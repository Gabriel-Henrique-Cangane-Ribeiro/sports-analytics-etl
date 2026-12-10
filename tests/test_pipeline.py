"""Testes de ponta a ponta sobre a liga fictícia, comparando com o gabarito do gerador."""

from collections import defaultdict

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from matchdata import pipeline, quality, samples
from matchdata.models import (
    EtlRun,
    Incident,
    Lineup,
    Match,
    MatchResult,
    MatchStatistics,
    Player,
    Standing,
    Team,
    TopScorer,
)


def count(engine, model) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model))


def test_every_check_passes(loaded):
    _, report = loaded
    assert report.failures == []
    assert len(report.checks) == 10


def test_bronze_holds_each_match_once(loaded, expected):
    engine, _ = loaded
    assert count(engine, Match) == len(expected) == 56
    assert count(engine, Team) == 8
    assert count(engine, Player) == 8 * 16


def test_only_finished_matches_reach_silver(loaded, expected):
    engine, _ = loaded
    finished = [match for match in expected if match.status == "finished"]
    assert {match.status for match in expected} == {"finished", "postponed", "notstarted"}
    assert count(engine, MatchResult) == len(finished)


def test_scores_in_silver_match_the_generated_results(loaded, expected):
    engine, _ = loaded
    with Session(engine) as session:
        stored = {
            row.match_id: (row.home_score, row.away_score)
            for row in session.scalars(select(MatchResult))
        }
    assert stored == {
        match.id: (match.home_score, match.away_score)
        for match in expected
        if match.status == "finished"
    }


def test_standings_match_an_independent_calculation(loaded, expected):
    engine, _ = loaded
    points, goal_difference = defaultdict(int), defaultdict(int)
    for match in expected:
        if match.status != "finished":
            continue
        home, away = match.home_score, match.away_score
        points[match.home_team_id] += 3 if home > away else 1 if home == away else 0
        points[match.away_team_id] += 3 if away > home else 1 if home == away else 0
        goal_difference[match.home_team_id] += home - away
        goal_difference[match.away_team_id] += away - home

    with Session(engine) as session:
        standings = session.scalars(select(Standing).order_by(Standing.position)).all()

    assert {row.team_id: row.points for row in standings} == dict(points)
    assert {row.team_id: row.goal_difference for row in standings} == dict(goal_difference)
    assert [row.position for row in standings] == list(range(1, 9))
    ordering = [(row.points, row.goal_difference, row.goals_for) for row in standings]
    assert ordering == sorted(ordering, reverse=True)


def test_top_scorers_are_ranked_by_goals(loaded):
    engine, _ = loaded
    with Session(engine) as session:
        scorers = session.scalars(select(TopScorer).order_by(TopScorer.position)).all()
    goals = [row.goals for row in scorers]
    assert goals == sorted(goals, reverse=True)
    assert min(goals) >= 1


def test_player_names_are_cleaned(loaded):
    engine, _ = loaded
    with Session(engine) as session:
        names = session.scalars(select(Player.name)).all()
    assert all(name == " ".join(name.split()) for name in names)


def test_match_without_statistics_is_flagged_not_dropped(loaded, expected):
    engine, _ = loaded
    finished = sum(match.status == "finished" for match in expected)
    with Session(engine) as session:
        flagged = session.scalars(
            select(Match).where(Match.status == "finished", Match.has_statistics.is_(False))
        ).all()
    assert len(flagged) == 1
    assert flagged[0].has_lineups and flagged[0].has_incidents
    assert count(engine, MatchStatistics) == finished - 1


def test_rerun_does_not_duplicate_rows(loaded, source):
    engine, first = loaded
    before = {model: count(engine, model) for model in (Match, Lineup, Incident, Standing)}

    second = pipeline.run(engine, source, source.available_days())

    assert second.ok
    assert second.stages == first.stages
    assert {model: count(engine, model) for model in before} == before


def test_each_stage_is_logged(loaded):
    engine, report = loaded
    with Session(engine) as session:
        runs = session.scalars(select(EtlRun).where(EtlRun.run_id == report.run_id)).all()
    assert [run.stage for run in runs] == ["bronze", "silver", "gold"]
    assert all(run.status == "ok" for run in runs)


def test_score_change_at_the_source_updates_every_layer(loaded, source, expected):
    engine, _ = loaded
    match = next(m for m in expected if m.status == "finished" and m.home_score == m.away_score)

    class Corrected:
        """Origem que devolve um placar corrigido para uma partida."""

        def __getattr__(self, name):
            return getattr(source, name)

        def scheduled_events(self, day):
            events = source.scheduled_events(day)
            for event in events:
                if event["id"] == match.id:
                    event["homeScore"] = {"current": match.home_score + 1}
            return events

    report = pipeline.run(engine, Corrected(), source.available_days())

    with Session(engine) as session:
        result = session.get(MatchResult, match.id)
    assert (result.result, result.home_points, result.away_points) == ("H", 3, 0)
    failed = {check.name for check in report.failures}
    assert failed == {"incident_goals_match_score", "player_goals_match_score"}


def test_failed_run_leaves_the_database_untouched(loaded, source):
    engine, _ = loaded
    before = count(engine, Match)

    class Broken:
        def scheduled_events(self, day):
            return [{"id": 999}]  # evento sem os campos obrigatórios

    try:
        pipeline.run(engine, Broken(), source.available_days()[:1])
    except KeyError:
        pass
    else:
        raise AssertionError("a carga deveria ter falhado")

    assert count(engine, Match) == before
    with Session(engine) as session:
        assert all(check.passed for check in quality.run_checks(session))


def test_samples_are_deterministic(tmp_path):
    first = samples.generate(tmp_path / "a")
    second = samples.generate(tmp_path / "b")
    assert first == second
    file = "event/500010/lineups.json"
    assert (tmp_path / "a" / file).read_bytes() == (tmp_path / "b" / file).read_bytes()


def test_gold_tables_can_be_queried_with_plain_sql(loaded):
    engine, _ = loaded
    with engine.connect() as connection:
        leader = connection.execute(
            text(
                "SELECT t.name, s.points FROM gold_standings AS s "
                "INNER JOIN bronze_teams AS t ON t.id = s.team_id WHERE s.position = 1"
            )
        ).one()
    assert leader.points > 0

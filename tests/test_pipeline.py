"""Testes de ponta a ponta sobre as ligas fictícias, comparando com o gabarito do gerador."""

from collections import defaultdict

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from sportsdata import pipeline, quality, samples
from sportsdata.models import (
    EtlRun,
    Incident,
    Lineup,
    Match,
    MatchResult,
    MatchStatistic,
    Player,
    PlayerLeader,
    PlayerMatch,
    PlayerStatistic,
    Standing,
    Team,
    TeamStatistic,
    Tournament,
)
from sportsdata.sports import SPORTS

SEASON = {"football": 9101, "ice_hockey": 9102}
TEAMS = {"football": 8, "ice_hockey": 6}


def count(engine, model, *where) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model).where(*where))


def finished(matches):
    return [match for match in matches if match.status == "finished"]


def test_every_check_passes(loaded):
    _, report = loaded
    assert report.failures == []
    assert len(report.checks) == 16


def test_bronze_holds_each_match_once(loaded, expected):
    engine, _ = loaded
    assert len(expected["football"]) == 56 and len(expected["ice_hockey"]) == 30
    assert count(engine, Match) == 56 + 30
    assert count(engine, Team) == 8 + 6
    assert count(engine, Player) == 8 * 16 + 6 * 20
    with Session(engine) as session:
        sports = session.scalars(select(Tournament.sport).order_by(Tournament.id)).all()
    assert sports == ["football", "ice_hockey"]


@pytest.mark.parametrize("sport", list(SPORTS))
def test_only_finished_matches_reach_silver(loaded, expected, sport):
    engine, _ = loaded
    assert {match.status for match in expected[sport]} == {"finished", "postponed", "notstarted"}
    assert count(engine, MatchResult, MatchResult.sport == sport) == len(finished(expected[sport]))


def test_scores_in_silver_match_the_generated_results(loaded, expected):
    engine, _ = loaded
    with Session(engine) as session:
        stored = {
            row.match_id: (row.home_score, row.away_score, row.decided_in)
            for row in session.scalars(select(MatchResult))
        }
    assert stored == {
        match.id: (match.home_score, match.away_score, match.decided_in)
        for matches in expected.values()
        for match in finished(matches)
    }


@pytest.mark.parametrize("sport", list(SPORTS))
def test_standings_match_an_independent_calculation(loaded, expected, sport):
    engine, _ = loaded
    rule = SPORTS[sport]
    points, goal_difference = defaultdict(int), defaultdict(int)
    for match in finished(expected[sport]):
        home, away = match.home_score, match.away_score
        if home == away:
            home_points = away_points = rule.draw_points
        else:
            consolation = rule.overtime_loss_points if match.decided_in != "regulation" else 0
            home_points = rule.win_points if home > away else consolation
            away_points = rule.win_points if away > home else consolation
        points[match.home_team_id] += home_points
        points[match.away_team_id] += away_points
        goal_difference[match.home_team_id] += home - away
        goal_difference[match.away_team_id] += away - home

    with Session(engine) as session:
        standings = session.scalars(
            select(Standing).where(Standing.season_id == SEASON[sport]).order_by(Standing.position)
        ).all()

    assert {row.team_id: row.points for row in standings} == dict(points)
    assert {row.team_id: row.goal_difference for row in standings} == dict(goal_difference)
    assert [row.position for row in standings] == list(range(1, TEAMS[sport] + 1))
    ordering = [(row.points, row.wins, row.goal_difference, row.goals_for) for row in standings]
    assert ordering == sorted(ordering, reverse=True)


def test_draws_and_overtime_losses_follow_the_sport(loaded, expected):
    engine, _ = loaded
    with Session(engine) as session:
        totals = {
            sport: session.execute(
                select(func.sum(Standing.draws), func.sum(Standing.overtime_losses)).where(
                    Standing.season_id == season
                )
            ).one()
            for sport, season in SEASON.items()
        }
    beyond_regulation = [
        m for m in finished(expected["ice_hockey"]) if m.decided_in != "regulation"
    ]
    assert {match.decided_in for match in beyond_regulation} == {"overtime", "shootout"}
    assert tuple(totals["ice_hockey"]) == (0, len(beyond_regulation))
    assert totals["football"][0] > 0 and totals["football"][1] == 0


def test_shootout_goal_counts_for_the_score_but_for_no_player(loaded, expected):
    engine, _ = loaded
    match = next(m for m in finished(expected["ice_hockey"]) if m.decided_in == "shootout")
    with Session(engine) as session:
        credited = session.scalar(
            select(func.sum(PlayerMatch.goals)).where(PlayerMatch.match_id == match.id)
        )
        deciding = session.scalars(
            select(Incident).where(
                Incident.match_id == match.id, Incident.incident_class == "shootout"
            )
        ).all()
    assert credited == match.home_score + match.away_score - 1
    assert len(deciding) == 1
    assert deciding[0].is_home == (match.home_score > match.away_score)


@pytest.mark.parametrize(("sport", "rank"), [("football", "goals"), ("ice_hockey", "points")])
def test_leaders_are_ranked_by_the_metric_of_the_sport(loaded, sport, rank):
    engine, _ = loaded
    assert SPORTS[sport].leaders_rank == f"{rank}_rank"
    with Session(engine) as session:
        leaders = session.scalars(
            select(PlayerLeader)
            .where(PlayerLeader.season_id == SEASON[sport])
            .order_by(getattr(PlayerLeader, f"{rank}_rank"))
        ).all()
    values = [getattr(row, rank) for row in leaders]
    assert values == sorted(values, reverse=True)
    assert all(row.points == row.goals + row.assists > 0 for row in leaders)


def test_player_names_are_cleaned(loaded):
    engine, _ = loaded
    with Session(engine) as session:
        names = session.scalars(select(Player.name)).all()
    assert all(name == " ".join(name.split()) for name in names)


def test_statistics_are_stored_long_with_canonical_names(loaded):
    engine, _ = loaded
    with Session(engine) as session:
        by_sport = defaultdict(set)
        rows = session.execute(
            select(MatchResult.sport, MatchStatistic.statistic)
            .join(MatchStatistic, MatchStatistic.match_id == MatchResult.match_id)
            .distinct()
        )
        for sport, statistic in rows:
            by_sport[sport].add(statistic)
        goalies_with_saves = session.scalar(
            select(func.count())
            .select_from(PlayerStatistic)
            .where(PlayerStatistic.statistic == "saves")
        )
    for key, sport in SPORTS.items():
        # só o que o modelo conhece é guardado ("Offsides" e "Giveaways" ficam de fora)
        assert by_sport[key] == set(sport.match_statistics.values())
    assert by_sport["football"] & by_sport["ice_hockey"] == {"shots_on_target"}
    assert goalies_with_saves == 2 * count(engine, MatchResult, MatchResult.sport == "ice_hockey")


def test_team_statistics_average_what_the_matches_reported(loaded):
    engine, _ = loaded
    with Session(engine) as session:
        row = session.scalars(
            select(TeamStatistic).where(
                TeamStatistic.season_id == SEASON["football"],
                TeamStatistic.statistic == "ball_possession",
            )
        ).first()
        possession = session.scalar(
            select(func.sum(TeamStatistic.total) / func.sum(TeamStatistic.matches)).where(
                TeamStatistic.statistic == "ball_possession"
            )
        )
    assert row.average == pytest.approx(row.total / row.matches)
    assert possession == pytest.approx(50)  # a posse dos dois lados soma 100 em todo jogo


@pytest.mark.parametrize("sport", list(SPORTS))
def test_match_without_statistics_is_flagged_not_dropped(loaded, expected, sport):
    engine, _ = loaded
    ids = [match.id for match in expected[sport]]
    with Session(engine) as session:
        flagged = session.scalars(
            select(Match).where(
                Match.id.in_(ids), Match.status == "finished", Match.has_statistics.is_(False)
            )
        ).all()
    assert len(flagged) == 1
    assert flagged[0].has_lineups and flagged[0].has_incidents
    assert count(engine, MatchResult, MatchResult.match_id == flagged[0].id) == 1


def test_rerun_does_not_duplicate_rows(loaded, feeds):
    engine, first = loaded
    models = (Match, Lineup, Incident, PlayerStatistic, MatchStatistic, Standing, PlayerLeader)
    before = {model: count(engine, model) for model in models}

    second = pipeline.run(engine, feeds)

    assert second.ok
    assert second.stages == first.stages
    assert {model: count(engine, model) for model in models} == before


def test_one_sport_can_be_reloaded_without_touching_the_other(loaded, feeds):
    engine, _ = loaded
    before = count(engine, Match)

    report = pipeline.run(engine, [feed for feed in feeds if feed.sport.key == "ice_hockey"])

    assert report.ok
    assert list(report.stages) == ["bronze.ice_hockey", "silver", "gold"]
    assert count(engine, Match) == before
    assert count(engine, Standing) == sum(TEAMS.values())


def test_each_stage_is_logged(loaded):
    engine, report = loaded
    with Session(engine) as session:
        runs = session.scalars(select(EtlRun).where(EtlRun.run_id == report.run_id)).all()
    assert [run.stage for run in runs] == ["bronze.football", "bronze.ice_hockey", "silver", "gold"]
    assert all(run.status == "ok" for run in runs)


class Corrected:
    """Origem que devolve um placar alterado para uma partida."""

    def __init__(self, source, match_id, **scores):
        self._source, self._match_id, self._scores = source, match_id, scores

    def __getattr__(self, name):
        return getattr(self._source, name)

    def scheduled_events(self, day):
        events = self._source.scheduled_events(day)
        for event in events:
            if event["id"] == self._match_id:
                event.update(self._scores)
        return events


def test_score_change_at_the_source_updates_every_layer(loaded, feeds, expected):
    engine, _ = loaded
    match = next(m for m in finished(expected["football"]) if m.home_score == m.away_score)
    football = next(feed for feed in feeds if feed.sport.key == "football")
    corrected = Corrected(football.source, match.id, homeScore={"current": match.home_score + 1})

    report = pipeline.run(engine, [pipeline.Feed(football.sport, corrected, football.days)])

    with Session(engine) as session:
        result = session.get(MatchResult, match.id)
    assert (result.result, result.home_points, result.away_points) == ("H", 3, 0)
    failed = {check.name for check in report.failures}
    assert failed == {"incident_goals_match_score", "player_goals_match_score"}


def test_tied_hockey_score_stays_out_of_silver_and_is_reported(loaded, feeds, expected):
    engine, _ = loaded
    match = next(m for m in finished(expected["ice_hockey"]) if m.decided_in == "regulation")
    hockey = next(feed for feed in feeds if feed.sport.key == "ice_hockey")
    tied = Corrected(hockey.source, match.id, homeScore={"current": 2}, awayScore={"current": 2})

    report = pipeline.run(engine, [pipeline.Feed(hockey.sport, tied, hockey.days)])

    assert count(engine, MatchResult, MatchResult.match_id == match.id) == 0
    assert "every_finished_match_is_in_silver" in {check.name for check in report.failures}


def test_failed_run_leaves_the_database_untouched(loaded, feeds):
    engine, _ = loaded
    before = count(engine, Match)

    class Broken:
        def scheduled_events(self, day):
            return [{"id": 999}]  # evento sem os campos obrigatórios

    feed = pipeline.Feed(SPORTS["football"], Broken(), list(feeds[0].days)[:1])
    with pytest.raises(KeyError):
        pipeline.run(engine, [feed])

    assert count(engine, Match) == before
    with Session(engine) as session:
        assert all(check.passed for check in quality.run_checks(session))


def test_samples_are_deterministic(tmp_path):
    first = samples.generate(tmp_path / "a")
    second = samples.generate(tmp_path / "b")
    only_hockey = samples.generate(tmp_path / "c", ["ice_hockey"])

    assert first == second
    assert only_hockey["ice_hockey"] == first["ice_hockey"]
    for file in ("football/event/500010/lineups.json", "ice_hockey/event/700010/incidents.json"):
        assert (tmp_path / "a" / file).read_bytes() == (tmp_path / "b" / file).read_bytes()


def test_gold_tables_can_be_queried_with_plain_sql(loaded):
    engine, _ = loaded
    with engine.connect() as connection:
        leaders = connection.execute(
            text(
                "SELECT o.sport, t.name, s.points FROM gold_standings AS s "
                "INNER JOIN bronze_teams AS t ON t.id = s.team_id "
                "INNER JOIN bronze_seasons AS e ON e.id = s.season_id "
                "INNER JOIN bronze_tournaments AS o ON o.id = e.tournament_id "
                "WHERE s.position = 1 ORDER BY o.sport"
            )
        ).all()
    assert [row.sport for row in leaders] == ["football", "ice_hockey"]
    assert all(row.points > 0 for row in leaders)

"""Linha de comando: ``python -m sportsdata demo``."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from sqlalchemy import Engine, text

from . import pipeline, samples
from .database import DEFAULT_URL, connect
from .source import FileSource
from .sports import SPORTS, Sport

_SEASONS = """
    SELECT s.id, s.name FROM bronze_seasons AS s
    INNER JOIN bronze_tournaments AS t ON t.id = s.tournament_id
    WHERE t.sport = :sport ORDER BY s.id
"""
_STANDINGS = """
    SELECT s.position, t.name, s.played, s.wins, s.draws, s.losses, s.overtime_losses,
           s.goals_for, s.goals_against, s.goal_difference, s.points
    FROM gold_standings AS s INNER JOIN bronze_teams AS t ON t.id = s.team_id
    WHERE s.season_id = :season ORDER BY s.position
"""
_LEADERS = """
    SELECT g.{rank}, p.name, t.name, g.matches, g.goals, g.assists, g.points
    FROM gold_player_leaders AS g
    INNER JOIN bronze_players AS p ON p.id = g.player_id
    INNER JOIN bronze_teams AS t ON t.id = g.team_id
    WHERE g.season_id = :season AND g.{rank} <= 5
    ORDER BY g.{rank}
"""


def _print_season(connection, sport: Sport, season_id: int, season_name: str) -> None:
    # V vitórias, E empates, D derrotas, DP derrotas na prorrogação ou nos pênaltis
    outcomes = ("V", "E", "D") if sport.allows_draw else ("V", "D", "DP")
    header = "".join(f"{label:>4}" for label in ("J", *outcomes, "GP", "GC", "SG"))
    print(f"\n{sport.label} · {season_name}")
    print(f"{'#':>2}  {'time':<22}{header}{'PTS':>5}")
    for row in connection.execute(text(_STANDINGS), {"season": season_id}):
        position, name, played, wins, draws, losses, overtime_losses, *goals, points = row
        results = (wins, draws, losses) if sport.allows_draw else (wins, losses, overtime_losses)
        numbers = "".join(f"{number:>4}" for number in (played, *results, *goals))
        print(f"{position:>2}  {name:<22}{numbers}{points:>5}")

    print(f"\n{'#':>2}  {'jogador':<20}{'time':<22}{'J':>3}{'G':>4}{'A':>4}{'PTS':>5}")
    leaders = text(_LEADERS.format(rank=sport.leaders_rank))
    for rank, player, team, *numbers, points in connection.execute(leaders, {"season": season_id}):
        columns = f"{numbers[0]:>3}" + "".join(f"{number:>4}" for number in numbers[1:])
        print(f"{rank:>2}  {player:<20}{team:<22}{columns}{points:>5}")


def _print_report(engine: Engine, report: pipeline.RunReport, sports: list[Sport]) -> None:
    print(f"\nexecução {report.run_id}")
    width = max(len(stage) for stage in report.stages) + 2
    for stage, rows in report.stages.items():
        print(
            f"  {stage:<{width}}" + ", ".join(f"{table}={count}" for table, count in rows.items())
        )
    passed = len(report.checks) - len(report.failures)
    print(f"  verificações: {passed} de {len(report.checks)} aprovadas")
    for check in report.failures:
        print(f"    FALHOU {check.name}: {check.detail}")

    with engine.connect() as connection:
        for sport in sports:
            for season_id, season_name in connection.execute(text(_SEASONS), {"sport": sport.key}):
                _print_season(connection, sport, season_id, season_name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sportsdata", description=__doc__)
    parser.add_argument("command", choices=("samples", "run", "demo"))
    parser.add_argument(
        "--sport", action="append", choices=tuple(SPORTS), help="limita a um esporte (pode repetir)"
    )
    parser.add_argument("--samples-dir", default="data/samples", type=Path)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", DEFAULT_URL),
        help="URL do SQLAlchemy (padrão: variável DATABASE_URL ou SQLite local)",
    )
    args = parser.parse_args(argv)
    sports = [SPORTS[key] for key in args.sport or SPORTS]

    if args.command in ("samples", "demo"):
        generated = samples.generate(args.samples_dir, [sport.key for sport in sports])
        for sport in sports:
            folder = args.samples_dir / sport.key
            print(f"{sport.label}: {len(generated[sport.key])} partidas de exemplo em {folder}")
    if args.command in ("run", "demo"):
        feeds = []
        for sport in sports:
            source = FileSource(args.samples_dir / sport.key)
            feeds.append(pipeline.Feed(sport, source, source.available_days()))
        engine = connect(args.database_url)
        report = pipeline.run(engine, feeds)
        _print_report(engine, report, sports)
        return 0 if report.ok else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

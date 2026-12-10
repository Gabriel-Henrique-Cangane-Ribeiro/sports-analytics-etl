"""Linha de comando: ``python -m matchdata demo``."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from sqlalchemy import text

from . import pipeline, samples
from .database import DEFAULT_URL, connect
from .source import FileSource

_STANDINGS = """
    SELECT s.position, t.name, s.played, s.wins, s.draws, s.losses,
           s.goals_for, s.goals_against, s.goal_difference, s.points
    FROM gold_standings AS s INNER JOIN bronze_teams AS t ON t.id = s.team_id
    ORDER BY s.season_id, s.position
"""
_TOP_SCORERS = """
    SELECT g.position, p.name, t.name, g.goals, g.assists, g.matches
    FROM gold_top_scorers AS g
    INNER JOIN bronze_players AS p ON p.id = g.player_id
    INNER JOIN bronze_teams AS t ON t.id = g.team_id
    WHERE g.position <= 5
    ORDER BY g.season_id, g.position
"""


def _print_report(engine, report: pipeline.RunReport) -> None:
    print(f"\nexecução {report.run_id}")
    for stage, rows in report.stages.items():
        print(f"  {stage:<7}" + ", ".join(f"{table}={count}" for table, count in rows.items()))
    passed = len(report.checks) - len(report.failures)
    print(f"  verificações: {passed} de {len(report.checks)} aprovadas")
    for check in report.failures:
        print(f"    FALHOU {check.name}: {check.detail}")

    with engine.connect() as connection:
        header = "".join(f"{label:>3}" for label in "JVED")
        header += "".join(f"{label:>4}" for label in ("GP", "GC", "SG"))
        print(f"\n{'#':>2}  {'time':<22}{header}{'PTS':>5}")
        for row in connection.execute(text(_STANDINGS)):
            position, name, *numbers, points = row
            columns = "".join(f"{number:>3}" for number in numbers[:4])
            columns += "".join(f"{number:>4}" for number in numbers[4:])
            print(f"{position:>2}  {name:<22}{columns}{points:>5}")

        print(f"\n{'#':>2}  {'artilheiro':<22}{'time':<22}{'gols':>5}{'assist.':>8}{'jogos':>6}")
        for position, player, team, goals, assists, matches in connection.execute(
            text(_TOP_SCORERS)
        ):
            print(f"{position:>2}  {player:<22}{team:<22}{goals:>5}{assists:>8}{matches:>6}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="matchdata", description=__doc__)
    parser.add_argument("command", choices=("samples", "run", "demo"))
    parser.add_argument("--samples-dir", default="data/samples", type=Path)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", DEFAULT_URL),
        help="URL do SQLAlchemy (padrão: variável DATABASE_URL ou SQLite local)",
    )
    args = parser.parse_args(argv)

    if args.command in ("samples", "demo"):
        matches = samples.generate(args.samples_dir)
        print(f"{len(matches)} partidas de exemplo geradas em {args.samples_dir}")
    if args.command in ("run", "demo"):
        source = FileSource(args.samples_dir)
        engine = connect(args.database_url)
        report = pipeline.run(engine, source, source.available_days())
        _print_report(engine, report)
        return 0 if report.ok else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Orquestra os três estágios em uma transação e registra a execução."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from . import aggregate, load, quality, refine
from .models import EtlRun
from .source import Source


@dataclass
class RunReport:
    run_id: str
    stages: dict[str, dict[str, int]] = field(default_factory=dict)
    checks: list[quality.Check] = field(default_factory=list)

    @property
    def failures(self) -> list[quality.Check]:
        return [check for check in self.checks if not check.passed]

    @property
    def ok(self) -> bool:
        return not self.failures


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _stage(
    session: Session, report: RunReport, name: str, work: Callable[[], dict[str, int]]
) -> None:
    started = _now()
    rows = work()
    report.stages[name] = rows
    session.add(
        EtlRun(
            run_id=report.run_id,
            stage=name,
            started_at=started,
            finished_at=_now(),
            rows=sum(rows.values()),
            status="ok",
            detail=", ".join(f"{table}={count}" for table, count in rows.items())[:500],
        )
    )


def run(engine: Engine, source: Source, days: Iterable[date]) -> RunReport:
    """Executa bronze, silver, gold e as verificações.

    Tudo acontece em uma única transação: se um estágio falhar, o banco volta ao
    estado anterior à execução.
    """
    report = RunReport(run_id=uuid.uuid4().hex[:12])
    with Session(engine) as session, session.begin():
        _stage(session, report, "bronze", lambda: dict(load.load_days(session, source, days)))
        _stage(
            session,
            report,
            "silver",
            lambda: {"silver_match_results": refine.build_match_results(session)},
        )
        _stage(session, report, "gold", lambda: aggregate.build_gold(session))
        report.checks = quality.run_checks(session)
    return report

"""Estágio 2 (silver): partidas válidas para análise, com resultado derivado."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import Match, MatchResult


def build_match_results(session: Session) -> int:
    """Recria ``silver_match_results`` com as partidas encerradas que têm placar."""
    session.execute(delete(MatchResult))
    finished = session.scalars(
        select(Match).where(
            Match.status == "finished",
            Match.home_score.is_not(None),
            Match.away_score.is_not(None),
        )
    )

    results = []
    for match in finished:
        if match.home_score > match.away_score:
            result, home_points, away_points = "H", 3, 0
        elif match.home_score < match.away_score:
            result, home_points, away_points = "A", 0, 3
        else:
            result, home_points, away_points = "D", 1, 1
        results.append(
            MatchResult(
                match_id=match.id,
                season_id=match.season_id,
                round=match.round,
                match_date=match.start_time.date(),
                home_team_id=match.home_team_id,
                away_team_id=match.away_team_id,
                home_score=match.home_score,
                away_score=match.away_score,
                result=result,
                home_points=home_points,
                away_points=away_points,
            )
        )
    session.add_all(results)
    session.flush()
    return len(results)

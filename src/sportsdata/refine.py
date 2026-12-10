"""Estágio 2 (silver): partidas válidas para análise e desempenho por jogador."""

from __future__ import annotations

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from .models import Match, MatchResult, PlayerMatch, Season, Tournament
from .sports import SPORTS

PLAYER_MATCHES_SQL = """
INSERT INTO silver_player_matches (
    match_id, player_id, season_id, team_id, goals, assists, shots
)
SELECT
    s.match_id,
    s.player_id,
    r.season_id,
    MAX(s.team_id) AS team_id,
    CAST(COALESCE(SUM(CASE WHEN s.statistic = 'goals' THEN s.value END), 0) AS INTEGER),
    CAST(COALESCE(SUM(CASE WHEN s.statistic = 'assists' THEN s.value END), 0) AS INTEGER),
    CAST(COALESCE(SUM(CASE WHEN s.statistic = 'shots' THEN s.value END), 0) AS INTEGER)
FROM bronze_player_statistics AS s
INNER JOIN silver_match_results AS r ON r.match_id = s.match_id
GROUP BY s.match_id, s.player_id, r.season_id
"""
"""Passa as estatísticas do formato longo para colunas, só com as métricas comuns."""


def build_match_results(session: Session) -> int:
    """Recria ``silver_match_results`` com as partidas encerradas que têm placar válido.

    O resultado e os pontos seguem a regra do esporte do torneio. Uma partida com
    placar impossível para o esporte fica de fora, e a verificação
    ``every_finished_match_is_in_silver`` acusa a falta.
    """
    session.execute(delete(MatchResult))
    finished = session.execute(
        select(Match, Tournament.sport)
        .join(Season, Season.id == Match.season_id)
        .join(Tournament, Tournament.id == Season.tournament_id)
        .where(
            Match.status == "finished",
            Match.home_score.is_not(None),
            Match.away_score.is_not(None),
        )
    )

    results = []
    for match, sport_key in finished:
        outcome = SPORTS[sport_key].outcome(match.home_score, match.away_score, match.decided_in)
        if outcome is None:
            continue
        result, home_points, away_points = outcome
        results.append(
            MatchResult(
                match_id=match.id,
                sport=sport_key,
                season_id=match.season_id,
                round=match.round,
                match_date=match.start_time.date(),
                home_team_id=match.home_team_id,
                away_team_id=match.away_team_id,
                home_score=match.home_score,
                away_score=match.away_score,
                decided_in=match.decided_in,
                result=result,
                home_points=home_points,
                away_points=away_points,
            )
        )
    session.add_all(results)
    session.flush()
    return len(results)


def build_player_matches(session: Session) -> int:
    """Recria ``silver_player_matches`` a partir das estatísticas da bronze."""
    session.execute(delete(PlayerMatch))
    session.execute(text(PLAYER_MATCHES_SQL))
    return session.scalar(select(func.count()).select_from(PlayerMatch))


def build_silver(session: Session) -> dict[str, int]:
    return {
        MatchResult.__tablename__: build_match_results(session),
        PlayerMatch.__tablename__: build_player_matches(session),
    }

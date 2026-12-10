"""Verificações de consistência entre as camadas.

Os dados de uma partida chegam por caminhos diferentes (placar, lances,
estatísticas por jogador). As verificações cruzam essas fontes: se o placar diz
2 a 1, tem de haver dois gols de um lado e um do outro nos lances e na soma dos
jogadores, e a classificação tem de fechar com os resultados.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


_QUERIES = {
    # Cada consulta devolve o número de violações: zero significa aprovado.
    "finished_match_has_score": """
        SELECT COUNT(*) FROM bronze_matches
        WHERE status = 'finished' AND (home_score IS NULL OR away_score IS NULL)
    """,
    "incident_goals_match_score": """
        SELECT COUNT(*) FROM bronze_matches AS m
        WHERE m.has_incidents AND m.status = 'finished' AND (
            m.home_score <> (SELECT COUNT(*) FROM bronze_incidents AS i
                             WHERE i.match_id = m.id AND i.incident_type = 'goal' AND i.is_home)
            OR m.away_score <> (SELECT COUNT(*) FROM bronze_incidents AS i
                                WHERE i.match_id = m.id AND i.incident_type = 'goal'
                                  AND NOT i.is_home)
        )
    """,
    "player_goals_match_score": """
        SELECT COUNT(*) FROM bronze_matches AS m
        WHERE m.has_lineups AND m.status = 'finished' AND (
            m.home_score <> (SELECT COALESCE(SUM(s.goals), 0) FROM bronze_player_statistics AS s
                             WHERE s.match_id = m.id AND s.team_id = m.home_team_id)
            OR m.away_score <> (SELECT COALESCE(SUM(s.goals), 0) FROM bronze_player_statistics AS s
                                WHERE s.match_id = m.id AND s.team_id = m.away_team_id)
        )
    """,
    "possession_sums_to_100": """
        SELECT COUNT(*) FROM bronze_match_statistics
        WHERE ball_possession_home + ball_possession_away <> 100
    """,
    "every_finished_match_is_in_silver": """
        SELECT COUNT(*) FROM bronze_matches AS m
        WHERE m.status = 'finished' AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM silver_match_results AS r WHERE r.match_id = m.id)
    """,
    "standings_games_balance": """
        SELECT COUNT(*) FROM gold_standings WHERE played <> wins + draws + losses
    """,
    "standings_cover_all_results": """
        SELECT ABS((SELECT COALESCE(SUM(played), 0) FROM gold_standings)
                   - 2 * (SELECT COUNT(*) FROM silver_match_results))
    """,
    "standings_goals_balance": """
        SELECT ABS(COALESCE(SUM(goals_for), 0) - COALESCE(SUM(goals_against), 0))
        FROM gold_standings
    """,
    "standings_points_match_results": """
        SELECT ABS((SELECT COALESCE(SUM(points), 0) FROM gold_standings)
                   - (SELECT COALESCE(SUM(home_points + away_points), 0)
                      FROM silver_match_results))
    """,
    "top_scorers_within_goals_scored": """
        SELECT CASE WHEN (SELECT COALESCE(SUM(goals), 0) FROM gold_top_scorers)
                         > (SELECT COALESCE(SUM(home_score + away_score), 0)
                            FROM silver_match_results)
                    THEN 1 ELSE 0 END
    """,
}


def run_checks(session: Session) -> list[Check]:
    checks = []
    for name, query in _QUERIES.items():
        violations = session.scalar(text(query)) or 0
        checks.append(Check(name, violations == 0, f"violações={violations}"))
    return checks

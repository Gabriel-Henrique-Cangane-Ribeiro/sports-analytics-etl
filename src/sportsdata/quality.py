"""Verificações de consistência entre as camadas.

Os dados de uma partida chegam por caminhos diferentes (placar, lances,
estatísticas do jogo, estatísticas por jogador). As verificações cruzam essas
fontes: se o placar diz 2 a 1, tem de haver dois gols de um lado e um do outro
nos lances e na soma dos jogadores, e a classificação tem de fechar com os
resultados. Nenhuma consulta cita um esporte; cada uma vale onde o dado existe.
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


# Gols com a bola (ou o disco) em jogo: o gol que decide nos pênaltis entra no
# placar, mas não é creditado a nenhum jogador nem conta como finalização.
_HOME_IN_PLAY = """(m.home_score - CASE WHEN m.decided_in = 'shootout'
                                         AND m.home_score > m.away_score THEN 1 ELSE 0 END)"""
_AWAY_IN_PLAY = """(m.away_score - CASE WHEN m.decided_in = 'shootout'
                                         AND m.away_score > m.home_score THEN 1 ELSE 0 END)"""


def _player_total(statistic: str, team: str) -> str:
    return f"""(SELECT COALESCE(SUM(p.value), 0) FROM bronze_player_statistics AS p
                WHERE p.match_id = m.id AND p.statistic = '{statistic}'
                  AND p.team_id = m.{team}_team_id)"""


def _incident_total(expression: str, incident_type: str, side: str) -> str:
    return f"""(SELECT COALESCE({expression}, 0) FROM bronze_incidents AS i
                WHERE i.match_id = m.id AND i.incident_type = '{incident_type}'
                  AND {"i.is_home" if side == "home" else "NOT i.is_home"})"""


_QUERIES = {
    # Cada consulta devolve o número de violações: zero significa aprovado.
    "finished_match_has_score": """
        SELECT COUNT(*) FROM bronze_matches
        WHERE status = 'finished' AND (home_score IS NULL OR away_score IS NULL)
    """,
    "overtime_decision_has_a_winner": """
        SELECT COUNT(*) FROM bronze_matches
        WHERE status = 'finished' AND decided_in <> 'regulation' AND home_score = away_score
    """,
    "incident_goals_match_score": f"""
        SELECT COUNT(*) FROM bronze_matches AS m
        WHERE m.has_incidents AND m.status = 'finished' AND (
            m.home_score <> {_incident_total("COUNT(*)", "goal", "home")}
            OR m.away_score <> {_incident_total("COUNT(*)", "goal", "away")}
        )
    """,
    "player_goals_match_score": f"""
        SELECT COUNT(*) FROM bronze_matches AS m
        WHERE m.has_lineups AND m.status = 'finished' AND (
            {_HOME_IN_PLAY} <> {_player_total("goals", "home")}
            OR {_AWAY_IN_PLAY} <> {_player_total("goals", "away")}
        )
    """,
    "possession_sums_to_100": """
        SELECT COUNT(*) FROM bronze_match_statistics
        WHERE statistic = 'ball_possession' AND home_value + away_value <> 100
    """,
    "shots_on_target_cover_goals": f"""
        SELECT COUNT(*) FROM bronze_match_statistics AS s
        INNER JOIN bronze_matches AS m ON m.id = s.match_id
        WHERE s.statistic = 'shots_on_target'
          AND (s.home_value < {_HOME_IN_PLAY} OR s.away_value < {_AWAY_IN_PLAY})
    """,
    "penalty_minutes_match_incidents": f"""
        SELECT COUNT(*) FROM bronze_match_statistics AS s
        INNER JOIN bronze_matches AS m ON m.id = s.match_id
        WHERE s.statistic = 'penalty_minutes' AND m.has_incidents AND (
            s.home_value <> {_incident_total("SUM(i.penalty_minutes)", "penalty", "home")}
            OR s.away_value <> {_incident_total("SUM(i.penalty_minutes)", "penalty", "away")}
        )
    """,
    "penalty_minutes_match_players": f"""
        SELECT COUNT(*) FROM bronze_match_statistics AS s
        INNER JOIN bronze_matches AS m ON m.id = s.match_id
        WHERE s.statistic = 'penalty_minutes' AND m.has_lineups AND (
            s.home_value <> {_player_total("penalty_minutes", "home")}
            OR s.away_value <> {_player_total("penalty_minutes", "away")}
        )
    """,
    "saves_match_shots_faced": f"""
        SELECT COUNT(*) FROM bronze_match_statistics AS s
        INNER JOIN bronze_matches AS m ON m.id = s.match_id
        WHERE s.statistic = 'shots_on_target'
          AND EXISTS (SELECT 1 FROM bronze_player_statistics AS p
                      WHERE p.match_id = m.id AND p.statistic = 'saves')
          AND (
            {_player_total("saves", "home")} <> s.away_value - {_AWAY_IN_PLAY}
            OR {_player_total("saves", "away")} <> s.home_value - {_HOME_IN_PLAY}
        )
    """,
    "every_finished_match_is_in_silver": """
        SELECT COUNT(*) FROM bronze_matches AS m
        WHERE m.status = 'finished' AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM silver_match_results AS r WHERE r.match_id = m.id)
    """,
    "standings_games_balance": """
        SELECT COUNT(*) FROM gold_standings
        WHERE played <> wins + draws + losses + overtime_losses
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
    "leaders_within_goals_scored": """
        SELECT CASE WHEN (SELECT COALESCE(SUM(goals), 0) FROM gold_player_leaders)
                         > (SELECT COALESCE(SUM(home_score + away_score), 0)
                            FROM silver_match_results)
                    THEN 1 ELSE 0 END
    """,
    "team_statistics_match_bronze": """
        SELECT CAST(ROUND(ABS(
            (SELECT COALESCE(SUM(total), 0) FROM gold_team_statistics)
            - (SELECT COALESCE(SUM(COALESCE(s.home_value, 0) + COALESCE(s.away_value, 0)), 0)
               FROM bronze_match_statistics AS s
               INNER JOIN silver_match_results AS r ON r.match_id = s.match_id)
        )) AS INTEGER)
    """,
}


def run_checks(session: Session) -> list[Check]:
    checks = []
    for name, query in _QUERIES.items():
        violations = session.scalar(text(query)) or 0
        checks.append(Check(name, violations == 0, f"violações={violations}"))
    return checks

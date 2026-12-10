"""Estágio 3 (gold): classificação, líderes e médias por time, calculados em SQL.

As consultas não citam nenhum esporte. A regra de pontos já foi aplicada na
silver, e as estatísticas chegam em formato longo com nomes canônicos.
"""

from __future__ import annotations

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from .models import PlayerLeader, Standing, TeamStatistic

STANDINGS_SQL = """
INSERT INTO gold_standings (
    season_id, team_id, position, played, wins, draws, losses, overtime_losses,
    goals_for, goals_against, goal_difference, points
)
WITH sides AS (
    SELECT season_id, home_team_id AS team_id, home_score AS goals_for,
           away_score AS goals_against, home_points AS points,
           CASE WHEN result = 'H' THEN 'W' WHEN result = 'D' THEN 'D'
                WHEN decided_in = 'regulation' THEN 'L' ELSE 'OTL' END AS outcome
    FROM silver_match_results
    UNION ALL
    SELECT season_id, away_team_id, away_score, home_score, away_points,
           CASE WHEN result = 'A' THEN 'W' WHEN result = 'D' THEN 'D'
                WHEN decided_in = 'regulation' THEN 'L' ELSE 'OTL' END
    FROM silver_match_results
),
totals AS (
    SELECT
        season_id,
        team_id,
        COUNT(*) AS played,
        SUM(CASE WHEN outcome = 'W' THEN 1 ELSE 0 END) AS wins,
        SUM(CASE WHEN outcome = 'D' THEN 1 ELSE 0 END) AS draws,
        SUM(CASE WHEN outcome = 'L' THEN 1 ELSE 0 END) AS losses,
        SUM(CASE WHEN outcome = 'OTL' THEN 1 ELSE 0 END) AS overtime_losses,
        SUM(goals_for) AS goals_for,
        SUM(goals_against) AS goals_against,
        SUM(goals_for) - SUM(goals_against) AS goal_difference,
        SUM(points) AS points
    FROM sides
    GROUP BY season_id, team_id
)
SELECT
    season_id,
    team_id,
    ROW_NUMBER() OVER (
        PARTITION BY season_id
        ORDER BY points DESC, wins DESC, goal_difference DESC, goals_for DESC, team_id
    ) AS position,
    played, wins, draws, losses, overtime_losses,
    goals_for, goals_against, goal_difference, points
FROM totals
"""

PLAYER_LEADERS_SQL = """
INSERT INTO gold_player_leaders (
    season_id, player_id, team_id, matches, goals, assists, points, goals_rank, points_rank
)
WITH totals AS (
    SELECT
        season_id,
        player_id,
        MAX(team_id) AS team_id,
        COUNT(*) AS matches,
        SUM(goals) AS goals,
        SUM(assists) AS assists
    FROM silver_player_matches
    GROUP BY season_id, player_id
    HAVING SUM(goals) + SUM(assists) > 0
)
SELECT
    season_id, player_id, team_id, matches, goals, assists,
    goals + assists AS points,
    ROW_NUMBER() OVER (
        PARTITION BY season_id
        ORDER BY goals DESC, assists DESC, matches, player_id
    ) AS goals_rank,
    ROW_NUMBER() OVER (
        PARTITION BY season_id
        ORDER BY goals + assists DESC, goals DESC, matches, player_id
    ) AS points_rank
FROM totals
"""

TEAM_STATISTICS_SQL = """
INSERT INTO gold_team_statistics (season_id, team_id, statistic, matches, total, average)
WITH sides AS (
    SELECT r.season_id, r.home_team_id AS team_id, s.statistic, s.home_value AS value
    FROM bronze_match_statistics AS s
    INNER JOIN silver_match_results AS r ON r.match_id = s.match_id
    WHERE s.home_value IS NOT NULL
    UNION ALL
    SELECT r.season_id, r.away_team_id, s.statistic, s.away_value
    FROM bronze_match_statistics AS s
    INNER JOIN silver_match_results AS r ON r.match_id = s.match_id
    WHERE s.away_value IS NOT NULL
)
SELECT
    season_id, team_id, statistic,
    COUNT(*) AS matches,
    SUM(value) AS total,
    SUM(value) * 1.0 / COUNT(*) AS average
FROM sides
GROUP BY season_id, team_id, statistic
"""


def build_gold(session: Session) -> dict[str, int]:
    """Recria as tabelas da gold a partir da silver e devolve as linhas de cada uma."""
    rows = {}
    for model, statement in (
        (Standing, STANDINGS_SQL),
        (PlayerLeader, PLAYER_LEADERS_SQL),
        (TeamStatistic, TEAM_STATISTICS_SQL),
    ):
        session.execute(delete(model))
        session.execute(text(statement))
        rows[model.__tablename__] = session.scalar(select(func.count()).select_from(model))
    return rows

"""Estágio 3 (gold): classificação e artilharia, calculadas em SQL."""

from __future__ import annotations

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from .models import Standing, TopScorer

STANDINGS_SQL = """
INSERT INTO gold_standings (
    season_id, team_id, position, played, wins, draws, losses,
    goals_for, goals_against, goal_difference, points
)
WITH sides AS (
    SELECT season_id, home_team_id AS team_id, home_score AS goals_for,
           away_score AS goals_against, home_points AS points
    FROM silver_match_results
    UNION ALL
    SELECT season_id, away_team_id, away_score, home_score, away_points
    FROM silver_match_results
),
totals AS (
    SELECT
        season_id,
        team_id,
        COUNT(*) AS played,
        SUM(CASE WHEN points = 3 THEN 1 ELSE 0 END) AS wins,
        SUM(CASE WHEN points = 1 THEN 1 ELSE 0 END) AS draws,
        SUM(CASE WHEN points = 0 THEN 1 ELSE 0 END) AS losses,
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
        ORDER BY points DESC, goal_difference DESC, goals_for DESC, team_id
    ) AS position,
    played, wins, draws, losses, goals_for, goals_against, goal_difference, points
FROM totals
"""

TOP_SCORERS_SQL = """
INSERT INTO gold_top_scorers (
    season_id, player_id, position, team_id, matches, minutes_played, goals, assists
)
WITH totals AS (
    SELECT
        r.season_id,
        s.player_id,
        MAX(s.team_id) AS team_id,
        COUNT(*) AS matches,
        SUM(s.minutes_played) AS minutes_played,
        SUM(s.goals) AS goals,
        SUM(s.assists) AS assists
    FROM bronze_player_statistics AS s
    INNER JOIN silver_match_results AS r ON r.match_id = s.match_id
    GROUP BY r.season_id, s.player_id
    HAVING SUM(s.goals) > 0
)
SELECT
    season_id,
    player_id,
    ROW_NUMBER() OVER (
        PARTITION BY season_id
        ORDER BY goals DESC, assists DESC, minutes_played, player_id
    ) AS position,
    team_id, matches, minutes_played, goals, assists
FROM totals
"""


def build_gold(session: Session) -> dict[str, int]:
    """Recria as tabelas da gold a partir da silver e devolve as linhas de cada uma."""
    rows = {}
    for model, statement in ((Standing, STANDINGS_SQL), (TopScorer, TOP_SCORERS_SQL)):
        session.execute(delete(model))
        session.execute(text(statement))
        rows[model.__tablename__] = session.scalar(select(func.count()).select_from(model))
    return rows

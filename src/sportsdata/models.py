"""Modelo relacional das três camadas (SQLAlchemy 2.0).

As tabelas usam o prefixo da camada (``bronze_``, ``silver_``, ``gold_``) em vez
de schemas, para o mesmo modelo funcionar em SQLite e em PostgreSQL. As chaves
primárias da bronze são os próprios ids da origem, o que torna a carga idempotente.

O modelo é o mesmo para todos os esportes. As estatísticas ficam em formato
longo (uma linha por estatística), porque cada esporte tem as suas: incluir um
esporte não muda nenhuma tabela.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _key(target: str | None = None) -> Mapped[int]:
    """Coluna de chave primária sem autoincremento (o id vem da origem)."""
    if target is None:
        return mapped_column(primary_key=True, autoincrement=False)
    return mapped_column(ForeignKey(target), primary_key=True, autoincrement=False)


# --------------------------------------------------------------------------- bronze


class Tournament(Base):
    __tablename__ = "bronze_tournaments"

    id: Mapped[int] = _key()
    sport: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str | None] = mapped_column(String(255))


class Season(Base):
    __tablename__ = "bronze_seasons"

    id: Mapped[int] = _key()
    tournament_id: Mapped[int] = mapped_column(ForeignKey("bronze_tournaments.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    year: Mapped[str | None] = mapped_column(String(20))


class Team(Base):
    __tablename__ = "bronze_teams"

    id: Mapped[int] = _key()
    name: Mapped[str] = mapped_column(String(255))


class Player(Base):
    __tablename__ = "bronze_players"

    id: Mapped[int] = _key()
    name: Mapped[str] = mapped_column(String(255))
    position: Mapped[str | None] = mapped_column(String(10))


class Match(Base):
    __tablename__ = "bronze_matches"

    id: Mapped[int] = _key()
    season_id: Mapped[int] = mapped_column(ForeignKey("bronze_seasons.id"), index=True)
    home_team_id: Mapped[int] = mapped_column(ForeignKey("bronze_teams.id"), index=True)
    away_team_id: Mapped[int] = mapped_column(ForeignKey("bronze_teams.id"), index=True)
    status: Mapped[str] = mapped_column(String(30))
    start_time: Mapped[datetime]
    round: Mapped[int | None]
    home_score: Mapped[int | None]
    away_score: Mapped[int | None]
    decided_in: Mapped[str] = mapped_column(String(20), default="regulation")
    """``regulation``, ``overtime`` ou ``shootout``."""
    has_lineups: Mapped[bool] = mapped_column(default=False)
    has_statistics: Mapped[bool] = mapped_column(default=False)
    has_incidents: Mapped[bool] = mapped_column(default=False)


class Lineup(Base):
    __tablename__ = "bronze_lineups"

    match_id: Mapped[int] = _key("bronze_matches.id")
    player_id: Mapped[int] = _key("bronze_players.id")
    team_id: Mapped[int] = mapped_column(ForeignKey("bronze_teams.id"), index=True)
    is_home: Mapped[bool]
    is_starter: Mapped[bool]
    shirt_number: Mapped[int | None]


class PlayerStatistic(Base):
    """Uma estatística de um jogador em uma partida (formato longo)."""

    __tablename__ = "bronze_player_statistics"

    match_id: Mapped[int] = _key("bronze_matches.id")
    player_id: Mapped[int] = _key("bronze_players.id")
    statistic: Mapped[str] = mapped_column(String(40), primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("bronze_teams.id"), index=True)
    value: Mapped[float]


class MatchStatistic(Base):
    """Uma estatística de uma partida, com o valor de cada lado (formato longo)."""

    __tablename__ = "bronze_match_statistics"

    match_id: Mapped[int] = _key("bronze_matches.id")
    statistic: Mapped[str] = mapped_column(String(40), primary_key=True)
    home_value: Mapped[float | None]
    away_value: Mapped[float | None]


class Incident(Base):
    __tablename__ = "bronze_incidents"

    match_id: Mapped[int] = _key("bronze_matches.id")
    sequence: Mapped[int] = _key()
    incident_type: Mapped[str] = mapped_column(String(30))
    incident_class: Mapped[str | None] = mapped_column(String(30))
    minute: Mapped[int | None]
    is_home: Mapped[bool | None]
    player_id: Mapped[int | None] = mapped_column(ForeignKey("bronze_players.id"))
    player_in_id: Mapped[int | None] = mapped_column(ForeignKey("bronze_players.id"))
    player_out_id: Mapped[int | None] = mapped_column(ForeignKey("bronze_players.id"))
    penalty_minutes: Mapped[int | None]
    """Duração da penalidade, em esportes que punem com tempo fora do jogo."""
    home_score: Mapped[int | None]
    away_score: Mapped[int | None]


# --------------------------------------------------------------------------- silver


class MatchResult(Base):
    """Partidas encerradas, com resultado e pontos derivados pela regra do esporte."""

    __tablename__ = "silver_match_results"

    match_id: Mapped[int] = _key()
    sport: Mapped[str] = mapped_column(String(30), index=True)
    season_id: Mapped[int] = mapped_column(index=True)
    round: Mapped[int | None]
    match_date: Mapped[date]
    home_team_id: Mapped[int]
    away_team_id: Mapped[int]
    home_score: Mapped[int]
    away_score: Mapped[int]
    decided_in: Mapped[str] = mapped_column(String(20))
    result: Mapped[str] = mapped_column(String(1))
    home_points: Mapped[int]
    away_points: Mapped[int]


class PlayerMatch(Base):
    """Desempenho de cada jogador por partida, nas métricas comuns aos esportes."""

    __tablename__ = "silver_player_matches"

    match_id: Mapped[int] = _key()
    player_id: Mapped[int] = _key()
    season_id: Mapped[int] = mapped_column(index=True)
    team_id: Mapped[int]
    goals: Mapped[int]
    assists: Mapped[int]
    shots: Mapped[int]


# --------------------------------------------------------------------------- gold


class Standing(Base):
    """Classificação de cada temporada."""

    __tablename__ = "gold_standings"

    season_id: Mapped[int] = _key()
    team_id: Mapped[int] = _key()
    position: Mapped[int]
    played: Mapped[int]
    wins: Mapped[int]
    draws: Mapped[int]
    losses: Mapped[int]
    overtime_losses: Mapped[int]
    goals_for: Mapped[int]
    goals_against: Mapped[int]
    goal_difference: Mapped[int]
    points: Mapped[int]


class PlayerLeader(Base):
    """Jogadores com gol ou assistência na temporada, com dois rankings."""

    __tablename__ = "gold_player_leaders"

    season_id: Mapped[int] = _key()
    player_id: Mapped[int] = _key()
    team_id: Mapped[int]
    matches: Mapped[int]
    goals: Mapped[int]
    assists: Mapped[int]
    points: Mapped[int]
    """Gols mais assistências."""
    goals_rank: Mapped[int]
    points_rank: Mapped[int]


class TeamStatistic(Base):
    """Total e média por jogo de cada estatística, por time e temporada."""

    __tablename__ = "gold_team_statistics"

    season_id: Mapped[int] = _key()
    team_id: Mapped[int] = _key()
    statistic: Mapped[str] = mapped_column(String(40), primary_key=True)
    matches: Mapped[int]
    total: Mapped[float]
    average: Mapped[float]


# --------------------------------------------------------------------------- controle


class EtlRun(Base):
    """Registro de cada estágio executado."""

    __tablename__ = "etl_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    stage: Mapped[str] = mapped_column(String(30))
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime]
    rows: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(String(500))

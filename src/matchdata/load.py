"""Estágio 1 (bronze): carrega as respostas da origem no modelo relacional.

A carga é idempotente. Cadastros e partidas são gravados por chave (insere ou
atualiza); os dados dependentes de uma partida são substituídos por inteiro,
de modo que reprocessar um dia nunca duplica linhas.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date

from sqlalchemy import delete
from sqlalchemy.orm import Session

from . import parsing
from .models import (
    Incident,
    Lineup,
    Match,
    MatchStatistics,
    Player,
    PlayerStatistics,
    Season,
    Team,
    Tournament,
)
from .source import Source


def _upsert(session: Session, model: type, rows: Iterable[dict]) -> set[int]:
    """Insere ou atualiza pela chave e devolve os ids gravados."""
    ids = set()
    for row in rows:
        session.merge(model(**row))
        ids.add(row["id"])
    session.flush()
    return ids


def _replace(session: Session, model: type, match_id: int, rows: list[dict]) -> int:
    session.execute(delete(model).where(model.match_id == match_id))
    session.add_all(model(**row) for row in rows)
    session.flush()
    return len(rows)


def _load_details(session: Session, source: Source, match: dict) -> tuple[Counter, set[int]]:
    """Carrega escalações, estatísticas e lances de uma partida encerrada.

    Devolve as linhas gravadas por tabela e os ids dos jogadores encontrados.
    """
    rows: Counter = Counter()
    player_ids: set[int] = set()
    match_id = match["id"]
    flags = {"has_lineups": False, "has_statistics": False, "has_incidents": False}

    if (payload := source.lineups(match_id)) is not None:
        players, lineups, statistics = parsing.parse_lineups(
            match_id, match["home_team_id"], match["away_team_id"], payload
        )
        player_ids = _upsert(session, Player, players)
        rows["lineups"] += _replace(session, Lineup, match_id, lineups)
        rows["player_statistics"] += _replace(session, PlayerStatistics, match_id, statistics)
        flags["has_lineups"] = bool(lineups)

    if (payload := source.statistics(match_id)) is not None:
        statistics_row = parsing.parse_statistics(match_id, payload)
        rows["match_statistics"] += _replace(
            session, MatchStatistics, match_id, [statistics_row] if statistics_row else []
        )
        flags["has_statistics"] = statistics_row is not None

    if (payload := source.incidents(match_id)) is not None:
        incidents = parsing.parse_incidents(match_id, payload)
        rows["incidents"] += _replace(session, Incident, match_id, incidents)
        flags["has_incidents"] = bool(incidents)

    _upsert(session, Match, [{**match, **flags}])
    return rows, player_ids


def load_days(session: Session, source: Source, days: Iterable[date]) -> Counter:
    """Carrega a agenda dos dias informados e devolve as linhas gravadas por tabela."""
    rows: Counter = Counter()
    ids: dict[str, set[int]] = {
        name: set() for name in ("tournaments", "seasons", "teams", "matches", "players")
    }
    for day in days:
        for event in source.scheduled_events(day):
            if event["id"] in ids["matches"]:  # o mesmo jogo pode aparecer em dois dias
                continue

            parsed = parsing.parse_event(event)
            ids["tournaments"] |= _upsert(session, Tournament, [parsed["tournament"]])
            ids["seasons"] |= _upsert(session, Season, [parsed["season"]])
            ids["teams"] |= _upsert(session, Team, [parsed["home_team"], parsed["away_team"]])
            ids["matches"] |= _upsert(session, Match, [parsed["match"]])
            if parsed["match"]["status"] == "finished":
                detail_rows, player_ids = _load_details(session, source, parsed["match"])
                rows += detail_rows
                ids["players"] |= player_ids

    return Counter({name: len(found) for name, found in ids.items()}) + rows

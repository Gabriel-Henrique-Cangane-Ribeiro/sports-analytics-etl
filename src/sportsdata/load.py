"""Estágio 1 (bronze): carrega as respostas da origem no modelo relacional.

A carga é idempotente. Cadastros e partidas são gravados por chave (insere ou
atualiza); os dados dependentes de uma partida são substituídos por inteiro,
de modo que reprocessar um dia nunca duplica linhas.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date

from sqlalchemy import delete, insert
from sqlalchemy.orm import Session

from . import parsing
from .models import (
    Incident,
    Lineup,
    Match,
    MatchStatistic,
    Player,
    PlayerStatistic,
    Season,
    Team,
    Tournament,
)
from .source import Source
from .sports import Sport


class _Writer:
    """Grava cadastros e partidas por chave, uma vez por conteúdo.

    O mesmo time ou jogador aparece em dezenas de eventos; a linha só volta ao
    banco quando chega diferente da última gravada nesta execução.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._written: dict[tuple[type, int], dict] = {}

    def upsert(self, model: type, rows: Iterable[dict]) -> set[int]:
        """Insere ou atualiza pela chave e devolve os ids recebidos."""
        ids = set()
        for row in rows:
            ids.add(row["id"])
            if self._written.get((model, row["id"])) != row:
                self._session.merge(model(**row))
                self._written[model, row["id"]] = row
        self._session.flush()
        return ids


def _replace(session: Session, model: type, match_id: int, rows: list[dict]) -> int:
    """Troca todas as linhas da partida na tabela, com uma única inserção em lote."""
    session.execute(delete(model).where(model.match_id == match_id))
    if rows:
        session.execute(insert(model), rows)
    return len(rows)


def _load_details(
    session: Session, writer: _Writer, source: Source, sport: Sport, match: dict
) -> tuple[Counter, set[int]]:
    """Carrega escalações, estatísticas e lances de uma partida encerrada.

    Devolve as linhas gravadas por tabela e os ids dos jogadores encontrados.
    """
    rows: Counter = Counter()
    player_ids: set[int] = set()
    match_id = match["id"]
    flags = {"has_lineups": False, "has_statistics": False, "has_incidents": False}

    if (payload := source.lineups(match_id)) is not None:
        players, lineups, statistics = parsing.parse_lineups(
            match_id, match["home_team_id"], match["away_team_id"], payload, sport
        )
        player_ids = writer.upsert(Player, players)
        rows["lineups"] += _replace(session, Lineup, match_id, lineups)
        rows["player_statistics"] += _replace(session, PlayerStatistic, match_id, statistics)
        flags["has_lineups"] = bool(lineups)

    if (payload := source.statistics(match_id)) is not None:
        statistics = parsing.parse_statistics(match_id, payload, sport)
        rows["match_statistics"] += _replace(session, MatchStatistic, match_id, statistics)
        flags["has_statistics"] = bool(statistics)

    if (payload := source.incidents(match_id)) is not None:
        incidents = parsing.parse_incidents(match_id, payload, sport)
        rows["incidents"] += _replace(session, Incident, match_id, incidents)
        flags["has_incidents"] = bool(incidents)

    writer.upsert(Match, [{**match, **flags}])
    return rows, player_ids


def load_days(session: Session, source: Source, sport: Sport, days: Iterable[date]) -> Counter:
    """Carrega a agenda dos dias informados e devolve as linhas gravadas por tabela."""
    rows: Counter = Counter()
    writer = _Writer(session)
    ids: dict[str, set[int]] = {
        name: set() for name in ("tournaments", "seasons", "teams", "matches", "players")
    }
    for day in days:
        for event in source.scheduled_events(day):
            if event["id"] in ids["matches"]:  # o mesmo jogo pode aparecer em dois dias
                continue

            parsed = parsing.parse_event(event, sport)
            ids["tournaments"] |= writer.upsert(Tournament, [parsed["tournament"]])
            ids["seasons"] |= writer.upsert(Season, [parsed["season"]])
            ids["teams"] |= writer.upsert(Team, [parsed["home_team"], parsed["away_team"]])
            ids["matches"] |= writer.upsert(Match, [parsed["match"]])
            if parsed["match"]["status"] == "finished":
                detail_rows, player_ids = _load_details(
                    session, writer, source, sport, parsed["match"]
                )
                rows += detail_rows
                ids["players"] |= player_ids

    return Counter({name: len(found) for name, found in ids.items()}) + rows

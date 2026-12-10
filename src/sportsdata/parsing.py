"""Converte as respostas JSON da origem em linhas para as tabelas da bronze.

Funções puras: recebem dicionários e devolvem dicionários. Tudo que a origem
manda fora do padrão (número como texto, percentual com ``%``, nome com espaços
sobrando, campo ausente) é tratado aqui. O que muda de um esporte para outro
(nomes das estatísticas, tipos de lance) vem da definição em ``sports.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .sports import Sport


def to_number(value: Any) -> float | None:
    """Número a partir de número ou texto como ``"12"``, ``"7.4"`` e ``"55%"``."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).strip().rstrip("%"))
    except ValueError:
        return None


def to_int(value: Any) -> int | None:
    """Inteiro a partir de número ou texto (nulo se inválido)."""
    number = to_number(value)
    return None if number is None else int(number)


def clean_name(value: Any) -> str:
    """Remove espaços nas pontas e espaços repetidos no meio."""
    return " ".join(str(value or "").split())


def _decided_in(home_score: dict[str, Any], away_score: dict[str, Any]) -> str:
    """A origem só manda os campos de prorrogação e pênaltis quando eles aconteceram."""
    if "penalties" in home_score or "penalties" in away_score:
        return "shootout"
    if "overtime" in home_score or "overtime" in away_score:
        return "overtime"
    return "regulation"


def parse_event(event: dict[str, Any], sport: Sport) -> dict[str, dict[str, Any]]:
    """Separa um evento da agenda em torneio, temporada, times e partida."""
    tournament = event.get("tournament") or {}
    season = event.get("season") or {}
    home, away = event.get("homeTeam") or {}, event.get("awayTeam") or {}
    home_score, away_score = event.get("homeScore") or {}, event.get("awayScore") or {}

    return {
        "tournament": {
            "id": tournament["id"],
            "sport": sport.key,
            "name": clean_name(tournament.get("name")),
            "category": clean_name((tournament.get("category") or {}).get("name")) or None,
        },
        "season": {
            "id": season["id"],
            "tournament_id": tournament["id"],
            "name": clean_name(season.get("name")),
            "year": str(season["year"]) if season.get("year") is not None else None,
        },
        "home_team": {"id": home["id"], "name": clean_name(home.get("name"))},
        "away_team": {"id": away["id"], "name": clean_name(away.get("name"))},
        "match": {
            "id": event["id"],
            "season_id": season["id"],
            "home_team_id": home["id"],
            "away_team_id": away["id"],
            "status": (event.get("status") or {}).get("type") or "unknown",
            "start_time": datetime.fromtimestamp(event["startTimestamp"], UTC).replace(tzinfo=None),
            "round": to_int((event.get("roundInfo") or {}).get("round")),
            "home_score": to_int(home_score.get("current")),
            "away_score": to_int(away_score.get("current")),
            "decided_in": _decided_in(home_score, away_score),
        },
    }


def parse_lineups(
    match_id: int, home_team_id: int, away_team_id: int, payload: dict[str, Any], sport: Sport
) -> tuple[list[dict], list[dict], list[dict]]:
    """Devolve (jogadores, escalações, estatísticas por jogador) de uma partida.

    As estatísticas saem em formato longo, com os nomes canônicos do esporte, e
    só para quem de fato jogou (campo de participação maior que zero).
    """
    players, lineups, statistics = [], [], []
    for side, team_id in (("home", home_team_id), ("away", away_team_id)):
        for entry in (payload.get(side) or {}).get("players") or []:
            player = entry.get("player") or {}
            if player.get("id") is None:
                continue
            players.append(
                {
                    "id": player["id"],
                    "name": clean_name(player.get("name")),
                    "position": player.get("position"),
                }
            )
            lineups.append(
                {
                    "match_id": match_id,
                    "player_id": player["id"],
                    "team_id": team_id,
                    "is_home": side == "home",
                    "is_starter": not entry.get("substitute", False),
                    "shirt_number": to_int(entry.get("shirtNumber")),
                }
            )
            raw = entry.get("statistics") or {}
            if (to_number(raw.get(sport.played_field)) or 0) <= 0:
                continue
            for field, statistic in sport.player_statistics.items():
                value = to_number(raw.get(field))
                if value is not None:
                    statistics.append(
                        {
                            "match_id": match_id,
                            "player_id": player["id"],
                            "statistic": statistic,
                            "team_id": team_id,
                            "value": value,
                        }
                    )
    return players, lineups, statistics


def parse_statistics(match_id: int, payload: dict[str, Any], sport: Sport) -> list[dict[str, Any]]:
    """Estatísticas do jogo inteiro (período ``ALL``), uma linha por estatística conhecida."""
    period = next(
        (item for item in payload.get("statistics") or [] if item.get("period") == "ALL"), None
    )
    rows = []
    for group in (period or {}).get("groups") or []:
        for item in group.get("statisticsItems") or []:
            statistic = sport.match_statistics.get(item.get("name"))
            if statistic:
                rows.append(
                    {
                        "match_id": match_id,
                        "statistic": statistic,
                        "home_value": to_number(item.get("home")),
                        "away_value": to_number(item.get("away")),
                    }
                )
    return rows


def parse_incidents(match_id: int, payload: dict[str, Any], sport: Sport) -> list[dict[str, Any]]:
    """Lances da partida em ordem cronológica, numerados a partir de 1.

    A origem entrega do mais recente para o mais antigo; a ordem é invertida
    antes de ordenar por minuto para manter a sequência de lances do mesmo minuto.
    """
    relevant = [
        incident
        for incident in reversed(payload.get("incidents") or [])
        if incident.get("incidentType") in sport.incident_types
    ]
    relevant.sort(key=lambda incident: to_int(incident.get("time")) or 0)

    return [
        {
            "match_id": match_id,
            "sequence": sequence,
            "incident_type": incident["incidentType"],
            "incident_class": incident.get("incidentClass"),
            "minute": to_int(incident.get("time")),
            "is_home": incident.get("isHome"),
            "player_id": (incident.get("player") or {}).get("id"),
            "player_in_id": (incident.get("playerIn") or {}).get("id"),
            "player_out_id": (incident.get("playerOut") or {}).get("id"),
            "penalty_minutes": to_int(incident.get("penaltyMinutes")),
            "home_score": to_int(incident.get("homeScore")),
            "away_score": to_int(incident.get("awayScore")),
        }
        for sequence, incident in enumerate(relevant, start=1)
    ]

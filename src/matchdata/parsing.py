"""Converte as respostas JSON da origem em linhas para as tabelas da bronze.

Funções puras: recebem dicionários e devolvem dicionários. Tudo que a origem
manda fora do padrão (número como texto, percentual com ``%``, nome com espaços
sobrando, campo ausente) é tratado aqui.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

STATISTIC_COLUMNS = {
    "Ball possession": "ball_possession",
    "Total shots": "total_shots",
    "Shots on target": "shots_on_target",
    "Corner kicks": "corner_kicks",
    "Fouls": "fouls",
    "Yellow cards": "yellow_cards",
    "Red cards": "red_cards",
}
"""Nome da estatística na origem -> prefixo das colunas ``_home`` e ``_away``."""


def to_int(value: Any) -> int | None:
    """Inteiro a partir de número ou texto como ``"12"`` e ``"55%"`` (nulo se inválido)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(float(str(value).strip().rstrip("%")))
    except ValueError:
        return None


def to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def clean_name(value: Any) -> str:
    """Remove espaços nas pontas e espaços repetidos no meio."""
    return " ".join(str(value or "").split())


def parse_event(event: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Separa um evento da agenda em torneio, temporada, times e partida."""
    tournament = event.get("tournament") or {}
    season = event.get("season") or {}
    home, away = event.get("homeTeam") or {}, event.get("awayTeam") or {}

    return {
        "tournament": {
            "id": tournament["id"],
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
            "home_score": to_int((event.get("homeScore") or {}).get("current")),
            "away_score": to_int((event.get("awayScore") or {}).get("current")),
        },
    }


def parse_lineups(
    match_id: int, home_team_id: int, away_team_id: int, payload: dict[str, Any]
) -> tuple[list[dict], list[dict], list[dict]]:
    """Devolve (jogadores, escalações, estatísticas por jogador) de uma partida.

    Só entra em ``estatísticas`` quem de fato jogou (minutos maiores que zero).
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
            stats = entry.get("statistics") or {}
            minutes = to_int(stats.get("minutesPlayed")) or 0
            if minutes > 0:
                statistics.append(
                    {
                        "match_id": match_id,
                        "player_id": player["id"],
                        "team_id": team_id,
                        "minutes_played": minutes,
                        "rating": to_float(stats.get("rating")),
                        "goals": to_int(stats.get("goals")) or 0,
                        "assists": to_int(stats.get("goalAssist")) or 0,
                        "total_shots": to_int(stats.get("totalShots")) or 0,
                        "shots_on_target": to_int(stats.get("shotsOnTarget")) or 0,
                        "total_passes": to_int(stats.get("totalPass")) or 0,
                        "accurate_passes": to_int(stats.get("accuratePass")) or 0,
                        "tackles": to_int(stats.get("totalTackle")) or 0,
                    }
                )
    return players, lineups, statistics


def parse_statistics(match_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Estatísticas do jogo inteiro (período ``ALL``) em uma linha, ou nulo se não houver."""
    period = next(
        (item for item in payload.get("statistics") or [] if item.get("period") == "ALL"), None
    )
    if period is None:
        return None

    row: dict[str, Any] = {"match_id": match_id}
    for group in period.get("groups") or []:
        for item in group.get("statisticsItems") or []:
            column = STATISTIC_COLUMNS.get(item.get("name"))
            if column:
                row[f"{column}_home"] = to_int(item.get("home"))
                row[f"{column}_away"] = to_int(item.get("away"))
    return row if len(row) > 1 else None


def parse_incidents(match_id: int, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Lances da partida em ordem cronológica, numerados a partir de 1.

    A origem entrega do mais recente para o mais antigo; a ordem é invertida
    antes de ordenar por minuto para manter a sequência de lances do mesmo minuto.
    """
    relevant = [
        incident
        for incident in reversed(payload.get("incidents") or [])
        if incident.get("incidentType") in ("goal", "card", "substitution")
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
            "home_score": to_int(incident.get("homeScore")),
            "away_score": to_int(incident.get("awayScore")),
        }
        for sequence, incident in enumerate(relevant, start=1)
    ]

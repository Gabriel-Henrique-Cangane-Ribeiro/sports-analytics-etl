"""Estrutura comum às ligas de exemplo: elencos, tabela de jogos, agenda e arquivos."""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

FIRST_NAMES = (
    "André", "Bruno", "Caio", "Davi", "Enzo", "Felipe", "Gustavo", "Hugo", "Igor", "João",
    "Kauã", "Leandro", "Mateus", "Nícolas", "Otávio", "Pedro", "Rafael", "Samuel", "Thiago",
    "Vítor",
)  # fmt: skip
LAST_NAMES = (
    "Almeida", "Barros", "Cardoso", "Duarte", "Esteves", "Ferraz", "Gomes", "Lima",
    "Moraes", "Nunes", "Pires", "Rocha", "Souza", "Teixeira", "Vieira", "Xavier",
)  # fmt: skip


@dataclass(frozen=True)
class League:
    """Uma liga fictícia, em turno e returno."""

    sport: str
    tournament: dict
    season: dict
    teams: tuple[str, ...]
    positions: tuple[str, ...]
    """Posição de cada jogador do elenco, na ordem do número da camisa."""
    first_team_id: int
    first_match_id: int
    first_round: date
    finished_rounds: int
    postponed: tuple[int, int]
    """(rodada, índice do jogo) de uma partida adiada."""
    without_statistics: tuple[int, int]
    """(rodada, índice do jogo) de uma partida encerrada sem arquivo de estatísticas."""
    kickoffs: tuple[time, ...]
    """Horário (UTC) de cada jogo da rodada. Jogo depois das 23h aparece em dois dias."""


@dataclass
class Played:
    """O que o simulador de um esporte devolve para uma partida encerrada."""

    home_score: dict
    away_score: dict
    lineups: dict
    incidents: list[dict]
    """Lances dos dois times, em qualquer ordem."""
    statistics: list[tuple[str, str, str]]
    """(nome na origem, valor do mandante, valor do visitante)."""
    decided_in: str = "regulation"


@dataclass(frozen=True)
class SampleMatch:
    """Resumo de uma partida gerada, usado pelos testes como gabarito."""

    sport: str
    id: int
    round: int
    home_team_id: int
    away_team_id: int
    status: str
    home_score: int | None = None
    away_score: int | None = None
    decided_in: str = field(default="regulation")


Simulator = Callable[[random.Random, list[dict], list[dict]], Played]


def poisson(rng: random.Random, mean: float) -> int:
    limit, count, product = math.exp(-mean), 0, rng.random()
    while product > limit:
        count += 1
        product *= rng.random()
    return count


def person(player: dict) -> dict:
    """Referência a um jogador dentro de um lance."""
    return {"id": player["id"], "name": player["name"]}


def round_robin(team_ids: list[int]) -> list[list[tuple[int, int]]]:
    """Turno e returno pelo método do círculo."""
    rotation = team_ids[:]
    first_leg = []
    for round_index in range(len(rotation) - 1):
        pairs = []
        for i in range(len(rotation) // 2):
            home, away = rotation[i], rotation[-1 - i]
            pairs.append((home, away) if (round_index + i) % 2 == 0 else (away, home))
        first_leg.append(pairs)
        rotation = [rotation[0], rotation[-1], *rotation[1:-1]]
    return first_leg + [[(away, home) for home, away in pairs] for pairs in first_leg]


def write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _squads(rng: random.Random, league: League) -> dict[int, list[dict]]:
    squads = {}
    for index in range(len(league.teams)):
        team_id = league.first_team_id + index
        squad = []
        for number, position in enumerate(league.positions, start=1):
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
            squad.append(
                {"id": team_id * 100 + number, "name": name, "position": position,
                 "number": number,
                 # Um jogador por time vem com espaços sobrando, como acontece na origem.
                 "display_name": f"  {name.replace(' ', '  ')} " if number == 7 else name}
            )  # fmt: skip
        squads[team_id] = squad
    return squads


def build_league(
    root: Path, league: League, rng: random.Random, simulate: Simulator
) -> list[SampleMatch]:
    """Escreve os arquivos da liga em ``root`` e devolve o gabarito das partidas."""
    squads = _squads(rng, league)
    names = dict(zip(squads, league.teams, strict=True))

    matches: list[SampleMatch] = []
    agenda: dict[date, list[dict]] = {}
    for round_index, pairs in enumerate(round_robin(list(squads))):
        round_number = round_index + 1
        for game_index, (home_id, away_id) in enumerate(pairs):
            match_id = league.first_match_id + round_number * 10 + game_index
            day = league.first_round + timedelta(days=7 * round_index + game_index // 2)
            kickoff = datetime.combine(day, league.kickoffs[game_index], UTC)

            if (round_number, game_index) == league.postponed:
                status = "postponed"
            elif round_number <= league.finished_rounds:
                status = "finished"
            else:
                status = "notstarted"

            event = {
                "id": match_id,
                "tournament": league.tournament,
                "season": league.season,
                "roundInfo": {"round": round_number},
                "homeTeam": {"id": home_id, "name": names[home_id]},
                "awayTeam": {"id": away_id, "name": names[away_id]},
                "status": {"type": status},
                "startTimestamp": int(kickoff.timestamp()),
                "homeScore": {},
                "awayScore": {},
            }
            summary = SampleMatch(league.sport, match_id, round_number, home_id, away_id, status)

            if status == "finished":
                played = simulate(rng, squads[home_id], squads[away_id])
                event["homeScore"], event["awayScore"] = played.home_score, played.away_score

                timeline = sorted(played.incidents, key=lambda incident: incident["time"])
                score = [0, 0]
                for incident in timeline:
                    if incident["incidentType"] == "goal":
                        score[0 if incident["isHome"] else 1] += 1
                        incident["homeScore"], incident["awayScore"] = score

                folder = root / "event" / str(match_id)
                write(folder / "lineups.json", played.lineups)
                # A origem lista os lances do mais recente para o mais antigo.
                write(folder / "incidents.json", {"incidents": timeline[::-1]})
                if (round_number, game_index) != league.without_statistics:
                    items = [
                        {"name": name, "home": home_value, "away": away_value}
                        for name, home_value, away_value in played.statistics
                    ]
                    groups = [{"groupName": "Match overview", "statisticsItems": items}]
                    write(
                        folder / "statistics.json",
                        {"statistics": [{"period": "ALL", "groups": groups},
                                        {"period": "1ST", "groups": []}]},
                    )  # fmt: skip
                summary = SampleMatch(
                    league.sport, match_id, round_number, home_id, away_id, status,
                    played.home_score["current"], played.away_score["current"], played.decided_in,
                )  # fmt: skip

            agenda.setdefault(day, []).append(event)
            if league.kickoffs[game_index] >= time(23, 0):
                agenda.setdefault(day + timedelta(days=1), []).append(event)
            matches.append(summary)

    for day, events in agenda.items():
        write(root / "scheduled-events" / f"{day.isoformat()}.json", {"events": events})
    return matches

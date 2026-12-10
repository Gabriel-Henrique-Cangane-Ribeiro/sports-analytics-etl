"""Gera respostas de exemplo de uma liga fictícia, no formato lido pelo pipeline.

Times, jogadores e resultados são inventados e a geração é determinística.
Os arquivos reproduzem situações comuns em APIs de resultados esportivos:
o mesmo jogo listado em dois dias, jogos adiados ou ainda não realizados,
números enviados como texto, nomes com espaços sobrando e partidas sem
estatísticas disponíveis.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

TOURNAMENT = {"id": 9001, "name": "Liga Aurora", "category": {"name": "País Fictício"}}
SEASON = {"id": 9101, "name": "Liga Aurora 2026", "year": "2026"}
FIRST_ROUND = date(2026, 8, 1)
FINISHED_ROUNDS = 12
POSTPONED = (9, 2)
"""(rodada, índice do jogo) de uma partida adiada."""
WITHOUT_STATISTICS = (4, 1)
"""(rodada, índice do jogo) de uma partida encerrada sem arquivo de estatísticas."""

_TEAMS = (
    "Estrela do Norte", "União Serrana", "Porto Azul", "Atlético Planalto",
    "Vale Verde", "Ferroviário Central", "Litoral Sul", "Cruzeiro das Colinas",
)  # fmt: skip
_FIRST_NAMES = (
    "André", "Bruno", "Caio", "Davi", "Enzo", "Felipe", "Gustavo", "Hugo", "Igor", "João",
    "Kauã", "Leandro", "Mateus", "Nícolas", "Otávio", "Pedro", "Rafael", "Samuel", "Thiago",
    "Vítor",
)  # fmt: skip
_LAST_NAMES = (
    "Almeida", "Barros", "Cardoso", "Duarte", "Esteves", "Ferraz", "Gomes", "Lima",
    "Moraes", "Nunes", "Pires", "Rocha", "Souza", "Teixeira", "Vieira", "Xavier",
)  # fmt: skip
_POSITIONS = ("G", "D", "D", "D", "D", "M", "M", "M", "M", "F", "F", "G", "D", "M", "M", "F")
_KICKOFFS = (time(19, 0), time(21, 30), time(19, 0), time(23, 30))
"""Horários em UTC. O jogo das 23h30 também aparece na agenda do dia seguinte."""


@dataclass(frozen=True)
class SampleMatch:
    """Resumo de uma partida gerada, usado pelos testes como gabarito."""

    id: int
    round: int
    home_team_id: int
    away_team_id: int
    status: str
    home_score: int | None
    away_score: int | None


def _poisson(rng: random.Random, mean: float) -> int:
    limit, count, product = math.exp(-mean), 0, rng.random()
    while product > limit:
        count += 1
        product *= rng.random()
    return count


def _round_robin(team_ids: list[int]) -> list[list[tuple[int, int]]]:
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


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _play_side(rng: random.Random, squad: list[dict], goals: int, is_home: bool) -> dict:
    """Simula um time em uma partida: substituições, gols, cartões e estatísticas."""
    starters, bench = squad[:11], squad[11:]
    minutes = {player["id"]: 90 for player in starters} | {player["id"]: 0 for player in bench}
    incidents = []

    outfield = [player for player in starters if player["position"] != "G"]
    for leaving, entering in zip(
        rng.sample(outfield, 3), rng.sample([p for p in bench if p["position"] != "G"], 3),
        strict=True,
    ):  # fmt: skip
        minute = rng.randint(55, 85)
        minutes[leaving["id"]], minutes[entering["id"]] = minute, 90 - minute
        incidents.append(
            {"incidentType": "substitution", "time": minute, "isHome": is_home,
             "playerIn": {"id": entering["id"], "name": entering["name"]},
             "playerOut": {"id": leaving["id"], "name": leaving["name"]}}
        )  # fmt: skip

    def on_pitch(minute: int) -> list[dict]:
        entered_at = {p["id"]: 90 - minutes[p["id"]] for p in bench}
        return [
            player
            for player in squad
            if player["position"] != "G"
            and (
                (player in starters and minute <= minutes[player["id"]])
                or (player in bench and minutes[player["id"]] and minute > entered_at[player["id"]])
            )
        ]

    tally = {player["id"]: {"goals": 0, "assists": 0, "yellow": 0} for player in squad}
    for minute in sorted(rng.randint(1, 90) for _ in range(goals)):
        available = on_pitch(minute)
        weights = [{"F": 5, "M": 3, "D": 1}[player["position"]] for player in available]
        scorer = rng.choices(available, weights)[0]
        tally[scorer["id"]]["goals"] += 1
        if rng.random() < 0.6:
            helper = rng.choice([player for player in available if player is not scorer])
            tally[helper["id"]]["assists"] += 1
        incidents.append(
            {"incidentType": "goal", "time": minute, "isHome": is_home,
             "incidentClass": "penalty" if rng.random() < 0.1 else "regular",
             "player": {"id": scorer["id"], "name": scorer["name"]}}
        )  # fmt: skip

    for booked in rng.sample(outfield, rng.randint(0, 3)):
        tally[booked["id"]]["yellow"] += 1
        incidents.append(
            {"incidentType": "card", "time": rng.randint(5, minutes[booked["id"]]),
             "isHome": is_home, "incidentClass": "yellow",
             "player": {"id": booked["id"], "name": booked["name"]}}
        )  # fmt: skip

    entries = []
    for player in squad:
        played = minutes[player["id"]]
        statistics = {}
        if played:
            scored = tally[player["id"]]["goals"]
            on_target = scored + rng.randint(0, 2 if player["position"] == "F" else 1)
            passes = rng.randint(8, 70) * played // 90 + 1
            statistics = {
                "minutesPlayed": played,
                "rating": round(min(10.0, rng.uniform(6.0, 7.6) + 0.8 * scored), 1),
                "goals": scored,
                "goalAssist": tally[player["id"]]["assists"],
                "totalShots": on_target + rng.randint(0, 2),
                "shotsOnTarget": on_target,
                "totalPass": passes,
                "accuratePass": round(passes * rng.uniform(0.65, 0.95)),
                "totalTackle": rng.randint(0, 5),
            }
        entries.append(
            {"player": {"id": player["id"], "name": player["display_name"],
                        "position": player["position"]},
             "shirtNumber": str(player["number"]), "substitute": player in bench,
             "statistics": statistics}
        )  # fmt: skip

    return {
        "lineup": {"formation": "4-4-2", "players": entries},
        "incidents": incidents,
        "shots": sum(entry["statistics"].get("totalShots", 0) for entry in entries),
        "on_target": sum(entry["statistics"].get("shotsOnTarget", 0) for entry in entries),
        "yellow": sum(counts["yellow"] for counts in tally.values()),
    }


def generate(root: Path, seed: int = 7) -> list[SampleMatch]:
    """Escreve os arquivos de exemplo em ``root`` e devolve o gabarito das partidas."""
    rng = random.Random(seed)

    teams = [{"id": 101 + index, "name": name} for index, name in enumerate(_TEAMS)]
    squads = {}
    for team in teams:
        squad = []
        for number, position in enumerate(_POSITIONS, start=1):
            name = f"{rng.choice(_FIRST_NAMES)} {rng.choice(_LAST_NAMES)}"
            squad.append(
                {"id": team["id"] * 100 + number, "name": name, "position": position,
                 "number": number,
                 # Um jogador por time vem com espaços sobrando, como acontece na origem.
                 "display_name": f"  {name.replace(' ', '  ')} " if number == 7 else name}
            )  # fmt: skip
        squads[team["id"]] = squad
    names = {team["id"]: team["name"] for team in teams}

    matches: list[SampleMatch] = []
    agenda: dict[date, list[dict]] = {}
    for round_index, pairs in enumerate(_round_robin([team["id"] for team in teams])):
        round_number = round_index + 1
        for game_index, (home_id, away_id) in enumerate(pairs):
            match_id = 500_000 + round_number * 10 + game_index
            day = FIRST_ROUND + timedelta(days=7 * round_index + game_index // 2)
            kickoff = datetime.combine(day, _KICKOFFS[game_index], UTC)

            if (round_number, game_index) == POSTPONED:
                status = "postponed"
            elif round_number <= FINISHED_ROUNDS:
                status = "finished"
            else:
                status = "notstarted"

            event = {
                "id": match_id,
                "tournament": TOURNAMENT,
                "season": SEASON,
                "roundInfo": {"round": round_number},
                "homeTeam": {"id": home_id, "name": names[home_id]},
                "awayTeam": {"id": away_id, "name": names[away_id]},
                "status": {"type": status},
                "startTimestamp": int(kickoff.timestamp()),
                "homeScore": {},
                "awayScore": {},
            }
            home_goals = away_goals = None

            if status == "finished":
                home_goals, away_goals = _poisson(rng, 1.5), _poisson(rng, 1.1)
                event["homeScore"], event["awayScore"] = (
                    {"current": home_goals},
                    {"current": away_goals},
                )
                home = _play_side(rng, squads[home_id], home_goals, is_home=True)
                away = _play_side(rng, squads[away_id], away_goals, is_home=False)

                timeline = sorted(home["incidents"] + away["incidents"], key=lambda i: i["time"])
                score = [0, 0]
                for incident in timeline:
                    if incident["incidentType"] == "goal":
                        score[0 if incident["isHome"] else 1] += 1
                        incident["homeScore"], incident["awayScore"] = score
                folder = root / "event" / str(match_id)
                _write(folder / "lineups.json", {"home": home["lineup"], "away": away["lineup"]})
                # A origem lista os lances do mais recente para o mais antigo.
                _write(folder / "incidents.json", {"incidents": timeline[::-1]})

                if (round_number, game_index) != WITHOUT_STATISTICS:
                    possession = rng.randint(35, 65)
                    items = [
                        ("Ball possession", f"{possession}%", f"{100 - possession}%"),
                        ("Total shots", str(home["shots"]), str(away["shots"])),
                        ("Shots on target", str(home["on_target"]), str(away["on_target"])),
                        ("Corner kicks", str(rng.randint(0, 11)), str(rng.randint(0, 9))),
                        ("Fouls", str(rng.randint(6, 20)), str(rng.randint(6, 20))),
                        ("Yellow cards", str(home["yellow"]), str(away["yellow"])),
                        ("Red cards", "0", "0"),
                    ]
                    groups = [
                        {"groupName": "Match overview",
                         "statisticsItems": [
                             {"name": name, "home": home_value, "away": away_value}
                             for name, home_value, away_value in items
                         ]}
                    ]  # fmt: skip
                    _write(
                        folder / "statistics.json",
                        {"statistics": [{"period": "ALL", "groups": groups},
                                        {"period": "1ST", "groups": []}]},
                    )  # fmt: skip

            agenda.setdefault(day, []).append(event)
            if _KICKOFFS[game_index] >= time(23, 0):
                agenda.setdefault(day + timedelta(days=1), []).append(event)
            matches.append(
                SampleMatch(
                    match_id, round_number, home_id, away_id, status, home_goals, away_goals
                )
            )

    for day, events in agenda.items():
        _write(root / "scheduled-events" / f"{day.isoformat()}.json", {"events": events})
    return matches

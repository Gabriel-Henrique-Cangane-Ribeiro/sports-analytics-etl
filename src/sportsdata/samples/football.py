"""Liga fictícia de futebol: 8 times, dois tempos de 45 minutos, empate vale ponto."""

from __future__ import annotations

import random
from datetime import date, time

from .common import League, Played, person, poisson

LEAGUE = League(
    sport="football",
    tournament={"id": 9001, "name": "Liga Aurora", "category": {"name": "País Fictício"}},
    season={"id": 9101, "name": "Liga Aurora 2026", "year": "2026"},
    teams=(
        "Estrela do Norte", "União Serrana", "Porto Azul", "Atlético Planalto",
        "Vale Verde", "Ferroviário Central", "Litoral Sul", "Cruzeiro das Colinas",
    ),
    positions=("G", "D", "D", "D", "D", "M", "M", "M", "M", "F", "F", "G", "D", "M", "M", "F"),
    first_team_id=101,
    first_match_id=500_000,
    first_round=date(2026, 8, 1),
    finished_rounds=12,
    postponed=(9, 2),
    without_statistics=(4, 1),
    kickoffs=(time(19, 0), time(21, 30), time(19, 0), time(23, 30)),
)  # fmt: skip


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
             "playerIn": person(entering), "playerOut": person(leaving)}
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
             "player": person(scorer)}
        )  # fmt: skip

    for booked in rng.sample(outfield, rng.randint(0, 3)):
        tally[booked["id"]]["yellow"] += 1
        incidents.append(
            {"incidentType": "card", "time": rng.randint(5, minutes[booked["id"]]),
             "isHome": is_home, "incidentClass": "yellow", "player": person(booked)}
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


def simulate(rng: random.Random, home_squad: list[dict], away_squad: list[dict]) -> Played:
    home_goals, away_goals = poisson(rng, 1.5), poisson(rng, 1.1)
    home = _play_side(rng, home_squad, home_goals, is_home=True)
    away = _play_side(rng, away_squad, away_goals, is_home=False)
    possession = rng.randint(35, 65)
    return Played(
        home_score={"current": home_goals},
        away_score={"current": away_goals},
        lineups={"home": home["lineup"], "away": away["lineup"]},
        incidents=home["incidents"] + away["incidents"],
        # A origem manda os números como texto; "Offsides" não faz parte do modelo.
        statistics=[
            ("Ball possession", f"{possession}%", f"{100 - possession}%"),
            ("Total shots", str(home["shots"]), str(away["shots"])),
            ("Shots on target", str(home["on_target"]), str(away["on_target"])),
            ("Corner kicks", str(rng.randint(0, 11)), str(rng.randint(0, 9))),
            ("Fouls", str(rng.randint(6, 20)), str(rng.randint(6, 20))),
            ("Yellow cards", str(home["yellow"]), str(away["yellow"])),
            ("Red cards", "0", "0"),
            ("Offsides", str(rng.randint(0, 5)), str(rng.randint(0, 5))),
        ],
    )

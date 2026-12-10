"""Liga fictícia de hóquei no gelo: 6 times, três períodos de 20 minutos, sem empate.

Jogo empatado no tempo normal vai para a prorrogação e, se preciso, para a
disputa de pênaltis. Como nas ligas reais, o gol que decide nos pênaltis entra
no placar final, mas não nas estatísticas de nenhum jogador.
"""

from __future__ import annotations

import random
from datetime import date, time

from .common import League, Played, person, poisson

LEAGUE = League(
    sport="ice_hockey",
    tournament={"id": 9002, "name": "Liga Boreal", "category": {"name": "País Fictício"}},
    season={"id": 9102, "name": "Liga Boreal 2026/27", "year": "26/27"},
    teams=(
        "Lobos do Gelo", "Ursos do Norte", "Falcões de Aço",
        "Raposas Brancas", "Tubarões da Baía", "Trovão da Serra",
    ),
    # goleiro titular, 6 defensores, 12 atacantes e goleiro reserva
    positions=("G", *("D",) * 6, *("F",) * 12, "G"),
    first_team_id=201,
    first_match_id=700_000,
    first_round=date(2026, 10, 3),
    finished_rounds=8,
    postponed=(6, 1),
    without_statistics=(3, 2),
    kickoffs=(time(22, 0), time(23, 30), time(22, 0)),
)  # fmt: skip

_PENALTIES = {2: "minor", 5: "major", 10: "misconduct"}


def _skaters(squad: list[dict]) -> list[dict]:
    return [player for player in squad if player["position"] != "G"]


def simulate(rng: random.Random, home_squad: list[dict], away_squad: list[dict]) -> Played:
    squads = {True: home_squad, False: away_squad}
    tally = {
        player["id"]: {"goals": 0, "assists": 0, "shots": 0, "penalty": 0, "plus_minus": 0}
        for squad in squads.values()
        for player in squad
    }

    # (minuto, é do mandante, classe do gol)
    goals = [
        (rng.randint(1, 60), is_home, rng.choices(("regular", "powerplay", "shorthanded"),
                                                  (78, 18, 4))[0])
        for is_home, mean in ((True, 2.9), (False, 2.5))
        for _ in range(poisson(rng, mean))
    ]  # fmt: skip
    regulation = {side: sum(1 for _, is_home, _ in goals if is_home is side) for side in squads}

    decided_in, seconds, shootout_winner = "regulation", 3600, None
    if regulation[True] == regulation[False]:
        winner = rng.random() < 0.5
        if rng.random() < 0.6:
            decided_in, minute = "overtime", rng.randint(61, 65)
            goals.append((minute, winner, "regular"))
            seconds = minute * 60
        else:
            decided_in, seconds, shootout_winner = "shootout", 3900, winner

    incidents = []
    for minute, is_home, goal_class in sorted(goals):
        skaters = _skaters(squads[is_home])
        scorer = rng.choices(skaters, [5 if p["position"] == "F" else 1.5 for p in skaters])[0]
        others = [player for player in skaters if player is not scorer]
        helpers = rng.sample(others, rng.choices((0, 1, 2), (10, 35, 55))[0])
        tally[scorer["id"]]["goals"] += 1
        for helper in helpers:
            tally[helper["id"]]["assists"] += 1
        if goal_class != "powerplay":  # o saldo não conta gols em vantagem numérica
            for player in [scorer, *rng.sample(others, 4)]:
                tally[player["id"]]["plus_minus"] += 1
            for player in rng.sample(_skaters(squads[not is_home]), 5):
                tally[player["id"]]["plus_minus"] -= 1
        incident = {"incidentType": "goal", "time": minute, "isHome": is_home,
                    "incidentClass": goal_class, "player": person(scorer)}  # fmt: skip
        for label, helper in zip(("assist1", "assist2"), helpers, strict=False):
            incident[label] = person(helper)
        incidents.append(incident)

    if shootout_winner is not None:
        taker = rng.choice([p for p in squads[shootout_winner] if p["position"] == "F"])
        incidents.append(
            {"incidentType": "goal", "time": 65, "isHome": shootout_winner,
             "incidentClass": "shootout", "player": person(taker)}
        )  # fmt: skip

    for is_home, squad in squads.items():
        for _ in range(poisson(rng, 3.0)):
            length = rng.choices(tuple(_PENALTIES), (86, 9, 5))[0]
            offender = rng.choice(_skaters(squad))
            tally[offender["id"]]["penalty"] += length
            incidents.append(
                {"incidentType": "penalty", "time": rng.randint(1, 60), "isHome": is_home,
                 "incidentClass": _PENALTIES[length], "penaltyMinutes": length,
                 "player": person(offender)}
            )  # fmt: skip
        for player in _skaters(squad):
            extra = rng.randint(0, 3 if player["position"] == "F" else 2)
            tally[player["id"]]["shots"] = tally[player["id"]]["goals"] + extra

    def total(is_home: bool, statistic: str) -> int:
        return sum(tally[player["id"]][statistic] for player in squads[is_home])

    in_play = {side: regulation[side] + (decided_in == "overtime" and goals[-1][1] is side)
               for side in squads}  # fmt: skip

    lineups = {}
    for is_home, squad in squads.items():
        starter, backup = squad[0], squad[-1]
        entries = []
        for player in squad:
            counts = tally[player["id"]]
            if player is backup:
                statistics = {}
            elif player is starter:
                faced = total(not is_home, "shots")
                statistics = {"secondsPlayed": seconds, "saves": faced - in_play[not is_home]}
            else:
                ice_time = (540, 1260) if player["position"] == "F" else (900, 1500)
                statistics = {
                    "secondsPlayed": rng.randint(*ice_time),
                    "goals": counts["goals"],
                    "assists": counts["assists"],
                    "shots": counts["shots"],
                    "penaltyMinutes": counts["penalty"],
                    "plusMinus": counts["plus_minus"],
                }
            entries.append(
                {"player": {"id": player["id"], "name": player["display_name"],
                            "position": player["position"]},
                 "shirtNumber": str(player["number"]), "substitute": player is backup,
                 "statistics": statistics}
            )  # fmt: skip
        lineups["home" if is_home else "away"] = {"players": entries}

    def score(is_home: bool) -> dict:
        periods = [0, 0, 0]
        for minute, side, _ in goals:
            if side is is_home and minute <= 60:
                periods[(minute - 1) // 20] += 1
        won_shootout = shootout_winner is is_home
        detail = {
            "current": in_play[is_home] + won_shootout,
            **{f"period{number}": count for number, count in enumerate(periods, start=1)},
        }
        if decided_in != "regulation":
            detail["overtime"] = in_play[is_home] - regulation[is_home]
        if decided_in == "shootout":
            detail["penalties"] = int(won_shootout)
        return detail

    powerplay = {
        side: sum(1 for _, is_home, goal_class in goals
                  if is_home is side and goal_class == "powerplay")
        for side in squads
    }  # fmt: skip
    faceoffs, home_faceoffs = rng.randint(48, 66), rng.randint(20, 34)
    return Played(
        home_score=score(True),
        away_score=score(False),
        lineups=lineups,
        incidents=incidents,
        # A origem manda os números como texto; "Giveaways" não faz parte do modelo.
        statistics=[
            ("Shots on goal", str(total(True, "shots")), str(total(False, "shots"))),
            ("Goals in powerplay", str(powerplay[True]), str(powerplay[False])),
            ("Penalty minutes", str(total(True, "penalty")), str(total(False, "penalty"))),
            ("Faceoff wins", str(home_faceoffs), str(faceoffs - home_faceoffs)),
            ("Hits", str(rng.randint(8, 34)), str(rng.randint(8, 34))),
            ("Blocked shots", str(rng.randint(5, 22)), str(rng.randint(5, 22))),
            ("Giveaways", str(rng.randint(2, 14)), str(rng.randint(2, 14))),
        ],
        decided_in=decided_in,
    )

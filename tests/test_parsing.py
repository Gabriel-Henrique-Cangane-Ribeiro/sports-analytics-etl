"""Conversão das respostas da origem, com exemplos mínimos escritos à mão."""

from datetime import datetime

from sportsdata import parsing
from sportsdata.sports import FOOTBALL, ICE_HOCKEY


def test_numbers_arrive_as_text_or_percent():
    assert parsing.to_int("12") == 12
    assert parsing.to_int("55%") == 55
    assert parsing.to_int(7) == 7
    assert parsing.to_int("n/d") is None
    assert parsing.to_int(None) is None
    assert parsing.to_int(True) is None
    assert parsing.to_number("7.4") == 7.4


def test_names_lose_extra_spaces():
    assert parsing.clean_name("  Rafael   Souza ") == "Rafael Souza"
    assert parsing.clean_name(None) == ""


def make_event(**overrides):
    event = {
        "id": 1,
        "tournament": {"id": 10, "name": " Liga  Teste ", "category": {"name": "País"}},
        "season": {"id": 20, "name": "Liga Teste 2026", "year": 2026},
        "roundInfo": {"round": 3},
        "homeTeam": {"id": 100, "name": "Casa"},
        "awayTeam": {"id": 200, "name": "Fora"},
        "status": {"type": "finished"},
        "startTimestamp": 1785610800,
        "homeScore": {"current": 2},
        "awayScore": {"current": 1},
    }
    return {**event, **overrides}


def test_event_is_split_into_dimensions_and_match():
    parsed = parsing.parse_event(make_event(), FOOTBALL)

    assert parsed["tournament"] == {
        "id": 10,
        "sport": "football",
        "name": "Liga Teste",
        "category": "País",
    }
    assert parsed["season"]["tournament_id"] == 10
    assert parsed["season"]["year"] == "2026"
    assert parsed["match"]["start_time"] == datetime(2026, 8, 1, 19, 0)
    assert (parsed["match"]["home_score"], parsed["match"]["away_score"]) == (2, 1)
    assert parsed["match"]["round"] == 3
    assert parsed["match"]["decided_in"] == "regulation"


def test_match_not_played_has_no_score():
    parsed = parsing.parse_event(
        make_event(status={"type": "postponed"}, homeScore={}, awayScore={}), FOOTBALL
    )
    assert parsed["match"]["status"] == "postponed"
    assert parsed["match"]["home_score"] is None


def test_overtime_and_shootout_are_read_from_the_score_breakdown():
    overtime = make_event(
        homeScore={"current": 3, "period1": 1, "period2": 1, "period3": 0, "overtime": 1},
        awayScore={"current": 2, "period1": 0, "period2": 2, "period3": 0, "overtime": 0},
    )
    shootout = make_event(
        homeScore={"current": 2, "overtime": 0, "penalties": 0},
        awayScore={"current": 3, "overtime": 0, "penalties": 1},
    )
    assert parsing.parse_event(overtime, ICE_HOCKEY)["match"]["decided_in"] == "overtime"
    assert parsing.parse_event(shootout, ICE_HOCKEY)["match"]["decided_in"] == "shootout"
    assert parsing.parse_event(shootout, ICE_HOCKEY)["tournament"]["sport"] == "ice_hockey"


def test_lineups_keep_everyone_but_statistics_only_for_who_played():
    payload = {
        "home": {
            "players": [
                {
                    "player": {"id": 1, "name": " Ana  Lima ", "position": "F"},
                    "shirtNumber": "9",
                    "substitute": False,
                    "statistics": {"minutesPlayed": 90, "rating": 7.4, "goals": 1, "xG": 0.8},
                },
                {
                    "player": {"id": 2, "name": "Bia Rocha", "position": "M"},
                    "shirtNumber": "14",
                    "substitute": True,
                    "statistics": {},
                },
            ]
        },
        "away": {"players": [{"player": {"name": "sem id"}}]},
    }

    players, lineups, statistics = parsing.parse_lineups(1, 100, 200, payload, FOOTBALL)

    assert [player["name"] for player in players] == ["Ana Lima", "Bia Rocha"]
    assert [(row["player_id"], row["is_starter"], row["shirt_number"]) for row in lineups] == [
        (1, True, 9),
        (2, False, 14),
    ]
    # formato longo: uma linha por estatística conhecida de quem jogou
    assert {(row["player_id"], row["statistic"]): row["value"] for row in statistics} == {
        (1, "minutes_played"): 90,
        (1, "rating"): 7.4,
        (1, "goals"): 1,
    }
    assert {row["team_id"] for row in statistics} == {100}


def test_each_sport_maps_its_own_player_statistics():
    payload = {
        "home": {
            "players": [
                {
                    "player": {"id": 30, "name": "Goleiro", "position": "G"},
                    "statistics": {"secondsPlayed": 3600, "saves": "27"},
                },
                {
                    "player": {"id": 31, "name": "Atacante", "position": "F"},
                    "statistics": {"secondsPlayed": 900, "goals": 1, "plusMinus": -1},
                },
                {
                    "player": {"id": 32, "name": "Reserva", "position": "G"},
                    "substitute": True,
                    "statistics": {},
                },
            ]
        }
    }

    _, lineups, statistics = parsing.parse_lineups(1, 100, 200, payload, ICE_HOCKEY)

    assert len(lineups) == 3
    assert {(row["player_id"], row["statistic"]): row["value"] for row in statistics} == {
        (30, "seconds_played"): 3600,
        (30, "saves"): 27,
        (31, "seconds_played"): 900,
        (31, "goals"): 1,
        (31, "plus_minus"): -1,
    }


def test_statistics_use_the_full_match_period_and_canonical_names():
    payload = {
        "statistics": [
            {"period": "1ST", "groups": [{"statisticsItems": [{"name": "Fouls", "home": "9"}]}]},
            {
                "period": "ALL",
                "groups": [
                    {
                        "statisticsItems": [
                            {"name": "Ball possession", "home": "58%", "away": "42%"},
                            {"name": "Total shots", "home": "14", "away": "6"},
                            {"name": "Estatística desconhecida", "home": "1", "away": "1"},
                        ]
                    }
                ],
            },
        ]
    }

    rows = parsing.parse_statistics(1, payload, FOOTBALL)

    assert rows == [
        {"match_id": 1, "statistic": "ball_possession", "home_value": 58, "away_value": 42},
        {"match_id": 1, "statistic": "shots", "home_value": 14, "away_value": 6},
    ]
    assert parsing.parse_statistics(1, {"statistics": []}, FOOTBALL) == []


def test_the_same_metric_has_one_name_across_sports():
    def payload(name):
        items = [{"name": name, "home": "31", "away": "24"}]
        return {"statistics": [{"period": "ALL", "groups": [{"statisticsItems": items}]}]}

    football = parsing.parse_statistics(1, payload("Shots on target"), FOOTBALL)
    hockey = parsing.parse_statistics(1, payload("Shots on goal"), ICE_HOCKEY)

    assert football[0]["statistic"] == hockey[0]["statistic"] == "shots_on_target"
    # cada esporte só reconhece os nomes da sua origem
    assert parsing.parse_statistics(1, payload("Shots on goal"), FOOTBALL) == []


def test_incidents_come_out_in_chronological_order():
    payload = {
        "incidents": [
            {"incidentType": "period", "time": 90},
            {"incidentType": "goal", "time": 70, "isHome": False, "player": {"id": 5}},
            {
                "incidentType": "substitution",
                "time": 60,
                "playerIn": {"id": 8},
                "playerOut": {"id": 3},
            },
            {"incidentType": "goal", "time": 12, "isHome": True, "player": {"id": 1}},
        ]
    }

    incidents = parsing.parse_incidents(1, payload, FOOTBALL)

    assert [(row["sequence"], row["incident_type"], row["minute"]) for row in incidents] == [
        (1, "goal", 12),
        (2, "substitution", 60),
        (3, "goal", 70),
    ]
    assert incidents[1]["player_in_id"] == 8 and incidents[1]["player_out_id"] == 3


def test_hockey_incidents_keep_penalties_with_their_length():
    payload = {
        "incidents": [
            {"incidentType": "goal", "time": 44, "isHome": True, "incidentClass": "powerplay"},
            {
                "incidentType": "penalty",
                "time": 43,
                "isHome": False,
                "incidentClass": "minor",
                "penaltyMinutes": 2,
                "player": {"id": 9},
            },
            {"incidentType": "substitution", "time": 10},
        ]
    }

    incidents = parsing.parse_incidents(1, payload, ICE_HOCKEY)

    assert [(row["incident_type"], row["incident_class"]) for row in incidents] == [
        ("penalty", "minor"),
        ("goal", "powerplay"),
    ]
    assert incidents[0]["penalty_minutes"] == 2 and incidents[1]["penalty_minutes"] is None

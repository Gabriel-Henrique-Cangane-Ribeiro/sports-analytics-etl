"""Conversão das respostas da origem, com exemplos mínimos escritos à mão."""

from datetime import datetime

from matchdata import parsing


def test_numbers_arrive_as_text_or_percent():
    assert parsing.to_int("12") == 12
    assert parsing.to_int("55%") == 55
    assert parsing.to_int(7) == 7
    assert parsing.to_int("n/d") is None
    assert parsing.to_int(None) is None
    assert parsing.to_int(True) is None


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
    parsed = parsing.parse_event(make_event())

    assert parsed["tournament"] == {"id": 10, "name": "Liga Teste", "category": "País"}
    assert parsed["season"]["tournament_id"] == 10
    assert parsed["season"]["year"] == "2026"
    assert parsed["match"]["start_time"] == datetime(2026, 8, 1, 19, 0)
    assert (parsed["match"]["home_score"], parsed["match"]["away_score"]) == (2, 1)
    assert parsed["match"]["round"] == 3


def test_match_not_played_has_no_score():
    parsed = parsing.parse_event(
        make_event(status={"type": "postponed"}, homeScore={}, awayScore={})
    )
    assert parsed["match"]["status"] == "postponed"
    assert parsed["match"]["home_score"] is None


def test_lineups_keep_everyone_but_statistics_only_for_who_played():
    payload = {
        "home": {
            "players": [
                {
                    "player": {"id": 1, "name": " Ana  Lima ", "position": "F"},
                    "shirtNumber": "9",
                    "substitute": False,
                    "statistics": {"minutesPlayed": 90, "rating": 7.4, "goals": 1},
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

    players, lineups, statistics = parsing.parse_lineups(1, 100, 200, payload)

    assert [player["name"] for player in players] == ["Ana Lima", "Bia Rocha"]
    assert [(row["player_id"], row["is_starter"], row["shirt_number"]) for row in lineups] == [
        (1, True, 9),
        (2, False, 14),
    ]
    assert len(statistics) == 1
    assert statistics[0]["goals"] == 1 and statistics[0]["assists"] == 0


def test_statistics_use_the_full_match_period():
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

    row = parsing.parse_statistics(1, payload)

    assert row == {
        "match_id": 1,
        "ball_possession_home": 58,
        "ball_possession_away": 42,
        "total_shots_home": 14,
        "total_shots_away": 6,
    }
    assert parsing.parse_statistics(1, {"statistics": []}) is None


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

    incidents = parsing.parse_incidents(1, payload)

    assert [(row["sequence"], row["incident_type"], row["minute"]) for row in incidents] == [
        (1, "goal", 12),
        (2, "substitution", 60),
        (3, "goal", 70),
    ]
    assert incidents[1]["player_in_id"] == 8 and incidents[1]["player_out_id"] == 3

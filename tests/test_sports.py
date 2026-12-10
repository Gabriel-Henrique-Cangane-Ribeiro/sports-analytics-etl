"""Regra de pontos de cada esporte."""

import pytest

from sportsdata.sports import FOOTBALL, ICE_HOCKEY, SPORTS


@pytest.mark.parametrize(
    ("score", "expected"),
    [((2, 1), ("H", 3, 0)), ((0, 3), ("A", 0, 3)), ((1, 1), ("D", 1, 1))],
)
def test_football_awards_three_points_for_a_win_and_one_for_a_draw(score, expected):
    assert FOOTBALL.outcome(*score) == expected


@pytest.mark.parametrize(
    ("score", "decided_in", "expected"),
    [
        ((4, 2), "regulation", ("H", 2, 0)),
        ((1, 3), "regulation", ("A", 0, 2)),
        ((3, 2), "overtime", ("H", 2, 1)),
        ((2, 3), "shootout", ("A", 1, 2)),
    ],
)
def test_hockey_gives_the_overtime_loser_one_point(score, decided_in, expected):
    assert ICE_HOCKEY.outcome(*score, decided_in) == expected


def test_a_tied_score_is_invalid_where_there_are_no_draws():
    assert ICE_HOCKEY.outcome(2, 2) is None
    assert ICE_HOCKEY.outcome(2, 2, "overtime") is None
    assert FOOTBALL.outcome(2, 2, "shootout") is None


def test_every_sport_maps_the_metrics_shared_by_the_silver_layer():
    for sport in SPORTS.values():
        canonical = set(sport.player_statistics.values())
        assert {"goals", "assists", "shots"} <= canonical, sport.key
        assert sport.played_field in sport.player_statistics
        assert "goal" in sport.incident_types

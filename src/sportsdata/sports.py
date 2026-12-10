"""Os esportes atendidos e o que muda de um para o outro.

O pipeline é o mesmo para todos. Cada esporte declara aqui três coisas: como a
origem nomeia as estatísticas (e o nome canônico de cada uma), quais lances
interessam e como um resultado vira pontos na classificação.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

DECISIONS = ("regulation", "overtime", "shootout")
"""Como a partida foi decidida: no tempo normal, na prorrogação ou nos pênaltis."""


@dataclass(frozen=True)
class Sport:
    key: str
    label: str
    win_points: int
    draw_points: int | None
    """Pontos de cada time no empate; ``None`` quando o esporte não admite empate."""
    overtime_loss_points: int
    """Pontos de quem perde na prorrogação ou nos pênaltis."""
    match_statistics: Mapping[str, str]
    """Nome da estatística do jogo na origem -> nome canônico."""
    player_statistics: Mapping[str, str]
    """Campo da estatística do jogador na origem -> nome canônico."""
    played_field: str
    """Campo que indica participação: só entra nas estatísticas quem tem valor maior que zero."""
    incident_types: tuple[str, ...]
    leaders_rank: str
    """Coluna de ``gold_player_leaders`` usada como ranking principal do esporte."""

    @property
    def allows_draw(self) -> bool:
        return self.draw_points is not None

    def outcome(
        self, home_score: int, away_score: int, decided_in: str = "regulation"
    ) -> tuple[str, int, int] | None:
        """Resultado (``H``, ``D`` ou ``A``) e pontos de mandante e visitante.

        Devolve ``None`` quando o placar é impossível para o esporte (empate onde
        não há empate): a partida fica fora da silver e uma verificação acusa.
        """
        if home_score == away_score:
            if self.draw_points is None or decided_in != "regulation":
                return None
            return "D", self.draw_points, self.draw_points

        loser_points = self.overtime_loss_points if decided_in != "regulation" else 0
        if home_score > away_score:
            return "H", self.win_points, loser_points
        return "A", loser_points, self.win_points


FOOTBALL = Sport(
    key="football",
    label="Futebol",
    win_points=3,
    draw_points=1,
    overtime_loss_points=0,
    match_statistics={
        "Ball possession": "ball_possession",
        "Total shots": "shots",
        "Shots on target": "shots_on_target",
        "Corner kicks": "corner_kicks",
        "Fouls": "fouls",
        "Yellow cards": "yellow_cards",
        "Red cards": "red_cards",
    },
    player_statistics={
        "minutesPlayed": "minutes_played",
        "rating": "rating",
        "goals": "goals",
        "goalAssist": "assists",
        "totalShots": "shots",
        "shotsOnTarget": "shots_on_target",
        "totalPass": "passes",
        "accuratePass": "accurate_passes",
        "totalTackle": "tackles",
    },
    played_field="minutesPlayed",
    incident_types=("goal", "card", "substitution"),
    leaders_rank="goals_rank",
)

ICE_HOCKEY = Sport(
    key="ice_hockey",
    label="Hóquei no gelo",
    win_points=2,
    draw_points=None,
    overtime_loss_points=1,
    match_statistics={
        "Shots on goal": "shots_on_target",
        "Goals in powerplay": "powerplay_goals",
        "Penalty minutes": "penalty_minutes",
        "Faceoff wins": "faceoff_wins",
        "Hits": "hits",
        "Blocked shots": "blocked_shots",
    },
    player_statistics={
        "secondsPlayed": "seconds_played",
        "goals": "goals",
        "assists": "assists",
        "shots": "shots",
        "penaltyMinutes": "penalty_minutes",
        "plusMinus": "plus_minus",
        "saves": "saves",
    },
    played_field="secondsPlayed",
    incident_types=("goal", "penalty"),
    leaders_rank="points_rank",
)

SPORTS: dict[str, Sport] = {sport.key: sport for sport in (FOOTBALL, ICE_HOCKEY)}

"""Gera respostas de exemplo de ligas fictícias, no formato lido pelo pipeline.

Times, jogadores e resultados são inventados e a geração é determinística.
Os arquivos reproduzem situações comuns em APIs de resultados esportivos:
o mesmo jogo listado em dois dias, jogos adiados ou ainda não realizados,
números enviados como texto, nomes com espaços sobrando, estatísticas que o
modelo não conhece e partidas sem estatísticas disponíveis.

Cada esporte fica em uma pasta, com a mesma organização dos endpoints::

    <raiz>/<esporte>/scheduled-events/<data>.json
    <raiz>/<esporte>/event/<id>/<lineups|statistics|incidents>.json
"""

from __future__ import annotations

import random
from pathlib import Path

from . import football, ice_hockey
from .common import League, SampleMatch, Simulator, build_league

LEAGUES: dict[str, tuple[League, Simulator]] = {
    module.LEAGUE.sport: (module.LEAGUE, module.simulate) for module in (football, ice_hockey)
}

__all__ = ["LEAGUES", "SampleMatch", "generate"]


def generate(
    root: Path, sports: list[str] | None = None, seed: int = 8
) -> dict[str, list[SampleMatch]]:
    """Escreve os arquivos de exemplo em ``root`` e devolve o gabarito por esporte."""
    matches = {}
    for sport in sports or list(LEAGUES):
        league, simulate = LEAGUES[sport]
        # Uma semente por esporte: gerar um só não muda os dados do outro.
        rng = random.Random(seed + 1000 * list(LEAGUES).index(sport))
        matches[sport] = build_league(root / sport, league, rng, simulate)
    return matches

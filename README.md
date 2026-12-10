# Sports Analytics ETL

ETL em Python que transforma respostas JSON de uma API de resultados esportivos em um modelo relacional em três estágios: **bronze** (dados normalizados da origem), **silver** (partidas válidas e desempenho por jogador) e **gold** (classificação, líderes e médias por time). O mesmo pipeline atende **futebol** e **hóquei no gelo**: o que muda de um esporte para o outro fica em uma definição declarativa, e nenhuma tabela nem consulta cita um esporte.

A carga é idempotente, roda em uma única transação e termina com 16 verificações que cruzam placar, lances e estatísticas.

> **Sobre os dados.** Este repositório nasceu de dois projetos pessoais de coleta e modelagem de dados esportivos, um de futebol e um de hóquei no gelo. A versão pública une os dois em um só pipeline e usa **ligas fictícias** geradas pelo próprio projeto, com times, jogadores e resultados inventados. A coleta ao vivo não faz parte do repositório: o pipeline lê de uma interface (`Source`) e traz a implementação que lê arquivos locais.

## Arquitetura

```mermaid
flowchart LR
    F[Respostas JSON por esporte<br>agenda do dia, escalações,<br>estatísticas, lances] --> P[parsing.py<br>conversão e limpeza]
    D[/sports.py<br>nomes canônicos, lances,<br>regra de pontos/] -.-> P
    D -.-> S
    P --> B[(Bronze<br>9 tabelas normalizadas)]
    B --> S[(Silver<br>match_results<br>player_matches)]
    S --> G[(Gold<br>standings, player_leaders,<br>team_statistics)]
    B & S & G --> C{Verificações<br>cruzadas}
    B & S & G --> L[(etl_runs)]
```

| Estágio | O que faz | Como |
|---|---|---|
| **Bronze** | Normaliza o JSON aninhado em torneios, temporadas, times, jogadores, partidas, escalações, estatísticas e lances. | Python + SQLAlchemy, gravação por chave |
| **Silver** | Mantém só partidas encerradas com placar válido, deriva resultado e pontos pela regra do esporte e reúne o desempenho de cada jogador por partida. | SQLAlchemy ORM e SQL |
| **Gold** | Calcula a classificação, os líderes em gols e em pontos e as médias de cada estatística por time. | SQL com CTEs e funções de janela |
| **Verificações** | Cruza as fontes de cada partida e fecha a classificação com os resultados. | SQL |

## Um pipeline, dois esportes

Cada esporte é uma definição em [`sports.py`](src/sportsdata/sports.py): como a origem nomeia as estatísticas, quais lances interessam e como um resultado vira pontos.

| | Futebol | Hóquei no gelo |
|---|---|---|
| Vitória / empate / derrota | 3 / 1 / 0 | 2 / não há empate / 0 |
| Jogo empatado no tempo normal | termina empatado | prorrogação e, se preciso, pênaltis; quem perde assim leva 1 ponto |
| Lances guardados | gol, cartão, substituição | gol (com a classe: normal, vantagem numérica, inferioridade, pênaltis) e penalidade com a duração |
| Estatísticas do jogo | posse, finalizações, escanteios, faltas, cartões | chutes a gol, gols em vantagem numérica, minutos de penalidade, faceoffs, hits, bloqueios |
| Estatísticas do jogador | minutos, nota, gols, assistências, finalizações, passes, desarmes | tempo de gelo, gols, assistências, chutes, minutos de penalidade, saldo (+/−), defesas |
| Ranking principal de jogadores | gols (artilharia) | pontos (gols + assistências) |

Três decisões de modelagem permitem isso:

- **Estatísticas em formato longo.** `bronze_match_statistics` e `bronze_player_statistics` têm uma linha por estatística, e não uma coluna para cada. Incluir um esporte não altera nenhuma tabela.
- **Nomes canônicos.** `Shots on target` (futebol) e `Shots on goal` (hóquei) viram a mesma estatística, `shots_on_target`. A silver e a gold trabalham só com nomes canônicos.
- **Regra de pontos aplicada uma vez.** A silver grava o resultado, como a partida foi decidida (`regulation`, `overtime` ou `shootout`) e os pontos de cada lado. A classificação na gold só soma.

Incluir um terceiro esporte é escrever outra definição em `sports.py`.

### Modelo de dados

```mermaid
erDiagram
    bronze_tournaments ||--o{ bronze_seasons : tem
    bronze_seasons ||--o{ bronze_matches : tem
    bronze_teams ||--o{ bronze_matches : "joga em"
    bronze_matches ||--o{ bronze_lineups : escala
    bronze_matches ||--o{ bronze_player_statistics : registra
    bronze_matches ||--o{ bronze_match_statistics : resume
    bronze_matches ||--o{ bronze_incidents : registra
    bronze_players ||--o{ bronze_lineups : participa
    bronze_matches ||--o| silver_match_results : origina
    bronze_player_statistics }o--|| silver_player_matches : alimenta
    silver_match_results }o--|| gold_standings : alimenta
    silver_player_matches }o--|| gold_player_leaders : alimenta
    bronze_match_statistics }o--|| gold_team_statistics : alimenta
```

As chaves primárias da bronze são os ids da própria origem. Por isso reprocessar um dia atualiza as linhas em vez de duplicá-las. O esporte fica em `bronze_tournaments.sport` e é repetido em `silver_match_results.sport`.

## Problemas da origem que o pipeline trata

| Situação | Tratamento |
|---|---|
| O mesmo jogo aparece na agenda de dois dias (partidas perto da meia-noite) | Gravado uma vez, pela chave |
| Jogos adiados ou ainda não realizados, sem placar | Ficam na bronze com o status; não entram na silver |
| Números enviados como texto (`"12"`, `"55%"`) | Convertidos na leitura; valor inválido vira nulo |
| Nomes com espaços sobrando | Normalizados |
| Estatísticas que o modelo não conhece | Ignoradas; só entram as mapeadas na definição do esporte |
| Partida encerrada sem estatísticas disponíveis | Carregada mesmo assim, marcada com `has_statistics = false` |
| Lances entregues do mais recente para o mais antigo | Reordenados e numerados em sequência |
| Prorrogação e pênaltis informados só no detalhamento do placar | Lidos para a coluna `decided_in` |
| Gol que decide nos pênaltis: entra no placar, mas não é de nenhum jogador | As verificações descontam esse gol ao comparar placar e jogadores |
| Placar empatado em esporte sem empate | A partida fica fora da silver e uma verificação acusa |
| Placar corrigido depois da primeira carga | A partida é atualizada e silver e gold são recalculadas |

## Verificações

Ao final de cada execução, 16 consultas contam violações; qualquer número diferente de zero faz o comando terminar com erro. Cada uma vale onde o dado existe, sem citar esporte.

- Toda partida encerrada tem placar, e partida decidida na prorrogação ou nos pênaltis tem vencedor.
- Os gols registrados nos lances batem com o placar, lado a lado.
- A soma dos gols dos jogadores bate com o placar (descontado o gol dos pênaltis).
- A posse de bola dos dois times soma 100.
- Os chutes a gol de cada time são pelo menos os gols que ele marcou.
- Os minutos de penalidade do jogo batem com a soma dos lances e com a soma dos jogadores.
- As defesas dos goleiros são iguais aos chutes a gol do adversário menos os gols sofridos.
- Toda partida encerrada chegou à silver.
- Na classificação: jogos = vitórias + empates + derrotas + derrotas na prorrogação; gols pró = gols contra no total; os pontos somam o que os resultados distribuíram; e cada resultado conta para dois times.
- Os líderes não têm mais gols do que os marcados, e os totais por time fecham com as estatísticas da bronze.

## Como rodar

Requer Python 3.11 ou superior.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

python -m sportsdata demo                      # gera as ligas de exemplo e roda os três estágios
python -m sportsdata run                       # roda de novo sobre os mesmos arquivos (nada duplica)
python -m sportsdata run --sport ice_hockey    # recarrega só um esporte
```

Saída do `demo`:

```text
Futebol: 56 partidas de exemplo em data/samples/football
Hóquei no gelo: 30 partidas de exemplo em data/samples/ice_hockey

  bronze.football    tournaments=1, seasons=1, teams=8, matches=56, players=128, lineups=1504, player_statistics=11844, match_statistics=322, incidents=515
  bronze.ice_hockey  tournaments=1, seasons=1, teams=6, matches=30, players=120, lineups=920, player_statistics=5060, match_statistics=132, incidents=277
  silver             silver_match_results=70, silver_player_matches=2190
  gold               gold_standings=14, gold_player_leaders=183, gold_team_statistics=92
  verificações: 16 de 16 aprovadas

Futebol · Liga Aurora 2026
 #  time                     J   V   E   D  GP  GC  SG  PTS
 1  Porto Azul              12   7   1   4  14   9   5   22
 2  Ferroviário Central     12   7   1   4  18  14   4   22
 3  Cruzeiro das Colinas    12   6   2   4  21  16   5   20
 4  Atlético Planalto       12   4   5   3  12  11   1   17
 5  Estrela do Norte        12   4   3   5  13  13   0   15
 6  Litoral Sul             12   3   3   6   9  14  -5   12
 7  União Serrana           11   3   3   5   7  12  -5   12
 8  Vale Verde              11   3   2   6   8  13  -5   11

Hóquei no gelo · Liga Boreal 2026/27
 #  time                     J   V   D  DP  GP  GC  SG  PTS
 1  Raposas Brancas          8   5   2   1  30  23   7   11
 2  Tubarões da Baía         7   5   2   0  20  15   5   10
 3  Ursos do Norte           7   4   1   2  16  19  -3   10
 4  Trovão da Serra          8   4   3   1  25  17   8    9
 5  Lobos do Gelo            8   3   5   0  16  29 -13    6
 6  Falcões de Aço           8   2   5   1  22  26  -4    5

 #  jogador             time                    J   G   A  PTS
 1  Otávio Duarte       Trovão da Serra         8   2   8   10
 2  Gustavo Teixeira    Trovão da Serra         8   5   1    6
 3  Felipe Gomes        Trovão da Serra         8   5   1    6
```

`DP` são as derrotas na prorrogação ou nos pênaltis, que valem 1 ponto no hóquei. O comando também imprime os líderes do futebol (omitidos acima).

O banco padrão é um arquivo SQLite em `data/sportsdata.db`. Depois de rodar, as tabelas podem ser consultadas com qualquer cliente SQL:

```sql
-- times que mais chutam a gol por jogo, nos dois esportes
SELECT o.sport, t.name, s.matches, ROUND(s.average, 1) AS shots_on_target
FROM gold_team_statistics AS s
INNER JOIN bronze_teams AS t ON t.id = s.team_id
INNER JOIN bronze_seasons AS e ON e.id = s.season_id
INNER JOIN bronze_tournaments AS o ON o.id = e.tournament_id
WHERE s.statistic = 'shots_on_target'
ORDER BY o.sport, s.average DESC;
```

Para outro banco, informe a URL do SQLAlchemy em `DATABASE_URL` ou em `--database-url`. O SQL usa apenas recursos comuns a SQLite e PostgreSQL, mas os testes e a integração contínua rodam em SQLite; o PostgreSQL não foi exercitado.

## Estrutura

```text
src/sportsdata/
  sports.py      definição de cada esporte: nomes canônicos, lances e regra de pontos
  models.py      tabelas das três camadas e do registro de execuções
  source.py      interface Source e leitura de arquivos locais
  parsing.py     conversão do JSON em linhas (funções puras)
  load.py        estágio 1: carga idempotente na bronze
  refine.py      estágio 2: silver
  aggregate.py   estágio 3: gold em SQL
  quality.py     verificações cruzadas
  pipeline.py    orquestração em uma transação
  samples/       geradores determinísticos das ligas fictícias
    common.py      elencos, tabela de jogos, agenda e arquivos
    football.py    simulador de uma partida de futebol
    ice_hockey.py  simulador de uma partida de hóquei no gelo
tests/           regra de pontos, conversão do JSON e testes de ponta a ponta
```

## Testes

```bash
ruff check . && ruff format --check .
pytest -q
```

Os testes comparam a classificação de cada esporte com um cálculo independente feito a partir do gabarito do gerador, e cobrem a regra de pontos (incluindo prorrogação e pênaltis), a reexecução sem duplicatas, a recarga de um esporte sem tocar no outro, a correção de placar na origem, o placar impossível para o esporte, o desfazimento completo quando a carga falha e a conversão de cada tipo de resposta.

## Limitações e próximos passos

- Não há coleta ao vivo. Para ligar um provedor de dados, basta implementar os quatro métodos de `Source`, respeitando os termos de uso do provedor.
- A silver e a gold são recalculadas por inteiro a cada execução, o que é suficiente para o volume de uma liga.
- Gols contra (futebol) e gols com o gol vazio (hóquei) não são tratados à parte nas conferências.
- A classificação desempata por vitórias, saldo e gols marcados; confronto direto não entra.

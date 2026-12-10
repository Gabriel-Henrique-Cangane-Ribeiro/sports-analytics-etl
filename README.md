# Football Match Data ETL

ETL em Python que transforma respostas JSON de uma API de resultados de futebol em um modelo relacional em três estágios: **bronze** (dados normalizados da origem), **silver** (partidas válidas, com resultado derivado) e **gold** (classificação e artilharia). A carga é idempotente, roda em uma única transação e termina com verificações que cruzam placar, lances e estatísticas.

> **Sobre os dados.** Este repositório nasceu de um projeto pessoal de coleta e modelagem de dados de futebol. A versão pública mantém o modelo de dados e os estágios, e usa uma **liga fictícia** gerada pelo próprio projeto, com times, jogadores e resultados inventados. A coleta ao vivo não faz parte do repositório: o pipeline lê de uma interface (`Source`) e traz a implementação que lê arquivos locais.

## Arquitetura

```mermaid
flowchart LR
    F[Respostas JSON<br>agenda do dia, escalações,<br>estatísticas, lances] --> P[parsing.py<br>conversão e limpeza]
    P --> B[(Bronze<br>9 tabelas normalizadas)]
    B --> S[(Silver<br>match_results)]
    S --> G[(Gold<br>standings, top_scorers)]
    B & S & G --> C{Verificações<br>cruzadas}
    B & S & G --> L[(etl_runs)]
```

| Estágio | O que faz | Como |
|---|---|---|
| **Bronze** | Normaliza o JSON aninhado em torneios, temporadas, times, jogadores, partidas, escalações, estatísticas e lances. | Python + SQLAlchemy ORM, gravação por chave |
| **Silver** | Mantém só partidas encerradas com placar e deriva resultado (casa, empate, fora) e pontos. | SQLAlchemy ORM |
| **Gold** | Calcula a classificação e a artilharia de cada temporada. | SQL com CTEs e funções de janela |
| **Verificações** | Cruza as fontes de cada partida e fecha a classificação com os resultados. | SQL |

### Modelo de dados

```mermaid
erDiagram
    bronze_tournaments ||--o{ bronze_seasons : tem
    bronze_seasons ||--o{ bronze_matches : tem
    bronze_teams ||--o{ bronze_matches : "joga em"
    bronze_matches ||--o{ bronze_lineups : escala
    bronze_matches ||--o{ bronze_player_statistics : registra
    bronze_matches ||--o| bronze_match_statistics : resume
    bronze_matches ||--o{ bronze_incidents : registra
    bronze_players ||--o{ bronze_lineups : participa
    bronze_matches ||--o| silver_match_results : origina
    silver_match_results }o--|| gold_standings : alimenta
    bronze_player_statistics }o--|| gold_top_scorers : alimenta
```

As chaves primárias da bronze são os ids da própria origem. Por isso reprocessar um dia atualiza as linhas em vez de duplicá-las.

## Problemas da origem que o pipeline trata

| Situação | Tratamento |
|---|---|
| O mesmo jogo aparece na agenda de dois dias (partidas perto da meia-noite) | Gravado uma vez, pela chave |
| Jogos adiados ou ainda não realizados, sem placar | Ficam na bronze com o status; não entram na silver |
| Números enviados como texto (`"12"`, `"55%"`) | Convertidos na leitura; valor inválido vira nulo |
| Nomes com espaços sobrando | Normalizados |
| Partida encerrada sem estatísticas disponíveis | Carregada mesmo assim, marcada com `has_statistics = false` |
| Lances entregues do mais recente para o mais antigo | Reordenados e numerados em sequência |
| Placar corrigido depois da primeira carga | A partida é atualizada e silver e gold são recalculadas |

## Verificações

Ao final de cada execução, dez consultas contam violações; qualquer número diferente de zero faz o comando terminar com erro.

- Toda partida encerrada tem placar.
- Os gols registrados nos lances batem com o placar, lado a lado.
- A soma dos gols dos jogadores bate com o placar.
- A posse de bola dos dois times soma 100.
- Toda partida encerrada chegou à silver.
- Na classificação: jogos = vitórias + empates + derrotas; gols pró = gols contra no total; os pontos somam o que os resultados distribuíram; e cada resultado conta para dois times.
- A artilharia não tem mais gols do que os marcados.

## Como rodar

Requer Python 3.11 ou superior.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

python -m matchdata demo     # gera a liga de exemplo e roda os três estágios
python -m matchdata run      # roda de novo sobre os mesmos arquivos (nada duplica)
```

Saída do `demo`:

```text
56 partidas de exemplo geradas em data/samples

  bronze tournaments=1, seasons=1, teams=8, matches=56, players=128, lineups=1504, player_statistics=1316, match_statistics=46, incidents=550
  silver silver_match_results=47
  gold   gold_standings=8, gold_top_scorers=62
  verificações: 10 de 10 aprovadas

 #  time                    J  V  E  D  GP  GC  SG  PTS
 1  Cruzeiro das Colinas   12  8  2  2  26  10  16   26
 2  Litoral Sul            12  6  3  3  21  17   4   21
 3  Porto Azul             12  4  4  4  15  14   1   16
 4  Vale Verde             11  4  3  4  18  15   3   15
 5  Ferroviário Central    12  4  3  5  13  19  -6   15
 6  Estrela do Norte       12  2  7  3  15  18  -3   13
 7  União Serrana          11  3  4  4  11  17  -6   13
 8  Atlético Planalto      12  2  2  8   9  18  -9    8
```

O banco padrão é um arquivo SQLite em `data/matchdata.db`. Depois de rodar, as tabelas podem ser consultadas com qualquer cliente SQL:

```sql
SELECT t.name, s.points, s.goal_difference
FROM gold_standings AS s
INNER JOIN bronze_teams AS t ON t.id = s.team_id
ORDER BY s.position;
```

Para outro banco, informe a URL do SQLAlchemy em `DATABASE_URL` ou em `--database-url`. O SQL da gold usa apenas recursos comuns a SQLite e PostgreSQL, mas os testes e a integração contínua rodam em SQLite; o PostgreSQL não foi exercitado.

## Estrutura

```text
src/matchdata/
  models.py      tabelas das três camadas e do registro de execuções
  source.py      interface Source e leitura de arquivos locais
  samples.py     gerador determinístico da liga fictícia
  parsing.py     conversão do JSON em linhas (funções puras)
  load.py        estágio 1: carga idempotente na bronze
  refine.py      estágio 2: silver
  aggregate.py   estágio 3: gold em SQL
  quality.py     verificações cruzadas
  pipeline.py    orquestração em uma transação
tests/           conversão do JSON e testes de ponta a ponta
```

## Testes

```bash
ruff check . && ruff format --check .
pytest -q
```

Os testes comparam a classificação com um cálculo independente feito a partir do gabarito do gerador, e cobrem a reexecução sem duplicatas, a correção de placar na origem, o desfazimento completo quando a carga falha e a conversão de cada tipo de resposta.

## Limitações e próximos passos

- Não há coleta ao vivo. Para ligar um provedor de dados, basta implementar os quatro métodos de `Source`, respeitando os termos de uso do provedor.
- A silver e a gold são recalculadas por inteiro a cada execução, o que é suficiente para o volume de uma liga.
- Gols contra não são tratados à parte na conferência entre gols dos jogadores e placar.

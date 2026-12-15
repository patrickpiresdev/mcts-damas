# MCTS puro no jogo de damas inglesas contra o Chinook

Código e dados do trabalho de conclusão de curso *MCTS puro no jogo de damas
inglesas: um estudo contra o Chinook* (Ciência da Computação, UERJ, 2026).

O projeto joga partidas automatizadas entre um MCTS puro (seleção por UCT,
simulações aleatórias, sem redes neurais nem heurísticas do jogo) e a versão web
do Chinook (<http://games.cs.ualberta.ca/cgi-bin/chinook.cgi>), registrando o
resultado e as estatísticas de busca de cada lance.

## Requisitos

- Python 3.11 ou superior, com `venv`;
- `gcc` (C11) e `make`. No Debian/Ubuntu:

```bash
sudo apt install build-essential python3 python3-venv
```

Dependências Python:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Banco de finais do Chinook

O banco de finais de 2 a 6 peças **não** está neste repositório. Ele é
distribuído pela equipe do Chinook em
<http://games.cs.ualberta.ca/databases/> (link *2- through 6-piece db (ZIP)*).
Baixe o arquivo e salve-o como:

```
src/games/checkers/endgame/DB6.zip
```

Os arquivos `dbaccess.c` e `dbaccess_lib.c` são versões modificadas do
*Database access code* disponibilizado na mesma página, adaptadas para compilar
em 64 bits; as mudanças estão descritas em
`src/games/checkers/endgame/DBACCESS_64BIT_PORT.md`. O código original é da
equipe do Chinook (University of Alberta).

## Compilação

A partir da raiz do repositório:

```bash
make endgamedbaccess   # descompacta o DB6.zip em build/ e compila o acesso ao banco (usado pelo orquestrador)
make worker            # compila o MCTS em C (build/mcts_worker), que também consulta o banco
make negamax_viz       # opcional: usado só pela página /minimax da ferramenta web
```

Todos os comandos devem ser executados a partir da raiz do repositório, pois os
programas procuram o banco em `build/DB6`.

## Dados do TCC

A pasta `data/` traz os 10 experimentos (310 partidas) analisados no TCC:

```
data/
├── experiments.csv          configuração de cada experimento
├── players.csv              configuração de cada jogador
└── experiment_{id}/
    ├── experiment_time.txt  duração do experimento (s)
    └── game_{n}/
        ├── status.txt              resultado (black won / white won / draw)
        ├── plays.txt               lances da partida
        ├── branches.csv            estatísticas do MCTS para cada lance possível
        ├── ply_times.csv           tempo de cada lance (s)
        ├── chinook_analysis.csv    avaliação textual do Chinook a cada lance
        └── game_time.txt           duração da partida (s)
```

O jogador `p1` joga com as peças pretas e faz o primeiro lance.

Para refazer as análises do TCC:

```bash
python tools/analise_vde.py              # tabelas de vitórias/empates/derrotas e a figura por tempo por lance
python tools/empates_60_lances.py        # separa os empates do banco de finais e da regra dos 60 lances (requer build/DB6)
```

## Rodando novos experimentos

Um experimento é uma linha de `data/experiments.csv` que aponta para dois
jogadores de `data/players.csv`.

`data/players.csv`:

| coluna | significado |
|---|---|
| `id` | identificador do jogador |
| `kind` | `mcts` ou `chinook` |
| `simulation_policy` | política de simulação do MCTS (`random` no TCC) |
| `simulation_depth` | profundidade da política de simulação (não usada com `random`) |
| `backend` | `c` (processo em C) ou `python` |
| `use_adjudicator` | `true` para o MCTS consultar o banco de finais nas simulações |

Nas linhas de `kind = chinook`, as demais colunas ficam vazias.

`data/experiments.csv`:

| coluna | significado |
|---|---|
| `id` | identificador do experimento (use um número novo) |
| `status` | `not_started` para ser executado; o programa muda para `running` e depois `done` ou `failed` |
| `play_choice` | como o MCTS escolhe o lance ao fim da busca (`most_visited` no TCC) |
| `number_of_games` | número de partidas |
| `level` | nível do Chinook: `novice`, `amateur` ou `intermediate` |
| `timeout` | tempo por lance do MCTS, em segundos |
| `p1_id`, `p2_id` | jogadores; `p1` joga com as pretas e começa |
| `description`, `observations` | texto livre |
| `turn`, `max_plays`, `board` | não usadas nos experimentos do TCC (deixe vazias) |

Exemplo, igual ao experimento 10 do TCC (MCTS começa, nível *amateur*, 210 s por lance):

```
11,not_started,most_visited,31,amateur,,,,,,1,3,210
```

### Identificação na página do Chinook

O formulário de início de partida da página do Chinook tem campos de nome e
e-mail, que o agente preenche automaticamente. Antes de rodar um experimento,
troque os valores das constantes no início de `src/agents/chinook_agent.py`
pelos seus:

```python
NAME  = '<nome_aqui>'
EMAIL = '<email_aqui>'
```

Elas são enviadas nos campos `u_name` e `u_email` a cada partida.

### Execução

Para executar todos os experimentos com `status = not_started`:

```bash
python manage.py ee
```

Os resultados saem em `data/experiment_{id}/game_{n}/`. Observações:

- a página do Chinook atende uma partida por vez, e cada partida leva de 30 min
  a várias horas, conforme o tempo por lance;
- o tempo por lance precisa respeitar o limite de resposta do Chinook em cada
  nível (a página permite de 3 a 6 minutos);
- uma partida interrompida por falha é descartada e refeita do início, até 3
  tentativas.

## Ferramenta web de análise

```bash
python manage.py web
```

- <http://127.0.0.1:8000/games>: reproduz uma partida lance a lance, com as
  estatísticas do MCTS para cada lance possível;
- <http://127.0.0.1:8000/minimax>: busca minimax a partir de uma posição
  (requer `make negamax_viz`).

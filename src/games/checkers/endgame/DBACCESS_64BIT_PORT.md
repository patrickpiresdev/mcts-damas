# Código de acesso ao banco de finais do Chinook

Esta pasta usa o banco de finais de 2 a 6 peças do Chinook para decidir o
resultado de posições com poucas peças. O banco e o programa que o lê foram
criados pela equipe do Chinook (University of Alberta) e são distribuídos em
<http://games.cs.ualberta.ca/databases/>:

- **2- through 6-piece db (ZIP)**: o banco, `DB6.zip`, com os arquivos `DB6` e
  `DB6.idx`. Não está no repositório; veja o README da raiz para baixá-lo.
- **Database access code**: o programa em C que consulta o banco. Os arquivos
  `dbaccess.c` e `dbaccess_lib.c` desta pasta são versões modificadas dele.

O algoritmo de consulta e o formato do banco não foram alterados. As mudanças,
descritas abaixo, só adaptam o código para compilar em 64 bits e para ser usado
pelo projeto. No código, cada trecho alterado está comentado, e a linha original
foi mantida em comentário ao lado.

## Os arquivos

| arquivo | o que é | quem usa |
|---|---|---|
| `dbaccess.c` | o programa original, interativo (lê comandos pela entrada padrão), com as correções de 64 bits | `make endgamedbaccess` gera `build/endgamedbaccess`, chamado por `db.py`; é por ele que o orquestrador em Python decide pelo banco o fim da partida principal |
| `dbaccess_lib.c` | uma cópia de `dbaccess.c` transformada em biblioteca: sem `main()` e com uma função de consulta | compilada junto com o MCTS em C (`make worker`), que consulta o banco durante as simulações, e com `make negamax_viz` |
| `dbaccess.h` | o protótipo da função de consulta de `dbaccess_lib.c` | `db.c` |

Os dois programas procuram o banco em `./build/DB6` e `./build/DB6.idx`, por
isso devem ser executados a partir da raiz do repositório.

## Mudanças em relação ao original

### Nos dois arquivos

**1. Caminho do banco.** O original abre `DB6` e `DB6.idx` na pasta atual; aqui,
abre `./build/DB6` e `./build/DB6.idx`, onde o `Makefile` descompacta o banco.

**2. Ponteiros para vetores de inteiros (`DBrevindex` e `DBindex`).** O código
original foi escrito para máquinas de 32 bits, em que `int` e `long` têm o mesmo
tamanho (4 bytes). Essas duas funções recebem vetores de `int` (as casas das
peças), mas declaram o parâmetro como ponteiro para `long`. Em 64 bits, `long`
tem 8 bytes: cada leitura junta duas casas num número só, o índice calculado sai
do vetor e o programa termina com falha de segmentação logo na primeira consulta.
A correção declara o parâmetro como ponteiro para `int`, o tipo real dos vetores,
o que funciona em 32 e em 64 bits.

**3. Marcador dos sub-bancos de valor único (`DBLookup`).** Algumas partes do
banco têm o mesmo resultado para todas as posições (todas vitória, todas derrota
ou todas empate). Para elas, o código não calcula um índice: devolve um número
negativo de 32 bits que indica o resultado. Em 64 bits, esse número é guardado
numa variável de 8 bytes sem sinal e passa a ser lido como um número positivo
enorme. O teste "é negativo?" falha, o programa procura uma posição que não
existe e termina com a mensagem `ERROR: scanned block and did not find`. A
correção compara só os 32 bits de baixo, com sinal, como o código original fazia
em 32 bits.

Com as correções 2 e 3, o código compila e funciona em 64 bits sem a opção
`-m32`. As duas falhas aparecem em sequência: a 3 só é alcançada depois que a 2
está corrigida.

### Só em `dbaccess_lib.c`

**4. Sem `main()`.** A função `main()` interativa foi desativada (`#if 0`),
porque o MCTS em C já tem a sua.

**5. Mensagens de progresso desligadas.** As mensagens que o original imprime ao
carregar o banco ("Wait for database loading..." etc.) foram comentadas, porque
o MCTS em C usa a saída padrão para conversar com o Python. As mensagens de erro
(`ERROR: ...`) foram mantidas.

**6. Função de consulta.** No fim do arquivo, foram acrescentadas:

- `endgame_db_init()`: carrega o banco uma única vez;
- `setup_from_string()`: monta a posição a partir de um texto no mesmo formato
  do comando `s` do programa interativo;
- `endgame_db_query(turn, board)`: a função usada pelo projeto. Recebe o jogador
  da vez (`'B'` para pretas, `'W'` para brancas) e a posição, e devolve o
  resultado do ponto de vista do jogador da vez: 0 = vitória, 1 = derrota,
  2 = empate, 3 = desconhecido.

## Limitação do banco

Segundo a documentação no início do código original, o resultado só é correto
para posições em que o jogador da vez não tem captura disponível e em que o
adversário também não teria captura se a vez passasse para ele. O projeto só
consulta o banco quando há 6 peças ou menos e o jogador da vez não tem captura
pendente (`adjudicate.c` e `adjudicate.py`); a segunda condição, a captura do
adversário, não é verificada.

## Compilação

O código original é C anterior ao padrão ANSI e não compila com as opções do
resto do projeto (`-Wall -Werror`). Por isso, o `Makefile` o compila à parte,
sem avisos (`-w`) e com as definições de tipo que ele espera
(`-D"u_int=unsigned int" -D"u_char=unsigned char"`):

```bash
make endgamedbaccess   # dbaccess.c -> build/endgamedbaccess, e descompacta o banco em build/
make worker            # dbaccess_lib.c -> build/dbaccess_lib.o, ligado ao MCTS em C
```

"""Análise de V/E/D do MCTS contra o Chinook.

Junta o status.txt das partidas numa tabela (uma linha por partida) e imprime,
do ponto de vista do MCTS:
  1. V/E/D por experimento;
  2. V/E/D por nível e tempo por lance;
  3. V/E/D por nível e quem começa (nas damas inglesas, as pretas começam);
  4. comparações entre pares de grupos.
Também salva o gráfico das taxas de vitória, empate e derrota por tempo por
lance, um painel por nível, em figuras/vde_por_tempo.pdf.

Leitura sem fórmula (usada no TCC): as repetições (exp 2 × 5, 4 × 6)
mostram quanto o resultado varia só por acaso, em configurações idênticas.
Diferenças entre grupos desse tamanho ou menores não são atribuídas ao fator.

Faixas (desativadas por padrão; ligar com --faixas): taxa ± 2 * sqrt(p * (1 - p) / n),
intervalo de confiança de 95% para uma proporção.

Uso (a partir da raiz do projeto):
    python tools/analise_vde.py              tabelas no terminal + gráfico
    python tools/analise_vde.py --latex      também a tabela por experimento em LaTeX
    python tools/analise_vde.py --faixas     inclui as faixas nas tabelas e no gráfico
"""
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')  # só salva o arquivo, não abre janela
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
FIGURE = ROOT / 'figuras' / 'vde_por_tempo.pdf'
STARTER = {'black': 'MCTS', 'white': 'Chinook'}  # as pretas fazem o 1º lance
FAIXAS = '--faixas' in sys.argv  # faixas desligadas por padrão


# ---------- dados ----------

def load_games():
    """Uma linha por partida: exp, nivel, comeca (MCTS ou Chinook), tempo, resultado (V/E/D)."""
    players = pd.read_csv(DATA / 'players.csv', dtype=str).set_index('id')
    experiments = pd.read_csv(DATA / 'experiments.csv', dtype={'p1_id': str})
    rows = []
    for exp in experiments.itertuples():
        # p1 joga de pretas; o MCTS é o jogador cujo kind é 'mcts'
        color = 'black' if players.loc[exp.p1_id, 'kind'] == 'mcts' else 'white'
        for status_file in (DATA / f'experiment_{exp.id}').glob('game_*/status.txt'):
            status = status_file.read_text().strip()
            if status == 'draw':
                result = 'E'
            elif status == f'{color} won':
                result = 'V'
            elif status.endswith(' won'):
                result = 'D'
            else:
                raise ValueError(f'status desconhecido em {status_file}: {status!r}')
            rows.append({'exp': exp.id, 'nivel': exp.level, 'comeca': STARTER[color],
                         'tempo': exp.timeout, 'resultado': result})
    return pd.DataFrame(rows)


# ---------- estatística ----------

def faixa(k, n):
    """Faixa da taxa k/n: taxa ± 2 * sqrt(p * (1 - p) / n), limitada a [0, 1]."""
    p = k / n
    margem = 2 * math.sqrt(p * (1 - p) / n)
    return max(0.0, p - margem), min(1.0, p + margem)


# ---------- tabelas ----------

def count_vde(games, by):
    """Contagem de V, E, D e total n para cada grupo de `by`."""
    counts = games.groupby(by)['resultado'].value_counts().unstack(fill_value=0)
    counts = counts.reindex(columns=['V', 'E', 'D'], fill_value=0)
    counts['n'] = counts.sum(axis=1)
    return counts


def total_vde(games):
    """Contagem de V, E, D e total n de um grupo inteiro de partidas (sem agrupar)."""
    counts = games['resultado'].value_counts().reindex(['V', 'E', 'D'], fill_value=0)
    counts['n'] = counts.sum()
    return counts


def rate_text(k, n):
    """'taxa%', ou 'taxa% [faixa]' com --faixas."""
    if not FAIXAS:
        return f'{k / n:.0%}'
    lo, hi = faixa(k, n)
    return f'{k / n:.0%} [{lo:.0%}–{hi:.0%}]'


def with_rates(counts):
    """Troca cada contagem por 'k (taxa%)'."""
    def cell(k, n):
        return f'{k} ({rate_text(k, n)})'
    table = counts[['n']].copy()
    for col in ['V', 'E', 'D']:
        table[col] = [cell(k, n) for k, n in zip(counts[col], counts['n'])]
    return table


def print_table(title, games, by):
    print(f'\n## {title}   (contagem (taxa))\n')
    print(with_rates(count_vde(games, by)).to_string())


def compare(title, a, b):
    """Compara V, E e D de dois grupos: taxas e diferença em pontos percentuais."""
    print(f'\n{title}')
    ca, cb = total_vde(a), total_vde(b)
    for col in ['V', 'E', 'D']:
        diff = (cb[col] / cb['n'] - ca[col] / ca['n']) * 100
        line = (f"  {col}: {rate_text(ca[col], ca['n'])} × {rate_text(cb[col], cb['n'])}"
                f'   diferença {diff:+.0f} p.p.')
        if FAIXAS:
            (lo_a, hi_a), (lo_b, hi_b) = faixa(ca[col], ca['n']), faixa(cb[col], cb['n'])
            overlap = lo_a <= hi_b and lo_b <= hi_a
            line += '   faixas ' + ('sobrepõem' if overlap else 'NÃO sobrepõem')
        print(line)


# ---------- gráfico ----------

def plot_vde_by_time(games):
    """Taxas de V, E e D por tempo por lance: um painel por nível (faixas com --faixas)."""
    counts = count_vde(games, ['nivel', 'tempo'])
    # cor + marcador + traço: a identidade da curva não depende só da cor (impressão P&B)
    style = {'V': ('Vitória', '#257de0', 'o', '-'),
             'E': ('Empate', '#00b894', 's', '--'),
             'D': ('Derrota', '#f47230', '^', ':')}
    levels = ['novice', 'amateur']

    fig, axes = plt.subplots(1, 2, figsize=(8, 3.8), sharey=True,
                             gridspec_kw={'width_ratios': [3, 2]})
    for ax, level in zip(axes, levels):
        rows = counts.loc[level]
        times = list(rows.index)
        x = list(range(len(times)))  # tempos igualmente espaçados no eixo
        for key, (label, color, marker, dash) in style.items():
            rate = rows[key] / rows['n'] * 100
            err = None
            if FAIXAS:
                ranges = [faixa(k, n) for k, n in zip(rows[key], rows['n'])]
                err = [[r - lo * 100 for r, (lo, _) in zip(rate, ranges)],
                       [hi * 100 - r for r, (_, hi) in zip(rate, ranges)]]
            ax.errorbar(x, rate, yerr=err, color=color, marker=marker, markersize=7,
                        linestyle=dash, linewidth=2, capsize=4, label=label)
            ax.annotate(label, (x[-1], rate.iloc[-1]), xytext=(8, 0),
                        textcoords='offset points', va='center', fontsize=9, color='#333333')
        ax.set_xticks(x, [f'{t} s' for t in times])
        ax.set_xlim(-0.3, len(times) - 0.4)
        ax.set_title(level, fontstyle='italic')
        ax.set_xlabel('Tempo por lance do MCTS')
        ax.grid(axis='y', color='#e5e5e5')
        ax.spines[['top', 'right']].set_visible(False)

    # no amateur, quem começa muda junto com o tempo: deixar isso visível no eixo,
    # embaixo do tempo (dentro do gráfico, colidia com o ponto da vitória perto de 0%)
    starter = games[games['nivel'] == 'amateur'].groupby('tempo')['comeca'].first()
    axes[1].set_xticks(range(len(starter)),
                       [f'{t} s\n({who} começa)' for t, who in starter.items()])

    axes[0].set_ylim(0, 100)
    axes[0].set_ylabel('Partidas do MCTS (%)')
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', ncol=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE)
    print(f'\nGráfico salvo em {FIGURE.relative_to(ROOT)}')


# ---------- principal ----------

def main():
    games = load_games()
    novice = games[games['nivel'] == 'novice']

    print_table('Por experimento', games, ['exp', 'nivel', 'comeca', 'tempo'])
    print_table('Por nível e tempo por lance', games, ['nivel', 'tempo'])
    print_table('Por nível e quem começa', games, ['nivel', 'comeca'])

    print('\n## Comparações   (as repetições mostram a variação só por acaso)')
    exp = lambda i: games[games['exp'] == i]
    compare('Repetição, mesma configuração: exp 2 × exp 5', exp(2), exp(5))
    compare('Repetição, mesma configuração: exp 4 × exp 6', exp(4), exp(6))
    compare('Novice, tempo: 30 s × 120 s', novice[novice['tempo'] == 30],
            novice[novice['tempo'] == 120])
    compare('Novice, quem começa: MCTS × Chinook', novice[novice['comeca'] == 'MCTS'],
            novice[novice['comeca'] == 'Chinook'])
    compare('Nível, mesmo quem começa e tempo: exp 7 (novice) × exp 9 (amateur)', exp(7), exp(9))
    compare('Amateur: exp 9 × exp 10 (ATENÇÃO: muda quem começa E tempo)', exp(9), exp(10))

    plot_vde_by_time(games)

    if '--latex' in sys.argv:
        print('\n## Tabela LaTeX (por experimento)\n')
        print(count_vde(games, ['exp', 'nivel', 'comeca', 'tempo']).to_latex())


if __name__ == '__main__':
    main()

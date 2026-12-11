"""Render slide figures from the frozen reports with no pipeline execution."""
import csv
import json
import re
import subprocess
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter, MaxNLocator, PercentFormatter

OUT = Path(__file__).resolve().parents[1]
REPORTS = OUT.parent / 'reports'
ANALYSIS = REPORTS / 'final-exam/analysis-v3'
NAVY, TEAL, GRAY, RED = '#14284B', '#0F766E', '#94A3B8', '#B4413C'
FONT = next(name for name in ('Be Vietnam Pro', 'Inter', 'DejaVu Sans')
            if any(font.name == name for font in font_manager.fontManager.ttflist))
mpl.rcParams.update({
    'font.family': FONT, 'font.size': 18, 'axes.labelsize': 19,
    'axes.titlesize': 21, 'xtick.labelsize': 16, 'ytick.labelsize': 16,
    'axes.spines.top': False, 'axes.spines.right': False, 'axes.axisbelow': True,
    'axes.labelcolor': NAVY, 'text.color': NAVY, 'xtick.color': NAVY,
    'ytick.color': NAVY, 'axes.edgecolor': GRAY, 'grid.color': '#E2E8F0',
    'svg.fonttype': 'path', 'figure.facecolor': 'white', 'savefig.facecolor': 'white',
})

def read(path, root=ANALYSIS):
    return json.loads((root / path).read_text())

def rows(path):
    with (ANALYSIS / path).open(newline='') as file:
        return list(csv.DictReader(file))

def integer(value):
    return f'{value:,.0f}'.replace(',', ' ')

def figure(count=1, height=6, width=16, sharey=False):
    fig, axs = plt.subplots(1, count, figsize=(width, height), sharey=sharey,
                            layout='constrained', squeeze=False)
    for ax in axs[0]:
        ax.grid(axis='y')
    return fig, axs[0]

def save(fig, name):
    for extension in ('png', 'svg'):
        (OUT / extension).mkdir(exist_ok=True)
        fig.savefig(OUT / extension / f'{name}.{extension}', dpi=2400 / fig.get_figwidth())
    plt.close(fig)

def path_length():
    networks = read('smallworld/smallworld.json')['networks']
    fig, axs = figure(3, sharey=True)
    actual = []
    for ax, net, color in zip(axs, ('N1', 'N2', 'N4'), (TEAL, NAVY, NAVY)):
        real = networks[net]['real']
        hist = {int(k): v for k, v in real['histogram'].items()}
        assert sum(hist.values()) == real['pairs']
        ax.bar(hist.keys(), np.array(list(hist.values())) / real['pairs'], color=color)
        ax.axvline(real['L'], color=NAVY, ls='--', lw=2)
        ax.text(.97, .97, f"L = {real['L']:.2f}\nĐường kính = {real['diameter']}",
                transform=ax.transAxes, ha='right', va='top', fontsize=16,
                bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .92, 'pad': 3})
        ax.set(title=net, ylim=(0, .68))
        ax.xaxis.set_major_locator(MaxNLocator(nbins=8, integer=True))
        actual.append(f"{real['L']:.2f}")
    assert actual == ['8.81', '3.25', '3.36']
    axs[0].set_ylabel('Tỉ lệ cặp nút trong LCC')
    axs[0].yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    fig.supxlabel('Độ dài đường đi ngắn nhất', fontsize=19)
    save(fig, 'slide09-path-length')

def evolution():
    data = {k: [row for row in v if 'year' in row] for k, v in read('smallworld/evolution.json').items()}
    fig, axs = figure(2)
    for ax, metric, title in zip(axs, ('L', 'C'), ('Độ dài đường đi trung bình (L)', 'Hệ số phân cụm (C)')):
        for net, color in [('N1', TEAL), ('N2', NAVY)]:
            years = [r['year'] for r in data[net]]
            values = [r[metric] for r in data[net]]
            ax.plot(years, values, '-o', color=color, lw=3)
            ax.annotate(net, (years[-1], values[-1]), xytext=(8, 0), textcoords='offset points',
                        va='center', color=color, fontweight='bold')
        ax.set(title=title, xlabel='Năm tích lũy', xticks=years, xlim=(years[0]-.20, years[-1]+.55))
        ax.margins(y=.25)
    peak = max(data['N1'], key=lambda r: r['L'])
    assert peak['year'] == 2023
    axs[0].scatter(peak['year'], peak['L'], s=120, facecolors='white', edgecolors=TEAL, lw=2, zorder=4)
    axs[0].annotate(f"Đỉnh {peak['year']}  ·  {peak['L']:.2f}", (peak['year'], peak['L']),
                    xytext=(0, 13), textcoords='offset points', ha='center', color=TEAL, fontsize=16)
    save(fig, 'slide10-evolution')

def ccdf():
    fig, axs = figure(3, sharey=True)
    for ax, (net, data), color in zip(axs, read('smallworld/degree-tail.json').items(), (TEAL, NAVY, GRAY)):
        pairs = sorted((int(key), count) for key, count in data['degree_counts'].items())
        x, count = np.array(pairs).T
        assert count.sum() == data['n']
        y = count[::-1].cumsum()[::-1] / count.sum()
        ax.step(x, y, where='pre', color=color, lw=2.6)
        ax.axvline(data['xmin'], color=color, ls='--', alpha=.8)
        ax.annotate(f"xₘᵢₙ = {data['xmin']:.0f}", (data['xmin'], .035), xytext=(5, 0),
                    textcoords='offset points', fontsize=16, color=NAVY)
        ax.set(xscale='log', yscale='log', title=net, xlabel='Bậc nút k')
        if not data['power_law_claim_allowed']:
            ax.text(.04, .04, 'Đuôi nặng, không phải\nluật lũy thừa thuần túy',
                    transform=ax.transAxes, color=RED, fontsize=15)
    axs[0].set_ylabel('Tỉ lệ nút có bậc ≥ k')
    save(fig, 'slide10-degree-ccdf')

def cores():
    fig, axs = figure(2, sharey=True)
    for ax, net in zip(axs, ('N1', 'N2')):
        data = read(f'cores/cores-{net}.json')
        assert data['k_max'] == {'N1': 16, 'N2': 31}[net]
        if net == 'N2':
            assert data['innermost_core']['nodes'] == 72
        strict = data['strict_variant']
        for variant, color, style, label, offset in [
            (data, TEAL, '-', 'Mọi cạnh', (8, 0)),
            (strict, NAVY, '--', f"Strict (≥ {strict['min_support']} bài)", (8, -14)),
        ]:
            profile = variant['profile']
            k = variant['k_max']
            n = profile[-1]['nodes']
            assert profile[-1]['k'] == k == variant['innermost_core']['k_max']
            ax.step([r['k'] for r in profile], [r['nodes'] for r in profile], where='post',
                    color=color, lw=2.8, ls=style, label=label)
            ax.scatter(k, n, color=color, s=45, zorder=3)
            ax.annotate(f'kₘₐₓ = {k}\n{integer(n)} nút', (k, n), xytext=offset,
                        textcoords='offset points', va='center', color=color, fontsize=16)
        ax.set(title=net, xlabel='Ngưỡng k', yscale='log', ylim=(7, 65000),
               xlim=(0, data['k_max'] * 1.35 + 1))
        ax.legend(loc='upper right', frameon=False, fontsize=16)
    axs[0].set_ylabel('Số nút còn lại (thang log)')
    save(fig, 'slide13-core-profile')

def rich_club():
    fig, axs = figure(2, sharey=True)
    for ax, net in zip(axs, ('N1', 'N2')):
        meta = read(f'cores/cores-{net}.json')['rich_club']
        data = [row for row in rows(f'cores/rich-club-{net}.csv') if row['rho']]
        k, mean, sd, top, observed = np.array([[float(row[c]) for row in data]
            for c in ('k', 'phi_rand_mean', 'phi_rand_sd', 'phi_rand_max', 'rho')])
        spread = 2 * sd / mean
        ax.fill_between(k, np.maximum(0, 1-spread), 1+spread, color=GRAY, alpha=.36,
                        label='Trung bình rewiring ± 2 SD')
        ax.plot(k, top / mean, color=GRAY, ls='--', lw=2,
                label=f"Cực đại của {meta['replicates']} lần rewiring")
        ax.plot(k, observed, color=TEAL, lw=3, label='ρ quan sát')
        ax.set(title=net, xlabel='Ngưỡng bậc k', ylim=(0, None))
    axs[0].set_ylabel('ρ(k) = φ quan sát / φ rewiring TB')
    axs[1].legend(frameon=False, loc='upper left', fontsize=15)
    save(fig, 'slide13-rich-club')

def end_labels(ax, series, min_gap):
    previous = -np.inf
    for name, x, y, color in sorted(series, key=lambda item: item[2]):
        label_y = max(y, previous + min_gap)
        previous = label_y
        ax.plot([x, x+.12], [y, label_y], color=color, lw=1, clip_on=False)
        ax.text(x+.16, label_y, name, va='center', color=color, fontsize=15, clip_on=False)

def trends():
    fig, axs = plt.subplots(1, 2, figsize=(16, 6))
    fig.subplots_adjust(left=.075, right=.84, bottom=.14, top=.91, wspace=.85)
    groups = [
        ('topic', 'Chủ đề', {'Multimodal learning': TEAL}),
        ('method', 'Phương pháp', {'Large Language Models (LLMs)': TEAL, 'diffusion models': NAVY,
            'CLIP': TEAL, 'generative adversarial networks': GRAY, 'convolutional neural networks': GRAY}),
    ]
    aliases = {'Large Language Models (LLMs)': 'LLMs', 'generative adversarial networks': 'GAN',
               'convolutional neural networks': 'CNN', 'diffusion models': 'Diffusion models'}
    for ax, (kind, title, palette) in zip(axs, groups):
        data = rows(f'trends/trends-{kind}.csv')
        years = sorted(int(k.removeprefix('share_')) for k in data[0] if k.startswith('share_'))
        labels = []
        for row in sorted(data, key=lambda r: palette.get(r['name'], GRAY) != GRAY):
            name = row['name']
            if kind == 'method' and name not in palette:
                continue
            color = palette.get(name, GRAY)
            y = [float(row[f'share_{year}']) for year in years]
            strong = color != GRAY
            ax.plot(years, y, color=color, alpha=1 if strong else .55,
                    lw=3 if strong else 1.2, marker='o' if strong else None,
                    ls='--' if name == 'CLIP' else '-')
            if name in palette:
                display = aliases.get(name, name)
                if kind == 'topic':
                    assert [f'{v:.1%}' for v in (y[0], y[-1])] == ['8.0%', '16.1%']
                    ax.annotate(f'{y[0]:.1%}', (years[0], y[0]), xytext=(9, 6),
                                textcoords='offset points', color=TEAL, fontsize=16)
                    display = f'Multimodal learning\n{y[-1]:.1%}'
                labels.append((display, years[-1], y[-1], color if strong else '#52657C'))
        end_labels(ax, labels, .0028)
        ax.set(title=title, xlabel='Năm', ylabel='Tỉ trọng bài báo', xticks=years, ylim=(0, None),
               xlim=(years[0]-.17, years[-1]+.18))
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=int(kind == 'method')))
        ax.grid(axis='y')
    save(fig, 'slide14-trends')

def ablation():
    data = read('enrichment-v1/quality.json', REPORTS)['entity_precision_by_variant']
    fig, (ax,) = figure(height=7.5, width=10)
    variants = ['encoder_only', 'slm_only', 'default']
    data = [data[k]['all_types'] for k in variants]
    y = np.array([r['estimate'] for r in data])
    assert [f'{v:.3f}' for v in y] == ['0.610', '0.720', '0.927']
    low, high = np.array([[r[key] for r in data] for key in ('low', 'high')])
    ax.bar(variants, y, width=.6, yerr=[y-low, high-y], capsize=6, color=[GRAY, NAVY, TEAL])
    for i, value in enumerate(y):
        ax.text(i, high[i]+.025, f'{value:.3f}', ha='center', fontweight='bold')
    ax.set(ylim=(0, 1.04), ylabel='Precision thực thể')
    confidence = re.search(r'Wilson (\d+%)', (REPORTS / 'enrichment-v1/quality.md').read_text())[1]
    fig.supxlabel(f'AI đánh giá · KTC Wilson {confidence}', fontsize=16)
    save(fig, 'slide07-ablation')

def relations():
    data = read('enrichment-v3/graph-summary.json', REPORTS)['counts']['enrichment_layer']['edges_by_relation']
    fig, (ax,) = figure(height=7.5, width=10)
    labels, vals = zip(*sorted(data.items(), key=lambda item: item[1]))
    bars = ax.barh(labels, vals, height=.64, color=TEAL)
    ax.bar_label(bars, [integer(v) for v in vals], padding=6, fontsize=17)
    ax.set(xlabel='Số cạnh làm giàu', xlim=(0, max(vals)*1.19))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, pos: integer(v)))
    ax.grid(False)
    save(fig, 'slide06-relations')

def pagerank():
    fig, axs = figure(2, height=7, width=16)
    for ax, net in zip(axs, ('N1', 'N2')):
        data = read(f'ranking/ranking-{net}.json')['top'][:10]
        names = [r['name'].replace('University of Chinese Academy of Sciences', 'University of Chinese\nAcademy of Sciences')
                 .replace('University of Science and Technology of China', 'University of Science\nand Technology of China')
                 .replace('Centre National de la Recherche Scientifique', 'Centre National de la\nRecherche Scientifique') for r in data]
        score = [r['pagerank'] for r in data]
        bars = ax.barh(names, score, height=.64, color=[TEAL] + [NAVY]*9)
        ax.bar_label(bars, [f"bậc {integer(r['degree'])}" for r in data], padding=4, fontsize=14)
        ax.invert_yaxis()
        ax.tick_params(axis='y', labelsize=14)
        ax.set(title=net, xlabel='PageRank có trọng số', xlim=(0, max(score)*1.44))
        ax.xaxis.set_major_locator(MaxNLocator(4))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, pos: f'{v:.4f}'))
        ax.grid(False)
    save(fig, 'slide11-pagerank')

def k1():
    extraction = read('enrichment-v1/k1-model-selection.json', REPORTS)
    answers = read('final-exam/k1-answer/results.json', REPORTS)['decision']['answer_accuracy']
    keys = [('qwen4b', 'qwen3.5-4b'), ('gemma', 'gemma-4-e4b'), ('qwen9b', 'qwen3.5-9b')]
    fig, axs = figure(2, height=6.5, sharey=True)
    models = [extraction['models'][key] for key, _ in keys]
    spec = (OUT.parent / 'docs/final-exam/specification.md').read_text()
    ceiling = re.search(r'is ≤(\d+\.\d+B)', spec)[1]
    y = np.arange(len(models))
    for ax, vals, title in [
        (axs[0], [next(r['entity_f1'] for r in extraction['rows'] if r['model'] == m['model']
                     and r['variant'].startswith('GLiNER-Relex')) for m in models], 'F1 trích xuất thực thể'),
        (axs[1], [answers[key] for _, key in keys], 'Điểm trả lời câu hỏi thực chứng'),
    ]:
        bars = ax.barh(y, vals, color=[TEAL, NAVY, GRAY], height=.53)
        ax.bar_label(bars, [f'{v:.3f}' for v in vals], padding=6, fontsize=17)
        ax.set(title=title, xlim=(0, .85))
        ax.grid(False)
    axs[0].set_yticks(y, [f"{m['hf'].split('/')[-1]} · {m['total_parameters_b']:g}B"
                          + ('' if m['eligible'] else f'\nvượt {ceiling}, chỉ tham chiếu') for m in models])
    axs[0].invert_yaxis()
    fig.supxlabel('Tập phát triển · Trích xuất dùng nhãn tham chiếu do AI đánh giá', fontsize=16)
    save(fig, 'slide15-k1')

def qa_by_hop():
    data = read('final-exam/qa-eval-v1/results.json', REPORTS)['factual']
    fig, (ax,) = figure()
    hops = [key for key, row in data['S4_multihop']['by_hop'].items() if key.isdigit()]
    x = np.arange(len(hops))
    ci_key = next(key for key in data['S4_multihop']['by_hop'][hops[0]]
                  if re.fullmatch(r'bootstrap_\d+_ci', key))
    for i, ((key, result), label, color) in enumerate(zip(data.items(),
        ('S1 chỉ SLM', 'S2 Vector RAG', 'S3 GraphRAG', 'S4 Multi-hop'),
        (GRAY, '#CBD5E1', NAVY, TEAL))):
        by_hop = [result['by_hop'][hop] for hop in hops]
        y = np.array([row['mean_score'] for row in by_hop])
        lo, hi = np.array([row[ci_key] for row in by_hop]).T
        pos = x + (i-1.5)*.19
        ax.bar(pos, y, .175, label=label, color=color, yerr=[y-lo, hi-y], capsize=5)
        if key == 'S4_multihop':
            assert [f'{v:.3f}' for v in y] == ['0.419', '0.253', '0.647']
            for px, score, limit in zip(pos, y, hi):
                ax.text(px, limit+.025, f'{score:.3f}', ha='center', color=TEAL, fontweight='bold')
    ax.set(ylim=(0, 1), ylabel='Điểm khớp với đồ thị',
           xticks=x, xticklabels=[f"{hop} bước (n = {data['S4_multihop']['by_hop'][hop]['count']})" for hop in hops])
    ax.legend(loc='upper left', ncols=4, frameon=False, fontsize=15)
    fig.supxlabel(f'Thanh sai số là KTC bootstrap {ci_key.split("_")[1]}%', fontsize=16)
    save(fig, 'slide19-qa-by-hop')

def schema():
    import io

    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
    from matplotlib.path import Path as PlotPath
    from PIL import Image

    counts = read('enrichment-v3/graph-summary.json', REPORTS)['counts']
    base = counts['v4_layer']['nodes_by_label']
    added = counts['enrichment_layer']['nodes_by_label']
    nodes = {
        'Researcher': (390, 385), 'Organization': (780, 385),
        'Venue': (110, 247), 'Paper': (510, 247), 'Topic': (900, 247),
        'Method': (155, 102), 'Task': (510, 102), 'Dataset': (865, 102),
    }
    # Cubic splines in point coordinates, including three self-loop lanes.
    edges = [
        ('Researcher', 'Organization', 'AFFILIATED_WITH', (585, 402), [(470,385),(545,385),(635,385),(700,385)]),
        ('Researcher', 'Paper', 'AUTHORED', (384, 307), [(403,354),(423,331),(456,306),(481,278)]),
        ('Paper', 'Venue', 'PUBLISHED_IN', (310, 265), [(430,247),(340,247),(260,247),(190,247)]),
        ('Paper', 'Paper', 'CITES', (533, 331), [(502,278),(492,331),(568,330),(552,278)]),
        ('Paper', 'Topic', 'HAS_TOPIC', (706, 265), [(590,247),(665,247),(748,247),(820,247)]),
        ('Topic', 'Topic', 'SUBTOPIC_OF', (1001, 331), [(932,278),(944,326),(1025,320),(971,272)]),
        ('Organization', 'Organization', 'PART_OF', (942, 402), [(860,398),(926,428),(926,342),(860,373)]),
        ('Paper', 'Method', 'USES_METHOD', (278, 183), [(458,216),(389,174),(275,138),(235,123)]),
        ('Paper', 'Task', 'ADDRESSES_TASK', (580, 167), [(510,216),(510,201),(510,154),(510,133)]),
        ('Paper', 'Dataset', 'USES_DATASET', (740, 182), [(562,216),(631,174),(738,137),(785,123)]),
        ('Method', 'Task', 'APPLIED_TO', (332, 120), [(235,102),(285,102),(382,102),(430,102)]),
        ('Task', 'Dataset', 'EVALUATED_ON', (687, 120), [(590,102),(641,102),(730,102),(785,102)]),
        ('Method', 'Dataset', 'EVALUATED_ON', (510, 39), [(155,71),(155,39),(243,19),(510,19),
            (777,19),(865,39),(865,71)]),
    ]
    enrichment = {'USES_METHOD', 'ADDRESSES_TASK', 'USES_DATASET', 'APPLIED_TO',
                  'EVALUATED_ON', 'PART_OF'}
    graph = f'''digraph {{
      graph [bgcolor="white", pad=.24, outputorder=edgesfirst];
      node [shape=box, style="rounded,filled", width=2.22, height=.86, fixedsize=true,
            fontname="{FONT} Bold", fontsize=20, fontcolor=white, penwidth=0];
      edge [fontname="{FONT}", fontsize=15, arrowsize=.78, penwidth=1.6];
    '''
    node_styles = {}
    for node, (x, y) in nodes.items():
        label = integer(base[node] if node in base else added[node])
        if node == 'Organization':
            label += f" + {integer(added[node])}"
        color = NAVY if node in base else TEAL
        node_styles[node] = label, color
        graph += f'{node} [pos="{x},{y}!", label="{node}\\n{label}", fillcolor="{color}"];\n'
    for start, finish, relation, (lx, ly), points in edges:
        color = TEAL if relation in enrichment else NAVY
        (px, py), (ex, ey) = points[-2:]
        dx, dy = px-ex, py-ey
        gap = 8 / np.hypot(dx, dy)
        body = ' '.join(f'{x:g},{y:g}' for x, y in [*points[:-1], (ex+dx*gap, ey+dy*gap)])
        graph += (f'{start} -> {finish} [pos="e,{ex},{ey} {body}", lp="{lx},{ly}", '
                  f'label="{relation}", color="{color}", fontcolor="{color}"];\n')
    graph += '}'
    try:
        svg = subprocess.run(['neato', '-n2', '-Tsvg:cairo'], input=graph, text=True,
                             check=True, capture_output=True).stdout
        logical_width = float(re.search(r'<svg\b[^>]*\bwidth="([\d.]+)', svg)[1])
        rendered = subprocess.run(['neato', '-n2', '-Tpng', f'-Gdpi={2400*72/logical_width}'],
                                  input=graph.encode(), check=True, capture_output=True).stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        # ponytail: use the same fixed geometry when the neato layout plugin is unavailable.
        fig, ax = plt.subplots(figsize=(16, 6.5))
        fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
        ax.set(xlim=(10, 1080), ylim=(-7, 430), aspect='equal')
        ax.axis('off')
        for _, _, relation, (lx, ly), points in edges:
            color = TEAL if relation in enrichment else NAVY
            curve = PlotPath(points, [PlotPath.MOVETO] + [PlotPath.CURVE4] * (len(points)-1))
            ax.add_patch(FancyArrowPatch(path=curve, arrowstyle='-|>', color=color, lw=1.6,
                                         mutation_scale=14))
            ax.text(lx, ly, relation, ha='center', va='center', color=color, fontsize=16)
        for node, (x, y) in nodes.items():
            label, color = node_styles[node]
            ax.add_patch(FancyBboxPatch((x-80, y-31), 160, 62, boxstyle='round,pad=0,rounding_size=9',
                                        facecolor=color, edgecolor='none', zorder=2))
            ax.text(x, y, f'{node}\n{label}', ha='center', va='center',
                    color='white', fontsize=21, fontweight='bold', zorder=3)
        save(fig, 'slide08-kg-schema')
        return
    (OUT / 'svg/slide08-kg-schema.svg').write_text(svg)
    img = Image.open(io.BytesIO(rendered)).convert('RGB')
    img.resize((2400, round(img.height*2400/img.width)), Image.Resampling.LANCZOS).save(OUT / 'png/slide08-kg-schema.png')

if __name__ == '__main__':
    for draw in (path_length, evolution, ccdf, cores, rich_club, trends, ablation, relations,
                 pagerank, k1, qa_by_hop, schema):
        try:
            draw()
        except FileNotFoundError as error:
            print(f'SKIP {draw.__name__}: {error}')
    print(f'Font: {FONT}')

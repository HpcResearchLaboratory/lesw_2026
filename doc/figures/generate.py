#!/usr/bin/env python3
"""Paper figures (PDF) and tables (LaTeX) from results/. Run: uv run generate.py"""

import csv
import math
import re
from functools import cache
from pathlib import Path
from statistics import mean, stdev

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent.parent / 'results'

QUANTS = ['q3_k_l', 'q4_k_m', 'q6_k', 'q8_0']
PAIR = ['q4_k_m', 'q8_0']
FREQS = [1500, 1800, 2100, 2400]
IDLE_MHZ = 1500  # clock pinned by bench/validate.sh for the idle measurements
THREADS = [1, 2, 4]
SHORT, LONG = 16, 80
LINE_BYTES = 64
DECODE_WIDTH = 4
PEAK_BANDWIDTH = 4267e6 * 4
BITS = {'Q3_K': 3, 'Q4_K': 4, 'Q5_K': 5, 'Q6_K': 6, 'Q8_0': 8}

INK, MUTED, GRID, AXIS = '#191919', '#666666', '#e7e7e7', '#c2c2c2'
COLOR = {'q4_k_m': '#257de0', 'q8_0': '#ec4647', 'q3_k_l': '#00b894', 'q6_k': '#f2a600'}
STALLED, UNSTALLED = '#5c5c5c', '#d4d4d4'
RAMP = {3: '#84b9f3', 4: '#519ced', 5: '#257de0', 6: '#1b64be', 8: '#0f4a96'}
# Bytes per 256 weights; scales combine the FP16 super-block scale(s) and the sub-block scales.
LAYOUT = {
    'Q3_K': {'codes': 64, 'plane': 32, 'scales': 14},
    'Q4_K': {'codes': 128, 'scales': 16},
    'Q5_K': {'codes': 128, 'plane': 32, 'scales': 16},
    'Q6_K': {'codes': 128, 'plane': 64, 'scales': 18},
    'Q8_0': {'codes': 256, 'scales': 16},
}
PARTS = {'codes': ('#257de0', 'codes'), 'plane': ('#84b9f3', 'high-bit plane'), 'scales': ('#c2c2c2', 'scales')}
COLUMN = 252 / 72.27  # IEEEtran \columnwidth; figures are included at 1:1 scale
TEXT = 516 / 72.27  # IEEEtran \textwidth
SMALL = 7.5  # in-plot annotations
CORE, DRAM, OTHER = '#1b64be', '#84b9f3', '#c2c2c2'

plt.rcParams.update({
    'font.family': 'STIXGeneral',
    'mathtext.fontset': 'stix',
    'font.size': 8.5,
    'axes.titlesize': 8.5,
    'axes.labelsize': 8.5,
    'xtick.labelsize': 8,
    'ytick.labelsize': 8,
    'legend.fontsize': 8,
    'legend.frameon': False,
    'text.color': INK,
    'axes.labelcolor': INK,
    'axes.edgecolor': AXIS,
    'axes.linewidth': 0.6,
    'axes.spines.top': False,
    'axes.spines.right': False,
    'axes.grid': True,
    'axes.axisbelow': True,
    'grid.color': GRID,
    'grid.linewidth': 0.5,
    'xtick.color': MUTED,
    'ytick.color': MUTED,
    'xtick.major.width': 0.6,
    'ytick.major.width': 0.6,
    'lines.linewidth': 1.4,
    'lines.markersize': 4.5,
    'hatch.linewidth': 0.6,
    # Fixed figure size (no tight crop) so every PDF is exactly COLUMN wide.
    'figure.constrained_layout.use': True,
    'figure.constrained_layout.h_pad': 0.02,
    'figure.constrained_layout.w_pad': 0.02,
})


def label(q):
    return q.upper()


def tex(q):
    return label(q).replace('_', r'\_')


def sem(values):
    return stdev(values) / len(values) ** 0.5 if len(values) > 1 else 0.0


@cache
def run(quant, threads, mhz, tokens, index):
    stem = RESULTS / 'runs' / f'{quant}_t{threads}_{mhz}_n{tokens}_r{index}'
    d = {}
    for line in stem.with_suffix('.perf').read_text().splitlines():
        fields = line.split(',')
        if not line.startswith('#') and len(fields) > 2 and fields[0] and fields[2]:
            d[fields[2]] = float(fields[0])
    with stem.with_suffix('.energy').open() as f:
        energy = list(csv.DictReader(f))[-1]
    d['seconds'] = (int(energy['end_ns']) - int(energy['start_ns'])) / 1e9
    d['joules'] = float(energy['VDD_CORE_J'])
    d['volts'] = float(energy['VDD_CORE_V'])
    d['dram_joules'] = float(energy['DDR_VDD2_J']) + float(energy['DDR_VDDQ_J'])
    d['total_joules'] = sum(float(v) for k, v in energy.items() if k.endswith('_J'))
    d['other_joules'] = d['total_joules'] - d['joules'] - d['dram_joules']
    d.update({f'rail:{k[:-2]}': float(v) for k, v in energy.items() if k.endswith('_J')})
    d['samples'] = int(energy['samples'])
    return d


@cache
def runs(quant, threads, mhz, tokens):
    out, index = [], 1
    while (RESULTS / 'runs' / f'{quant}_t{threads}_{mhz}_n{tokens}_r{index}.energy').exists():
        out.append(run(quant, threads, mhz, tokens, index))
        index += 1
    return out


@cache
def decode(quant, threads=1, mhz=2400):
    short, long = runs(quant, threads, mhz, SHORT), runs(quant, threads, mhz, LONG)
    n = LONG - SHORT
    d = {}
    for key in long[0]:
        a, b = [r[key] for r in short], [r[key] for r in long]
        d[key] = (mean(b) - mean(a)) / n
        d[key + '_sem'] = (sem(a) ** 2 + sem(b) ** 2) ** 0.5 / n
    d['volts'] = mean(r['volts'] for r in long)
    d['ipc'] = d['instructions'] / d['cpu-cycles']
    d['ghz'] = d['cpu-cycles'] / d['task-clock']
    d['stall'] = d['stalled-cycles-backend'] / d['cpu-cycles']
    d['dram_bytes'] = d['LLC-load-misses'] * LINE_BYTES
    d['watts'] = d['joules'] / d['seconds']
    return d


@cache
def composition():
    kinds = {q: {} for q in QUANTS}
    params = {q: 0 for q in QUANTS}
    with (RESULTS / 'models.csv').open() as f:
        for row in csv.DictReader(f):
            kinds[row['model']][row['type']] = kinds[row['model']].get(row['type'], 0) + int(row['bytes'])
            params[row['model']] += int(row['params'])
    return kinds, params


def weights(q):
    return sum(composition()[0][q].values())


def profile(q):
    out = {}
    for line in (RESULTS / 'profile' / f'{q}.txt').read_text().splitlines():
        m = re.match(r'\s*([\d.]+)%\s+\[[.k]\]\s+(\S+)', line)
        if not m:
            continue
        share, symbol = float(m[1]), m[2]
        if k := re.match(r'ggml_(gemv|vec_dot)_(q\d_k|q8_0)_', symbol, re.IGNORECASE):
            group = f'GEMV {k[2].upper()}'
        elif symbol.startswith('ggml_gemm_'):
            group = 'GEMM (prefill)'
        elif symbol.startswith('repack_'):
            group = 'Repacking (load)'
        else:
            group = 'Other'
        out[group] = out.get(group, 0) + share
    out['Other'] = out.get('Other', 0) + 100 - sum(out.values())
    return out


def save(fig, name):
    fig.savefig(HERE / f'{name}.pdf')
    plt.close(fig)
    print(f'  {name}.pdf')


def write(name, text):
    (HERE / f'{name}.tex').write_text(text)
    print(f'  {name}.tex')


def ink(kind):
    return INK if BITS[kind] <= 4 else 'white'


def fig_layout():
    fig, ax = plt.subplots(figsize=(COLUMN, 1.75))
    for i, (kind, parts) in enumerate(reversed(LAYOUT.items())):
        left = 0
        for part, (color, _) in PARTS.items():
            if size := parts.get(part, 0):
                ax.barh(i, size, left=left, height=0.6, color=color, edgecolor='white', linewidth=0.8)
                left += size
        ax.text(left + 5, i, f'{left * 8 / 256:.2f} bits/weight', va='center', fontsize=SMALL, color=MUTED)
    ax.set_yticks(range(len(LAYOUT)), list(reversed(LAYOUT)))
    ax.set_xlabel('Bytes per 256 weights')
    ax.set_xlim(0, 350)
    ax.set_xticks([0, 64, 128, 192, 256])
    ax.grid(axis='y', visible=False)
    ax.tick_params(axis='y', length=0)
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c, _ in PARTS.values()],
              labels=[n for _, n in PARTS.values()], loc='lower left', ncol=3, bbox_to_anchor=(-0.02, 1.0),
              handlelength=1, columnspacing=1.2, handletextpad=0.4)
    save(fig, 'fig_layout')


def fig_composition():
    kinds, params = composition()
    fig, ax = plt.subplots(figsize=(COLUMN, 1.55))
    for i, q in enumerate(reversed(QUANTS)):
        total = weights(q)
        left = 0
        for kind in sorted((k for k in kinds[q] if k in BITS), key=BITS.get):
            mb, share = kinds[q][kind] / 1e6, kinds[q][kind] / total
            ax.barh(i, mb, left=left, height=0.74, color=RAMP[BITS[kind]], edgecolor='white', linewidth=0.8)
            text = f'{kind}\n{share:.0%}' if share < 0.995 else kind
            ax.text(left + mb / 2, i, text, ha='center', va='center', fontsize=SMALL, linespacing=1, color=ink(kind))
            left += mb
        ax.text(left + 15, i, f'{total * 8 / params[q]:.2f} bits/weight', va='center', fontsize=SMALL, color=MUTED)
    ax.set_yticks(range(len(QUANTS)), [label(q) for q in reversed(QUANTS)])
    ax.set_xlabel('Weight bytes (MB)')
    ax.set_xlim(0, 1650)
    ax.grid(axis='y', visible=False)
    ax.tick_params(axis='y', length=0)
    save(fig, 'fig_composition')


def fig_cycles():
    fig, ax = plt.subplots(figsize=(COLUMN, 1.85))
    for i, q in enumerate(QUANTS):
        d = decode(q)
        cycles, stalled = d['cpu-cycles'] / 1e6, d['stalled-cycles-backend'] / 1e6
        ax.bar(i, stalled, width=0.6, color=STALLED, edgecolor='white', linewidth=0.8)
        ax.bar(i, cycles - stalled, bottom=stalled, width=0.6, color=UNSTALLED, edgecolor='white', linewidth=0.8)
        ax.text(i, cycles + 8, f'IPC {d["ipc"]:.2f}', ha='center', va='bottom', fontsize=SMALL)
        ax.text(i, stalled / 2, f'{d["stall"]:.0%}', ha='center', va='center', fontsize=SMALL, color='white')
    ax.set_xticks(range(len(QUANTS)), [label(q) for q in QUANTS])
    ax.set_ylabel('Cycles per token (M)')
    ax.set_ylim(0, max(decode(q)['cpu-cycles'] for q in QUANTS) / 1e6 * 1.22)
    ax.grid(axis='x', visible=False)
    ax.tick_params(axis='x', length=0)
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=UNSTALLED), plt.Rectangle((0, 0), 1, 1, color=STALLED)],
              labels=['other cycles', 'back-end stall cycles'], loc='lower left', ncol=2,
              bbox_to_anchor=(-0.02, 1.0), handlelength=1, columnspacing=1.2)
    save(fig, 'fig_cycles')


def attainable(mhz):
    return max(decode(q, *c)['dram_bytes'] / decode(q, *c)['seconds'] for q in QUANTS for c in configs(q) if c[1] == mhz)


def fig_roofline():
    fig, ax = plt.subplots(figsize=(COLUMN, 2.05))
    xmin, xmax = 0.1, 4
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(0.5, 6)
    # One roof per clock, labeled on its slope; the 1.5 GHz roof is drawn light because only Q8_0 is shown there.
    roofs = []
    for mhz, shade, x, dy, va in [(FREQS[0], AXIS, 0.105, 3, 'bottom'), (FREQS[-1], INK, 0.13, -3, 'top')]:
        per_cycle = attainable(mhz) / (mhz * 1e6)
        ridge = DECODE_WIDTH / per_cycle
        ax.plot([xmin, ridge, xmax], [xmin * per_cycle, DECODE_WIDTH, DECODE_WIDTH], color=shade, lw=1, zorder=1)
        text = ax.annotate(f'{mhz / 1000:.1f} GHz', (x, x * per_cycle), xytext=(0, dy), textcoords='offset points',
                           ha='left', va=va, fontsize=SMALL, color=MUTED, rotation_mode='anchor')
        roofs.append((text, per_cycle))
    ax.text(xmax / 1.04, DECODE_WIDTH * 1.05, 'decode width', ha='right', va='bottom', fontsize=SMALL, color=MUTED)
    offsets = {'q3_k_l': (6, 0, 'left'), 'q4_k_m': (-6, 0, 'right'), 'q6_k': (0, 8, 'center'), 'q8_0': (6, -4, 'left')}
    for q in QUANTS:
        d = decode(q, 1, FREQS[-1])
        point = (d['instructions'] / d['dram_bytes'], d['ipc'])
        ax.plot(*point, 'o', color=COLOR[q], markersize=6, markeredgecolor='white', markeredgewidth=0.6, zorder=3)
        dx, dy, ha = offsets[q]
        ax.annotate(label(q), point, xytext=(dx, dy), textcoords='offset points', ha=ha, va='center', fontsize=8)
    d = decode('q8_0', 1, FREQS[0])
    point = (d['instructions'] / d['dram_bytes'], d['ipc'])
    ax.plot(*point, 'o', markerfacecolor='white', markeredgecolor=COLOR['q8_0'], markeredgewidth=1.1, markersize=5.5,
            zorder=3)
    ax.annotate('1.5 GHz', point, xytext=(6, 4), textcoords='offset points', ha='left', va='center', fontsize=SMALL,
                color=MUTED)
    ax.set_xlabel('Instructions per DRAM byte')
    ax.set_ylabel('Instructions per cycle')
    ax.set_yticks([0.5, 1, 2, 4], ['0.5', '1', '2', '4'])
    ax.set_xticks([0.1, 0.2, 0.5, 1, 2, 4], ['0.1', '0.2', '0.5', '1', '2', '4'])
    ax.minorticks_off()
    fig.canvas.draw()  # final axes geometry, needed to align the roof labels with their slopes
    for text, per_cycle in roofs:
        (x0, y0), (x1, y1) = ax.transData.transform([(0.2, 0.2 * per_cycle), (0.4, 0.4 * per_cycle)])
        text.set_rotation(math.degrees(math.atan2(y1 - y0, x1 - x0)))
    save(fig, 'fig_roofline')


def fig_attribution():
    rest = {'GEMM (prefill)': '#8f8f8f', 'repacking': '#b8b8b8', 'other': '#dedede'}
    names = {'GEMM (prefill)': 'GEMM (prefill)', 'Repacking (load)': 'repacking', 'Other': 'other'}
    fig, ax = plt.subplots(figsize=(COLUMN, 1.85))
    for i, q in enumerate(reversed(QUANTS)):
        shares = {names.get(g, g): v for g, v in profile(q).items()}
        for g in [g for g in shares if g != 'other' and shares[g] < 1]:
            shares['other'] += shares.pop(g)
        gemv = sorted((g for g in shares if g.startswith('GEMV')), key=lambda g: BITS[g.split()[1]])
        left = 0
        for g in gemv + [g for g in rest if g in shares]:
            v, kind = shares[g], g.split()[1] if g in gemv else None
            ax.barh(i, v, left=left, height=0.74, color=RAMP[BITS[kind]] if kind else rest[g], edgecolor='white',
                    linewidth=0.8)
            if kind:
                ax.text(left + v / 2, i, f'{kind}\n{v:.0f}%', ha='center', va='center', fontsize=SMALL, linespacing=1,
                        color=ink(kind))
            elif v >= 5:
                ax.text(left + v / 2, i, f'{v:.0f}%', ha='center', va='center', fontsize=SMALL)
            left += v
    ax.set_yticks(range(len(QUANTS)), [label(q) for q in reversed(QUANTS)])
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100], ['0', '25', '50', '75', '100%'])
    ax.set_xlabel('Share of sampled L1D refills')
    ax.grid(axis='y', visible=False)
    ax.tick_params(axis='y', length=0)
    swatches = {'GEMV': RAMP[5], **rest}
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in swatches.values()], labels=list(swatches),
              loc='lower left', ncol=4, bbox_to_anchor=(-0.02, 1.0), handlelength=1, columnspacing=1.0,
              handletextpad=0.4)
    save(fig, 'fig_attribution')


def fig_dvfs():
    fig, axes = plt.subplots(1, 3, figsize=(TEXT, 2.0), sharex=True)
    ghz = [mhz / 1000 for mhz in FREQS]
    data = {key: {q: [1e3 * decode(q, 1, mhz)[key] for mhz in FREQS] for q in QUANTS}
            for key in ('seconds', 'joules', 'total_joules')}
    energy_top = 1.08 * max(max(v) for key in ('joules', 'total_joules') for v in data[key].values())
    panels = [('seconds', 'Time per token (ms)', 1.1 * max(max(v) for v in data['seconds'].values())),
              ('joules', 'VDD_CORE energy per token (mJ)', energy_top),
              ('total_joules', 'Total energy per token (mJ)', energy_top)]
    for ax, (key, title, top) in zip(axes, panels):
        for q in QUANTS:
            ax.plot(ghz, data[key][q], '-o', color=COLOR[q], markersize=4, markeredgecolor='white',
                    markeredgewidth=0.5, label=label(q))
        ax.set_ylim(0, top)
        ax.set_title(title, loc='left')
        ax.set_xticks(ghz, [f'{g:.1f}' for g in ghz])
        ax.set_xlim(1.4, 2.5)
    fig.supxlabel('Clock (GHz)', fontsize=8.5)
    fig.legend(*axes[0].get_legend_handles_labels(), loc='outside upper center', ncol=4, handlelength=1.6)
    save(fig, 'fig_dvfs')


def fig_threads():
    fig, axes = plt.subplots(2, 2, figsize=(COLUMN, 2.7), sharex=True, sharey='row')
    rows = [('seconds', 'Time (ms)'), ('total_joules', 'Energy (mJ)')]
    for col, q in enumerate(PAIR):
        for row, (key, _) in enumerate(rows):
            ax = axes[row, col]
            for mhz in (FREQS[-1], FREQS[0]):
                ys = [1e3 * decode(q, t, mhz)[key] for t in THREADS]
                face = COLOR[q] if mhz == FREQS[-1] else 'white'
                ax.plot(range(len(THREADS)), ys, '-o', color=COLOR[q], markerfacecolor=face, markeredgewidth=1,
                        markersize=4.5, lw=1.2)
                if (row, col) == (1, 0):  # the clocks are labeled once, where their lines are far apart
                    above = mhz == FREQS[-1]
                    ax.annotate(f'{mhz / 1000:.1f} GHz', (1, ys[1]), xytext=(0, 5 if above else -5),
                                textcoords='offset points', ha='center', va='bottom' if above else 'top',
                                fontsize=SMALL, color=MUTED)
        axes[0, col].set_title(label(q), loc='left')
        axes[1, col].set_xticks(range(len(THREADS)), [str(t) for t in THREADS])
        axes[1, col].set_xlabel('Threads')
        axes[1, col].set_xlim(-0.3, len(THREADS) - 0.7)
    for row, (key, ylabel) in enumerate(rows):
        top = max(1e3 * decode(q, t, mhz)[key] for q in PAIR for t in THREADS for mhz in (FREQS[0], FREQS[-1]))
        axes[row, 0].set_ylim(0, 1.12 * top)
        axes[row, 0].set_ylabel(ylabel)
    save(fig, 'fig_threads')


def fig_pareto():
    fig, ax = plt.subplots(figsize=(COLUMN, 2.15))

    def xy(d):
        return 1e3 * d['seconds'], 1e3 * d['total_joules']

    points = [(q, c, decode(q, *c)) for q in QUANTS for c in configs(q)]
    for q, c, d in points:
        ax.plot(*xy(d), 'o', color=COLOR[q], markersize=5, markeredgecolor='white', markeredgewidth=0.5, zorder=3)
    front, best = [], float('inf')
    for q, c, d in sorted(points, key=lambda p: p[2]['seconds']):
        if d['total_joules'] < best:
            best = d['total_joules']
            front.append(xy(d))
    ax.plot(*zip(*front), color=INK, lw=0.8, zorder=2)
    q, c, d = min(points, key=lambda p: p[2]['total_joules'])
    ax.annotate(f'{label(q)}, {c[0]} threads, {c[1] / 1000:.1f} GHz', xy(d), xytext=(7, -7),
                textcoords='offset points', ha='left', va='top', fontsize=SMALL)
    handles = [Line2D([], [], color=COLOR[q], marker='o', lw=0, markersize=5, label=label(q)) for q in QUANTS]
    ax.legend(handles=handles, loc='lower left', ncol=4, bbox_to_anchor=(-0.02, 1.0), handletextpad=0.3,
              columnspacing=1.0)
    ax.set_xlabel('Time per token (ms)')
    ax.set_ylabel('Total energy per token (mJ)')
    ax.set_xlim(60, 330)
    ax.set_ylim(250, 1050)
    save(fig, 'fig_pareto')


def dram_fit():
    points = [decode(q, 1, mhz) for q in QUANTS for mhz in FREQS]
    sbb = sum(d['dram_bytes'] ** 2 for d in points)
    sbt = sum(d['dram_bytes'] * d['seconds'] for d in points)
    stt = sum(d['seconds'] ** 2 for d in points)
    sbe = sum(d['dram_bytes'] * d['dram_joules'] for d in points)
    ste = sum(d['seconds'] * d['dram_joules'] for d in points)
    det = sbb * stt - sbt ** 2
    per_byte = (sbe * stt - ste * sbt) / det
    watts = (sbb * ste - sbt * sbe) / det
    predicted = [per_byte * d['dram_bytes'] + watts * d['seconds'] for d in points]
    actual = [d['dram_joules'] for d in points]
    residual = sum((a - b) ** 2 for a, b in zip(actual, predicted))
    total = sum((a - mean(actual)) ** 2 for a in actual)
    return per_byte, watts, 1 - residual / total


def fig_energy():
    fig, ax = plt.subplots(figsize=(COLUMN, 2.15))
    # Core-rail power barely depends on the stall share, so core energy is split in proportion to stalled cycles.
    parts = [
        ('VDD_CORE, stalled cycles', lambda d: d['joules'] * d['stall'],
         dict(facecolor=CORE, hatch='////', hatchcolor='white')),
        ('VDD_CORE, other cycles', lambda d: d['joules'] * (1 - d['stall']), dict(facecolor=CORE)),
        ('DRAM', lambda d: d['dram_joules'], dict(facecolor=DRAM)),
        ('other rails', lambda d: d['other_joules'], dict(facecolor=OTHER)),
    ]
    top = 0
    for i, q in enumerate(QUANTS):
        for offset, mhz in [(-0.19, 2400), (0.19, 1500)]:
            d = decode(q, 1, mhz)
            bottom = 0
            for _, value, style in parts:
                ax.bar(i + offset, 1e3 * value(d), bottom=bottom, width=0.34, edgecolor='white', linewidth=0.8,
                       **style)
                bottom += 1e3 * value(d)
            ax.text(i + offset, bottom + 10, f'{bottom:.0f}', ha='center', va='bottom', fontsize=SMALL)
            ax.text(i + offset, -15, f'{mhz / 1000:.1f}', ha='center', va='top', fontsize=SMALL, color=MUTED)
            top = max(top, bottom)
    ax.set_xticks(range(len(QUANTS)), [label(q) for q in QUANTS])
    ax.tick_params(axis='x', length=0, pad=11)
    ax.set_ylabel('Energy per token (mJ)')
    ax.set_ylim(0, top * 1.15)
    ax.grid(axis='x', visible=False)
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, edgecolor='white', linewidth=0, **style) for _, _, style in parts],
              labels=[name for name, _, _ in parts], loc='lower left', ncol=2, bbox_to_anchor=(-0.02, 1.0),
              handlelength=1.4, handleheight=1.0, columnspacing=1.2)
    save(fig, 'fig_energy')


def tab_per_token():
    _, params = composition()
    d = {q: decode(q) for q in QUANTS}
    rows = [
        ('Weight bytes (MB)', lambda q: f'{weights(q) / 1e6:.0f}'),
        ('DRAM reads (MB)', lambda q: f'{d[q]["dram_bytes"] / 1e6:.0f}'),
        (r'\quad ratio to weight bytes', lambda q: f'{d[q]["dram_bytes"] / weights(q):.3f}'),
        ('DRAM bandwidth (GB/s)', lambda q: f'{d[q]["dram_bytes"] / d[q]["seconds"] / 1e9:.1f}'),
        ('L1D refills per DRAM line', lambda q: f'{d[q]["L1-dcache-load-misses"] / d[q]["LLC-load-misses"]:.2f}'),
        None,
        ('Instructions (M)', lambda q: f'{d[q]["instructions"] / 1e6:,.0f}'),
        (r'\quad per weight', lambda q: f'{d[q]["instructions"] / params[q]:.2f}'),
        ('Cycles (M)', lambda q: f'{d[q]["cpu-cycles"] / 1e6:.0f}'),
        ('IPC', lambda q: f'{d[q]["ipc"]:.2f}'),
        (r'Back-end stall cycles (\%)', lambda q: f'{100 * d[q]["stall"]:.0f}'),
        ('Time (ms)', lambda q: f'{1e3 * d[q]["seconds"]:.0f}'),
        None,
        ('VDD\\_CORE energy (mJ)', lambda q: f'{1e3 * d[q]["joules"]:.0f}'),
        ('DRAM energy (mJ)', lambda q: f'{1e3 * d[q]["dram_joules"]:.0f}'),
        ('Other rails energy (mJ)', lambda q: f'{1e3 * d[q]["other_joules"]:.0f}'),
        ('Total energy (mJ)', lambda q: f'{1e3 * d[q]["total_joules"]:.0f}'),
        ('VDD\\_CORE power (W)', lambda q: f'{d[q]["watts"]:.2f}'),
        ('Total power (W)', lambda q: f'{d[q]["total_joules"] / d[q]["seconds"]:.2f}'),
    ]
    write('tab_per_token', ''.join(r'\midrule' + '\n' if row is None else
                                   f'{row[0]} & ' + ' & '.join(row[1](q) for q in QUANTS) + r' \\' + '\n'
                                   for row in rows))


def configs(q):
    out = [(1, mhz) for mhz in FREQS]
    if q in PAIR:
        out += [(t, mhz) for t in THREADS[1:] for mhz in [FREQS[0], FREQS[-1]]]
    return out


def idle_rails():
    with (RESULTS / 'validation' / 'idle_b2b.energy').open() as f:
        rows = list(csv.DictReader(f))
    seconds = [(int(r['end_ns']) - int(r['start_ns'])) / 1e9 for r in rows]
    rails = [k[:-2] for k in rows[0] if k.endswith('_J')]
    watts = {rail: mean(float(r[f'{rail}_J']) / t for r, t in zip(rows, seconds)) for rail in rails}
    volts = {rail: mean(float(r[f'{rail}_V']) for r in rows) for rail in rails}
    return watts, volts


def tab_rails():
    idle, volts = idle_rails()
    lo, hi = decode('q4_k_m', 1, FREQS[0]), decode('q4_k_m', 1, FREQS[-1])
    power = {rail: (idle[rail], lo[f'rail:{rail}'] / lo['seconds'], hi[f'rail:{rail}'] / hi['seconds']) for rail in idle}
    order = ['VDD_CORE', 'DDR_VDD2', 'DDR_VDDQ'] + sorted((r for r in idle if not r.startswith(('VDD', 'DDR'))),
                                                          key=lambda r: -power[r][2])
    # Rails that never reach 0.1 W share one row; the DRAM rails stay separate because the text discusses them.
    minor = [r for r in order if not r.startswith('DDR') and max(power[r]) < 0.1]
    lines = [f'{rail.replace("_", chr(92) + "_")} & {volts[rail]:.2f} & ' + ' & '.join(f'{w:.2f}' for w in power[rail])
             + r' \\' for rail in order if rail not in minor]
    lines.append(f'{len(minor)} rails below 0.1~W & & '
                 + ' & '.join(f'{sum(power[r][i] for r in minor):.2f}' for i in range(3)) + r' \\')
    totals = [sum(p[i] for p in power.values()) for i in range(3)]
    lines += [r'\midrule', 'Total & & ' + ' & '.join(f'{w:.2f}' for w in totals) + r' \\']
    write('tab_rails', '\n'.join(lines) + '\n')


def tab_idle_sensitivity():
    idle, _ = idle_rails()
    idle_watts = sum(idle.values())
    mhz = IDLE_MHZ
    assert mhz in FREQS, f'idle clock {mhz} MHz not in sweep'
    lines = []
    selected = [('q4_k_m', 1), ('q4_k_m', 2), ('q4_k_m', 4), ('q8_0', 1)]
    for i, (q, threads) in enumerate(selected):
        point = decode(q, threads, mhz)
        rows = sum(s[0] == q for s in selected)
        first = i == 0 or selected[i - 1][0] != q
        head = (rf'\multirow{{{rows}}}{{*}}{{{tex(q)}}}' if rows > 1 else tex(q)) if first else ''
        if first and i > 0:
            lines.append(r'\midrule')
        # Subtract idle energy per run to preserve energy-time covariance.
        short, long = [
            [r['total_joules'] - idle_watts * r['seconds'] for r in runs(q, threads, mhz, n)]
            for n in (SHORT, LONG)
        ]
        energy = (mean(long) - mean(short)) / (LONG - SHORT)
        energy_sem = (sem(short) ** 2 + sem(long) ** 2) ** 0.5 / (LONG - SHORT)
        lines.append(
            f'{head} & {threads} & {1e3 * point["seconds"]:.0f}'
            rf' & $ {1e3 * point["total_joules"]:.1f} \pm {1e3 * point["total_joules_sem"]:.1f}$'
            rf' & $ {1e3 * energy:.1f} \pm {1e3 * energy_sem:.1f}$' + r' \\'
        )
    write('tab_idle_sensitivity', '\n'.join(lines) + '\n')


def throttled(d, config):
    return d['ghz'] < 0.99 * config[1] / 1000


def path(q):
    """Configurations from the default (one thread per core, top clock) to the lowest-energy one: threads, then clock."""
    default = (THREADS[-1], FREQS[-1])
    best = min(configs(q), key=lambda c: decode(q, *c)['total_joules'])
    steps = [default]
    if best[0] != default[0]:
        steps.append((best[0], default[1]))
    if best[1] != default[1]:
        steps.append(best)
    return steps


def tab_before_after():
    lines = []
    for q in reversed(PAIR):  # Q8_0 first: the text follows its two steps
        lines.append(rf'\multicolumn{{8}}{{l}}{{\textit{{{tex(q)}}}}} \\')
        for c in path(q):
            d = decode(q, *c)
            core = 1e3 * d['joules']
            cells = [f'{c[0]}', f'{c[1] / 1000:.1f}', f'{1e3 * d["seconds"]:.0f}', f'{100 * d["stall"]:.0f}',
                     f'{core:.0f} ({core * d["stall"]:.0f})', f'{1e3 * d["dram_joules"]:.0f}',
                     f'{1e3 * d["other_joules"]:.0f}', f'{1e3 * d["total_joules"]:.0f}']
            lines.append(' & '.join(cells) + r' \\')
        lines.append(r'\midrule')
    write('tab_before_after', '\n'.join(lines[:-1]) + '\n')


def tab_configs():
    lines = []
    for q in QUANTS:
        points = {c: decode(q, *c) for c in configs(q)}
        best = min(points, key=lambda c: points[c]['total_joules'])
        for i, c in enumerate(points):
            d = points[c]
            ghz = f'{c[1] / 1000:.1f}' + (r'$^\dagger$' if throttled(d, c) else '')
            cells = [f'{c[0]}', ghz, f'{d["volts"]:.3f}', f'{1e3 * d["seconds"]:.0f}',
                     f'{d["cpu-cycles"] / 1e6:.0f}', f'{d["ipc"]:.2f}', f'{100 * d["stall"]:.0f}',
                     f'{d["dram_bytes"] / d["seconds"] / 1e9:.1f}', f'{d["watts"]:.2f}',
                     f'{d["total_joules"] / d["seconds"]:.2f}', f'{1e3 * d["joules"]:.0f}',
                     f'{1e3 * d["dram_joules"]:.0f}', f'{1e3 * d["other_joules"]:.0f}',
                     f'{1e3 * d["total_joules"]:.0f}']
            if c == best:
                cells = [rf'\textbf{{{x}}}' for x in cells]
            head = rf'\multirow{{{len(points)}}}{{*}}{{{tex(q)}}}' if i == 0 else ''
            lines.append(' & '.join([head] + cells) + r' \\')
        lines.append(r'\midrule')
    write('tab_configs', '\n'.join(lines[:-1]) + '\n')



def validation():
    folder = RESULTS / 'validation'
    idle = {}
    for mode in ('b2b', '1hz'):
        with (folder / f'idle_{mode}.energy').open() as f:
            rows = list(csv.DictReader(f))
        idle[mode] = mean(float(r['VDD_CORE_J']) / ((int(r['end_ns']) - int(r['start_ns'])) / 1e9) for r in rows)
    real, user, system = map(float, (folder / 'sampler.time').read_text().split(','))
    return idle, 100 * (user + system) / real


def change(new, old):
    return 100 * (new / old - 1)


def span(values, digits=0):
    return f'{min(values):.{digits}f}', f'{max(values):.{digits}f}'


def numbers():
    _, params = composition()
    kquants = [q for q in QUANTS if q != 'q8_0']
    top = {q: decode(q) for q in QUANTS}
    low = {q: decode(q, 1, FREQS[0]) for q in QUANTS}
    v = {}

    def put(key, value):
        v[key] = value

    def put_span(key, values, digits=0):
        v[f'{key}-lo'], v[f'{key}-hi'] = span(values, digits)

    every = [r for q in QUANTS for c in configs(q) for n in (SHORT, LONG) for r in runs(q, *c, n)]
    single = [runs(q, 1, mhz, n) for q in QUANTS for mhz in FREQS for n in (SHORT, LONG)]
    steady = [(r, c) for q in QUANTS for c in configs(q) if not throttled(decode(q, *c), c)
              for n in (SHORT, LONG) for r in runs(q, *c, n)]
    hot = [decode(q, *c)['ghz'] for q in PAIR for c in configs(q) if throttled(decode(q, *c), c)]
    put('runs', f'{len(every)}')
    put('inst-spread', f'{max(100 * (max(r["instructions"] for r in g) / min(r["instructions"] for r in g) - 1) for g in single):.2f}')
    put('freq-dev', f'{max(abs(r["cpu-cycles"] / r["task-clock"] / (c[1] * 1e-3) - 1) * 100 for r, c in steady):.1f}')
    put_span('eff', hot, 1)
    put('rate', f'{mean(r["samples"] / r["seconds"] for r in every):.0f}')
    with (RESULTS / 'runs' / 'thermal.csv').open() as f:
        thermal = list(csv.DictReader(f))
    put('temp-max', f'{max(float(row["temp_after_c"]) for row in thermal):.0f}')
    put_span('temp-start', [float(row['temp_before_c']) for row in thermal], 1)
    rails, _ = idle_rails()
    put('idle-total', f'{sum(rails.values()):.2f}')
    put('idle-other', f'{sum(w for r, w in rails.items() if not r.startswith(("VDD", "DDR"))):.2f}')
    put('idle-wifi', f'{rails["3V7_WL_SW"]:.2f}')
    put('idle-hdmi', f'{rails["HDMI"]:.2f}')
    idle, cpu = validation()
    put('idle-b2b', f'{idle["b2b"]:.3f}')
    put('idle-1hz', f'{idle["1hz"]:.3f}')
    put('sampler-cpu', f'{cpu:.1f}')
    put('sem-max', f'{max(100 * decode(q, *c)["total_joules_sem"] / decode(q, *c)["total_joules"] for q in QUANTS for c in configs(q)):.1f}')

    put_span('excess', [change(top[q]['dram_bytes'], weights(q)) for q in QUANTS], 1)
    put_span('excessmb', [(top[q]['dram_bytes'] - weights(q)) / 1e6 for q in QUANTS])
    put('l3-times', f'{min(weights(q) for q in QUANTS) / 2 ** 21:.0f}')

    for q in QUANTS:
        d = top[q]
        put(f'cyc-{q}', f'{d["cpu-cycles"] / 1e6:.0f}')
        put(f'ipw-{q}', f'{d["instructions"] / params[q]:.2f}')
        put(f'ipc-{q}', f'{d["ipc"]:.2f}')
        put(f'stall-{q}', f'{100 * d["stall"]:.0f}')
        put(f'bw-{q}', f'{d["dram_bytes"] / d["seconds"] / 1e9:.1f}')
        put(f'int-{q}', f'{d["instructions"] / d["dram_bytes"]:.2f}')
        put(f'ipc15-{q}', f'{low[q]["ipc"]:.2f}')
        put(f'ms-{q}', f'{1e3 * d["seconds"]:.0f}')
        put(f'total-{q}', f'{1e3 * d["total_joules"]:.0f}')
        put(f'pw-{q}', f'{d["watts"]:.2f}')
        put(f'pw15-{q}', f'{low[q]["watts"]:.2f}')
    put_span('ipw', [top[q]['instructions'] / params[q] for q in kquants], 2)
    put_span('kipc', [top[q]['ipc'] for q in kquants], 1)
    put_span('kstall', [100 * top[q]['stall'] for q in kquants])
    put_span('kbw', [top[q]['dram_bytes'] / top[q]['seconds'] / 1e9 for q in kquants], 1)
    put_span('kint', [top[q]['instructions'] / top[q]['dram_bytes'] for q in kquants], 1)
    put('bwpeak-q8_0', f'{100 * top["q8_0"]["dram_bytes"] / top["q8_0"]["seconds"] / PEAK_BANDWIDTH:.0f}')
    put('q3-cyc-more', f'{change(top["q3_k_l"]["cpu-cycles"], top["q4_k_m"]["cpu-cycles"]):.0f}')
    put('q3-inst-more', f'{change(top["q3_k_l"]["instructions"], top["q4_k_m"]["instructions"]):.0f}')
    put('q3-energy-more', f'{change(top["q3_k_l"]["total_joules"], top["q4_k_m"]["total_joules"]):.0f}')
    for mhz in FREQS:
        bytes_per_cycle = attainable(mhz) / (mhz * 1e6)
        put(f'att-{mhz}', f'{attainable(mhz) / 1e9:.1f}')
        put(f'attc-{mhz}', f'{bytes_per_cycle:.1f}')
        put(f'ridge-{mhz}', f'{DECODE_WIDTH / bytes_per_cycle:.2f}')
    put('peak', f'{PEAK_BANDWIDTH / 1e9:.1f}')
    put('q8-cyc-step', f'{change(decode("q8_0", 1, 2100)["cpu-cycles"], decode("q8_0", 1, 1800)["cpu-cycles"]):.0f}')
    put('kcyc-hi', f'{max(abs(change(top[q]["cpu-cycles"], low[q]["cpu-cycles"])) for q in kquants):.0f}')
    put('l1-k-lo', f'{min(top[q]["L1-dcache-load-misses"] / top[q]["LLC-load-misses"] for q in kquants):.2f}')
    put('l1-k-hi', f'{max(top[q]["L1-dcache-load-misses"] / top[q]["LLC-load-misses"] for q in kquants):.2f}')
    put('l1-q8_0', f'{top["q8_0"]["L1-dcache-load-misses"] / top["q8_0"]["LLC-load-misses"]:.2f}')
    put('csave-hi', f'{max(-change(low[q]["joules"], top[q]["joules"]) for q in QUANTS):.0f}')

    shares = {q: profile(q) for q in QUANTS}
    put_span('gemv', [sum(x for g, x in shares[q].items() if g.startswith('GEMV')) for q in QUANTS])
    put('q3k-share', f'{shares["q3_k_l"].get("GEMV Q3_K", 0):.0f}')
    put('q3q6-share', f'{shares["q3_k_l"].get("GEMV Q6_K", 0):.0f}')

    put('v-1500', f'{mean(low[q]["volts"] for q in QUANTS):.3f}')
    put('v-2400', f'{mean(top[q]["volts"] for q in QUANTS):.3f}')
    put_span('pow-ratio', [top[q]['watts'] / low[q]['watts'] for q in QUANTS], 2)
    put('v2f-ratio', f'{float(v["v-2400"]) ** 2 * FREQS[-1] / (float(v["v-1500"]) ** 2 * FREQS[0]):.2f}')
    put_span('ktime', [change(low[q]['seconds'], top[q]['seconds']) for q in kquants])
    put_span('kcore', [-change(low[q]['joules'], top[q]['joules']) for q in kquants])
    put('q8-cyc-drop', f'{-change(low["q8_0"]["cpu-cycles"], top["q8_0"]["cpu-cycles"]):.0f}')
    put('q8-time', f'{change(low["q8_0"]["seconds"], top["q8_0"]["seconds"]):.0f}')
    put('q8-core', f'{-change(low["q8_0"]["joules"], top["q8_0"]["joules"]):.0f}')
    put_span('tsave', [-change(low[q]['total_joules'], top[q]['total_joules']) for q in QUANTS])

    single = [decode(q, 1, mhz) for q in QUANTS for mhz in FREQS]
    put_span('coreshare', [100 * d['joules'] / d['total_joules'] for d in single])
    put_span('dramshare', [100 * d['dram_joules'] / d['total_joules'] for d in single])
    put_span('otherw', [d['other_joules'] / d['seconds'] for d in single], 1)
    put_span('other15', [100 * low[q]['other_joules'] / low[q]['total_joules'] for q in QUANTS])
    put_span('other24', [100 * top[q]['other_joules'] / top[q]['total_joules'] for q in QUANTS])
    per_byte, watts, r2 = dram_fit()
    put('dram-pj', f'{per_byte * 1e12:.0f}')
    put('dram-pjbit', f'{per_byte * 1e12 / 8:.1f}')
    put('dram-mw', f'{watts * 1e3:.0f}')
    put('dram-r2', f'{r2:.2f}')
    put('dram-halve', f'{per_byte * (weights("q8_0") - weights("q4_k_m")) * 1e3:.0f}')
    # Core energy of stalled cycles, estimated as the stalled share of the core-rail energy.
    q8 = top['q8_0']
    put('stallmj-q8_0', f'{1e3 * q8["joules"] * q8["stall"]:.0f}')
    put('stalldram-q8_0', f'{q8["joules"] * q8["stall"] / q8["dram_joules"]:.1f}')

    # Before and after: from the default configuration to the lowest-energy one (tab_before_after).
    for q in PAIR:
        default, best = (decode(q, *c) for c in (path(q)[0], path(q)[-1]))
        put(f'ref-mj-{q}', f'{1e3 * default["total_joules"]:.0f}')
        put(f'ref-stallmj-{q}', f'{1e3 * default["joules"] * default["stall"]:.0f}')
        put(f'ref-stallshare-{q}', f'{100 * default["joules"] * default["stall"] / default["total_joules"]:.0f}')
        put(f'ref-dramshare-{q}', f'{100 * default["dram_joules"] / default["total_joules"]:.0f}')
        put(f'dcore-{q}', f'{1e3 * (default["joules"] - best["joules"]):.0f}')
        put(f'ddram-{q}', f'{1e3 * abs(best["dram_joules"] - default["dram_joules"]):.0f}')
        put(f'dother-{q}', f'{1e3 * (best["other_joules"] - default["other_joules"]):.0f}')
    default, fewer = (decode('q8_0', *c) for c in path('q8_0')[:2])
    put('t1save-q8_0', f'{-change(fewer["total_joules"], default["total_joules"]):.0f}')
    put('t1fast-q8_0', f'{-change(fewer["seconds"], default["seconds"]):.0f}')

    saves, slows = [], []
    for q in PAIR:
        reference, naive = decode(q, THREADS[-1], FREQS[-1]), decode(q, 1, FREQS[-1])
        best_config = min(configs(q), key=lambda c: decode(q, *c)['total_joules'])
        best = decode(q, *best_config)
        put(f'best-{q}', f'{best_config[0]} thread{"s" * (best_config[0] > 1)} at {best_config[1] / 1000:.1f}~GHz')
        saves.append(-change(best['total_joules'], reference['total_joules']))
        slows.append(change(best['seconds'], reference['seconds']))
        put(f'save-{q}', f'{saves[-1]:.0f}')
        put(f'slow-{q}', f'{slows[-1]:.0f}')
        put(f'save1-{q}', f'{-change(best["total_joules"], naive["total_joules"]):.0f}')
        put(f'speed1-{q}', f'{naive["seconds"] / best["seconds"]:.1f}')
        for t in THREADS[1:]:
            for mhz in (FREQS[0], FREQS[-1]):
                d = decode(q, t, mhz)
                put(f'speedup{t}-{mhz}-{q}', f'{decode(q, 1, mhz)["seconds"] / d["seconds"]:.2f}')
                put(f'stall{t}-{mhz}-{q}', f'{100 * d["stall"]:.0f}')
                put(f'bw{t}-{mhz}-{q}', f'{d["dram_bytes"] / d["seconds"] / 1e9:.1f}')
    q4, q8 = decode('q4_k_m', 1, FREQS[0]), decode('q8_0', 1, FREQS[-1])
    put('q4-tsave', f'{-change(min(decode("q4_k_m", t, FREQS[0])["total_joules"] for t in THREADS[1:]), q4["total_joules"]):.0f}')
    put('q8-t4-slower', f'{change(decode("q8_0", THREADS[-1], FREQS[-1])["seconds"], q8["seconds"]):.0f}')
    put('q8-t4-more', f'{change(decode("q8_0", THREADS[-1], FREQS[-1])["total_joules"], q8["total_joules"]):.0f}')
    every_config = [(q, c) for q in QUANTS for c in configs(q)]
    best_q, best_c = min(every_config, key=lambda x: decode(x[0], *x[1])['total_joules'])
    best = decode(best_q, *best_c)
    best_q8 = min(decode('q8_0', *c)['total_joules'] for c in configs('q8_0'))
    put('configs', f'{len(every_config)}')
    put('best-mj', f'{1e3 * best["total_joules"]:.0f}')
    put('best-ms', f'{1e3 * best["seconds"]:.0f}')
    put('best-tps', f'{1 / best["seconds"]:.0f}')
    put('vs-q8', f'{-change(best["total_joules"], best_q8):.0f}')
    put_span('save', saves)
    put_span('slow', slows)
    write('numbers', ''.join(f'\\defval{{{key}}}{{{value}}}\n' for key, value in v.items()))


if __name__ == '__main__':
    for job in [fig_layout, fig_pareto, fig_composition, fig_cycles, fig_roofline, fig_attribution, fig_dvfs, fig_energy, fig_threads,
                tab_per_token, tab_configs, tab_rails, tab_idle_sensitivity, tab_before_after, numbers]:
        job()

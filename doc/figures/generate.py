#!/usr/bin/env python3
"""Generate all paper figures from raw perf data.
Run from repo root: python3 doc/figures/generate.py
"""

import re
import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

RESULTS = os.path.join(os.path.dirname(__file__), '..', '..', 'results')
OUTDIR = os.path.dirname(__file__)

plt.rcParams.update({
    'font.size': 10,
    'figure.figsize': (3.5, 2.5),
    'figure.dpi': 300,
    'savefig.bbox': 'tight',
    'savefig.pad_inches': 0.05,
})

def parse_perf(path):
    d = {}
    with open(path) as f:
        for line in f:
            m = re.match(r'\s+([\d,]+)\s+(\S+)', line)
            if m:
                d[m.group(2)] = int(m.group(1).replace(',', ''))
            m2 = re.match(r'\s+([\d.]+)\s*\+\-\s*([\d.]+)\s+seconds', line)
            if m2:
                d['time_s'] = float(m2.group(1))
    return d

def parse_pmic(path):
    with open(path) as f:
        text = f.read()
    cs = [float(x) for x in re.findall(r'current.*?=([\d.]+)A', text)]
    vs = [float(x) for x in re.findall(r'volt.*?=([\d.]+)V', text)]
    if cs and vs:
        return sum(cs)/len(cs), sum(vs)/len(vs)
    return 0, 0

# ============================================================
# Figure 1: Per-token decode IPC and backend stalls by quantization
# ============================================================
def fig1_quant_ipc():
    models = ['q3_k_l', 'q4_k_m', 'q6_k', 'q8_0']
    labels = ['Q3_K_L', 'Q4_K_M', 'Q6_K', 'Q8_0']
    ipcs, stalls = [], []

    for m in models:
        n16 = parse_perf(f'{RESULTS}/baseline/perf_{m}_n16.txt')
        n80 = parse_perf(f'{RESULTS}/baseline/perf_{m}_n80.txt')
        dc = n80['cpu-cycles'] - n16['cpu-cycles']
        di = n80['instructions'] - n16['instructions']
        ds = n80['stalled-cycles-backend'] - n16['stalled-cycles-backend']
        ipcs.append(di / dc)
        stalls.append(ds / dc * 100)

    fig, ax1 = plt.subplots()
    x = np.arange(len(labels))
    w = 0.35

    bars1 = ax1.bar(x - w/2, ipcs, w, label='IPC', color='#2196F3')
    ax1.set_ylabel('IPC (decode)')
    ax1.set_ylim(0, 3.5)

    ax2 = ax1.twinx()
    bars2 = ax2.bar(x + w/2, stalls, w, label='Backend stalls', color='#F44336', alpha=0.7)
    ax2.set_ylabel('Backend stalls (%)')
    ax2.set_ylim(0, 80)

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_xlabel('Quantization format')

    lines = [bars1, bars2]
    ax1.legend(lines, ['IPC', 'Backend stalls (%)'], loc='upper left', fontsize=8)

    plt.savefig(f'{OUTDIR}/fig1_quant_ipc.pdf')
    plt.close()
    print('  fig1_quant_ipc.pdf')

# ============================================================
# Figure 2: DVFS energy vs frequency
# ============================================================
def fig2_dvfs_energy():
    freqs = [1.5, 1.8, 2.1, 2.4]
    q4_energy, q8_energy = [], []
    q4_time, q8_time = [], []

    for freq in [1500, 1800, 2100, 2400]:
        for model, e_list, t_list in [('q4_k_m', q4_energy, q4_time), ('q8_0', q8_energy, q8_time)]:
            perf = parse_perf(f'{RESULTS}/dvfs/perf_{model}_{freq}mhz.txt')
            pi, pv = parse_pmic(f'{RESULTS}/dvfs/pmic_{model}_{freq}mhz.txt')
            t = perf['time_s']
            e_list.append(pi * pv * t)
            t_list.append(t)

    fig, ax1 = plt.subplots()
    ax1.plot(freqs, q4_energy, 'o-', color='#2196F3', label='Q4_K_M energy')
    ax1.plot(freqs, q8_energy, 's-', color='#F44336', label='Q8_0 energy')
    ax1.set_xlabel('CPU frequency (GHz)')
    ax1.set_ylabel('Energy (J)')
    ax1.legend(fontsize=8)
    ax1.set_xticks(freqs)
    ax1.grid(True, alpha=0.3)

    plt.savefig(f'{OUTDIR}/fig2_dvfs_energy.pdf')
    plt.close()
    print('  fig2_dvfs_energy.pdf')

# ============================================================
# Figure 3: Thread scaling — IPC collapse
# ============================================================
def fig3_thread_ipc():
    threads = [1, 2, 4]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7, 2.5))

    for freq, ls in [(1500, '-'), (2400, '--')]:
        q4_ipc, q8_ipc = [], []
        q4_stall, q8_stall = [], []
        for t in threads:
            for model, ipc_list, stall_list in [('q4_k_m', q4_ipc, q4_stall), ('q8_0', q8_ipc, q8_stall)]:
                perf = parse_perf(f'{RESULTS}/thread_dvfs/perf_{model}_t{t}_{freq}mhz.txt')
                cy = perf['cpu-cycles']
                ins = perf['instructions']
                st = perf['stalled-cycles-backend']
                ipc_list.append(ins / cy)
                stall_list.append(st / cy * 100)

        ax1.plot(threads, q4_ipc, f'o{ls}', color='#2196F3', label=f'Q4 {freq//1000}G' if freq == 1500 else None)
        ax1.plot(threads, q8_ipc, f's{ls}', color='#F44336', label=f'Q8 {freq//1000}G' if freq == 1500 else None)

        ax2.plot(threads, q4_stall, f'o{ls}', color='#2196F3')
        ax2.plot(threads, q8_stall, f's{ls}', color='#F44336')

    ax1.set_xlabel('Threads')
    ax1.set_ylabel('IPC')
    ax1.set_xticks(threads)
    ax1.set_ylim(0, 3)
    ax1.legend(fontsize=7)
    ax1.grid(True, alpha=0.3)
    ax1.set_title('(a) IPC', fontsize=9)

    ax2.set_xlabel('Threads')
    ax2.set_ylabel('Backend stalls (%)')
    ax2.set_xticks(threads)
    ax2.set_ylim(0, 85)
    ax2.grid(True, alpha=0.3)
    ax2.set_title('(b) Backend stalls', fontsize=9)

    # Custom legend for line styles
    from matplotlib.lines import Line2D
    custom = [Line2D([0], [0], color='#2196F3', marker='o', label='Q4_K_M'),
              Line2D([0], [0], color='#F44336', marker='s', label='Q8_0'),
              Line2D([0], [0], color='gray', ls='-', label='1.5 GHz'),
              Line2D([0], [0], color='gray', ls='--', label='2.4 GHz')]
    ax2.legend(handles=custom, fontsize=6, loc='upper left')

    plt.tight_layout()
    plt.savefig(f'{OUTDIR}/fig3_thread_scaling.pdf')
    plt.close()
    print('  fig3_thread_scaling.pdf')

# ============================================================
# Figure 4: Per-function cache-miss attribution (pie chart)
# ============================================================
def fig4_cache_attribution():
    data = [
        ('GEMV Q6_K', 56.9),
        ('GEMV Q4_K', 13.6),
        ('GEMM Q4_K', 3.7),
        ('GEMM Q6_K', 3.0),
        ('vec_dot_f32', 2.8),
        ('repack', 3.7),
        ('flash_attn', 1.4),
        ('Other', 15.0),
    ]
    labels = [d[0] for d in data]
    sizes = [d[1] for d in data]
    colors = ['#F44336', '#E91E63', '#FF9800', '#FFC107',
              '#4CAF50', '#2196F3', '#9C27B0', '#9E9E9E']
    explode = [0.05, 0, 0, 0, 0, 0, 0, 0]

    fig, ax = plt.subplots(figsize=(4, 3))
    wedges, texts, autotexts = ax.pie(sizes, labels=None, autopct='%1.0f%%',
                                       colors=colors, explode=explode,
                                       textprops={'fontsize': 7},
                                       pctdistance=0.75)
    ax.legend(wedges, labels, loc='center left', bbox_to_anchor=(1, 0.5), fontsize=7)
    ax.set_title('Q4_K_M cache-miss attribution', fontsize=9)

    plt.savefig(f'{OUTDIR}/fig4_cache_attribution.pdf')
    plt.close()
    print('  fig4_cache_attribution.pdf')

# ============================================================
if __name__ == '__main__':
    print('Generating figures...')
    fig1_quant_ipc()
    fig2_dvfs_energy()
    fig3_thread_ipc()
    fig4_cache_attribution()
    print('Done.')

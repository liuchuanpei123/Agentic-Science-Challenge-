# 组里画循环性能图的脚本（示例）。三次平行实验取平均，阴影是标准差。
import numpy as np
import matplotlib.pyplot as plt


def make_figure():
    rng = np.random.default_rng(7)
    cycles = np.arange(1, 201)
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    specs = [('Pristine LiFePO4', 'tab:blue', 162.0, 0.0011),
             ('C-coated LiFePO4', 'tab:red', 158.0, 0.00035)]
    for name, color, q0, k in specs:
        runs = np.array([q0 * np.exp(-k * cycles) + rng.normal(0, 1.2, cycles.size) for _ in range(3)])
        mean, std = runs.mean(0), runs.std(0) + 0.8
        ax.plot(cycles, mean, color=color, lw=1.2, label=name)
        ax.fill_between(cycles, mean - std, mean + std, color=color, alpha=0.2, lw=0)
    ax.set_xlabel('Cycle number')
    ax.set_ylabel('Discharge capacity (mAh g$^{-1}$)')
    ax.set_xlim(0, 200)
    ax.grid(True, lw=0.3, ls='--', color='0.6')
    ax.legend(loc='lower left')
    fig.tight_layout()
    return fig


if __name__ == '__main__':
    make_figure().savefig('preview.png', dpi=100)

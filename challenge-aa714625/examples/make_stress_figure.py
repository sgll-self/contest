"""Synthetic export stress fixture; no scientific measurements are represented."""
import numpy as np
import matplotlib.pyplot as plt


def make_figure():
    fig, ax = plt.subplots(figsize=(6.4, 4.8), dpi=100)
    x = np.linspace(-2, 2, 9)
    ax.errorbar(x, np.sin(x), yerr=0.12, capsize=3, lw=0.25, label=r"Observed $\alpha$")
    ax.scatter(x, np.cos(x), c=x, cmap="viridis", alpha=0.45, edgecolors="black", linewidths=0.2, rasterized=True)
    image = np.linspace(0, 1, 900 * 900).reshape(900, 900)
    rgba = plt.cm.magma(image)
    rgba[..., 3] = 0.22
    ax.imshow(rgba, extent=(-2, 2, -1.2, 1.2), origin="lower", aspect="auto", interpolation="bilinear")
    ax.set_title("Kinetic limit $\\Delta G^\\ddagger$ — μm²/s\nSecond line with β and −2")
    ax.set_xlabel(r"Time $t$ (min); $\bar{x}=0.5$")
    ax.set_ylabel("Concentration (µmol L⁻¹)")
    ax.tick_params(axis="x", labelrotation=25, width=0.2)
    ax.tick_params(axis="y", width=0.2)
    ax.grid(alpha=0.25, linewidth=0.15)
    ax.legend()
    fig.text(0.99, 0.01, "Synthetic stress fixture", ha="right", va="bottom", fontsize=8)
    return fig

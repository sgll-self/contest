"""Synthetic plotting input for local export tests; not an official case."""
import matplotlib.pyplot as plt


def make_figure():
    fig, ax = plt.subplots()
    x = [0, 1, 2, 3, 4, 5]
    y = [0.0, 0.8, 1.9, 3.1, 4.8, 7.2]
    ax.plot(x, y, "o-", color="#0072B2", linewidth=1.2, label="Observed")
    ax.set_xlabel("Time (min)")
    ax.set_ylabel("Concentration (µmol L⁻¹)")
    ax.set_title("Synthetic calibration series")
    ax.legend(frameon=False)
    ax.grid(axis="y", linestyle=":", alpha=0.4)
    return fig

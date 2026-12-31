"""Regenerate publication figures offline from the public, aggregated experiment tables."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
A, B, C, INK = "#24639B", "#008377", "#DA692F", "#142F49"
plt.rcParams.update(
    {
        "font.size": 10,
        "font.family": "DejaVu Sans",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#BACDD9",
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.labelcolor": INK,
        "axes.titlecolor": INK,
        "axes.titleweight": "bold",
        "axes.titlepad": 11,
    }
)


def pair(labels, a, b, metric, names, ax):
    x = np.arange(len(labels))
    for off, values, color, name in [(-0.19, a, A, names[0]), (0.19, b, B, names[1])]:
        bars = ax.bar(x + off, values, 0.35, label=name, color=color)
        ax.bar_label(bars, padding=3, fmt="%.2f", fontsize=9, color=INK)
    ax.set_xticks(x, labels)
    ax.set_ylabel(metric + "  (USD/share)")
    ax.set_ylim(0, 1.4 * max(max(a), max(b)))
    ax.legend(loc="upper center", ncol=2, frameon=False, fontsize=9)


def finish(fig, out, name):
    for ax in fig.axes:
        ax.grid(axis="y", color="#E0E9EF", lw=0.85)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=5)
    fig.tight_layout(w_pad=2.4)
    fig.savefig(out / (name + ".png"), dpi=175, bbox_inches="tight", pad_inches=0.1)
    plt.close(fig)


def build(src, out):
    out.mkdir(exist_ok=True, parents=True)
    base = pd.read_csv(src / "bsm_baseline.csv").set_index(["group", "model"])
    v = pd.read_csv(src / "validation.csv").set_index(["group", "model"])
    cho = pd.read_csv(src / "chooser.csv")
    fine = cho[cho.steps == cho.steps.max()]
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 3.1))
    for ax, metric in zip([left, right], ["mae", "rmse"]):
        values = [
            [base.loc[(g, m), metric] for m in ["bs5", "bs20", "bs60"]]
            for g in ["low_vix", "high_vix"]
        ]
        pair(
            ["5 days", "20 days", "60 days"],
            *values,
            metric.upper(),
            ["A   VIX < 30", "B   VIX >= 30"],
            ax,
        )
    finish(fig, out, "regime")
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 3.1))
    for ax, metric in zip([left, right], ["mae", "rmse"]):
        values = [
            [v.loc[(g, m), metric] for g in ["2027-06-17", "2027-12-17", "test"]]
            for m in ["bsm", "heston"]
        ]
        pair(
            ["Jun 2027", "Dec 2027", "Both"], *values, metric.upper(), ["A   BSM", "B   Heston"], ax
        )
    finish(fig, out, "holdout")
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.1))
    for ax, models, title in zip(
        axs,
        [["bsm", "heston"], ["bs_am120", "he_am120"]],
        ["European / continuous yield", "American / cash scenario"],
    ):
        values = [[v.loc[(g, m), "mae"] for g in ["call", "put", "test"]] for m in models]
        pair(["Calls", "Puts", "Both"], *values, "MAE", ["A   BSM", "B   Heston"], ax)
        ax.set_title(title, fontsize=11)
    finish(fig, out, "exercise")
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 3.35))
    for ax, k in [(left, 310), (right, 350)]:
        f = fine[fine.strike == k]
        for key, color, label, mark in [
            ("bsm", A, "A   BSM", "o"),
            ("heston", B, "B   Heston", "s"),
        ]:
            ax.plot(f.t1 * 12, f[key], marker=mark, color=color, label=label, lw=2, ms=4)
        ax.errorbar(
            f.t1 * 12, f.mc, yerr=1.96 * f.se, fmt=".", label="QE-M", color=C, capsize=3, zorder=4
        )
        ax.set_xticks([0, 3, 6, 9, 12])
        ax.set_title(f"Strike = {k} USD", fontsize=11)
        ax.set_xlabel("Month of choice")
        ax.set_ylabel("Price (USD/share)")
        ax.legend(frameon=False, loc="lower right", fontsize=9)
    finish(fig, out, "t1")
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 3.2))
    con = pd.read_csv(src / "contrasts.csv")
    for ax, col in [(left, "mae"), (right, "bias")]:
        f = con[con.metric == col]
        y = np.arange(4)[::-1]
        ax.axvline(0, lw=1, color="#9DB4C6", ls="--")
        for i, r in enumerate(f.itertuples()):
            color = A if i < 2 else B
            ax.plot([r.low, r.high], [y[i]] * 2, color=color, lw=2.5)
            ax.plot(r.difference, y[i], "o", color=color, ms=7)
        ax.set_yticks(y, ["High VIX", "Monthly only", "News shift", "Restricted"])
        ax.set_ylim(-0.6, 3.6)
        ax.set_xlabel("Difference (USD/share)")
        ax.set_title("Daily " + ("MAE" if col == "mae" else "signed error"), fontsize=11)
    finish(fig, out, "contrasts")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, default=ROOT / "deliverables/week_04")
    ap.add_argument("--out", type=Path, default=ROOT / "data/week_04")
    a = ap.parse_args()
    build(a.src, a.out)

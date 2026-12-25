"""Choice-date experiment and matched axes for Huang, Wang & Wan (2021), Figures 1–6.

Run from the repository root with python -m scripts.compare_week3.
Source files, license, crop bounds and graph read-off limitations are in ab/README.md.
"""
from dataclasses import replace
from math import exp, sqrt
from pathlib import Path
import argparse

import numpy as np
import pandas as pd

from scripts.chooser import direction, payoff, quote
from scripts.run_week3 import ROOT, HISTORY, load_config
from scripts.week3_validation import integrate

ARCHIVE = ROOT / "deliverables/week_03/ab"
# Plot domains inferred from the published curves. Steps are ours.
GRIDS = {3: ("sigma", 0.10, 0.90, 81), 4: ("strike", 50, 450, 401),
         5: ("rate", 0, 0.08, 81), 6: ("dividend", 0, 0.08, 81)}
MONTHS = 12
SEED = 20261224


def path_check(c, pairs=500_000, seed=SEED):
    """All decision dates observe the same monthly path and terminal stock price.

    One observation is the discounted mean of two antithetic payoffs.
    For delay effects, subtract the *same pair's* six-month value before taking SEs.
    """
    if pairs < 2 or c.maturity != 1:
        raise ValueError("Requires at least two pairs and a 12-month maturity")
    rng = np.random.default_rng(seed)
    month = np.arange(MONTHS + 1)
    t = month / MONTHS
    drift = c.rate - c.dividend - c.sigma**2 / 2
    levels = np.array([replace(c, choice=x).boundary for x in t])
    sums = np.zeros((2, 2, len(month)))
    for offset in range(0, pairs, 20_000):
        n = min(20_000, pairs - offset)
        shocks = rng.standard_normal((n, MONTHS))
        brownian = np.zeros((n, MONTHS + 1))
        brownian[:, 1:] = shocks.cumsum(axis=1) / sqrt(MONTHS)
        avg = np.zeros_like(brownian)
        for sign in (1, -1):
            s = c.spot * np.exp(drift * t + sign * c.sigma * brownian)
            choose_call = s >= levels  # No terminal information enters earlier choices.
            st = s[:, -1:]
            cash = np.where(choose_call, st - c.strike, c.strike - st)
            avg += 0.5 * exp(-c.rate) * np.maximum(cash, 0)
        for j, series in enumerate((avg, avg - avg[:, [6]])):
            sums[j, 0] += series.sum(axis=0)
            sums[j, 1] += (series**2).sum(axis=0)
    res = dict(month=month, paths=2 * pairs, seed=seed)
    for label, (total, squares) in zip(("mc", "gap_mc"), sums):
        mean = total / pairs
        se = np.sqrt(np.maximum(squares - total**2/pairs, 0) / ((pairs-1) * pairs))
        res.update({label: mean, label+"_se": se, label+"_low": mean-1.96*se,
                    label+"_high": mean+1.96*se})
    return pd.DataFrame(res)


def repeated_gaps(c, runs=20, pairs=50_000):
    """Independent seed streams for checking the paired differences a second way."""
    streams = np.random.SeedSequence(SEED + 1).spawn(runs)
    samples = []
    for i, child in enumerate(streams):
        seed = int(child.generate_state(1)[0])
        frame = path_check(c, pairs=pairs, seed=seed)
        frame["replicate"] = i + 1
        samples.append(frame[["replicate", "seed", "paths", "month", "mc", "gap_mc"]])
    return pd.concat(samples, ignore_index=True)


def choice_dates(c, pairs=500_000):
    """Change the selection date only. At both endpoints use payoff identities."""
    base = quote(replace(c, choice=0.5))["chooser"]
    rows = []
    for m in range(13):
        trial = replace(c, choice=m/12)
        v = quote(trial)
        if m == 0:
            check = max(v["call"], v["put"])
            fixed = v["call"] if c.spot >= c.strike else v["put"]
        elif m == 12:
            check = fixed = v["call"] + v["put"]
        else:
            value = integrate(trial, order=96)
            check, fixed = value["optimal"], value["paper"]
        rows.append(dict(month=m, choice=m/12, boundary=trial.boundary,
                         value=v["chooser"], gain_vs_now=v["flexibility"],
                         gain_vs_6m=v["chooser"]-base, check=check,
                         abs_error=abs(check-v["chooser"]), strike_rule=fixed,
                         rule_gap=check-fixed, at_151=direction(trial, 151)))
    frame = pd.DataFrame(rows).merge(path_check(c, pairs), on="month", validate="1:1")
    frame["monthly_increment"] = frame.value.diff()
    return frame


def figure_series(c):
    history = pd.read_csv(HISTORY/"features.csv", usecols=["date", "close"])
    daily = history[history.date.between("2020-01-02", "2021-09-02")].copy()
    x = np.arange(50, 411)
    payments = pd.DataFrame({"terminal": x, **{
        side.lower(): [payoff(c, side, s) for s in x] for side in ("CALL", "PUT")}})
    rows = []
    for fig, (name, start, end, size) in GRIDS.items():
        for level in np.linspace(start, end, size):
            v = quote(replace(c, **{name: level}))
            rows.append(dict(figure=fig, parameter=name, level=level, call=v["call"],
                             put=v["put"], chooser=v["chooser"]))
    return daily, payments, pd.DataFrame(rows)


def anchor_check(curves):
    """Translate approximate y pixel locations into values, keeping both series."""
    a = pd.read_csv(ARCHIVE/"anchors.csv")
    scale = a.top_usd / (a.zero_y - a.top_y)
    a["three_pixels"] = 3 * scale
    for side in ("call", "put"):
        a["read_"+side] = (a.zero_y - a[side+"_y"]) * scale
    b = curves.copy()
    b["level"] = b.level.round(10)
    df = a.merge(b, how="left", on=["figure", "level"], validate="1:1")
    if df.isnull().any().any():
        raise ValueError("Missing curve point")
    for side in ("call", "put"):
        df["delta_"+side] = df[side] - df["read_"+side]
    return df


def build(pairs=500_000, repeat_pairs=50_000):
    _, c = load_config()
    daily, payments, curves = figure_series(c)
    times = choice_dates(c, pairs)
    repeats = repeated_gaps(c, pairs=repeat_pairs)
    groups = repeats.groupby("month").gap_mc
    times["repeat_gap"] = groups.mean()
    times["repeat_se"] = groups.sem()
    if times.abs_error.max() > 1e-8 or times.rule_gap.min() < -1e-8:
        raise ArithmeticError("Failed decision-date cross-check")
    return {"t1": times, "t1_repeats": repeats, "fig1_daily": daily, "fig2_payoffs": payments,
            "fig3_6_curves": curves, "readings": anchor_check(curves)}


def plot(out, tables):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter
    from matplotlib.dates import DateFormatter

    colors = ("#db6326", "#e4aa0b")
    def style(ax):
        ax.grid(True, color="#dde5ea", lw=.75)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, labelcolor="#30465c", labelsize=9, pad=4)
        for spine in ax.spines.values():
            spine.set_color("#d6e1e7")

    def save(fig, name):
        fig.savefig(out/name, dpi=210, facecolor="white")
        plt.close(fig)

    # Same axis extents as the original figures, including unused margins.
    scale = {2: ((0, 500), (0, 300), 50, "Terminal stock price (USD)"),
             3: ((0, 1), (0, 60), 10, "Volatility"),
             4: ((0, 500), (-50, 350), 50, "Strike (USD)"),
             5: ((0, .10), (0, 30), 5, "Risk-free rate"),
             6: ((0, .10), (0, 25), 5, "Dividend yield")}
    for i in range(1, 7):
        fig, ax = plt.subplots(figsize=(5.0, 3.03))
        fig.subplots_adjust(left=.115, bottom=.235, top=.94, right=.944)
        style(ax)
        if i == 1:
            df = tables["fig1_daily"]
            x = pd.to_datetime(df.date)
            ax.plot(x, df.close, color="#275b92", lw=1.4)
            ax.set(ylim=(0, 180), xlim=(x.min(), x.max()), yticks=range(0,181,20))
            ax.xaxis.set_major_formatter(DateFormatter("%y-%m"))
            ax.set_xticks(x.iloc[[0, 62, 126, 189, 253, 315, 378, -1]])
            ax.set_xlabel("JPM close (USD)   /   YY-MM", fontsize=9)
        else:
            limits, yrange, step, xlabel = scale[i]
            ax.set(xlim=limits, ylim=yrange, yticks=np.arange(yrange[0], yrange[1]+1, step))
            ax.set_xticks(np.linspace(*limits,6))
            if i in (3,5,6):
                ax.xaxis.set_major_formatter(PercentFormatter(xmax=1,decimals=0))
            frames = tables["fig3_6_curves"]
            df = tables["fig2_payoffs"] if i == 2 else frames[frames.figure == i]
            for side, color in zip(("call","put"),colors):
                ax.plot(df.terminal if i==2 else df.level, df[side], lw=2.8, color=color,
                        label=side.title(), clip_on=False)
            if i == 2:
                from scripts.run_week3 import replay
                cfg, contract = load_config()
                sample = replay(contract, cfg)
                ax.scatter(sample.terminal_spot, sample.calculated_payoff, s=22,
                           facecolor="none", edgecolor="#174a66", lw=1.15,
                           label="Table 3", zorder=5, clip_on=False)
            ax.legend(loc="upper center", bbox_to_anchor=(.5,-.138), ncol=3,
                      frameon=False, fontsize=9, handlelength=1.8)
            ax.set_title(xlabel, fontsize=9, pad=4, color="#30465c")
            fig.subplots_adjust(top=.89, bottom=.219)
        save(fig, f"fig{i}.png")

    v = tables["t1"]
    fig, axes = plt.subplots(1,2,figsize=(10.0,3.25),layout="constrained")
    for ax in axes:
        style(ax)
        ax.set(xticks=range(0,13,2), xlabel="Decision month (T1)")
        ax.axvline(6, color="#7a94a6",ls="--",lw=1)
    ax=axes[0]
    ax.plot(v.month, v.value, color="#125c83",lw=2.1,label="BSM")
    ax.scatter(v.month,v.mc,color="#cb5722",s=16,zorder=3,label="Monte Carlo")
    ax.set(ylim=(17,36), title="Chooser price (USD)")
    ax.legend(frameon=False, loc="lower right",fontsize=9)
    for m,side in [(0,8),(3,8),(6,8),(9,8),(12,-15)]:
        ax.annotate(f"{v.value[m]:.2f}",(m,v.value[m]),xytext=(0,side),
                    textcoords="offset points",ha="center",fontsize=9)
    ax=axes[1]
    ax.bar(v.month[1:],v.monthly_increment[1:],
           color=["#248478" if i != 6 else "#cb5722" for i in range(1,13)])
    ax.set(ylim=(0,3.9),title="Value of one more month (USD)")
    for m in [1,3,6,9,12]:
        ax.text(m,v.monthly_increment[m]+.09,f"{v.monthly_increment[m]:.2f}",
                ha="center",fontsize=9)
    save(fig,"t1.png")


def export(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tables = build()
    for key, df in tables.items():
        df.to_csv(out/f"{key}.csv",index=False,float_format="%.15g")
    plot(out, tables)
    return tables


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT/"data/week_03/ab")
    args = parser.parse_args()
    result = export(args.out)
    t = result["t1"]
    print(t[["month","boundary","value","gain_vs_6m","mc","gap_mc","gap_mc_low","gap_mc_high"]].round(6).to_string(index=False))
    print("Max reference difference",t.abs_error.max())
    print("Rows:", {name:len(df) for name,df in result.items()})

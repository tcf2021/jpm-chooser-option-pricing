"""Build public summaries without redistributing the option chains; check them offline."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.panel_week4 import KEY
from scripts.run_week4 import ARCHIVE, ROOT, export


def summarize(x):
    if not len(x) or not np.isfinite(x[["bsm", "heston", "mid"]].values).all():
        raise ValueError("Invalid group")
    b, h = (x[col] - x.mid for col in ("bsm", "heston"))
    wins = h.abs() < b.abs()
    result = {
        "days": x.quote_date.nunique(),
        "quotes": len(x),
        "contracts": len(x.drop_duplicates(KEY[1:])),
        "wins": wins.sum(),
        "ties": (h.abs() == b.abs()).sum(),
    }
    for name, e in [("b", b), ("h", h)]:
        result[name + "_mae"] = e.abs().mean()
        result[name + "_rmse"] = np.sqrt(np.mean(e**2))
        result[name + "_bias"] = e.mean()
        result[name + "_inside"] = (
            (x["bsm" if name == "b" else "heston"] >= x.bid)
            & (x["bsm" if name == "b" else "heston"] <= x.ask)
        ).mean()
    return result


def blocks(values, seed=104, length=4, n=5000):
    # Circular blocks of successive observed dates, not individual contracts.
    x = np.asarray(values, dtype=float)
    if len(x) < length or length < 1 or not np.isfinite(x).all():
        raise ValueError("Not enough valid dates for a block")
    rng = np.random.default_rng(seed)
    pos = rng.integers(len(x), size=(n, (len(x) + length - 1) // length, 1))
    idx = ((pos + np.arange(length)) % len(x)).reshape(n, -1)[:, : len(x)]
    return np.quantile(x[idx].mean(axis=1), [0.025, 0.975])


def daily_stats(daily):
    rows = []
    for kind, d in daily.sort_values("quote_date").groupby("kind"):
        delta = d.b_mae - d.h_mae
        low, high = blocks(delta) if len(d) >= 4 else (np.nan, np.nan)
        rows.append(
            {
                "kind": kind,
                "days": len(d),
                "better": (delta > 0).sum(),
                "b": d.b_mae.mean(),
                "h": d.h_mae.mean(),
                "delta": delta.mean(),
                "low": low,
                "high": high,
                "median_gap": delta.median(),
            }
        )
    return pd.DataFrame(rows)


def publish(z, out):
    rows = []
    keys = pd.MultiIndex.from_frame(z[KEY])
    common = keys[z.kind == "weekly"].intersection(keys[z.kind == "lag7"])
    for k, g in z.groupby("kind"):
        if k != "long" and len(common):
            part = g.loc[pd.MultiIndex.from_frame(g[KEY]).isin(common)]
            rows.append(dict(kind=k, group="matched", **summarize(part)))
        rows.append(dict(kind=k, group="all", **summarize(g)))
        for group in [
            "option_type",
            g.quote_date.str[:4],
            g.bound.astype(str).map({"True": "bound", "False": "interior"}),
        ]:
            for label, v in g.groupby(group):
                rows.append(dict(kind=k, group=label, **summarize(v)))
        if k == "long":
            for label, v in g.groupby("expiration"):
                rows.append(dict(kind=k, group=label, **summarize(v)))
        else:
            for label, v in g.groupby(
                pd.cut(g.dte, [13, 21, 35, 60], labels=["14-21", "22-35", "36-60"]),
                observed=True,
            ):
                rows.append(dict(kind=k, group=label, **summarize(v)))
    daily = pd.DataFrame(
        [
            dict(kind=k, quote_date=t, **summarize(v))
            for (k, t), v in z.groupby(["kind", "quote_date"])
        ]
    )
    export(pd.DataFrame(rows), out, "summary")
    export(daily, out, "daily")
    export(daily_stats(daily), out, "uncertainty")
    # Public replay table contains model inputs and outputs only.
    export(z.drop(columns=["bid", "ask", "mid"]), out, "prices")
    print(pd.DataFrame(rows).query("group=='all'").to_string(index=False))


def audit(src):
    from scripts.panel_week4 import predict

    daily, summary, fits, prices, uncertainty, coverage = [
        pd.read_csv(src / (n + ".csv"))
        for n in ["daily", "summary", "fits", "prices", "uncertainty", "coverage"]
    ]
    if prices.duplicated(["kind"] + KEY).any() or set(prices) & {"mid", "bid", "ask"}:
        raise ValueError("Duplicate or private output")
    if fits.duplicated(["fit_date", "held"]).any():
        raise ValueError("Fit not unique")
    labels = {"lag7", "weekly", "long"}
    if set(prices.kind) != labels or daily.duplicated(["kind", "quote_date"]).any():
        raise ValueError("Missing comparison or repeated day")
    overlap = pd.MultiIndex.from_frame(
        prices.loc[prices.kind == "weekly", KEY]
    ).intersection(pd.MultiIndex.from_frame(prices.loc[prices.kind == "lag7", KEY]))
    if summary.loc[summary.group == "matched", "quotes"].tolist() != [len(overlap)] * 2:
        raise ValueError("Inconsistent matched sample")
    cached = {(f.fit_date, f.held): f for f in fits[fits.status == "ok"].itertuples()}
    checks = prices.assign(bid=0.0, ask=0.0, mid=0.0)
    diffs = []
    for (group, t, held), y in checks.groupby(["kind", "fit_date", "held"]):
        fit = cached[t, held]
        if (
            fit.n_train < 10
            or fit.n_exp < 2
            or (group != "lag7" and fit.n_hold != len(y))
        ):
            raise ValueError("Incomplete split")
        vals = predict(y, fit, group)[["bsm", "heston"]].to_numpy()
        diffs.append(np.abs(vals - y[["bsm", "heston"]].to_numpy()).max())
    if not np.isfinite(diffs).all() or max(diffs) > 1e-7:
        raise ValueError("Replay error exceeds 1e-7")
    pd.testing.assert_frame_equal(
        daily_stats(daily), uncertainty, atol=1e-10, rtol=1e-10
    )
    for k, g in daily.groupby("kind"):
        r = summary[(summary.kind == k) & (summary.group == "all")].iloc[0]
        p = prices[prices.kind == k]
        if (
            len(g) != r.days
            or len(p) != r.quotes
            or g.quotes.sum() != r.quotes
            or g.wins.sum() != r.wins
            or len(p.drop_duplicates(KEY[1:])) != r.contracts
        ):
            raise ValueError("Inconsistent counts")
        if k != "long" and coverage[k].sum() != r.quotes:
            raise ValueError("Missing test dates")
        for c in [
            "b_mae",
            "h_mae",
            "b_bias",
            "h_bias",
            "b_inside",
            "h_inside",
            "b_rmse",
            "h_rmse",
        ]:
            power = 2 if c.endswith("rmse") else 1
            np.testing.assert_allclose(
                np.average(g[c] ** power, weights=g.quotes), r[c] ** power, atol=1e-10
            )
    print(
        f"Verified {len(prices)} prices per model in {len(diffs)} groups; maximum difference {max(diffs):.3g}"
    )
    return max(diffs)


def plot(src, out):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    s = pd.read_csv(src / "summary.csv")
    palette = ["#24639B", "#008377"]
    plt.rcParams.update(
        {
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#CEDDE5",
            "text.color": "#15334B",
            "xtick.color": "#15334B",
            "ytick.color": "#15334B",
        }
    )
    fig, axes = plt.subplots(
        1, 2, figsize=(11, 3.25), sharey=True, layout="constrained"
    )
    both = s.loc[s.group.str.fullmatch(r"20\d\d") & s.kind.ne("long")]
    top = both[["b_mae", "h_mae"]].max().max()
    for j, (k, title) in enumerate(
        [
            ("weekly", "A    Held-out expiry"),
            ("lag7", "B    Parameters from 7 days earlier"),
        ]
    ):
        a = axes[j]
        data = both.loc[both.kind == k].sort_values("group")
        pos = np.arange(len(data))
        a.set_title(title, loc="left", weight="bold", pad=13)
        for m, l, x, c in [
            ("b_mae", "BSM", -0.18, palette[0]),
            ("h_mae", "Heston", 0.18, palette[1]),
        ]:
            bars = a.bar(pos + x, data[m], 0.34, label=l, color=c)
            a.bar_label(bars, fmt="%.2f", padding=3, fontsize=8)
        a.set_xticks(pos, data.group)
        a.set_axisbelow(True)
        a.grid(axis="y", color="#E6EDF2")
        a.yaxis.set_major_locator(MaxNLocator(5))
        a.set_ylim(0, top * 1.36)
        a.legend(frameon=False, ncol=2, loc="upper right")
    axes[0].set_ylabel("MAE (USD/share)")
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / "annual.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=ARCHIVE / "panel")
    ap.add_argument("--out", type=Path, default=ROOT / "data/panel")
    a = ap.parse_args()
    audit(a.src)
    plot(a.src, a.out)

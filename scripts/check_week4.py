"""Recompute public aggregate MAE/RMSE from daily sums; compare days, not iid quotes."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "data/week_04"


def contrast(rows, rng, label, a, b):
    # Each date counts once. Resample whole dates within each group.
    if a.empty or b.empty:
        raise ValueError("Missing group: " + label)
    for metric in ("mae", "bias"):
        av, bv = a[metric].to_numpy(), b[metric].to_numpy()
        diffs = rng.choice(av, size=(5000, len(a))).mean(axis=1) - rng.choice(
            bv, size=(5000, len(b))
        ).mean(axis=1)
        rows.append(
            dict(
                comparison=label,
                metric=metric,
                nA=len(a),
                nB=len(b),
                meanA=av.mean(),
                meanB=bv.mean(),
                difference=av.mean() - bv.mean(),
                low=np.quantile(diffs, 0.025),
                high=np.quantile(diffs, 0.975),
            )
        )


def validate(folder):
    daily = pd.read_csv(folder / "by_day.csv")
    panel = pd.read_csv(folder / "calendar.csv")
    baseline = pd.read_csv(folder / "bsm_baseline.csv")
    v = pd.read_csv(folder / "validation.csv")
    mesh = pd.read_csv(folder / "mesh.csv")
    if len(mesh) != mesh.drop_duplicates(["expiration", "strike", "option_type"]).shape[0]:
        raise ValueError("Duplicate legs")
    if mesh.groupby("expiration").split.nunique().max() != 1:
        raise ValueError("Expiry leakage")
    for model in ["bs5", "bs20", "bs60"]:
        d = daily.loc[daily.model == model]
        target = baseline.loc[(baseline.group == "all") & (baseline.model == model)].iloc[0]
        assert d.n.sum() == target.n == panel.kept.sum() and d.quote_date.nunique() == target.days
        np.testing.assert_allclose(
            (
                np.average(d.mae, weights=d.n),
                np.average(d.rmse**2, weights=d.n),
                np.average(d.bias, weights=d.n),
            ),
            (target.mae, target.rmse**2, target.bias),
        )
    for part in ["fit", "test"]:
        subset = mesh.loc[mesh.split == part]
        for m in ["bsm", "heston"]:
            w = v[v.model == m].set_index("group")
            sub = w.loc[subset.expiration.unique()]
            assert sub.n.sum() == len(subset) == w.loc[part, "n"]
            np.testing.assert_allclose(np.average(sub.mae, weights=sub.n), w.loc[part, "mae"])
            np.testing.assert_allclose(
                np.average(sub.rmse**2, weights=sub.n), w.loc[part, "rmse"] ** 2
            )
    d = daily[daily.model == "bs60"].merge(panel, validate="1:1", on="quote_date")
    cfg = json.loads((ROOT / "config/week_04.json").read_text())["history"]
    high, jump = d.vix_prev >= cfg["vix_cutoff"], d.jump >= cfg["jump_cutoff"]
    normal = d.base & ~jump
    same = d.quote_date.str[:4].isin(d.loc[jump, "quote_date"].str[:4])
    rows, rng = [], np.random.default_rng(401)
    contrast(rows, rng, "vix", d[high], d[~high])
    contrast(rows, rng, "vix_monthly", d[high & d.base], d[~high & d.base])
    contrast(rows, rng, "news", d[jump], d[normal])
    contrast(rows, rng, "news_low_same_years", d[jump & ~high], d[normal & ~high & same])
    return pd.DataFrame(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--folder", type=Path, default=DEFAULT)
    ap.add_argument("--out", type=Path, default=DEFAULT)
    args = ap.parse_args()
    frame = validate(args.folder)
    args.out.mkdir(exist_ok=True, parents=True)
    frame.to_csv(args.out / "contrasts.csv", index=False, float_format="%.14g")
    print(frame.round(4).to_string(index=False))

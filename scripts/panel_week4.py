"""JPM out-of-fold repricing. One QuantLib clock per worker process."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from math import log1p
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.fetch_panel import calendar
from scripts.heston_week4 import Parameters, clock, curves, evaluate, fit, qdate
from scripts.run_week4 import (
    ARCHIVE,
    CFG,
    DATA,
    HISTORY,
    ROOT,
    export,
    load_snapshot,
    screen,
    vanilla,
)

KEY = ["quote_date", "expiration", "strike", "option_type"]
PARAMS = list(Parameters.__annotations__)
PANEL = ARCHIVE / "panel"
EXTRA = ROOT / "data/extra"
OUT = ROOT / "data/panel"
DEFAULT_INPUT = EXTRA / "JPM_wednesdays.csv"


def history(raw):
    if not raw.quote_date.isin(calendar()).all():
        raise ValueError("Date not in weekly calendar")
    daily = pd.read_csv(HISTORY).rename(columns={"date": "quote_date"})
    daily = daily.loc[
        daily.window.eq(20), ["quote_date", "spot", "rate", "dividend", "rate_date"]
    ]
    d = raw.merge(daily, on="quote_date", how="left", validate="m:1")
    if not (d.rate_date < d.quote_date).all() or d.isna().any().any():
        raise ValueError("Inconsistent quote inputs")
    return screen(d, "history")


def snapshot():
    d, _ = screen(load_snapshot(DATA), "chain")
    d["rate"] = 2 * log1p(CFG["dgs1"] / 2)
    d["dividend"] = 4 * CFG["quarter"] / CFG["spot"]
    return d


def split(x, held):
    if x.quote_date.nunique() != 1 or x.duplicated(KEY).any():
        raise ValueError("One unique daily surface required")
    mask = x.expiration.eq(held)
    if held != "all" and not mask.any():
        raise ValueError("Missing expiry")
    return x.loc[~mask].copy(), x.loc[mask].copy()


def eligible(train):
    return len(train) >= 10 and train.expiration.nunique() >= 2


def fit_one(job):
    date, frame, cache = job
    market = frame.iloc[0]
    day = qdate(date)
    rows = []
    for held in ["all", *sorted(frame.expiration.unique())]:
        if date == CFG["asof"] and held == "all":
            continue
        train, test = split(frame, held)
        row = {
            "fit_date": date,
            "held": held,
            "n_train": len(train),
            "n_exp": train.expiration.nunique(),
            "n_hold": len(test),
            "min_train": train.dte.min(),
            "max_train": train.dte.max(),
        }
        if not eligible(train):
            rows.append(dict(**row, status="insufficient"))
            continue
        # Cache only completed fits. Hash training inputs, pricing code and versioned split.
        code = (ROOT / "scripts/heston_week4.py").read_bytes()
        digest = sha256(
            code + train.to_csv(index=False).encode() + str(held).encode()
        ).hexdigest()
        target = cache / (digest + ".json") if cache else None
        if target and target.exists():
            rows.append(json.loads(target.read_text()))
            continue
        try:
            with clock(day):
                sigma, p, attempts = fit(
                    train, day, market.spot, market.rate, market.dividend
                )
            best = min((a for a in attempts if a["success"]), key=lambda a: a["rmse"])
            v = np.array(list(asdict(p).values()))
            at_bound = bool(
                np.any(v <= np.array([0.0025, 0.05, 0.0025, 0.01, -0.98]) + 1e-5)
                or np.any(v >= np.array([0.5, 15, 0.5, 2.5, 0.95]) - 1e-5)
            )
            row.update(
                status="ok",
                sigma=sigma,
                **asdict(p),
                bound=at_bound,
                train_rmse=best["rmse"],
                start=best["start"],
                n_success=sum(int(a["success"]) for a in attempts),
            )
        except (ValueError, ArithmeticError, RuntimeError) as err:
            row.update(status="failed", message=str(err))
        if target and row["status"] == "ok":
            target.write_text(json.dumps(row, default=lambda x: x.item()))
        rows.append(row)
    return rows


def calibrate(rows, workers, cache=None):
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    jobs = [(k, v, cache) for k, v in rows.groupby("quote_date")]
    with ProcessPoolExecutor(workers) as pool:
        return pd.DataFrame(
            [item for group in pool.map(fit_one, jobs) for item in group]
        )


def predict(x, params, kind):
    if x.empty or x.quote_date.nunique() != 1 or x.duplicated(KEY).any():
        raise ValueError("Invalid valuation surface")
    d = x.iloc[0]
    if kind == "lag7":
        if params.held != "all" or pd.Timestamp(d.quote_date) - pd.Timestamp(
            params.fit_date
        ) != pd.Timedelta(days=7):
            raise ValueError("Exactly seven days required")
    elif (
        kind not in ("weekly", "long")
        or params.fit_date != d.quote_date
        or not x.expiration.eq(params.held).all()
    ):
        raise ValueError("Not the holdout slice")
    day = qdate(d.quote_date)
    # Do not expose the test prices to either pricing function.
    y = x[KEY + ["spot", "rate", "dividend", "dte"]].copy()
    y["bsm"] = vanilla(y, params.sigma)
    with clock(day):
        y["heston"] = evaluate(
            y,
            curves(day, d.spot, d.rate, d.dividend),
            Parameters(**{key: getattr(params, key) for key in PARAMS}),
            day,
        )
    if not np.isfinite(y[["bsm", "heston"]]).all().all():
        raise ArithmeticError("Nonfinite price")
    y["kind"], y["fit_date"], y["held"], y["bound"] = (
        kind,
        params.fit_date,
        params.held,
        params.bound,
    )
    y["n_train"] = params.n_train
    y["mid"], y["bid"], y["ask"] = x.mid, x.bid, x.ask
    return y


def score(x, fits):
    if fits.duplicated(["fit_date", "held"]).any():
        raise ValueError("Duplicate fit")
    days = dict(list(x.groupby("quote_date")))
    parts = []
    for row in fits.loc[fits.status == "ok"].itertuples():
        if row.held == "all":
            target = str((pd.Timestamp(row.fit_date) + pd.Timedelta(days=7)).date())
            if target not in days:
                continue
            y, kind = days[target], "lag7"
        else:
            train, y = split(days[row.fit_date], row.held)
            if len(train) != row.n_train or len(y) != row.n_hold:
                raise ValueError("Fold size mismatch")
            kind = "long" if row.fit_date == CFG["asof"] else "weekly"
        parts.append(predict(y, row, kind))
    z = pd.concat(parts, ignore_index=True)
    if z.duplicated(["kind"] + KEY).any():
        raise ValueError("Repeated test observation")
    return z.sort_values(["kind"] + KEY)


def full(source, out, workers, cache=None, frozen=None):
    if frozen is not None:
        expected = (frozen.parent / "panel.sha256").read_text().split()[0]
        if sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError("Panel differs from the frozen calibration sample")
    raw = pd.read_csv(source, dtype={"bid": float, "ask": float, "strike": float})
    weekly, flow = history(raw)
    snap = snapshot()
    cols = KEY + ["spot", "rate", "dividend", "dte", "bid", "ask", "mid"]
    panel = pd.concat([weekly[cols], snap[cols]], ignore_index=True)
    if frozen is None:
        fits = calibrate(panel, workers, cache)
    else:
        fits = pd.read_csv(frozen, float_precision="round_trip")
    z = score(panel, fits)
    stat = pd.DataFrame({"quote_date": calendar()})
    stat["raw"] = (
        stat.quote_date.map(raw.quote_date.value_counts()).fillna(0).astype(int)
    )
    stat["kept"] = (
        stat.quote_date.map(weekly.quote_date.value_counts()).fillna(0).astype(int)
    )
    stat["expiries"] = (
        stat.quote_date.map(weekly.groupby("quote_date").expiration.nunique())
        .fillna(0)
        .astype(int)
    )
    for k in ["weekly", "lag7"]:
        stat[k] = (
            stat.quote_date.map(z[z.kind == k].quote_date.value_counts())
            .fillna(0)
            .astype(int)
        )
    export(stat, out, "coverage")
    export(pd.DataFrame(flow), out, "screens")
    export(z, out / "private", "predictions")
    fits.to_csv(out / "fits.csv", index=False)
    (out / "panel.sha256").write_text(
        sha256(source.read_bytes()).hexdigest() + "  data/extra/JPM_wednesdays.csv\n"
    )
    from scripts.panel_summary import publish

    publish(z, out)
    print(fits.status.value_counts(), stat.sum(numeric_only=True))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--workers", type=int, default=3, choices=range(1, 9))
    ap.add_argument("--cache", type=Path)
    ap.add_argument(
        "--frozen", type=Path, help="Reuse the saved fit table on the same inputs"
    )
    a = ap.parse_args()
    full(a.source, a.out, a.workers, a.cache, a.frozen)

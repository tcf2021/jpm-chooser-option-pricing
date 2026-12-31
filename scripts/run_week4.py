"""Week 4: matched JPM quotes, expiry holdout, and a separate chooser experiment."""

import argparse
import hashlib
import json
from dataclasses import asdict
from math import exp, log1p, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.chooser import Contract, european, quote
from scripts.fetch_week4 import ROOT, events
from scripts.heston_week4 import (
    Parameters,
    clock,
    curves,
    evaluate,
    fd,
    fit,
    model,
    payoff_samples,
    qdate,
    qe_paths,
    reference,
)

ARCHIVE = ROOT / "deliverables/week_04"
DATA = ROOT / "data/options"
CFG = json.loads((ROOT / "config/week_04.json").read_text())
OUT = ROOT / "data/week_04"
HISTORY = ROOT / "deliverables/week_03/daily.csv"


def export(frame, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    frame.to_csv(folder / (name + ".csv"), index=False, float_format="%.14g")


def load_snapshot(folder):
    file = folder / CFG["snapshot"]
    if hashlib.sha256(file.read_bytes()).hexdigest() != CFG["snapshot_sha256"]:
        raise ValueError("Snapshot differs from config, check date, hash and market inputs")
    frame = pd.read_csv(file)
    frame["quote_date"] = CFG["asof"]
    for col in ["retrieved_utc", "underlying_quote_utc"]:
        if not pd.to_datetime(frame[col], utc=True).dt.strftime("%Y-%m-%d").eq(CFG["asof"]).all():
            raise ValueError(col + " not on configured date")
    if not (frame.currency.eq("USD") & frame.contractSize.eq("REGULAR")).all():
        raise ValueError("Nonstandard contract")
    frame["spot"] = frame.underlying_price
    return frame


def screen(raw, group):
    """Sequential waterfall. Rank by expiry/strike only after selecting OTM legs."""
    cfg = CFG[group]
    keys = ["quote_date", "expiration", "strike", "option_type"]
    x = raw.copy()
    if not (x.symbol.eq("JPM") & x.option_type.isin(["call", "put"])).all():
        raise ValueError("Unexpected symbol or side")
    for col in ["bid", "ask", "strike", "spot"]:
        x[col] = pd.to_numeric(x[col], errors="coerce")
    if x.duplicated(keys).any() or x[keys].isna().any().any():
        raise ValueError("Duplicate or missing contract key")
    x["dte"] = (pd.to_datetime(x.expiration) - pd.to_datetime(x.quote_date)).dt.days
    x["mid"] = (x.ask + x.bid) / 2
    x["rel_spread"] = (x.ask - x.bid) / x.mid.where(x.mid > 0)
    x["ks"] = x.strike / x.spot
    gates = [
        (
            "valid",
            x.bid.gt(0) & x.ask.ge(x.bid) & np.isfinite(x.ask) & x.spot.gt(0) & np.isfinite(x.spot),
        ),
        ("term", x.dte.between(*cfg["dte"])),
        ("moneyness", x.ks.between(*cfg["strike_spot"])),
        ("spread", x.rel_spread.le(cfg["relative_spread"])),
    ]
    if group == "chain":
        gates.append(
            ("liquidity", x.volume.ge(cfg["min_volume"]) & x.openInterest.ge(cfg["min_oi"]))
        )
    gates.append(("otm", np.where(x.option_type.eq("call"), x.strike >= x.spot, x.strike < x.spot)))
    keep = np.ones(len(x), bool)
    counts = [dict(source=group, stage="raw", n=len(x), removed=0)]
    for label, mask in gates:
        before = keep.sum()
        keep &= np.asarray(mask, dtype=bool)
        counts.append(dict(source=group, stage=label, n=keep.sum(), removed=before - keep.sum()))
    return x.loc[keep].sort_values(keys).reset_index(drop=True), counts


def metrics(x, models, **group):
    rows = []
    for name in models:
        residual = x[name] - x.mid
        if not np.isfinite(residual).all() or not len(x):
            raise ValueError("Bad comparison group")
        rows.append(
            dict(
                **group,
                model=name,
                n=len(x),
                days=x.quote_date.nunique(),
                bias=residual.mean(),
                mae=residual.abs().mean(),
                rmse=np.sqrt(np.mean(residual**2)),
                pct_mae=100 * np.mean(abs(residual) / x.spot),
                inside=((x[name] >= x.bid) & (x[name] <= x.ask)).mean(),
            )
        )
    return rows


def vanilla(x, sigma):
    return np.array(
        [
            european(row.spot, row.strike, row.dte / 365, row.rate, row.dividend, vol)[
                int(row.option_type == "put")
            ]
            for row, vol in zip(x.itertuples(), np.broadcast_to(sigma, (len(x),)))
        ]
    )


def state_groups(x):
    stress = x.vix_prev.ge(CFG["history"]["vix_cutoff"])
    jump = x.jump.ge(CFG["history"]["jump_cutoff"])
    # Calendar-only controls for news. Missing sentiment never counts as a zero.
    return dict(
        all=x,
        low_vix=x[~stress],
        high_vix=x[stress],
        news_jump=x[jump],
        base_no_jump=x[x.base & ~jump],
        base=x[x.base],
        base_low=x[x.base & ~stress],
        base_high=x[x.base & stress],
    )


def historical(folder, out):
    raw = pd.read_csv(folder / "JPM_history.csv")
    agenda = events()
    agenda["quote_date"] = agenda.pop("date").dt.strftime("%Y-%m-%d")
    daily = pd.read_csv(HISTORY).rename(columns={"date": "quote_date"})
    vols = daily.pivot(index="quote_date", columns="window", values="sigma").add_prefix("hv")
    info = daily[daily.window == 20][["quote_date", "spot", "rate", "dividend", "rate_date"]]
    agenda = agenda.merge(info, validate="1:1").join(vols, on="quote_date")
    if (
        not (agenda.rate_date < agenda.quote_date).all()
        or not raw.quote_date.isin(agenda.quote_date).all()
    ):
        raise ValueError("Historical date mismatch")
    x, counts = screen(raw.merge(agenda, on="quote_date", validate="m:1"), "history")
    # Last-day cross-check against the original independent archive.
    old = pd.read_csv(next(folder.glob("JPM_dolt_2024-12-31_*.csv")))
    keys = ["quote_date", "expiration", "strike", "option_type"]

    def sorted_quotes(frame):
        return frame.set_index(keys)[["bid", "ask"]].sort_index()

    pd.testing.assert_frame_equal(
        sorted_quotes(old), sorted_quotes(raw[raw.quote_date == "2024-12-31"]), check_dtype=False
    )
    names = ["bs5", "bs20", "bs60"]
    # Realized historical volatility is frozen on the quote date. Each leg
    # still uses its own strike, side and remaining ACT/365 time to expiration.
    for w in (5, 20, 60):
        x[f"bs{w}"] = vanilla(x, x[f"hv{w}"].values)
    export(x, out / "private", "historical_quotes")
    by_date, summary = [], []
    for date, g in x.groupby("quote_date"):
        by_date += metrics(g, names, quote_date=date)
    for k, g in state_groups(x).items():
        if len(g):
            summary += metrics(g, names, group=k)
    for year, g in x.groupby(x.quote_date.str[:4]):
        summary += metrics(g, names, group=year)
    agenda["raw"] = agenda.quote_date.map(raw.quote_date.value_counts()).fillna(0).astype(int)
    agenda["kept"] = agenda.quote_date.map(x.quote_date.value_counts()).fillna(0).astype(int)
    export(agenda, out, "calendar")
    export(pd.DataFrame(by_date), out, "by_day")
    export(pd.DataFrame(summary), out, "bsm_baseline")
    return counts


def current(folder, out):
    x, counts = screen(load_snapshot(folder), "chain")
    s, q = CFG["spot"], 4 * CFG["quarter"] / CFG["spot"]
    r = 2 * log1p(CFG["dgs1"] / 2)
    if not x.spot.eq(s).all() or CFG["rate_date"] >= CFG["asof"]:
        raise ValueError("Spot or rate date mismatch")
    x["rate"], x["dividend"] = r, q
    mask = x.expiration.isin(CFG["holdout"])
    if set(x.expiration[mask]) != set(CFG["holdout"]) or (~mask).sum() < 10:
        raise ValueError("Missing maturity")
    x["split"] = np.where(mask, "test", "fit")
    day = qdate(CFG["asof"])
    with clock(day):
        vol, p, starts = fit(x.loc[~mask], day, s, r, q)
        x["bsm"] = vanilla(x, vol)
        x["heston"] = evaluate(x, curves(day, s, r, q), p, day)
        export(pd.DataFrame(starts), out, "starts")
        par = dict(spot=s, rate=r, dividend=q, sigma=vol, **asdict(p))
        export(pd.DataFrame([par]), out, "parameters")
        # Evaluate the fixed parameters without re-estimating on test data.
        for g in [60, 120]:
            b, h = fd(x.loc[mask], day, s, r, CFG["quarter"], CFG["dividend_dates"], vol, p, g)
            x.loc[mask, "bs_am" + str(g)] = b
            x.loc[mask, "he_am" + str(g)] = h
    rows = []
    for key, group in (
        list(x.groupby("split"))
        + list(x.groupby("expiration"))
        + list(x[mask].groupby("option_type"))
    ):
        names = ["bsm", "heston"]
        if group.split.eq("test").all():
            names += ["bs_am60", "he_am60", "bs_am120", "he_am120"]
        rows += metrics(group, names, group=key)
    export(pd.DataFrame(rows), out, "validation")
    export(x, out / "private", "chains")
    diffs = []
    for err in ["bsm", "heston"]:
        for k, g in x.loc[mask].groupby("expiration"):
            flag = "bs" if err == "bsm" else "he"
            fine = g[flag + "_am120"]
            diffs.append(
                dict(
                    expiration=k,
                    model=err,
                    n=len(g),
                    change_mean=(fine - g[err]).mean(),
                    max_grid_diff=abs(fine - g[flag + "_am60"]).max(),
                )
            )
    export(pd.DataFrame(diffs), out, "fd_check")
    wins = []
    for a, b in [("bsm", "heston"), ("bs_am120", "he_am120")]:
        g = x[mask]
        diff = abs(g[a] - g.mid) - abs(g[b] - g.mid)
        wins.append(
            dict(
                A=a,
                B=b,
                A_closer=(diff < 0).sum(),
                B_closer=(diff > 0).sum(),
                ties=(diff == 0).sum(),
                mae_reduction=1 - abs(g[b] - g.mid).sum() / abs(g[a] - g.mid).sum(),
            )
        )
    export(pd.DataFrame(wins), out, "paired")
    # Model-only mesh for public replay. The dated raw chains stay in the private package.
    export(x[["expiration", "dte", "strike", "option_type", "split", "bsm", "heston"]], out, "mesh")
    return counts, par


def chooser(par, out):
    cfg = CFG["chooser"]
    s, r, q, vol = [par[k] for k in ("spot", "rate", "dividend", "sigma")]
    p = Parameters(**{k: par[k] for k in Parameters.__annotations__})
    m = model(curves(qdate(CFG["asof"]), s, r, q), p)
    trials = []
    for k in cfg["strikes"]:
        for t in cfg["fractions"]:
            c = Contract(s, k, r, q, vol, t, cfg["maturity"])
            bs = quote(c)["chooser"]
            h = reference(c, m)
            trials.append(
                (c, dict(strike=k, t1=t, boundary=c.boundary, bsm=bs, heston=h, gap=h - bs))
            )
    rows = []
    for idx, steps in enumerate(cfg["steps"]):
        n, seed = cfg["paths"], cfg["seed"] + idx
        levels = qe_paths(s, r, q, p, steps, n, seed)
        for c, info in trials:
            v, call_share = payoff_samples(levels, c)
            mean, se = v.mean(), v.std(ddof=1) / sqrt(n)
            rows.append(
                dict(
                    **info,
                    steps=steps,
                    paths=n,
                    seed=seed,
                    mc=mean,
                    se=se,
                    low=mean - 1.96 * se,
                    high=mean + 1.96 * se,
                    mc_error=mean - info["heston"],
                    call_share=call_share,
                    discounted_stock=levels[-1].mean() * exp(-r),
                    stock_target=s * exp(-q),
                )
            )
    export(pd.DataFrame(rows), out, "chooser")


def replay(out):
    """No external market data required. Reprice the public grid then simulate the chooser."""
    par = pd.read_csv(ARCHIVE / "parameters.csv").iloc[0].to_dict()
    p = Parameters(**{k: par[k] for k in Parameters.__annotations__})
    mesh = pd.read_csv(ARCHIVE / "mesh.csv").assign(
        spot=par["spot"], rate=par["rate"], dividend=par["dividend"]
    )
    day = qdate(CFG["asof"])
    with clock(day):
        assert np.allclose(mesh.bsm, vanilla(mesh, par["sigma"]), atol=1e-8, rtol=0)
        calc = evaluate(mesh, curves(day, par["spot"], par["rate"], par["dividend"]), p, day)
        np.testing.assert_allclose(mesh.heston, calc, atol=1e-8, rtol=0)
    chooser(par, out)
    pd.testing.assert_frame_equal(
        pd.read_csv(out / "chooser.csv"), pd.read_csv(ARCHIVE / "chooser.csv"), rtol=1e-7, atol=1e-7
    )
    print("Repriced", len(mesh), "vanillas and verified 75 chooser scenarios.")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inputs", type=Path, default=DATA)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--mode", choices=["full", "replay", "snapshot", "history"], default="replay")
    args = ap.parse_args()
    out = args.out
    if args.mode == "replay":
        replay(out)
        return
    if args.mode in ("snapshot", "full"):
        counts, par = current(args.inputs, out)
        export(pd.DataFrame(counts), out, "screen_chain")
        print(par, flush=True)
        chooser(par, out)
    if args.mode in ("history", "full"):
        counts = historical(args.inputs, out)
        export(pd.DataFrame(counts), out, "screen_history")
    print(out)


if __name__ == "__main__":
    main()

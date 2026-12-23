"""Rebuild the Week 3 paper comparisons and historical scenarios from the repo root."""
import argparse
import json
from dataclasses import asdict, replace
from math import log1p, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.chooser import Contract, direction, european, payoff, quote
from scripts.week3_validation import integrate, simulate

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/week_03.json"
HISTORY = ROOT / "deliverables/week_02"


def load_config(path=CONFIG):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    return cfg, Contract(**cfg["contract"])


def replay(c, cfg):
    rows = []
    for index, (s1, s2, published, amount) in enumerate(cfg["table3"], 1):
        side = direction(c, s1, "paper")
        optimal = direction(c, s1)
        paid = payoff(c, side, s2)
        rows.append(dict(row=index, choice_spot=s1, terminal_spot=s2,
                         reported_side=published, paper_side=side, optimal_side=optimal,
                         reported_payoff=amount, calculated_payoff=round(paid, 2),
                         error_cents=round(100 * paid) - round(100 * amount),
                         side_match=side == published))
    return pd.DataFrame(rows)


def decisions(c, spots):
    rows = []
    for s in sorted(set(spots + [c.boundary])):
        call, put = european(s, c.strike, c.remaining, c.rate, c.dividend, c.sigma)
        rows.append(dict(choice_spot=s, call=call, put=put, difference=call - put,
                         paper_side=direction(c, s, "paper"), optimal_side=direction(c, s)))
    return pd.DataFrame(rows)


def sensitivity(c, grid):
    rows = []
    for name, levels in grid.items():
        for value in levels:
            trial = replace(c, **{name: value})
            rows.append(dict(parameter=name, level=value, **quote(trial)))
    return pd.DataFrame(rows)


def history_inputs(c, cfg, archive=HISTORY):
    """Require a common calendar for all vol windows. No forward observation is used."""
    if c.maturity != 1.0:
        raise ValueError("The archived DGS1 proxy is for a one-year maturity")
    panel = pd.read_csv(archive / "features.csv", parse_dates=["date", "rate_source_date"])
    divs = pd.read_csv(archive / "inputs/dividends.csv", parse_dates=["ex_date"])
    for dates in (panel.date, divs.ex_date):
        if dates.isna().any() or not dates.is_monotonic_increasing or not dates.is_unique:
            raise ValueError("Dates must be present, unique and increasing")
    # A dividend starts contributing on its ex-date, never on an earlier row.
    divs["cash4"] = divs.dividend_usd.rolling(4).sum()
    data = pd.merge_asof(panel, divs[["ex_date", "cash4"]], left_on="date",
                         right_on="ex_date", direction="backward")
    windows = cfg["history"]["windows"]
    eligible = data.dropna(subset=["close", "rate_decimal", "cash4"] +
                           [f"vol_{w}d" for w in windows])
    if eligible.empty or not (eligible.rate_source_date < eligible.date).all():
        raise ValueError("Missing historical observations or non-lagged rate")
    rows = []
    for row in eligible.itertuples():
        rate = 2 * log1p(row.rate_decimal / 2)
        for window in windows:
            contract = replace(c, spot=row.close, rate=rate, dividend=row.cash4 / row.close,
                               sigma=getattr(row, f"vol_{window}d"))
            rows.append((row.date.date().isoformat(), window, row.rate_source_date.date().isoformat(),
                         row.rate_decimal, row.ex_date.date().isoformat(), row.cash4, contract))
    return rows


def daily_prices(inputs):
    return pd.DataFrame([dict(date=d, window=w, rate_date=rd, dgs1=y,
                              last_ex_date=ex, cash4=cash, **asdict(c), **quote(c))
                         for d, w, rd, y, ex, cash, c in inputs])


def crosscheck(c, inputs, dates):
    cases = [("table2", 0, c)] + [(d, w, contract) for d, w, *_, contract in inputs if d in dates]
    if set(dates) - {d for d, _, _ in cases}:
        raise ValueError("Missing one or more requested dates")
    rows = []
    for name, window, trial in cases:
        prices = quote(trial)
        previous, current = integrate(trial, 64), integrate(trial, 96)
        rows.append(dict(case=name, window=window, **asdict(trial), **prices,
                         integral_64=previous["optimal"], integral_96=current["optimal"],
                         abs_error=abs(current["optimal"] - prices["chooser"]),
                         paper_policy=current["paper"],
                         policy_gain=current["optimal"] - current["paper"]))
    return pd.DataFrame(rows)


def same_date_bridge(c, inputs, cfg):
    """Sequentially substitute the observed inputs on the paper valuation date."""
    date = cfg["valuation_date"]
    hist = next(contract for d, *_, contract in inputs if d == date)
    panel = pd.read_csv(HISTORY / "features.csv", index_col="date")
    returns = panel.loc[:date, "log_ret_1d"].tail(252)
    if returns.count() != 252:
        raise ValueError("Need 252 observed log returns")
    trials = [("paper", c)]
    for name, value in (("spot", hist.spot), ("rate", hist.rate), ("dividend", hist.dividend),
                        ("sigma_252", returns.std(ddof=1) * sqrt(252))):
        field = "sigma" if name == "sigma_252" else name
        trials.append((name, replace(trials[-1][1], **{field: value})))
    df = pd.DataFrame([dict(step=label, **asdict(item), **quote(item)) for label, item in trials])
    df["change"] = df.chooser.diff().fillna(0)
    return df


def generate(cfg, c):
    inputs = history_inputs(c, cfg)
    comparison = crosscheck(c, inputs, cfg["history"]["dates"])
    if comparison.abs_error.max() > 1e-8 or comparison.policy_gain.min() < -1e-8:
        raise ArithmeticError("Quadrature check failed; inspect the parameter range")
    scenarios = pd.DataFrame(simulate(c, **cfg["simulation"]))
    row = comparison.iloc[0]
    benchmarks = {"optimal": row.chooser, "paper": row.paper_policy,
                  "paired_gap": row.policy_gain}
    scenarios["reference"] = scenarios.rule.map(benchmarks)
    scenarios["signed_error"] = scenarios.estimate - scenarios.reference
    return {"input_bridge": same_date_bridge(c, inputs, cfg),
            "paper_replay": replay(c, cfg), "decisions": decisions(c, cfg["choice_spots"]),
            "valuation": comparison, "simulation": scenarios,
            "sensitivity": sensitivity(c, cfg["sensitivity"]), "daily": daily_prices(inputs)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--out", type=Path, default=ROOT / "data/week_03")
    args = parser.parse_args()
    cfg, contract = load_config(args.config)
    tables = generate(cfg, contract)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(args.out / f"{name}.csv", index=False, float_format="%.15g")
    comp, replayed = tables["valuation"], tables["paper_replay"]
    matched = replayed.side_match & replayed.error_cents.eq(0)
    print(f"Table 3 matched: {matched.sum()}/{len(matched)}")
    print(f"Table 2 inputs: chooser={comp.iloc[0].chooser:.8f}, K-rule={comp.iloc[0].paper_policy:.8f}")
    print(f"Max integration difference: {comp.abs_error.max():.3g} USD; history: {len(tables['daily'])} quotes")


if __name__ == "__main__":
    main()

"""Weekly JPM panel, sampled independently of prices and volatility."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from scripts.fetch_week4 import ROOT, fetch


def calendar():
    daily = pd.read_csv(ROOT / "deliverables/week_03/daily.csv")
    t = daily.loc[daily.window.eq(20), "date"]
    return t[
        t.between("2020-01-01", "2024-12-31") & pd.to_datetime(t).dt.weekday.eq(2)
    ].tolist()


def download(dest, workers):
    cache = dest / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    dates = calendar()
    groups = []
    for year in range(2024, 2019, -1):
        days = [d for d in dates if d.startswith(str(year))]
        groups += [days[i : i + 5] for i in range(0, len(days), 5)]
    print(len(dates), "Wednesdays", len(groups), "batches", flush=True)
    with ThreadPoolExecutor(workers) as pool:
        parts = list(pool.map(lambda g: fetch(g, cache), groups))
    d = pd.DataFrame([row for part in parts for row in part])
    d = d.rename(columns={"date": "quote_date", "call_put": "option_type"})
    d["option_type"] = d.option_type.str.lower()
    d["symbol"] = "JPM"
    keys = ["quote_date", "expiration", "strike", "option_type"]
    if d.duplicated(keys).any() or not d.quote_date.isin(dates).all():
        raise ValueError("Unexpected or duplicate quote")
    d.sort_values(keys).to_csv(dest / "JPM_wednesdays.csv", index=False)
    print(len(d), "rows,", d.quote_date.nunique(), "observed dates")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "data/extra")
    ap.add_argument("--workers", type=int, choices=[1, 2, 3], default=3)
    args = ap.parse_args()
    download(args.out, args.workers)

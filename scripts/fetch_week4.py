"""Rebuild the historical JPM sample. No keys required. Archive each SQL response locally."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
URL = "https://www.dolthub.com/api/v1alpha1/post-no-preference/options/master"


def events():
    threshold = json.loads((ROOT / "config/week_04.json").read_text())["history"]["jump_cutoff"]
    dates = pd.read_csv(ROOT / "deliverables/week_02/features.csv", parse_dates=["date"])
    # Compare consecutive observed releases. Missing news is not neutral news.
    news = dates.news_sentiment.dropna().diff().abs()
    dates["jump"] = news.reindex(dates.index)
    d = dates.loc[dates.date.between("2019-01-01", "2024-12-31")].copy()
    d["base"] = ~d.date.dt.to_period("M").duplicated()
    stress = d.vix_prev.ge(40)
    d["stress"] = stress & ~d.date.where(stress).dt.to_period("W").duplicated()
    d["extra"] = d.date.eq("2024-12-31")
    return d.loc[
        d.base | d.stress | d.extra | d.jump.ge(threshold),
        ["date", "base", "stress", "extra", "jump", "vix_prev", "news_sentiment"],
    ]


def fetch(batch, dest):
    dates = ",".join("'" + d + "'" for d in batch)
    query = (
        "SELECT date, expiration, strike, call_put, bid, ask FROM option_chain "
        f"WHERE date IN ({dates}) AND act_symbol = 'JPM' "
        "ORDER BY date, expiration, strike, call_put LIMIT 1000"
    )
    path = dest / (batch[0] + ".json")
    if not path.exists():
        for trial in range(3):
            try:
                r = requests.get(URL, params={"q": query}, timeout=(12, 105))
                r.raise_for_status()
                data = r.json()
                if data.get("query_execution_status") != "Success":
                    raise ValueError(str(data.get("query_execution_message")))
                if data.get("sql_query") != query:
                    raise ValueError("Query mismatch")
                path.write_bytes(r.content)
                break
            except (requests.RequestException, ValueError) as err:
                print(batch[0], trial, err, flush=True)
                if trial == 2:
                    raise
                time.sleep(2**trial)
    data = json.loads(path.read_bytes())
    if data["sql_query"] != query:
        raise ValueError(f"Different sample in cache {path}")
    rows = data["rows"]
    if len(rows) >= 1000:
        if len(batch) == 1:
            raise ValueError("Source row limit reached")
        # Do not reuse the parent query under its first child's name.
        subdir = dest / "smaller"
        subdir.mkdir(exist_ok=True)
        n = len(batch) // 2
        return fetch(batch[:n], subdir) + fetch(batch[n:], subdir)
    if not all(row["date"] in batch for row in rows):
        raise ValueError("Unrequested date")
    print(batch[0], len(batch), len(rows), flush=True)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "data/options")
    ap.add_argument("--workers", type=int, choices=[1, 2, 3], default=2)
    args = ap.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    cache = args.out / ("dolt_cache_" + stamp)
    cache.mkdir(parents=True, exist_ok=True)
    dates = events().date.dt.strftime("%Y-%m-%d").tolist()
    batches = [dates[i : i + 5] for i in range(0, len(dates), 5)]
    with ThreadPoolExecutor(args.workers) as pool:
        result = list(pool.map(lambda b: fetch(b, cache), batches))
    d = pd.DataFrame([x for batch in result for x in batch])
    d = d.rename(columns={"date": "quote_date", "call_put": "option_type"})
    d["option_type"] = d.option_type.str.lower()
    d["symbol"] = "JPM"
    if d.duplicated(["quote_date", "expiration", "strike", "option_type"]).any():
        raise ValueError("Duplicate contract")
    print(len(dates), "requested", d.quote_date.nunique(), "observed", len(d), "rows")
    d.to_csv(args.out / "JPM_history.csv", index=False)


if __name__ == "__main__":
    main()

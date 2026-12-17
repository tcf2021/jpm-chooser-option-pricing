"""Build one end-of-session feature row per JPM trading day from archived inputs."""
import argparse
import os
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "deliverables/week_01/data"
INPUTS = ROOT / "deliverables/week_02/inputs"
FEATURES = [
    "ret_1d", "log_ret_1d", "ret_5d", "ret_20d", "vol_5d", "vol_20d", "vol_60d",
    "intraday_range", "volume_ratio_20d", "drawdown_60d", "vix_prev",
    "corr_vix_20d", "corr_vix_60d", "rate_decimal", "rate_mom_5d_bp",
    "rate_mom_20d_bp", "div_growth_yoy", "news_count", "news_sentiment",
]


def read_series(path, date_column="date"):
    data = pd.read_csv(path)
    data[date_column] = pd.to_datetime(data[date_column], format="%Y-%m-%d", errors="raise")
    if data.empty or data[date_column].isna().any():
        raise ValueError(f"{path}: empty table or missing date")
    return data.set_index(date_column, verify_integrity=True).sort_index()


def read_market(archive):
    manifest = pd.read_csv(archive / "manifest.csv").set_index("dataset", verify_integrity=True)
    tables = {}
    for name in ("jpm", "dgs1", "vixcls"):
        spec = manifest.loc[name]
        frame = read_series(archive / spec.path)
        field = "close" if name == "jpm" else "value"
        if len(frame) != spec.rows or frame[field].count() != spec.valid:
            raise ValueError(f"{name}: row count differs from manifest")
        tables[name] = frame

    daily = tables["jpm"]
    prices = daily[["open", "high", "low", "close", "adj_close"]]
    if not np.isfinite(prices).all().all() or (prices <= 0).any().any():
        raise ValueError("JPM: missing, nonfinite or nonpositive price")
    if (daily.high < prices[["open", "low", "close"]].max(axis=1)).any() or (
        daily.low > prices[["open", "high", "close"]].min(axis=1)
    ).any():
        raise ValueError("JPM: invalid OHLC range")
    if not np.isfinite(daily.volume).all() or (daily.volume < 0).any():
        raise ValueError("JPM: invalid volume")
    daily["dgs1_raw_pct"] = tables["dgs1"].value
    daily["vix_raw"] = tables["vixcls"].value
    return daily


def market_features(daily):
    price = daily.adj_close
    daily["ret_1d"] = price.pct_change(fill_method=None)
    daily["log_ret_1d"] = np.log(price).diff()
    for days in (5, 20):
        daily[f"ret_{days}d"] = price.pct_change(days, fill_method=None)
    for days in (5, 20, 60):
        daily[f"vol_{days}d"] = daily.log_ret_1d.rolling(days).std(ddof=1) * np.sqrt(252)
    daily["intraday_range"] = (daily.high - daily.low) / daily.close
    volume_base = daily.volume.shift().rolling(20).mean()
    daily["volume_ratio_20d"] = daily.volume / volume_base.replace(0, np.nan)
    daily["drawdown_60d"] = price / price.rolling(60).max() - 1

    # FRED supplies observation dates, not historically verified publication timestamps.
    # Use only previous sessions for model inputs and keep the observation date for audits.
    rate = daily.dgs1_raw_pct
    source = daily.index.to_series().where(rate.notna()).ffill(limit=3)
    daily["rate_filled"] = rate.isna() & source.notna()
    daily["dgs1_filled_pct"] = rate.ffill(limit=3)
    daily["rate_source_date"] = source.shift()
    daily["rate_decimal"] = daily.dgs1_filled_pct.shift() / 100
    daily["vix_prev"] = daily.vix_raw.shift()
    vix_change = daily.vix_prev.pct_change(fill_method=None)
    for days in (20, 60):
        daily[f"corr_vix_{days}d"] = daily.ret_1d.shift().rolling(days).corr(vix_change)
    for days in (5, 20):
        daily[f"rate_mom_{days}d_bp"] = daily.rate_decimal.diff(days) * 10000

    history = daily.ret_1d.shift().rolling(252, min_periods=60)
    q1, q3 = history.quantile(.25), history.quantile(.75)
    spread = q3 - q1
    daily["iqr_low"] = q1 - 1.5 * spread
    daily["iqr_high"] = q3 + 1.5 * spread
    daily["iqr_flag"] = (~daily.ret_1d.between(daily.iqr_low, daily.iqr_high)).astype("Int8")
    daily.loc[q1.isna(), "iqr_flag"] = pd.NA


def dividend_features(daily, path):
    cash = read_series(path, "ex_date").dividend_usd
    quarters = cash.index.to_period("Q")
    if quarters.has_duplicates or not np.isfinite(cash).all() or (cash <= 0).any():
        raise ValueError("Expected one positive dividend per observed quarter")
    prior_year = pd.Series(cash.to_numpy(), index=quarters).reindex(quarters - 4)
    growth = cash / prior_year.to_numpy() - 1
    daily["div_ex_date"] = cash.index.to_series().reindex(daily.index, method="ffill")
    daily["dividend_usd"] = cash.reindex(daily.index, method="ffill")
    daily["div_growth_yoy"] = growth.reindex(daily.index, method="ffill")


def news_features(daily, path):
    news = pd.read_csv(path)
    if news.url.isna().any() or news.url.duplicated().any():
        raise ValueError("Missing or duplicate release URL")
    dates = pd.to_datetime(news.published_date, format="%Y-%m-%d", errors="raise")
    counts = news[["positive_hits", "negative_hits"]]
    if dates.isna().any() or not np.isfinite(counts).all().all() or (counts < 0).any().any():
        raise ValueError("Invalid publication date or term counts")
    # Only the publication day is known. Even a weekday release enters one session later.
    locations = daily.index.searchsorted(dates, side="right")
    valid = (locations < len(daily)) & (dates >= daily.index[0])
    score = (1 + news.positive_hits) / (2 + news.positive_hits + news.negative_hits)
    scores = score[valid].groupby(daily.index[locations[valid]])
    daily["news_count"] = scores.size().reindex(daily.index, fill_value=0)
    daily["news_sentiment"] = scores.mean().reindex(daily.index)


def build(archive=ARCHIVE, inputs=INPUTS):
    daily = read_market(archive)
    market_features(daily)
    dividend_features(daily, inputs / "dividends.csv")
    news_features(daily, inputs / "news.csv")
    if np.isinf(daily[FEATURES]).any().any():
        raise ValueError("Nonfinite feature")
    return daily


def save(daily, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / output.name
        daily.to_csv(staged, float_format="%.12g", date_format="%Y-%m-%d")
        os.replace(staged, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--inputs", type=Path, default=INPUTS)
    parser.add_argument("--out", type=Path, default=ROOT / "data/week_02/features.csv")
    args = parser.parse_args()
    daily = build(args.archive, args.inputs)
    save(daily, args.out)
    print(f"{len(daily)} sessions, {len(FEATURES)} features, {daily.rate_filled.sum()} rate fills, "
          f"{daily.iqr_flag.sum()} IQR flags, {daily.news_count.sum()} releases")


if __name__ == "__main__":
    main()

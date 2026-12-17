"""Audit the saved research panel against the Week 1 archive."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from prepare_week2 import ARCHIVE, FEATURES, INPUTS, read_market, read_series, save


def check(path):
    df = read_series(path)
    raw = read_market(ARCHIVE)
    if not raw.index.equals(df.index):
        raise ValueError("JPM calendar mismatch")
    np.testing.assert_allclose(df[raw.columns], raw, rtol=1e-10, equal_nan=True)
    if np.isinf(df[FEATURES]).any().any():
        raise ValueError("Infinite feature value")
    if df.rate_filled.sum() != 13 or df.iqr_flag.sum() != 96:
        raise ValueError("Fixed 2018-2024 audit counts changed")
    for name in ("rate_source_date", "div_ex_date"):
        dates = pd.to_datetime(df[name])
        if (dates > df.index).any() or (name == "rate_source_date" and (dates == df.index).any()):
            raise ValueError(f"Invalid as-of date for {name}")
    expected_rate = raw.dgs1_raw_pct.ffill(limit=3)
    np.testing.assert_allclose(df.rate_decimal * 100, expected_rate.shift(), equal_nan=True)
    np.testing.assert_allclose(df.ret_1d, raw.adj_close / raw.adj_close.shift() - 1, equal_nan=True)
    if not df.news_sentiment.dropna().between(0, 1).all():
        raise ValueError("Sentiment must be in [0, 1]")
    if not df.news_sentiment.isna().equals(df.news_count.eq(0)):
        raise ValueError("Invalid mapping of days without news")
    events = pd.read_csv(INPUTS / "news.csv", parse_dates=["published_date"])
    in_range = events.published_date.between(df.index.min(), df.index.max(), inclusive="left")
    if df.news_count.sum() != in_range.sum():
        raise ValueError("Release count mismatch")

    flagged = df.loc[df.iqr_flag == 1, ["close", "adj_close", "ret_1d", "iqr_low", "iqr_high"]].copy()
    flagged["close_return"] = raw.close.pct_change(fill_method=None)
    flagged["abs_close_ge_10pct"] = flagged.close_return.abs() >= .1
    flagged["return_gap_bp"] = (flagged.ret_1d - flagged.close_return) * 10000
    flagged["ex_dividend"] = flagged.index.isin(pd.to_datetime(df.div_ex_date.dropna()))
    prior_flags = read_series(ARCHIVE.parent / "checks/large_close_moves.csv")
    if not prior_flags.index.isin(flagged.index).all():
        raise ValueError("A Week 1 large move needs further review")
    fills = df.loc[df.rate_filled, ["dgs1_raw_pct", "dgs1_filled_pct"]].copy()
    fills["filled_from"] = raw.index.to_series().where(raw.dgs1_raw_pct.notna()).ffill(limit=3)
    save(flagged, path.with_name("iqr_review.csv"))
    save(fills, path.with_name("rate_fills.csv"))
    coverage = df[FEATURES].agg(["count", "min", "max"]).T.rename_axis("feature")
    coverage["missing"] = len(df) - coverage["count"]
    save(coverage, path.with_name("feature_coverage.csv"))
    print(f"{len(df)} rows verified, {len(flagged)} flags, "
          f"{flagged.abs_close_ge_10pct.sum()} large raw moves flagged, {len(fills)} rate fills")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", type=Path, default=Path("data/week_02/features.csv"))
    check(parser.parse_args().features)

"""Audit a Week 1 data snapshot against the XNYS session calendar."""
import argparse
from pathlib import Path

import exchange_calendars as xc
import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("checks"))
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    manifest = pd.read_csv(args.data / "manifest.csv").set_index("dataset")
    frames = {n: pd.read_csv(args.data / manifest.at[n, "path"]).set_index("date").sort_index()
              for n in ("jpm", "dgs1", "vixcls")}
    sessions = xc.get_calendar("XNYS").sessions_in_range("2018-01-01", "2024-12-31").strftime("%Y-%m-%d")
    annual, issues = [], []
    for name, f in frames.items():
        col = "close" if name == "jpm" else "value"
        for year, group in f.groupby(f.index.str[:4]):
            annual.append(dict(dataset=name, year=year, rows=len(group), valid=int(group[col].count()),
                               missing=int(group[col].isna().sum()), duplicate_dates=int(group.index.duplicated().sum())))
        for day in f.index[f[col].isna()]:
            issues.append((name, day, "source_blank_on_equity_session" if day in sessions else "source_blank_outside_equity_sessions"))
        for day in sessions.difference(f.index):
            issues.append((name, day, "equity_session_absent_from_source"))
        for day in f.index[f[col].notna()].difference(sessions):
            issues.append((name, day, "valid_value_outside_equity_sessions"))
    pd.DataFrame(annual).to_csv(args.out / "annual_coverage.csv", index=False)
    pd.DataFrame(issues, columns=["dataset","date","observation_status"]).sort_values(["date","dataset"]).to_csv(args.out / "calendar_and_missing.csv",index=False)
    jpm = frames["jpm"]
    bad_prices = ((jpm[["open","high","low","close","adj_close"]] <= 0).any(axis=1)
                  | (jpm.high < jpm[["low","open","close"]].max(axis=1))
                  | (jpm.low > jpm[["high","open","close"]].min(axis=1))
                  | (jpm.volume < 0))
    moves = jpm.close.pct_change()
    large = jpm.loc[moves.abs().ge(.10), ["close"]].assign(close_return=moves)
    large.to_csv(args.out / "large_close_moves.csv")
    aligned = pd.concat([jpm.close, frames["dgs1"].value.rename("dgs1_pct"),
                         frames["vixcls"].value.rename("vix_points")], axis=1).reindex(jpm.index)
    aligned.loc[["2018-01-02","2020-03-16","2024-12-31"]].to_csv(args.out / "spot_checks.csv")
    print(f"XNYS sessions: {len(sessions)}, missing JPM sessions: {len(sessions.difference(jpm.index))}, extra JPM dates: {len(jpm.index.difference(sessions))}")
    print(f"JPM price/volume rule violations: {int(bad_prices.sum())}, absolute close moves of at least 10%: {len(large)}.")
    print(f"Equity sessions with three valid observations: {len(aligned.dropna())}.")
    print(aligned.loc[["2018-01-02","2020-03-16","2024-12-31"]].to_string())


if __name__ == "__main__":
    main()

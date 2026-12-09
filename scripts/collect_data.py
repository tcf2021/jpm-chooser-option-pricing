"""Collect the Week 1 market inputs. Both CLI date bounds are inclusive."""
import argparse
import os
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from uuid import uuid4

import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
PRICE_FIELDS = ["open", "high", "low", "close", "adj_close", "volume"]


def get(url, params, label):
    try:
        response = requests.get(url, params=params, timeout=(10, 35))
        response.raise_for_status()
        return response
    except requests.RequestException as exc:
        code = getattr(exc.response, "status_code", None)
        # Requests exceptions may include the URL, including the API key.
        raise ValueError(f"{label}: {type(exc).__name__}, HTTP {code or '无响应'}") from None


def observations(frame, start, end, field):
    frame = frame.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="raise").dt.date
    frame = frame.loc[frame["date"].between(start, end)].sort_values("date")
    if frame["date"].duplicated().any():
        raise ValueError(f"{field}: 返回重复日期")
    if frame[field].dropna().empty:
        raise ValueError(f"{field}: 区间内无有效观测")
    return frame.reset_index(drop=True)


def yahoo(start, end):
    frame = yf.download("JPM", start=start.isoformat(),
                        end=(end + timedelta(days=1)).isoformat(), auto_adjust=False,
                        progress=False, threads=False, multi_level_index=False, timeout=25)
    if frame.empty:
        raise ValueError("Yahoo Finance: JPM 无返回数据，请检查网络、日期和限流状态")
    frame = frame.rename_axis("date").reset_index()
    frame.columns = [name.lower().replace(" ", "_") for name in frame.columns]
    return observations(frame[["date", *PRICE_FIELDS]], start, end, "close")


def fred(series, start, end):
    key = os.getenv("FRED_API_KEY")
    if key:
        params = {"series_id": series, "api_key": key, "file_type": "json",
                  "observation_start": start.isoformat(), "observation_end": end.isoformat()}
        payload = get("https://api.stlouisfed.org/fred/series/observations", params, series).json()
        frame = pd.DataFrame(payload.get("observations", []), columns=["date", "value"])
        channel = "FRED API"
    else:
        params = {"id": series, "cosd": start.isoformat(), "coed": end.isoformat()}
        response = get("https://fred.stlouisfed.org/graph/fredgraph.csv", params, series)
        frame = pd.read_csv(StringIO(response.text))
        if series not in frame or len(frame.columns) != 2:
            raise ValueError(f"FRED {series}: CSV 字段不符")
        frame.columns = ["date", "value"]
        channel = "FRED CSV"
    frame["value"] = pd.to_numeric(frame["value"].replace(".", None), errors="raise")
    return observations(frame, start, end, "value"), channel


def alpha_check():
    key = os.getenv("ALPHA_VANTAGE_API_KEY")
    if not key:
        raise ValueError("--check-alpha 需要在 .env 配置 ALPHA_VANTAGE_API_KEY")
    params = {"function": "TIME_SERIES_DAILY", "symbol": "JPM",
              "outputsize": "compact", "apikey": key}
    payload = get("https://www.alphavantage.co/query", params, "Alpha Vantage").json()
    rows = payload.get("Time Series (Daily)")
    if not rows:
        raise ValueError("Alpha Vantage 未返回日线，请检查密钥、配额和访问权限")
    av = pd.DataFrame([{"date": date.fromisoformat(day), "alpha_close": float(fields["4. close"])}
                       for day, fields in rows.items()]).sort_values("date")
    other = yahoo(av.date.min(), av.date.max())[["date", "close"]]
    matched = av.merge(other.rename(columns={"close": "yahoo_close"}), on="date", validate="one_to_one")
    if matched.dropna().empty:
        raise ValueError("近期样本没有共同有效的收盘价")
    matched["difference_usd"] = matched["alpha_close"] - matched["yahoo_close"]
    return matched


def collect(start, end, output, check_alpha=False):
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    if start > end:
        raise ValueError("开始日期晚于结束日期")
    tables = [("jpm", "Yahoo Finance", "close", yahoo(start, end))]
    for series in ("DGS1", "VIXCLS"):
        frame, channel = fred(series, start, end)
        tables.append((series.lower(), channel, "value", frame))
    if check_alpha:
        tables.append(("recent_jpm_check", "Alpha Vantage + Yahoo Finance", "difference_usd", alpha_check()))

    folder = output / "raw" / run_id
    folder.mkdir(parents=True, exist_ok=False)
    manifest = []
    pending = output / f".manifest-{run_id}.csv"
    try:
        for name, source, field, frame in tables:
            file = folder / f"{name}.csv"
            frame.to_csv(file, index=False)
            valid = frame.loc[frame[field].notna(), "date"]
            manifest.append({"dataset": name, "source": source, "path": file.relative_to(output).as_posix(),
                             "downloaded_utc": now.isoformat(), "rows": len(frame), "valid": len(valid),
                             "first_valid": valid.min(), "last_valid": valid.max()})
        pd.DataFrame(manifest).to_csv(folder / "manifest.csv", index=False)
        shutil.copyfile(folder / "manifest.csv", pending)
        os.replace(pending, output / "manifest.csv")
    except Exception:
        pending.unlink(missing_ok=True)
        shutil.rmtree(folder)
        raise
    return pd.DataFrame(manifest)


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2018, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2024, 12, 31))
    parser.add_argument("--output", type=Path, default=ROOT / "data")
    parser.add_argument("--check-alpha", action="store_true", help="另取近期两源 JPM 收盘价核对")
    args = parser.parse_args()
    try:
        result = collect(args.start, args.end, args.output, args.check_alpha)
    except (ValueError, OSError, KeyError) as exc:
        print(f"采集失败：{exc}", file=sys.stderr)
        return 1
    print(result[["dataset", "rows", "first_valid", "last_valid"]].to_string(index=False))
    print(f"清单：{args.output / 'manifest.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

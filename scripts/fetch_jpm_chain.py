"""Get a Yahoo JPM chain snapshot, or historical quotes from DoltHub / Alpha Vantage."""

import argparse
import os
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

DOLT_API = "https://www.dolthub.com/api/v1alpha1/post-no-preference/options/master"


def utc_now():
    return datetime.now(timezone.utc)


def yahoo_chain():
    ticker = yf.Ticker("JPM")
    expiries = ticker.options
    if not expiries:
        raise ValueError("Yahoo 没有返回 JPM 到期日，请稍后重试。")
    parts = []
    for expiry in expiries:
        chain = ticker.option_chain(expiry)
        timestamp = utc_now().isoformat(timespec="seconds")
        underlying = chain.underlying or {}
        spot_time = pd.to_datetime(underlying.get("regularMarketTime"), unit="s", utc=True)
        for side, quotes in (("call", chain.calls), ("put", chain.puts)):
            if quotes is None or quotes.empty:
                raise ValueError(f"Yahoo 未返回 {expiry} {side} 数据，请稍后重试。")
            parts.append(
                quotes.assign(
                    expiration=expiry,
                    option_type=side,
                    retrieved_utc=timestamp,
                    symbol="JPM",
                    underlying_price=underlying.get("regularMarketPrice"),
                    underlying_quote_utc=spot_time,
                )
            )
    return pd.concat(parts, ignore_index=True)


def dolt_chain(as_of):
    # as_of is parsed by argparse as a calendar date before entering the SQL.
    sql = f"SELECT * FROM option_chain WHERE date = '{as_of}' AND act_symbol = 'JPM'"

    def query_rows(query):
        response = requests.get(DOLT_API, params={"q": query}, timeout=(10, 60))
        response.raise_for_status()
        payload = response.json()
        if payload.get("query_execution_status") != "Success":
            raise ValueError("DoltHub 查询失败，请稍后重试。")
        return payload["rows"]

    rows = query_rows(f"{sql} LIMIT 1000")
    if len(rows) == 1000:
        rows = []
        while True:
            query = f"{sql} ORDER BY expiration, strike, call_put LIMIT 500 OFFSET {len(rows)}"
            page = query_rows(query)
            rows.extend(page)
            if len(page) < 500:
                break
    return pd.DataFrame(rows).rename(
        columns={
            "date": "quote_date",
            "act_symbol": "symbol",
            "call_put": "option_type",
            "vol": "impliedVolatility",
        }
    )


def alpha_chain(as_of):
    load_dotenv(Path.cwd() / ".env")
    key = os.environ.get("ALPHA_VANTAGE_API_KEY")
    if not key:
        raise ValueError("请在项目 .env 中设置有历史期权权限的 ALPHA_VANTAGE_API_KEY。")
    try:
        response = requests.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "HISTORICAL_OPTIONS",
                "symbol": "JPM",
                "date": as_of.isoformat(),
                "apikey": key,
            },
            timeout=(10, 65),
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        raise ValueError("Alpha Vantage 请求失败，请检查网络和账户权限。") from None
    if "data" not in payload:
        raise ValueError("Alpha Vantage 未返回期权链，请核对订阅权限、额度和估值日。")
    return pd.DataFrame(payload["data"]).rename(
        columns={
            "date": "quote_date",
            "type": "option_type",
            "contractID": "contractSymbol",
            "last": "lastPrice",
            "open_interest": "openInterest",
            "implied_volatility": "impliedVolatility",
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, help="历史报价日期 YYYY-MM-DD")
    parser.add_argument("--source", choices=["yahoo", "dolt", "alpha"])
    parser.add_argument("--out", type=Path, default=Path("data/options"))
    args = parser.parse_args()
    source = args.source or ("dolt" if args.as_of else "yahoo")
    if (source == "yahoo") != (args.as_of is None):
        parser.error("Yahoo 取当前快照。dolt 和 alpha 需要 --as-of YYYY-MM-DD。")
    if source == "yahoo":
        frame = yahoo_chain()
    else:
        frame = (dolt_chain if source == "dolt" else alpha_chain)(args.as_of)
        if frame.empty:
            raise ValueError(
                f"{source} 在 {args.as_of} 没有 JPM 记录，请查其他来源或明确更换估值日。"
            )
        if set(frame["quote_date"]) != {args.as_of.isoformat()} or set(frame["symbol"]) != {"JPM"}:
            raise ValueError("返回的报价日期或标的和请求不一致。")
        frame["retrieved_utc"] = utc_now().isoformat(timespec="seconds")
    frame["source"] = source
    frame["option_type"] = frame["option_type"].str.lower().replace({"c": "call", "p": "put"})
    if not set(frame["option_type"]).issubset({"call", "put"}):
        raise ValueError("期权方向字段无法识别。")
    for column in ("bid", "ask", "strike"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    valid = (frame["bid"] > 0) & (frame["ask"] >= frame["bid"]) & (frame["ask"] < float("inf"))
    frame["mid"] = ((frame["bid"] + frame["ask"]) / 2).where(valid)
    frame.sort_values(["expiration", "strike", "option_type"], inplace=True)
    args.out.mkdir(parents=True, exist_ok=True)
    timestamp = utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    label = args.as_of.isoformat() if args.as_of else "snapshot"
    path = args.out / f"JPM_{source}_{label}_{timestamp}.csv"
    frame.to_csv(path, index=False)
    print(
        f"{path}\n{len(frame)} 条报价，{frame['expiration'].nunique()} 个到期日，"
        f"{valid.sum()} 条可计算买卖中间价。"
    )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, requests.RequestException) as error:
        raise SystemExit(str(error)) from None

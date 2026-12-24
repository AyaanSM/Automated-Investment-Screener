"""Downloads daily price bars for the Charts page: open, high, low, close and volume. Takes about four minutes.

Usage:  python fetch_bars.py

Writes  data/price_bars.parquet   two years, one row per stock and day, sorted by stock

Prices are adjusted for splits and dividends, so an old bar is lower than the price people paid that day.
GitHub runs this after every close and publishes the file outside the repository. See price_bars.py.
"""

import sys
import time

import pandas as pd
import yfinance as yf

import fetch_data as source
import price_bars

FIELDS = price_bars.COLUMNS
YEARS = "2y"  # the first year only feeds the 200-day average


def tidy(raw):
    """Yahoo's wide answer as one row per stock and day. Bars that can't be right are dropped."""
    table = raw.stack(level="Ticker", future_stack=True).rename(columns=str.lower).reset_index()
    table.columns = [str(name).lower() for name in table.columns]
    table = table[["ticker", "date", *FIELDS]].dropna(subset=["open", "high", "low", "close"])
    possible = (table["low"] > 0) & (table["high"] >= table[["open", "close"]].max(axis=1) * 0.999) \
        & (table["low"] <= table[["open", "close"]].min(axis=1) * 1.001)
    return table[possible]


def fetch_batch(tickers):
    try:
        raw = yf.download(tickers, period=YEARS, auto_adjust=True, progress=False, threads=False, group_by="column")
        return tidy(raw) if raw is not None and not raw.empty else pd.DataFrame()
    except Exception as exc:
        print(f"    failed: {type(exc).__name__}: {exc}")
        return pd.DataFrame()


def main():
    tickers = pd.read_csv(source.DATA_DIR / "stock_data.csv", keep_default_na=False, usecols=["ticker"])["ticker"].tolist()
    frames = []
    for start in range(0, len(tickers), source.PRICE_BATCH_SIZE):
        print(f"Bars {start + 1}-{start + source.PRICE_BATCH_SIZE} of {len(tickers)}", flush=True)
        frames.append(fetch_batch(tickers[start:start + source.PRICE_BATCH_SIZE]))
        time.sleep(source.REQUEST_DELAY)
    got = set().union(*(frame["ticker"] for frame in frames if len(frame)))
    for ticker in [t for t in tickers if t not in got]:
        frames.append(fetch_batch([ticker]))
    frames = [frame for frame in frames if len(frame)]
    bars = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["ticker"])
    if bars["ticker"].nunique() < source.MIN_COVERAGE * len(tickers):
        print(f"NOT SAVED: got {bars['ticker'].nunique()} of {len(tickers)} stocks. The old file was left alone.")
        return 1

    bars["date"] = pd.to_datetime(bars["date"]).dt.tz_localize(None)
    bars = source.drop_unfinished_day(bars.set_index("date").sort_index()).reset_index()
    bars["volume"] = bars["volume"].fillna(0)
    price_bars.save(bars[["ticker", "date", *FIELDS]].sort_values(["ticker", "date"], ignore_index=True))
    print(f"Saved {len(bars):,} bars for {bars['ticker'].nunique()} stocks")
    return 0


if __name__ == "__main__":
    sys.exit(main())

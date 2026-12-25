"""Data ingestion for the volume, gap and breakout screens.

Usage:  python fetch_volume.py     (after fetch_data.py)

Reads   data/stock_data.csv for the list of stocks
Writes  data/volume.csv  one row per stock, worked out by volume_signals.py from five years of daily
        opens, closes and volume. The history itself isn't saved, because it is large.
"""

import sys
import time

import pandas as pd
import yfinance as yf

import countries
from fetch_data import DATA_DIR, PRICE_BATCH_SIZE, PRICE_THREADS, REQUEST_DELAY, drop_unfinished_day, enough, save_csv, wait_for_yahoo
from volume_signals import measure_all

FIELDS = ["Open", "Close", "Volume"]


def download_days(tickers, country=countries.US):
    """{ticker: five years of daily opens, closes and volume}, adjusted for splits but not dividends."""
    try:
        raw = yf.download(tickers, period="5y", auto_adjust=False, progress=False, threads=PRICE_THREADS, group_by="ticker")
    except Exception as exc:
        print(f"    download failed: {type(exc).__name__}: {exc}")
        return {}
    if raw is None or raw.empty:
        return {}
    raw.index = pd.to_datetime(raw.index).tz_localize(None).strftime("%Y-%m-%d")
    raw = drop_unfinished_day(raw, country)
    raw.index = pd.to_datetime(raw.index)
    found = set(raw.columns.get_level_values(0))
    days = {ticker: raw[ticker][FIELDS].dropna(subset=["Close"]) for ticker in tickers if ticker in found}
    return {ticker: daily for ticker, daily in days.items() if len(daily)}


def main():
    tickers = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False)["ticker"].tolist()
    if not wait_for_yahoo():
        print("NOT SAVED: Yahoo is refusing requests. The old file was left untouched.")
        return 1
    frames, missing = [], tickers
    for attempt in ("first try", "second try"):
        queue, missing = missing, []
        for start in range(0, len(queue), PRICE_BATCH_SIZE):
            batch = queue[start:start + PRICE_BATCH_SIZE]
            print(f"Volume {start + len(batch)} of {len(queue)}, {attempt}", flush=True)
            days = download_days(batch)
            missing += [ticker for ticker in batch if ticker not in days]
            frames.append(measure_all(days))
            time.sleep(REQUEST_DELAY)
        if not missing:
            break
    found = pd.concat(frames)
    if not enough(found.index, tickers):
        print(f"NOT SAVED: only {len(found)} of {len(tickers)} stocks answered. The old file was left untouched.")
        return 1
    save_csv(found.reindex([t for t in tickers if t in found.index]).round(4), DATA_DIR / "volume.csv", index=True)
    print(f"Saved {len(found)} stocks" + (f". Missing: {', '.join(missing)}" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

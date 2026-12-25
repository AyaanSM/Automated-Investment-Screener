"""Insider trades and the largest institutional owners of every stock, from Yahoo Finance.

Usage:  python fetch_ownership.py

Reads   data/stock_data.csv (for the list of stocks)
Writes  data/insider_trades.csv.gz        open-market buys and sales by insiders, past six months
        data/institutional_owners.csv.gz  the ten largest institutions per stock

One request per stock, about forty minutes. If Yahoo blocks the run, the old files are kept and the
script still ends normally, so that it never holds up the rest of a data refresh.
"""

import sys
import time

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

import ownership_engine as ownership
from fetch_data import DATA_DIR, RATE_LIMIT_WAITS, REQUEST_DELAY, core_of, enough, wait_for_yahoo

TRADES_FILE = DATA_DIR / "insider_trades.csv.gz"
HOLDERS_FILE = DATA_DIR / "institutional_owners.csv.gz"
MIN_COVERAGE = 0.85
MAX_FAILURES_IN_A_ROW = 15


def fetch(ticker, today):
    """(trades, holders) for one stock, or None on failure. Never raises."""
    for wait in (*RATE_LIMIT_WAITS, None):
        try:
            source = yf.Ticker(ticker)
            # Both tables arrive in one response.
            return (
                ownership.tidy_trades(ticker, source.insider_transactions, today),
                ownership.tidy_holders(ticker, source.institutional_holders),
            )
        except YFRateLimitError:
            if wait is not None:
                time.sleep(wait)
        except Exception as error:
            print(f"    {ticker}: {type(error).__name__}: {error}", flush=True)
            return None
    return None


def main():
    tickers = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False)["ticker"]
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    if not wait_for_yahoo():
        print("NOT SAVED: Yahoo is refusing requests. Existing files were left untouched.")
        return 0
    trades, holders, answered, failures, core = [], [], [], 0, set(core_of(tickers))
    for position, ticker in enumerate(tickers, 1):
        found = fetch(ticker, today)
        # An empty answer for a company of the core means the request failed quietly. A tiny one may have no such owners.
        if found is None or (not found[1] and ticker in core):
            failures += 1
            if failures == MAX_FAILURES_IN_A_ROW and not wait_for_yahoo():
                break
        else:
            failures = 0
            answered.append(ticker)
        if found:
            trades += found[0]
            holders += found[1]
        if position % 50 == 0:
            print(f"{position} of {len(tickers)}", flush=True)
        time.sleep(REQUEST_DELAY)

    if not enough(answered, tickers, MIN_COVERAGE):
        print(f"NOT SAVED: only {len(answered)} of {len(tickers)} stocks answered. Existing files were left untouched.")
        return 0
    # mtime=0 makes identical data give an identical file.
    packed = {"index": False, "float_format": "%.6g", "compression": {"method": "gzip", "mtime": 0}}
    pd.DataFrame(trades, columns=ownership.TRADE_COLUMNS).sort_values(
        ["date", "ticker"], ascending=[False, True], kind="stable"
    ).to_csv(TRADES_FILE, **packed)
    pd.DataFrame(holders, columns=ownership.HOLDER_COLUMNS).to_csv(HOLDERS_FILE, **packed)
    print(f"Saved {len(trades)} insider trades and {len(holders)} stakes, from {len(answered)} stocks")
    return 0


if __name__ == "__main__":
    sys.exit(main())

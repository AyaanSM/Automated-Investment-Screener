"""Data ingestion: the only file that talks to Yahoo Finance.

Usage:  python fetch_data.py

Reads   tickers.csv
Writes  data/stock_data.csv  one row of fundamentals per ticker
        data/prices.csv      one year of daily adjusted closes, one column per ticker

Units in stock_data.csv
    returnOnEquity, operatingMargins, revenueGrowth, dividendYield   decimals (0.15 = 15%)
    debtToEquity                                                     ratio (1.5 = 1.5x)
    marketCap, freeCashflow                                          US dollars
"""

import logging
import math
import os
import sys
import time
from pathlib import Path

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

BASE_DIR = Path(__file__).resolve().parent
TICKERS_FILE = BASE_DIR / "tickers.csv"
DATA_DIR = BASE_DIR / "data"

REQUEST_DELAY = 0.1  # seconds between calls
RATE_LIMIT_WAITS = (15, 45, 90)  # seconds to back off when Yahoo returns "too many requests"
# Yahoo often refuses the first request of a run for a few minutes, so wait longer before giving up.
YAHOO_READY_WAITS = (15, 30, 60, 120, 240, 300)
PRICE_BATCH_SIZE = 25
SHORT_HISTORY = 0.8  # retry a stock with less than this share of the usual number of trading days
MAX_FAILURES_IN_A_ROW = 10  # Yahoo is blocking us at this point, so pause and check
MAX_PAUSES = 3  # give up for good after this many blocks in one run
MIN_COVERAGE = 0.9  # below this share of tickers, keep the old files instead of saving

# This script prints its own messages, so silence yfinance's much longer ones.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

STOCK_COLUMNS = [
    "ticker", "company", "sector", "marketCap", "forwardPE", "trailingPE", "pegRatio",
    "priceToBook", "debtToEquity", "returnOnEquity", "operatingMargins", "revenueGrowth",
    "freeCashflow", "beta", "dividendYield",
]

# Yahoo uses its own sector names. These are the GICS equivalents.
YAHOO_TO_GICS = {
    "Technology": "Information Technology",
    "Communication Services": "Communication Services",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Healthcare": "Health Care",
    "Financial Services": "Financials",
    "Industrials": "Industrials",
    "Energy": "Energy",
    "Utilities": "Utilities",
    "Real Estate": "Real Estate",
    "Basic Materials": "Materials",
}


def load_universe(path=TICKERS_FILE):
    """Read tickers.csv, tidy the symbols and drop blanks and duplicates."""
    # keep_default_na=False stops a ticker such as "NA" from being read as missing.
    df = pd.read_csv(path, comment="#", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df.columns = [str(col).strip().lower() for col in df.columns]
    df = df.rename(columns={"symbol": "ticker", "security": "company", "gics sector": "sector"})
    if "ticker" not in df.columns:
        raise ValueError("tickers.csv needs a 'ticker' column.")
    for col in ("company", "sector"):
        if col not in df.columns:
            df[col] = ""
    df = df[["ticker", "company", "sector"]].apply(lambda col: col.str.strip())
    df["ticker"] = df["ticker"].str.upper().str.replace(".", "-", regex=False)
    return df[df["ticker"] != ""].drop_duplicates("ticker").reset_index(drop=True)


def to_number(value):
    """Return a finite float, or None. Yahoo sometimes sends None or 'Infinity'."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def first_number(info, *keys):
    """Return the first usable number found under the given keys."""
    for key in keys:
        number = to_number(info.get(key))
        if number is not None:
            return number
    return None


def dividend_yield(info):
    """Dividend yield as a decimal.

    Yahoo's own dividendYield field has switched between 0.02 and 2.0 for the same 2% yield,
    so it is calculated from the dividend and the share price instead.
    """
    rate = first_number(info, "dividendRate", "trailingAnnualDividendRate")
    price = first_number(info, "currentPrice", "regularMarketPrice", "previousClose")
    if rate is not None and price:
        return rate / price
    # No dividend fields at all means the company does not pay one.
    return first_number(info, "trailingAnnualDividendYield") or 0.0


def parse_info(ticker, info, company="", sector=""):
    """Turn Yahoo's raw info dictionary into one clean row."""
    yahoo_sector = info.get("sector") or ""
    debt_to_equity = first_number(info, "debtToEquity")
    # A few foreign companies, such as ASML, report in another currency than their US share price.
    # Dividing one by the other gives nonsense, so these two metrics are left blank for them.
    in_dollars = info.get("financialCurrency") in (None, "USD")
    return {
        "ticker": ticker,
        "company": company or info.get("longName") or info.get("shortName") or ticker,
        "sector": sector or YAHOO_TO_GICS.get(yahoo_sector, yahoo_sector) or "Unknown",
        "marketCap": first_number(info, "marketCap"),
        "forwardPE": first_number(info, "forwardPE"),
        "trailingPE": first_number(info, "trailingPE"),
        "pegRatio": first_number(info, "pegRatio", "trailingPegRatio"),
        "priceToBook": first_number(info, "priceToBook") if in_dollars else None,
        # Yahoo reports debt/equity as a percentage: 150 means 1.5x.
        "debtToEquity": None if debt_to_equity is None else debt_to_equity / 100,
        "returnOnEquity": first_number(info, "returnOnEquity"),
        "operatingMargins": first_number(info, "operatingMargins"),
        "revenueGrowth": first_number(info, "revenueGrowth"),
        "freeCashflow": first_number(info, "freeCashflow") if in_dollars else None,
        "beta": first_number(info, "beta"),
        "dividendYield": dividend_yield(info),
    }


def fetch_info(ticker):
    """Return Yahoo's info dictionary, or None on failure. Never raises."""
    for wait in (*RATE_LIMIT_WAITS, None):
        try:
            info = yf.Ticker(ticker).info or {}
            if to_number(info.get("marketCap")) is None:
                print("    skipped: Yahoo returned no fundamentals")
                return None
            if info.get("currency") not in (None, "USD"):
                print(f"    skipped: trades in {info['currency']}, not USD")
                return None
            return info
        except YFRateLimitError:
            if wait is None:
                print("    skipped: still rate limited after several waits")
                return None
            print(f"    rate limited by Yahoo, waiting {wait}s")
            time.sleep(wait)
        except Exception as exc:
            print(f"    skipped: {type(exc).__name__}: {exc}")
            return None
    return None


def wait_for_yahoo():
    """Ask for one well-known stock until Yahoo answers. Returns False if it never does."""
    for wait in (*YAHOO_READY_WAITS, None):
        try:
            if to_number(yf.Ticker("AAPL").info.get("marketCap")) is not None:
                return True
        except Exception:
            pass  # any error means the same thing here: not ready yet
        if wait is not None:
            print(f"Yahoo isn't answering yet, waiting {wait}s", flush=True)
            time.sleep(wait)
    return False


def fetch_fundamentals(universe):
    """One row per ticker. Pauses when Yahoo blocks us, and gives every failure a second try."""
    items = list(universe.itertuples(index=False))
    rows = {}
    pauses = 0
    for attempt in ("first try", "second try"):
        queue = [item for item in items if item.ticker not in rows]
        position = failures_in_a_row = 0
        while position < len(queue):
            item = queue[position]
            print(f"[{position + 1}/{len(queue)}, {attempt}] {item.ticker}", flush=True)
            info = fetch_info(item.ticker)
            position += 1
            if info is not None:
                rows[item.ticker] = parse_info(item.ticker, info, item.company, item.sector)
                failures_in_a_row = 0
            else:
                failures_in_a_row += 1
            # On the second try every ticker has failed before, so a streak there is no surprise.
            if failures_in_a_row == MAX_FAILURES_IN_A_ROW and attempt == "first try":
                pauses += 1
                print(f"{failures_in_a_row} failures in a row, checking whether Yahoo is blocking us")
                if pauses > MAX_PAUSES or not wait_for_yahoo():
                    print("Stopping early: Yahoo is still blocking requests.")
                    return pd.DataFrame(rows.values(), columns=STOCK_COLUMNS)
                failures_in_a_row = 0
            time.sleep(REQUEST_DELAY)
    # Second tries come last, so put the rows back in the order of tickers.csv.
    ordered = [rows[item.ticker] for item in items if item.ticker in rows]
    return pd.DataFrame(ordered, columns=STOCK_COLUMNS)


def download_closes(tickers):
    """One year of adjusted closes for a batch. Returns an empty frame on failure."""
    try:
        # auto_adjust=True makes "Close" the split- and dividend-adjusted price.
        raw = yf.download(
            tickers, period="1y", interval="1d", auto_adjust=True, progress=False, threads=False
        )
        if raw is None or raw.empty:
            return pd.DataFrame()
        closes = raw["Close"]
        if isinstance(closes, pd.Series):
            closes = closes.to_frame(tickers[0])
        return closes.dropna(axis=1, how="all")
    except Exception as exc:
        print(f"    price download failed: {type(exc).__name__}: {exc}")
        return pd.DataFrame()


def drop_unfinished_day(prices):
    """Remove today's row while the US market may still be open, since it is not a close yet."""
    now = pd.Timestamp.now(tz="America/New_York")
    closed = now.time() >= pd.Timestamp("16:15").time()
    return prices if closed else prices[prices.index < now.strftime("%Y-%m-%d")]


def fetch_prices(tickers):
    frames = []
    for start in range(0, len(tickers), PRICE_BATCH_SIZE):
        batch = tickers[start:start + PRICE_BATCH_SIZE]
        print(f"Prices {start + 1}-{start + len(batch)} of {len(tickers)}", flush=True)
        frames.append(download_closes(batch))
        time.sleep(REQUEST_DELAY)

    # Give anything the batches missed or cut short one more try on its own.
    days = {ticker: count for frame in frames for ticker, count in frame.count().items()}
    usual = max(days.values(), default=0)
    for ticker in [t for t in tickers if days.get(t, 0) < SHORT_HISTORY * usual]:
        print(f"Retrying prices for {ticker}", flush=True)
        retry = download_closes([ticker])
        time.sleep(REQUEST_DELAY)
        # Recent listings really do have a short history, so only a longer answer replaces the first.
        if not retry.empty and retry[ticker].count() > days.get(ticker, 0):
            frames = [frame.drop(columns=ticker, errors="ignore") for frame in frames] + [retry]

    frames = [frame for frame in frames if not frame.empty]
    if not frames:
        return pd.DataFrame()
    prices = pd.concat(frames, axis=1).sort_index()
    prices.index = pd.to_datetime(prices.index).strftime("%Y-%m-%d")
    prices.index.name = "date"
    prices.columns.name = None
    prices = drop_unfinished_day(prices)
    return prices[[t for t in tickers if t in prices.columns]].round(4)


def save_csv(df, path, index):
    """Write to a temporary file first so a crash never leaves a half-written CSV."""
    temporary = path.with_suffix(".tmp")
    df.to_csv(temporary, index=index)
    os.replace(temporary, path)


def main():
    universe = load_universe()
    if universe.empty:
        print("tickers.csv has no tickers in it.")
        return 1

    print(f"Fetching {len(universe)} tickers from Yahoo Finance")
    if not wait_for_yahoo():
        print("\nNOT SAVED: Yahoo is refusing all requests. Existing files were left untouched. "
              "Try again in an hour.")
        return 1
    stocks = fetch_fundamentals(universe)
    prices = fetch_prices(stocks["ticker"].tolist()) if len(stocks) else pd.DataFrame()

    needed = MIN_COVERAGE * len(universe)
    if len(stocks) < needed or prices.shape[1] < needed:
        print(
            f"\nNOT SAVED: got fundamentals for {len(stocks)} and prices for {prices.shape[1]} "
            f"of {len(universe)} tickers. Any existing files in data/ were left untouched. "
            "Yahoo is probably blocking requests for now, so try again in an hour. "
            "If it keeps failing, check the symbols in tickers.csv."
        )
        return 1

    DATA_DIR.mkdir(exist_ok=True)
    save_csv(stocks, DATA_DIR / "stock_data.csv", index=False)
    save_csv(prices, DATA_DIR / "prices.csv", index=True)

    print(f"\nSaved {len(stocks)} stocks and {len(prices)} days of prices to {DATA_DIR}")
    missing = sorted(set(universe["ticker"]) - set(stocks["ticker"]))
    if missing:
        print("No fundamentals: " + ", ".join(missing))
    no_prices = sorted(set(stocks["ticker"]) - set(prices.columns))
    if no_prices:
        print("No prices: " + ", ".join(no_prices))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Downloads price bars for every price chart: open, high, low, close and volume. Takes about half an hour.

Usage:  python fetch_bars.py

Writes  data/price_history.parquet   daily bars as far back as Yahoo has them, one row per stock and day, sorted by stock
        data/intraday_history.parquet   60 days of 15-minute bars, which is as far back as Yahoo goes
        data/price_history_more_0.parquet and so on   the same two for the companies outside the core, in ten parts each

Prices are adjusted for splits, and daily ones for dividends too, so an old bar is lower than the price people paid
that day. GitHub runs this after every close and publishes the files outside the repository. See price_bars.py.
"""

import sys
import time

import pandas as pd
import yfinance as yf

import chart_symbols
import fetch_data as source
import price_bars

FIELDS = price_bars.COLUMNS
DAILY = {"period": "max", "interval": "1d"}
INTRADAY = {"period": "60d", "interval": "15m"}
RETRY_SIZE = 5
LEAST_OF_SMALL = 0.8  # many of the smallest companies go days without a trade


def tidy(raw):
    """Yahoo's wide answer as one row per stock and bar. Bars that can't be right are dropped."""
    raw = raw.rename_axis(index="date")
    table = raw.stack(level="Ticker", future_stack=True).rename(columns=str.lower).reset_index()
    table.columns = [str(name).lower() for name in table.columns]
    table = table[["ticker", "date", *FIELDS]].dropna(subset=["open", "high", "low", "close"])
    possible = (table["low"] > 0) & (table["high"] >= table[["open", "close"]].max(axis=1) * 0.999) \
        & (table["low"] <= table[["open", "close"]].min(axis=1) * 1.001)
    return table[possible]


def fetch_batch(tickers, span):
    try:
        raw = yf.download(tickers, **span, auto_adjust=True, progress=False, threads=source.PRICE_THREADS, group_by="column")
        return tidy(raw) if raw is not None and not raw.empty else pd.DataFrame()
    except Exception as exc:
        print(f"    failed: {type(exc).__name__}: {exc}")
        return pd.DataFrame()


def fetch_all(tickers, span, least=source.MIN_COVERAGE):
    """Every stock's bars in one table, or None if more than the share least is missing."""
    frames = []
    for start in range(0, len(tickers), source.PRICE_BATCH_SIZE):
        print(f"{span['interval']} bars {start + 1}-{start + source.PRICE_BATCH_SIZE} of {len(tickers)}", flush=True)
        frames.append(fetch_batch(tickers[start:start + source.PRICE_BATCH_SIZE], span))
        time.sleep(source.REQUEST_DELAY)
    got = set().union(*(frame["ticker"] for frame in frames if len(frame)))
    missing = [t for t in tickers if t not in got]
    for start in range(0, len(missing), RETRY_SIZE):
        frames.append(fetch_batch(missing[start:start + RETRY_SIZE], span))
    frames = [frame for frame in frames if len(frame)]
    bars = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["ticker"])
    if bars["ticker"].nunique() < least * len(tickers):
        print(f"NOT SAVED: got {bars['ticker'].nunique()} of {len(tickers)} stocks. The old file was left alone.")
        return None
    bars["volume"] = bars["volume"].fillna(0)
    return bars


def drop_unrecorded_payouts(bars):
    """Leaves out a mutual fund's last days while Yahoo hasn't recorded a payout. See fetch_data.hide_unrecorded_payouts."""
    recent = bars[bars["date"] >= bars["date"].max() - pd.Timedelta(days=60)]
    closes = recent.pivot_table(index="date", columns="ticker", values="close")
    hidden = source.hide_unrecorded_payouts(closes).isna() & closes.notna()
    gone = hidden.stack()
    gone = gone[gone].index
    return bars[~pd.MultiIndex.from_frame(bars[["date", "ticker"]]).isin(gone)] if len(gone) else bars


def drop_broken_days(bars):
    """Leaves out a day whose close is ten times off the days before and after it, while those two agree. Yahoo has a
    few, such as South Africa's index (^J203.JO) on July 23, 2025. The bars must be sorted by date."""
    closes = bars.groupby("ticker")["close"]
    before, after, close = closes.shift(), closes.shift(-1), bars["close"]
    low, high = close * 10 < pd.concat([before, after], axis=1).min(axis=1), close > 10 * pd.concat([before, after], axis=1).max(axis=1)
    return bars[~((low | high) & (before / after).between(0.5, 2))]


def save(bars, path):
    price_bars.save(bars[["ticker", "date", *FIELDS]].sort_values(["ticker", "date"], ignore_index=True), path)
    print(f"Saved {len(bars):,} bars for {bars['ticker'].nunique()} stocks, {path.stat().st_size / 1e6:.0f} MB")


def save_parts(bars, path):
    """The companies outside the core, spread over a fixed number of files by ticker."""
    parts = bars["ticker"].map({ticker: price_bars.part_of(path, ticker) for ticker in bars["ticker"].unique()})
    for part, rows in bars.groupby(parts):
        save(rows, part)


def collect(tickers, write, least=source.MIN_COVERAGE):
    """Download both kinds of bars and save them with write(bars, path). Returns whether both were saved."""
    daily = fetch_all(tickers, DAILY, least)
    if daily is not None:
        daily["date"] = pd.to_datetime(daily["date"]).dt.tz_localize(None)
        daily = drop_unrecorded_payouts(daily)
        daily = source.drop_unfinished_day(daily.set_index("date").sort_index()).reset_index()
        write(drop_broken_days(daily), price_bars.LOCAL_FILE)
    intraday = fetch_all(tickers, INTRADAY, least)
    if intraday is not None:
        intraday["date"] = pd.to_datetime(intraday["date"], utc=True)
        write(intraday, price_bars.LOCAL_INTRADAY)
    return daily is not None and intraday is not None


def main():
    stocks = pd.read_csv(source.DATA_DIR / "stock_data.csv", keep_default_na=False, usecols=["ticker"])["ticker"].tolist()
    funds = pd.read_csv(source.DATA_DIR / "funds.csv", usecols=["ticker"])["ticker"]
    main_file = list(dict.fromkeys([*source.core_of(stocks), *chart_symbols.NAMES, *funds]))
    others = [ticker for ticker in stocks if ticker not in set(main_file)]
    # The core goes first, so that a problem with the thousands of others can't hold it up.
    done = collect(main_file, save)
    return 0 if (not others or collect(others, save_parts, LEAST_OF_SMALL)) and done else 1


if __name__ == "__main__":
    sys.exit(main())

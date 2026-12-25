"""Collects unusual option activity from Yahoo. Runs on a schedule on GitHub, never for a visitor.

Usage:  python fetch_options.py            does whatever is due, in about half a minute
        python fetch_options.py --publish  also puts a new day on the "market-data" release, where the app reads it

Writes  data/option_held.json.gz       a finished day that may not be shown yet. Never publish or commit it
        data/option_activity.json.gz   the last 10 days that may be shown (see option_activity.py)

The exchanges charge for showing option data of the same day, even late, but not for a finished day once the next trading
day has opened (OPRA fee schedule, "historical" data, read on 2026-12-25). So a day is read in the evening, while the
number of open contracts is still that of its morning, and held back until the next trading day opens.
Yahoo's screener returns every contract in the USA above a volume, 250 at a time, which takes 30 to 60 requests.
"""

import argparse
import os
import sys
import time

import pandas as pd
from yfinance.data import YfData

import fetch_data as source
import fetch_market as yahoo
import market_feed as feed
import market_today as market
import option_activity as activity

SCREENER_URL = "https://query1.finance.yahoo.com/v1/finance/screener"
PAGE = 250
DEEPEST = 9000  # Yahoo repeats the same page beyond the first 10,000 results
MOST_PAGES = 200
HELD_FILE = source.DATA_DIR / "option_held.json.gz"
COMPLETE_AFTER = pd.Timedelta(minutes=35)  # options on some funds trade 15 minutes longer than shares, and arrive 20 minutes late
LONGEST_BREAK = pd.Timedelta(days=4)  # between two trading days. After more, a day in between was missed


def ask_page(offset, most):
    """One page of contracts by volume, from most down."""
    limits = [{"operator": "gte", "operands": ["dayvolume", activity.MIN_VOLUME]}]
    if most is not None:
        limits.append({"operator": "lte", "operands": ["dayvolume", most]})
    body = {"quoteType": "OPTION", "sortField": "dayvolume", "sortType": "DESC", "size": PAGE, "offset": offset,
            "query": {"operator": "and", "operands": limits}, "userId": "", "userIdType": "guid"}
    answer = yahoo.ask(lambda: YfData().post(SCREENER_URL, params={"lang": "en-US", "region": "US"}, body=body), yahoo.WATCH_WAITS)
    try:
        return answer["finance"]["result"][0]["quotes"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("Yahoo didn't return the option list") from None


def contract_row(quote):
    number = lambda key: source.to_number(quote.get(key))
    ends = number("expireDate")
    return {
        "symbol": quote["symbol"], "ticker": quote.get("underlyingSymbol") or "", "kind": quote.get("optionsType"), "strike": number("strike"),
        "ends": "" if ends is None else f"{pd.Timestamp(ends, unit='s'):%Y-%m-%d}", "volume": number("regularMarketVolume"),
        "open": number("openInterest"), "price": number("regularMarketPrice"), "time": number("regularMarketTime"),
    }


def fetch_contracts():
    """Every US contract with enough volume. Starts a new list from the lowest volume so far when one gets too long."""
    rows, offset, most = {}, 0, None
    for _ in range(MOST_PAGES):
        quotes = ask_page(offset, most)
        rows |= {quote["symbol"]: contract_row(quote) for quote in quotes}
        if len(quotes) < PAGE:
            return pd.DataFrame(rows.values(), columns=activity.COLUMNS[:-1])
        offset += PAGE
        if offset > DEEPEST:
            offset, most = 0, int(quotes[-1]["regularMarketVolume"])
        time.sleep(source.REQUEST_DELAY)
    raise RuntimeError("Yahoo's option list didn't end")


def share_row(quote):
    return {"name": quote.get("longName") or quote.get("shortName") or quote["symbol"], "type": quote.get("quoteType"),
            "price": source.to_number(quote.get("regularMarketPrice")), "change": yahoo.change_of(quote)}


def read_market():
    """(the newest trading day that has opened, whether all its trades have arrived)"""
    quote = yahoo.fetch_quotes(["SPY"]).get("SPY")
    if not quote:
        raise RuntimeError("Yahoo didn't return the market's state")
    last_trade = pd.Timestamp(quote["regularMarketTime"], unit="s", tz="UTC")
    complete = quote.get("marketState") != "REGULAR" and pd.Timestamp.now(tz="UTC") >= last_trade + COMPLETE_AFTER
    return f"{market.as_new_york(last_trade):%Y-%m-%d}", complete


def read_session(day):
    """The unusual contracts of the newest trading day."""
    contracts = fetch_contracts()
    tickers = [ticker for ticker in contracts["ticker"].unique() if ticker and ":" not in ticker]  # an index has a colon
    quotes = yahoo.fetch_quotes(tickers)
    if len(quotes) < source.MIN_COVERAGE * len(tickers):
        raise RuntimeError(f"Yahoo returned {len(quotes)} of {len(tickers)} share prices")
    shares = {ticker: share_row(quote) for ticker, quote in quotes.items()}
    found = activity.unusual(contracts, shares, day).assign(later=None)
    if found.empty:
        raise RuntimeError(f"Yahoo has no unusual contracts for {day}")
    return {"day": day, "shares": {ticker: shares[ticker] for ticker in found["ticker"].unique()}, "rows": found[activity.COLUMNS].astype(object).values.tolist()}


def fetch_open(symbols):
    """The number of open contracts now, by symbol. Contracts that have ended are missing."""
    return {symbol: source.to_number(quote.get("openInterest")) for symbol, quote in yahoo.fetch_quotes(symbols).items()}


def release(book, held, today):
    """The book with what may be shown now that the trading day today has opened. The same book if nothing changed."""
    sessions = (book or {}).get("sessions", [])
    if held and held["day"] < today and held["day"] not in {day["day"] for day in sessions}:
        sessions = activity.add_day(sessions, held)
    if sessions and sessions[0]["day"] < today and pd.Timestamp(today) - pd.Timestamp(sessions[0]["day"]) <= LONGEST_BREAK and not sessions[0].get("rebuilt") and not activity.has_later(sessions[0]):
        sessions = [activity.add_later(sessions[0], fetch_open([row[0] for row in sessions[0]["rows"]])), *sessions[1:]]
    if not sessions or sessions == (book or {}).get("sessions"):
        return book
    return {"taken": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"), "sessions": sessions}


def newest_book():
    return feed.newest(feed.read_local(feed.LOCAL_OPTIONS, activity.unpack), feed.read_remote(feed.REMOTE_OPTIONS, activity.unpack))


def write(file, value):
    temporary = file.with_suffix(".tmp")
    temporary.write_bytes(activity.pack(value))
    os.replace(temporary, file)


def main():
    options = argparse.ArgumentParser(description="Collect unusual option activity.")
    options.add_argument("--publish", action="store_true", help="put a new day on the release that the app reads")
    chosen = options.parse_args()
    book = newest_book()
    held = feed.read_local(HELD_FILE, activity.unpack_held)
    today, complete = read_market()
    renewed = release(book, held, today)
    if renewed is not book:
        write(feed.LOCAL_OPTIONS, renewed)
        if chosen.publish:
            yahoo.publish(feed.LOCAL_OPTIONS)
        print(f"Released: {', '.join(day['day'] for day in renewed['sessions'])}")
    if complete and (not held or held["day"] < today):
        held = read_session(today)
        write(HELD_FILE, held)
        print(f"Holding {today} back until the next trading day opens: {len(held['rows'])} contracts")
    return 0


if __name__ == "__main__":
    sys.exit(main())

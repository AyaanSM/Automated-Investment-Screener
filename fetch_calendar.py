"""Downloads what is coming up: economic reports by country, share splits, dividend payments and earnings calls. Runs once a day on GitHub.

Usage:  python fetch_calendar.py       about a minute

Writes  data/world_events.csv    important reports of the coming weeks, outside the US (those come with the market snapshot)
        data/splits.csv          stocks in BullKnight that are about to split
        data/dividends.csv       the coming dividend payments of stocks in BullKnight
        data/calls.csv           the coming earnings calls that already have a time
"""

import functools
import re
import sys

import pandas as pd
from yfinance.data import YfData

import fetch_data as source
import fetch_market as quotes

DAYS = 30
PAGE = 100
MOST_PAGES = 4
COUNTRIES = {"IN": "India", "EU": "Eurozone", "DE": "Germany", "GB": "United Kingdom", "JP": "Japan", "CN": "China", "CA": "Canada"}
# How Yahoo's name for a report starts, and a plain one. The first match counts, and the rest is left out.
REPORTS = [
    (r"(cpi inflation|cpi yy|cpi prelim yy|cpi flash yy|hicp flash yy|cpi, overall nationwide|cpi inflation yy)", "Consumer inflation"),
    (r"(gdp|prelim gdp|flash gdp).*(yy|qq)", "Economic growth (GDP)"),
    (r"unemployment rate", "Unemployment"),
    (r"(repo rate|boe bank rate|bank rate|refinancing rate|deposit rate|jp boj rate decision|boj rate|boc rate decision|loan prime rate 1y|policy rate)", "Central bank interest rate"),
    (r"(nbs manufacturing pmi|s&p global mfg flash pmi|s&p global mfg pmi|hsbc mfg pmi)", "Factory activity"),
    (r"retail sales yy", "Retail sales"),
]


def plain_report(name):
    name = name.lower().strip()
    return next((plain for start, plain in REPORTS if re.match(start, name)), None)


def calendar(kind, fields, more=()):
    """Every row of one of Yahoo's calendars for the coming DAYS, or None if Yahoo doesn't answer."""
    now, rows = pd.Timestamp.now(tz="UTC"), []
    for page in range(MOST_PAGES):
        between = [{"operator": sign, "operands": ["startdatetime", f"{day:%Y-%m-%d}"]} for sign, day in (("gte", now), ("lte", now + pd.Timedelta(days=DAYS)))]
        body = {
            "sortType": "ASC", "entityIdType": kind, "sortField": "startdatetime", "includeFields": fields, "size": PAGE, "offset": page * PAGE,
            "query": {"operator": "and", "operands": [*between, *more]},
        }
        answer = quotes.ask(lambda: YfData().post(quotes.CALENDAR_URL, params={"lang": "en-US", "region": "US"}, body=body), quotes.WATCH_WAITS)
        try:
            document = answer["finance"]["result"][0]["documents"][0]
            found = [dict(zip([column["id"] for column in document["columns"]], row)) for row in document["rows"]]
        except (KeyError, IndexError, TypeError):
            return rows or None
        rows += found
        if len(found) < PAGE:
            break
    return rows


def world_events():
    """None if any country failed, so that a gap never looks like a quiet month."""
    events = {}
    for code, country in COUNTRIES.items():
        rows = calendar("economic_event", ["econ_release", "startdatetime", "period"], [{"operator": "eq", "operands": ["country_code", code]}])
        if rows is None:
            return None
        for row in rows:
            name = plain_report(row["econ_release"])
            if name:
                events.setdefault((code, name, row["startdatetime"][:10]), {"time": row["startdatetime"], "country": country, "name": name, "period": row.get("period") or ""})
    return pd.DataFrame(sorted(events.values(), key=lambda event: event["time"]), columns=["time", "country", "name", "period"])


def splits(known):
    rows = calendar("splits", ["ticker", "startdatetime", "old_share_worth", "share_worth"], [{"operator": "eq", "operands": ["region", "us"]}])
    if rows is None:
        rows = calendar("splits", ["ticker", "startdatetime", "old_share_worth", "share_worth"])
    if rows is None:
        return None
    return pd.DataFrame([
        {"date": row["startdatetime"][:10], "ticker": row["ticker"], "company": known[row["ticker"]], "before": row["old_share_worth"], "after": row["share_worth"]}
        for row in rows if row["ticker"] in known
    ], columns=["date", "ticker", "company", "before", "after"])


@functools.cache
def quotes_of(tickers):
    """Yahoo's quotes for these stocks, or None if too few came. Dividends and calls are both in them, so they are asked once."""
    found = quotes.fetch_quotes(list(tickers))
    return found if source.enough(found, list(tickers)) else None


def calls(known):
    """Earnings calls of the coming DAYS. Yahoo gives a time only once the company has announced it."""
    found, now = quotes_of(tuple(known)), pd.Timestamp.now(tz="UTC")
    if found is None:
        return None
    rows = []
    for ticker, quote in found.items():
        stamp = source.to_number(quote.get("earningsCallTimestampStart"))
        if stamp and now <= pd.Timestamp(stamp, unit="s", tz="UTC") <= now + pd.Timedelta(days=DAYS):
            rows.append({"time": pd.Timestamp(stamp, unit="s", tz="UTC").isoformat(), "ticker": ticker})
    return pd.DataFrame(rows, columns=["time", "ticker"]).sort_values(["time", "ticker"])


def dividends(known):
    """Payments of the coming DAYS. Yahoo gives the day a dividend is paid, not the last day to buy the stock for it."""
    found, now = quotes_of(tuple(known)), pd.Timestamp.now(tz="UTC").normalize()
    if found is None:
        return None
    rows = []
    for ticker, quote in found.items():
        stamp, yearly = source.to_number(quote.get("dividendDate")), source.to_number(quote.get("dividendRate"))
        day = pd.Timestamp(stamp, unit="s", tz="UTC").normalize() if stamp else None
        if day is not None and now <= day <= now + pd.Timedelta(days=DAYS) and yearly:
            rows.append({"date": f"{day:%Y-%m-%d}", "ticker": ticker, "company": known[ticker], "yearly": yearly, "yield": source.to_number(quote.get("dividendYield")), "marketCap": source.to_number(quote.get("marketCap"))})
    return pd.DataFrame(rows, columns=["date", "ticker", "company", "yearly", "yield", "marketCap"]).sort_values(["date", "marketCap"], ascending=[True, False])


def main():
    stocks = pd.read_csv(source.DATA_DIR / "stock_data.csv", keep_default_na=False, usecols=["ticker", "company"])
    known, failed = dict(zip(stocks["ticker"], stocks["company"])), 0
    for name, collect in (("dividends", lambda: dividends(known)), ("calls", lambda: calls(known)), ("splits", lambda: splits(known)), ("world_events", world_events)):
        table = collect()
        if table is None:
            print(f"{name} NOT SAVED: Yahoo didn't answer in full.")
            failed += 1
            continue
        source.save_csv(table, source.DATA_DIR / f"{name}.csv", index=False)
        print(f"{name}: {len(table)} rows")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

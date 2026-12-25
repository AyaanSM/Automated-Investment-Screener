"""Takes a snapshot of today's market. Runs on a schedule on GitHub, never for a visitor.

Usage:  python fetch_market.py            today's snapshot, in about a minute
        python fetch_market.py --watch    a new snapshot every minute until the market closes, each one published
        python fetch_market.py --closes   the daily closes every other page uses, in about twenty minutes

Writes  data/market_today.json.gz   quotes for every stock, index moves, headlines and what comes next
        data/prices.csv, breadth.csv, fund_prices.csv and commodities.csv, with --closes

Yahoo answers 300 symbols in one request, so a snapshot takes about 40 requests, half of them for
headlines. While watching, the 1,200 core stocks are renewed every minute and the 4,000 smaller ones every 5 minutes.
Measured on 2026-12-24: Yahoo gives most US stocks within seconds, but about 300 of the 1,200 in the core, nearly all listed on the New York Stock Exchange, about 15 minutes late. The "time" column has the time of each price.
"""

import argparse
import os
import subprocess
import sys
import time

import pandas as pd
import yfinance as yf
from yfinance.data import YfData

import fetch_data as source
import market_feed as feed
import market_groups as groups
import market_today as market

QUOTES_URL = "https://query1.finance.yahoo.com/v7/finance/quote"
CALENDAR_URL = "https://query1.finance.yahoo.com/v1/finance/visualization"
QUOTES_PER_REQUEST = 300
WAITS = (5, 20, 60)
WATCH_WAITS = (2, 5)  # shorter while watching, since the next round comes within a minute anyway
WATCH_EVERY = 60  # seconds between snapshots
LINES_EVERY, NEWS_EVERY, MORE_EVERY = 5 * 60, 15 * 60, 5 * 60
WATCH_LIMIT = 5.6 * 3600  # GitHub stops a job after six hours, and the next one in line takes over
MOST_FAILURES = 20  # in a row. After that the job ends with an error, which GitHub reports by email

INDEXES = {"^GSPC": "S&P 500", "^IXIC": "Nasdaq", "^DJI": "Dow 30", "^RUT": "Small companies"}
# name, and how the value is written
OTHERS = {
    "^VIX": ("Fear gauge (VIX)", "number"), "^TNX": ("10-year Treasury yield", "yield"), "CL=F": ("Oil", "dollars"),
    "GC=F": ("Gold", "dollars"), "BTC-USD": ("Bitcoin", "dollars"), "DX-Y.NYB": ("US dollar index", "number"),
}
SECTORS = {
    "XLK": "Information Technology", "XLF": "Financials", "XLV": "Health Care", "XLE": "Energy", "XLI": "Industrials",
    "XLY": "Consumer Discretionary", "XLP": "Consumer Staples", "XLU": "Utilities", "XLC": "Communication Services",
    "XLB": "Materials", "XLRE": "Real Estate",
}
# The start of Yahoo's name for each release, and a plain one. Hundreds more are left out.
EVENTS = {
    "fomc decision fed funds": "Federal Reserve interest rate decision",
    "non-farm payrolls": "Jobs report: jobs added", "unemployment rate": "Jobs report: unemployment rate",
    "cpi yy, nsa": "Consumer inflation (CPI)", "core cpi yy": "Consumer inflation without food and energy",
    "ppi final demand yy": "Producer inflation (PPI)", "pce price index yy": "The Fed's inflation measure (PCE)",
    "core pce price index yy": "The Fed's inflation measure without food and energy",
    "gdp advance": "Economic growth (GDP), first estimate", "gdp 2nd estimate": "Economic growth (GDP), second estimate",
    "gdp final": "Economic growth (GDP), final", "retail sales mm": "Retail sales",
    "ism manufacturing pmi": "Factory activity (ISM)", "ism n-mfg pmi": "Services activity (ISM)",
    "jolts job openings": "Job openings", "initial jobless clm": "New unemployment claims",
    "adp national employment": "Private jobs added (ADP)", "consumer confidence": "Consumer confidence",
    "u mich sentiment": "Consumer sentiment", "durable goods": "Factory orders for long-lasting goods",
}
NO_NEWS = {"headlines": [], "events": [], "stockHeadlines": {}}
EVENT_DAYS = 16
HEADLINES_PER_LIST = 5  # stocks at the top of each list whose headlines are fetched
HEADLINES_PER_STOCK = 2
HEADLINE_AGE = pd.Timedelta(days=3)


def forget_login():
    """Make yfinance ask Yahoo for a new access code.

    When Yahoo refuses the code request, yfinance keeps the refusal text as if it were the code, and every
    later request in the same run fails with HTTP 401.
    """
    yahoo = YfData()
    yahoo._crumb = None


def ask(call, waits=WAITS):
    """Run a request, waiting and retrying when Yahoo refuses it."""
    for wait in (*waits, None):
        try:
            answer = call()
            if answer.status_code == 200:
                return answer.json()
            problem = f"HTTP {answer.status_code}"
            if answer.status_code == 401:
                forget_login()
        except Exception as exc:
            problem = type(exc).__name__
        if wait is None:
            print(f"    gave up: {problem}")
            return None
        print(f"    {problem}, waiting {wait}s", flush=True)
        time.sleep(wait)


def fetch_quotes(symbols, waits=WAITS, timeout=30):
    quotes = {}
    for start in range(0, len(symbols), QUOTES_PER_REQUEST):
        batch = symbols[start:start + QUOTES_PER_REQUEST]
        answer = ask(lambda: YfData().get(QUOTES_URL, params={"symbols": ",".join(batch)}, timeout=timeout), waits)
        for quote in ((answer or {}).get("quoteResponse") or {}).get("result") or []:
            quotes[quote["symbol"]] = quote
        time.sleep(source.REQUEST_DELAY)
    return quotes


def change_of(quote):
    percent = source.to_number(quote.get("regularMarketChangePercent"))
    return None if percent is None else round(percent / 100, 6)


def stock_row(ticker, company, sector, quote, now):
    number = lambda key: source.to_number(quote.get(key))
    first = number("firstTradeDateMilliseconds")
    return {
        "ticker": ticker, "company": company, "sector": sector, "price": number("regularMarketPrice"),
        "change": change_of(quote), "volume": number("regularMarketVolume"),
        "averageVolume": number("averageDailyVolume3Month"), "marketCap": number("marketCap"),
        "open": number("regularMarketOpen"), "dayHigh": number("regularMarketDayHigh"), "dayLow": number("regularMarketDayLow"),
        "yearHigh": number("fiftyTwoWeekHigh"), "yearLow": number("fiftyTwoWeekLow"),
        "daysListed": None if first is None else int((now.timestamp() - first / 1000) // 86400),
        "time": number("regularMarketTime"), "nextEarnings": number("earningsTimestampStart"),
        "nextEarningsIsEstimate": bool(quote.get("isEarningsDateEstimate")),
    }


def board_row(quote):
    """A market on the dashboard. points is the change in the price itself."""
    points = source.to_number(quote.get("regularMarketChange"))
    return {
        "price": source.to_number(quote.get("regularMarketPrice")), "change": change_of(quote),
        "points": None if points is None else round(points, 6), "time": source.to_number(quote.get("regularMarketTime")),
        "open": source.to_number(quote.get("regularMarketOpen")), "dayHigh": source.to_number(quote.get("regularMarketDayHigh")),
        "dayLow": source.to_number(quote.get("regularMarketDayLow")), "volume": source.to_number(quote.get("regularMarketVolume")) or 0,
    }


def usable(quote):
    return bool(quote) and source.to_number(quote.get("regularMarketPrice")) is not None and change_of(quote) is not None


def fetch_day_lines(symbols):
    """Five-minute prices of the latest session, for the small charts. Empty lists on failure."""
    try:
        raw = yf.download(list(symbols), period="1d", interval="5m", progress=False, threads=False, auto_adjust=True)
        closes = raw["Close"]
        return {symbol: closes[symbol].dropna().round(2).tolist() if symbol in closes else [] for symbol in symbols}
    except Exception as exc:
        print(f"    no day lines: {type(exc).__name__}")
        return {symbol: [] for symbol in symbols}


def fetch_headlines(query, count):
    try:
        found = yf.Search(query, news_count=count, max_results=0).news
    except Exception as exc:
        print(f"    no headlines for {query}: {type(exc).__name__}")
        return []
    return [
        {"title": item["title"], "publisher": item.get("publisher", ""), "link": item["link"],
         "time": int(item["providerPublishTime"])}
        for item in found
        if item.get("title") and str(item.get("link", "")).startswith("https://") and item.get("providerPublishTime")
    ]


def recent(items, now):
    oldest = (now - HEADLINE_AGE).timestamp()
    return sorted((item for item in items if item["time"] >= oldest), key=lambda item: -item["time"])


def fetch_stock_headlines(table, now):
    """Recent headlines that name the stocks at the top of each list."""
    wanted = {}
    for name in market.LISTS:
        for ticker in market.movers(table, name, HEADLINES_PER_LIST).index:
            wanted[ticker] = table.at[ticker, "company"]
    out = {}
    for ticker, company in wanted.items():
        items = [item for item in recent(fetch_headlines(ticker, 8), now) if market.mentions(item["title"], ticker, company)]
        if items:
            out[ticker] = items[:HEADLINES_PER_STOCK]
        time.sleep(source.REQUEST_DELAY)
    return out


def plain_event(name):
    """The plain name for a release worth showing, or None. The longest match wins."""
    name = name.lower().strip()
    matches = [start for start in EVENTS if name.startswith(start)]
    return EVENTS[max(matches, key=len)] if matches else None


def fetch_events(now):
    """Important US economic releases in the coming two weeks."""
    fields = ["econ_release", "startdatetime", "period", "consensus_estimate", "prior_release_actual"]
    rows = []
    for offset in (0, 100, 200):
        body = {
            "sortType": "ASC", "entityIdType": "economic_event", "sortField": "startdatetime",
            "includeFields": fields, "size": 100, "offset": offset,
            "query": {"operator": "and", "operands": [
                {"operator": "gte", "operands": ["startdatetime", f"{now:%Y-%m-%d}"]},
                {"operator": "lte", "operands": ["startdatetime", f"{now + pd.Timedelta(days=EVENT_DAYS):%Y-%m-%d}"]},
                {"operator": "eq", "operands": ["country_code", "US"]},
            ]},
        }
        answer = ask(lambda: YfData().post(CALENDAR_URL, params={"lang": "en-US", "region": "US"}, body=body))
        try:
            document = answer["finance"]["result"][0]["documents"][0]
            names = [column["id"] for column in document["columns"]]
            page = [dict(zip(names, row)) for row in document["rows"]]
        except (KeyError, IndexError, TypeError):
            break
        rows += page
        if len(page) < 100:
            break
    events = {}
    for row in rows:
        name = plain_event(row["econ_release"])
        if name:
            events.setdefault((name, row["startdatetime"]), {
                "name": name, "time": row["startdatetime"], "period": row.get("period") or "",
            })
    return sorted(events.values(), key=lambda event: event["time"])


def read_market(waits=WAITS, timeout=30):
    """The prices of a snapshot, without charts, headlines and calendar. None if too few stocks answered."""
    now = pd.Timestamp.now(tz="UTC")
    known = pd.read_csv(source.DATA_DIR / "stock_data.csv", keep_default_na=False, usecols=["ticker", "company", "sector"])
    known = known[known["ticker"].isin(source.core_of(known["ticker"]))]
    funds = pd.read_csv(source.DATA_DIR / "funds.csv", keep_default_na=False, usecols=["ticker"])["ticker"].tolist()
    quotes = fetch_quotes(list(dict.fromkeys([*INDEXES, *OTHERS, *SECTORS, *groups.MARKETS, *funds, *known["ticker"]])), waits, timeout)
    stocks = [
        stock_row(row.ticker, row.company, row.sector, quotes[row.ticker], now)
        for row in known.itertuples(index=False) if row.ticker in quotes
    ]
    if len(stocks) < source.MIN_COVERAGE * len(known) or "^GSPC" not in quotes:
        print(f"Got {len(stocks)} of {len(known)} stocks, which is too few to use.")
        return None
    # A stock's quote tells whether shares trade right now. Index quotes close a little later.
    states = pd.Series([quotes[row["ticker"]].get("marketState") for row in stocks])
    return {
        "taken": now.isoformat(timespec="seconds"),
        "marketTime": pd.Timestamp(pd.Series([row["time"] for row in stocks]).median(), unit="s", tz="UTC").isoformat(timespec="seconds"),
        "state": states.mode().iloc[0],
        "indexes": [
            {"symbol": symbol, "name": name, "price": quotes[symbol]["regularMarketPrice"], "change": change_of(quotes[symbol]), "line": []}
            for symbol, name in INDEXES.items() if symbol in quotes and change_of(quotes[symbol]) is not None
        ],
        "others": [
            {"symbol": symbol, "name": name, "kind": kind, "price": quotes[symbol]["regularMarketPrice"],
             "change": change_of(quotes[symbol]), "points": source.to_number(quotes[symbol].get("regularMarketChange"))}
            for symbol, (name, kind) in OTHERS.items() if symbol in quotes and change_of(quotes[symbol]) is not None
        ],
        "sectors": [{"name": name, "change": change_of(quotes[symbol])} for symbol, name in SECTORS.items() if symbol in quotes],
        "board": {symbol: board_row(quotes[symbol]) for symbol in groups.MARKETS if usable(quotes.get(symbol))},
        "funds": [{"ticker": ticker, **board_row(quotes[ticker])} for ticker in funds if usable(quotes.get(ticker))],
        "stocks": stocks,
    }


def read_more(waits=WAITS, timeout=30):
    """The prices of the companies outside the core, or None if too few answered. No list ranks them, so they need less."""
    known = pd.read_csv(source.DATA_DIR / "stock_data.csv", keep_default_na=False, usecols=["ticker"])["ticker"].tolist()
    core = set(source.core_of(known))
    wanted = [ticker for ticker in known if ticker not in core]
    quotes = fetch_quotes(wanted, waits, timeout)
    rows = [{"ticker": ticker, **board_row(quotes[ticker])} for ticker in wanted if usable(quotes.get(ticker))]
    for row in rows:
        del row["points"]  # nothing shows it, and the file is read by the app every minute
    return rows if len(rows) >= source.MIN_COVERAGE * len(wanted) else None


def fetch_news(prices):
    """The slow part of a snapshot: headlines and the calendar."""
    now = pd.Timestamp(prices["taken"])
    return {
        "headlines": [
            item for item in recent(fetch_headlines("stock market today", 20), now) if market.about_us_market(item["title"])
        ][:8],
        "events": fetch_events(now),
        "stockHeadlines": fetch_stock_headlines(market.stock_table(prices), now),
    }


def with_lines(prices, lines):
    """Adds the small charts. They are renewed less often than the prices, so each ends at the price shown."""
    return prices | {"indexes": [
        item | {"line": [*lines[item["symbol"]], round(item["price"], 2)] if lines.get(item["symbol"]) else []}
        for item in prices["indexes"]
    ]}


def old_more():
    return (feed.read_local() or {}).get("more", [])


def take_snapshot():
    """Everything the Today page shows, or None if Yahoo didn't answer for enough stocks."""
    prices = read_market()
    if prices is None:
        print("NOT SAVED: the last snapshot was left alone.")
        return None
    return with_lines(prices, fetch_day_lines(INDEXES)) | {"more": read_more() or old_more()} | fetch_news(prices)


def save_snapshot(snapshot):
    temporary = feed.LOCAL_FILE.with_suffix(".tmp")
    temporary.write_bytes(feed.pack(snapshot))
    os.replace(temporary, feed.LOCAL_FILE)


def publish(file=feed.LOCAL_FILE):
    """Replace the file on GitHub that the app reads. Raises an error if GitHub doesn't take it."""
    done = subprocess.run(
        ["gh", "release", "upload", "market-data", str(file), "--clobber"], capture_output=True, text=True, timeout=60,
    )
    if done.returncode:
        raise RuntimeError(f"GitHub refused the snapshot: {done.stderr.strip()[:200]}")


def next_step(prices, now):
    """What the watch does at this moment: "wait" for the open, "go" on, or "stop"."""
    now = market.as_new_york(now)
    minute = now.hour * 60 + now.minute
    if now.day_of_week > 4 or minute >= 16 * 60 + 5:
        return "stop"
    if minute < 9 * 60 + 30:
        return "wait"
    # On holidays and after an early close Yahoo doesn't report regular trading. It can start a little late.
    trading = prices is None or (prices["state"] == "REGULAR" and market.session_date(prices) == now.date())
    return "go" if trading or minute < 9 * 60 + 45 else "stop"


class Watch:
    """Takes and publishes snapshots, and remembers the parts that aren't renewed every time."""

    def __init__(self):
        self.lines, self.news, self.more, self.lines_due, self.news_due, self.more_due = {}, None, None, 0, 0, 0

    def round(self):
        """One snapshot. Returns its prices, or raises an error."""
        started = time.monotonic()
        prices = read_market(WATCH_WAITS, timeout=15)
        if prices is None:
            raise RuntimeError("Yahoo didn't answer for enough stocks")
        if started >= self.lines_due:
            self.lines, self.lines_due = fetch_day_lines(INDEXES), started + LINES_EVERY
        if self.news is None:  # the headlines take a while, so show the first prices without waiting for them
            old = feed.read_local() or {}
            self.news = {key: old.get(key) or empty for key, empty in NO_NEWS.items()}
        if started >= self.more_due:
            more = read_more(WATCH_WAITS, timeout=15)
            # After a refusal the old prices stay, each with its own time, and the next round tries again.
            self.more = more or self.more or old_more()
            self.more_due = started + MORE_EVERY if more is not None else 0
        save_snapshot(with_lines(prices, self.lines) | {"more": self.more} | self.news)
        publish()
        if started >= self.news_due:
            self.news, self.news_due = fetch_news(prices), started + NEWS_EVERY  # goes out with the next round
        return prices


def watch(minutes=None):
    """Publish a new snapshot every minute until the market closes. minutes sets a fixed length, for a test."""
    began, watcher, prices, failures = time.monotonic(), Watch(), None, 0
    while True:
        length = time.monotonic() - began
        step = next_step(prices, pd.Timestamp.now(tz="UTC"))
        if (length >= minutes * 60) if minutes else (step == "stop" or length >= WATCH_LIMIT):
            return True
        if step == "wait" and not minutes:
            time.sleep(20)
            continue
        started = time.monotonic()
        try:
            prices, failures, result = watcher.round(), 0, "published"
        except Exception as exc:  # one bad minute must not end the day
            failures, result = failures + 1, f"failed: {type(exc).__name__}: {exc}"
        spent = time.monotonic() - started
        print(f"{pd.Timestamp.now(tz=market.NEW_YORK):%H:%M:%S} {result} ({spent:.0f}s)", flush=True)
        if failures >= MOST_FAILURES:
            print("Stopping: too many failures in a row.")
            return False
        # After failures, leave Yahoo alone for longer: one minute more each time, up to ten.
        time.sleep(max(WATCH_EVERY - spent, 1) + 60 * min(failures, 10))


def refresh_closes():
    """The daily closes behind every other page. Each file is replaced only when nearly everything answered."""
    tickers = pd.read_csv(source.DATA_DIR / "stock_data.csv", keep_default_na=False, usecols=["ticker"])["ticker"].tolist()
    funds = pd.read_csv(source.DATA_DIR / "funds.csv", keep_default_na=False, usecols=["ticker"])["ticker"].tolist()
    prices, fund_prices = source.fetch_prices(tickers, "2y"), source.fetch_prices(funds)
    # Stocks and SPY are compared with each other, so they have to be replaced together.
    if not source.enough(prices.columns, tickers) or fund_prices.shape[1] < source.MIN_COVERAGE * len(funds) or "SPY" not in fund_prices:
        print(f"Closes NOT SAVED: got {prices.shape[1]} of {len(tickers)} stocks and {fund_prices.shape[1]} of {len(funds)} funds.")
        return False
    source.save_daily_prices(prices)
    source.save_csv(fund_prices, source.DATA_DIR / "fund_prices.csv", index=True)
    source.save_price_returns(prices)
    source.save_commodities()
    print(f"Saved closes through {prices.index[-1]}")
    return True


def main():
    options = argparse.ArgumentParser(description="Take a snapshot of today's market.")
    options.add_argument("--closes", action="store_true", help="refresh the daily closes instead")
    options.add_argument("--watch", action="store_true", help="publish a snapshot every minute until the close")
    options.add_argument("--minutes", type=float, help="watch for this long whatever the market does, for a test")
    chosen = options.parse_args()
    if chosen.closes:
        return 0 if refresh_closes() else 1
    if chosen.watch:
        return 0 if watch(chosen.minutes) else 1
    snapshot = take_snapshot()
    if snapshot is None:
        return 1
    save_snapshot(snapshot)
    print(f"Saved {len(snapshot['stocks'])} quotes, market {snapshot['state']}, "
          f"{len(snapshot['stockHeadlines'])} stocks with headlines, {len(snapshot['events'])} events")
    return 0


if __name__ == "__main__":
    sys.exit(main())

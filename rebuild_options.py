"""Rebuilds finished days of unusual option activity that were never collected, from each contract's daily volumes at Yahoo.

Usage:  python rebuild_options.py 2026-12-17 2026-12-23    the trading days from the first through the last, in about three hours

Writes  data/option_activity.json.gz, with the rebuilt days added. Commit it to publish them. The next run of
        options.yml adds its day to them and puts all on the release.

Yahoo keeps the volume of every past day, but not how many contracts were open. So the days are found with a stricter rule:
the contract traded more that day than on all its earlier days together. No more contracts can be open than ever traded, so
these did trade more than were open before. Contracts that fail only the stricter rule are missing.
Measured on 600 contracts found the normal way for 2026-12-24: the stricter rule finds 59% of them, with 66% of the money. Of 118
that it found in a random sample, 2 shouldn't have been, because Yahoo's volumes have small gaps.
Also missing: contracts that ended before Yahoo was asked, and ones that few people hold or trade any more.
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from yfinance.data import YfData

import fetch_data as source
import fetch_market as yahoo
import fetch_options as options
import market_feed as feed
import option_activity as activity

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
CANDIDATES_FILE = source.DATA_DIR.parent / ".cache" / "option_candidates.parquet"
TRADED, OPEN, OPEN_MONEY = 250, 250, 100_000  # a contract is looked at if it still trades this much, or this much of it is open
PROGRESS_FILE = CANDIDATES_FILE.with_name("option_progress.jsonl")  # what was found so far, so that a second try goes on from there
AT_ONCE, BATCH = 4, 100
BATCH_SECONDS = 12  # Yahoo paused us after 50,000 requests in an hour, so this asks for half as many
PAUSES = (300, 600, 1200, 1800)  # seconds to leave Yahoo alone after a refusal
EVER = 1_600_000_000  # Yahoo gives daily volumes only between two dates. This is in 2020, before any contract that trades now


def list_by(field, least):
    """Every contract with at least this much of field ("dayvolume" or "open_interest")."""
    name = {"dayvolume": "regularMarketVolume", "open_interest": "openInterest"}[field]
    rows, offset, most = {}, 0, None
    while True:
        limits = [{"operator": "gte", "operands": [field, least]}, {"operator": "gte", "operands": ["intradayprice", 0.05]}]
        if most is not None:
            limits.append({"operator": "lte", "operands": [field, most]})
        body = {"quoteType": "OPTION", "sortField": field, "sortType": "DESC", "size": options.PAGE, "offset": offset,
                "query": {"operator": "and", "operands": limits}, "userId": "", "userIdType": "guid"}
        answer = yahoo.ask(lambda: YfData().post(options.SCREENER_URL, params={"lang": "en-US", "region": "US"}, body=body))
        quotes = answer["finance"]["result"][0]["quotes"]
        rows |= {quote["symbol"]: options.contract_row(quote) for quote in quotes}
        if len(quotes) < options.PAGE:
            return rows
        offset += options.PAGE
        if offset > options.DEEPEST:
            offset, most = 0, int(quotes[-1][name])
            print(f"    {field} down to {most}: {len(rows):,} contracts", flush=True)


def closes():
    """Daily closes of the stocks and funds, by day and ticker."""
    read = lambda name: pd.read_csv(source.DATA_DIR / name, index_col=0)
    return read("prices.csv").join(read("fund_prices.csv"))


def candidates(prices):
    """The contracts worth asking about: on a share we have prices for, and not far in the money by any day's price."""
    table = pd.DataFrame((list_by("dayvolume", TRADED) | list_by("open_interest", OPEN)).values())
    table = table[table["ticker"].isin(prices.columns)]
    low, high = table["ticker"].map(prices.min()), table["ticker"].map(prices.max())
    near = (table["strike"] >= low * (1 - activity.DEEP)).where(table["kind"].eq(activity.CALL), table["strike"] <= high * (1 + activity.DEEP))
    held = table["open"] * table["price"] * activity.SHARES >= OPEN_MONEY
    money = table[["open", "volume"]].max(axis=1) * table["price"]  # the largest first, as they matter most if Yahoo stops answering
    return table.loc[money[near & (held | (table["volume"] >= TRADED))].sort_values(ascending=False).index].reset_index(drop=True)


def history(symbol):
    """Volume and closing price of every day a contract traded, by day as text. None if Yahoo doesn't have it."""
    params = {"period1": EVER, "period2": int(time.time()), "interval": "1d"}
    answer = YfData().get(CHART_URL + symbol, params=params)
    if answer.status_code == 404:
        return None
    if answer.status_code != 200:
        raise RuntimeError(f"HTTP {answer.status_code}")
    chart = answer.json()["chart"]["result"][0]
    if "timestamp" not in chart:
        return None
    days = pd.to_datetime(chart["timestamp"], unit="s", utc=True).tz_convert("America/New_York").strftime("%Y-%m-%d")
    quote = chart["indicators"]["quote"][0]
    return pd.DataFrame({"volume": quote["volume"], "price": quote["close"]}, index=days, dtype=float).groupby(level=0).agg({"volume": "sum", "price": "last"})


def found_days(contract, days):
    """(day, row) for each of the days on which a contract traded more than on all days before."""
    past = history(contract["symbol"])
    if past is None:
        return []
    before = past["volume"].cumsum().shift(fill_value=0)
    return [
        (day, contract | {"volume": past.at[day, "volume"], "price": past.at[day, "price"], "open": before[day],
                          "time": pd.Timestamp(f"{day} 16:00", tz="America/New_York").timestamp()})
        for day in days if day in past.index and past.at[day, "volume"] > before[day]
    ]


def ask_all(contracts, days):
    """What found_days gives for each batch of contracts. Continues where an earlier try ended."""
    done = [json.loads(line) for line in PROGRESS_FILE.read_text().splitlines()] if PROGRESS_FILE.exists() else []
    yield from done
    with ThreadPoolExecutor(AT_ONCE) as pool, PROGRESS_FILE.open("a") as progress:
        for start in range(len(done) * BATCH, len(contracts), BATCH):
            began = time.monotonic()
            for wait in (*PAUSES, None):
                try:
                    found = [item for items in pool.map(lambda contract: found_days(contract, days), contracts[start:start + BATCH]) for item in items]
                    break
                except Exception as exc:
                    print(f"    {type(exc).__name__} at {start:,}, waiting {wait}s", flush=True)
                    if wait is None:
                        raise
                    time.sleep(wait)
            progress.write(json.dumps(found) + "\n")
            progress.flush()
            if start % 5000 == 0:
                print(f"    {start:,}", flush=True)
            yield found
            time.sleep(max(BATCH_SECONDS - (time.monotonic() - began), 0))


def rebuild(rows, day, prices, names):
    """A saved day, in the form of fetch_options.read_session."""
    close, change = prices.loc[day], prices.pct_change(fill_method=None).loc[day]
    number = lambda value: None if pd.isna(value) else round(float(value), 6)
    shares = {ticker: {"name": names.at[ticker, "company"], "type": names.at[ticker, "type"], "price": number(close[ticker]), "change": number(change[ticker])}
              for ticker in {row["ticker"] for row in rows}}
    found = activity.unusual(pd.DataFrame(rows), shares, day).assign(later=None)
    return {"day": day, "rebuilt": True, "shares": {ticker: shares[ticker] for ticker in found["ticker"].unique()},
            "rows": found[activity.COLUMNS].astype(object).values.tolist()}


def main():
    first, last = sys.argv[1:3]
    prices = closes()
    days = [day for day in prices.index if first <= day <= last]
    if not days or days[-1] >= prices.index[-1]:
        sys.exit("Each day needs a later one that has opened. See fetch_options.py for why.")
    names = pd.concat([
        pd.read_csv(source.DATA_DIR / "stock_data.csv", keep_default_na=False, usecols=["ticker", "company"]).assign(type=activity.STOCK),
        pd.read_csv(source.DATA_DIR / "funds.csv", keep_default_na=False, usecols=["ticker", "name"]).rename(columns={"name": "company"}).assign(type=activity.FUND),
    ]).drop_duplicates("ticker").set_index("ticker")
    if not CANDIDATES_FILE.exists():  # kept, so that a second try can go straight on
        CANDIDATES_FILE.parent.mkdir(exist_ok=True)
        candidates(prices.loc[days]).to_parquet(CANDIDATES_FILE)
    contracts = pd.read_parquet(CANDIDATES_FILE).to_dict("records")
    print(f"Asking for the past of {len(contracts):,} contracts", flush=True)
    rows = {day: [] for day in days}
    for found in ask_all(contracts, days):
        for day, row in found:
            rows[day].append(row)
    book = options.newest_book() or {"sessions": []}
    kept = [day for day in book["sessions"] if day["day"] not in rows]
    for day in days:
        session = rebuild(rows[day], day, prices, names)
        print(f"{day}: {len(session['rows'])} contracts")
        kept = activity.add_day(kept, session)
    options.write(feed.LOCAL_OPTIONS, {"taken": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"), "sessions": kept})


if __name__ == "__main__":
    main()

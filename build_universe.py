"""Rebuild tickers.csv: every company with shares on the NYSE, Nasdaq or NYSE American, about 5,000.

Usage:  python build_universe.py

Indexes change every quarter, so rerun this about that often, then run fetch_data.py.
It replaces tickers.csv, so keep a copy first if you maintain your own list.

How the list is built
    1. Every member of the S&P 500, S&P MidCap 400, Nasdaq-100 and Dow 30.
    2. The most-traded other US companies until there are CORE_SIZE stocks. "Most traded"
       is the three-month average daily volume times the share price, so that a $2 stock doesn't
       outrank a $500 stock just because more of its shares change hands.
    3. Every other company on the three exchanges, marked LISTED. Foreign companies count here, because
       their shares trade in New York in dollars.
    4. One share class per company, the most traded one. Two classes of the same company move
       together, so listing both would only repeat it.

The first two groups are the core. Scores compare every stock with the core, so that thousands of very small
companies don't change what a good score means. See screener_engine.py.

Limits to know about
    - Today's members only. Companies that failed or were bought are missing (survivorship bias).
    - The index lists are free community copies, not official files, and can lag by a few days.
    - The core's top-up covers companies that Nasdaq's listing data places in the United States and that
      report in US dollars. Index members are always kept, including the few foreign companies in the Nasdaq-100.
    - Preferred shares, warrants, rights, notes, closed-end funds and shell companies looking for a business to
      buy (SPACs) are left out by their names, so a few can slip through or be missed. fetch_data.py leaves out the
      shell companies that only Yahoo recognizes.
    - Shares that trade off the exchanges (over the counter) are left out.
"""

import io
import json
import re
import sys
import time

import pandas as pd
import requests
import yfinance as yf

from fetch_data import RATE_LIMIT_WAITS, TICKERS_FILE, YAHOO_READY_WAITS, to_number, wait_for_yahoo
from fetch_market import fetch_quotes

CORE_SIZE = 1200
FEWEST_LISTED = 4500  # fewer than this means that a source was incomplete
MIN_MARKET_CAP = 500e6
MIN_DAILY_SHARES = 50_000
PAGE_SIZE = 250  # the most Yahoo returns at once

GITHUB = "https://raw.githubusercontent.com/"
SP500_URL = GITHUB + "datasets/s-and-p-500-companies/main/data/constituents.csv"
# Index name: (address, symbol column, fewest and most members a healthy file can have)
INDEXES = {
    "S&P 500": (SP500_URL, "Symbol", 495, 510),
    "S&P MidCap 400": (
        GITHUB + "benjaminpo/finance-dataset/main/config/listings/sp400-constituents.csv",
        "Symbol", 390, 410,
    ),
    "Nasdaq-100": (
        GITHUB + "unliftedq/index-constitution/main/latest/nasdaq100.csv", "symbol", 98, 105,
    ),
    "Dow 30": (GITHUB + "unliftedq/index-constitution/main/latest/dow30.csv", "symbol", 30, 30),
}
LISTINGS_URL = GITHUB + "rreichel3/US-Stock-Symbols/main/{0}/{0}_full_tickers.json"
MOST_TRADED = "Most traded"
LISTED = "Listed"  # on an exchange, but not part of the core

# What isn't a share in a business, by how the exchanges describe it.
NOT_SHARES = re.compile(
    r"Preferred (?:Stock|Share)|Preference|Warrant|\bRights?$|\bRights? to|\bUnits?$|Units?,? each|Notes\b|Debenture|Subordinated"
    r"|\d%|\bETF\b|\bETN\b|1/\d+th|STRATS|Synthetic Fixed", re.IGNORECASE)
REAL_SHARES = re.compile(  # partnerships, and foreign shares that say what each one stands for
    r"Common Units|Limited Partner|American Depositary|Global Depositary", re.IGNORECASE)
SHELLS = re.compile(r"Acquisitions? (?:Corp|Co\b|Company|Limited|Ltd|Inc|Holding)|Liquidity Opportunity Vehicle", re.IGNORECASE)
FUNDS = re.compile(
    r"\bFund\b|Municipal|Term Trust|Tax.Free|Portfolio\b|Oxford Lane|Eagle Point|OFS Credit|FS Credit Opp|Calamos L|Royce |abrdn"
    r"|Gabelli .*(?:Trust|Utility)|GAMCO N|Blackrock .*(?:Trust|Resources|Term)|Eaton Vance|Invesco .*Trust|Western Asset Inv"
    r"|Sprott Focus|Corporate Investors|Participation Investors|General American Investors|Tortoise Energy Inf|XAI |Thornburg Inc|ArrowMark"
    r"|Equus Total|Angel Oak Fin|Ives Ultra|Destiny Tech100|Pershing Square USA|Powerlaw|Robostrategy|Pearl Diver|ASA Gold", re.IGNORECASE)

HEADER = """\
# Stocks covered: {count} on US exchanges, built by build_universe.py on {date}.
# Lines that start with # are ignored by fetch_data.py.
# TO REFRESH: python build_universe.py (about once a quarter), then python fetch_data.py
# TO USE YOUR OWN LIST: replace the rows below the header and rerun: python fetch_data.py
# Only the ticker column is required. Blank or missing company and sector values are filled from Yahoo.
# Share classes work either way: BRK.B and BRK-B are treated as the same ticker.
# The source column says why a stock is here. It is for reading only.
"""


def clean_symbol(symbol):
    """Yahoo writes share classes with a dash: BRK-B, where others use BRK.B or BRK/B."""
    return re.sub(r"[./]", "-", str(symbol).strip().upper())


def tidy_name(name):
    """Drop the legal ending, so that "Snowflake Inc." reads "Snowflake"."""
    ending = r",?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Limited|Ltd\.?|plc|L\.P\.)$"
    return re.sub(ending, "", str(name).strip(), flags=re.IGNORECASE)


# ---------------------------------------------------------------- downloads

def download(url):
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.text


def read_index_members():
    """Return {ticker: [index names]}. Stops if a list has an unlikely number of members."""
    members = {}
    for name, (url, column, fewest, most) in INDEXES.items():
        table = pd.read_csv(io.StringIO(download(url)), dtype=str, keep_default_na=False)
        symbols = sorted({clean_symbol(symbol) for symbol in table[column] if symbol.strip()})
        if not fewest <= len(symbols) <= most:
            raise ValueError(f"The {name} list has {len(symbols)} members, expected {fewest}-{most}.")
        print(f"{name}: {len(symbols)} members")
        for symbol in symbols:
            members.setdefault(symbol, []).append(name)
    return members


def read_sp500_details():
    """Company name and official GICS sector for S&P 500 members, by ticker."""
    table = pd.read_csv(io.StringIO(download(SP500_URL)), dtype=str, keep_default_na=False)
    table["ticker"] = table["Symbol"].map(clean_symbol)
    return table.set_index("ticker")[["Security", "GICS Sector"]]


def read_listings():
    """Name and home country of every stock on the NYSE, Nasdaq and NYSE American, by ticker."""
    frames = [
        pd.DataFrame(json.loads(download(LISTINGS_URL.format(exchange))))
        for exchange in ("nasdaq", "nyse", "amex")
    ]
    listings = pd.concat(frames, ignore_index=True)
    listings["ticker"] = listings["symbol"].map(clean_symbol)
    return listings.drop_duplicates("ticker").set_index("ticker")[["name", "country", "industry"]]


def read_page(query, offset):
    """One page of Yahoo's screener. Waits and retries, because the first call is often refused."""
    waits = YAHOO_READY_WAITS if offset == 0 else RATE_LIMIT_WAITS
    for wait in (*waits, None):
        try:
            return yf.screen(query, offset=offset, size=PAGE_SIZE, sortField="avgdailyvol3m", sortAsc=False)
        except Exception as exc:
            if wait is None:
                raise
            print(f"    Yahoo refused ({type(exc).__name__}), waiting {wait}s", flush=True)
            time.sleep(wait)


def read_traded_stocks():
    """Every US-listed stock of a reasonable size, with its average daily dollar volume."""
    field = yf.EquityQuery
    query = field("and", [
        field("eq", ["region", "us"]),
        field("is-in", ["exchange", "NMS", "NYQ", "NGM", "NCM", "ASE"]),
        field("gt", ["intradaymarketcap", MIN_MARKET_CAP]),
        field("gt", ["avgdailyvol3m", MIN_DAILY_SHARES]),
    ])
    quotes, total = [], 1
    while len(quotes) < total:
        page = read_page(query, len(quotes))
        if not page["quotes"]:
            break
        quotes += page["quotes"]
        total = page["total"]
        time.sleep(0.5)
    columns = [
        "symbol", "longName", "quoteType", "financialCurrency", "averageDailyVolume3Month",
        "regularMarketPrice",
    ]
    stocks = pd.DataFrame(quotes).reindex(columns=columns).drop_duplicates("symbol")
    stocks["ticker"] = stocks["symbol"].map(clean_symbol)
    stocks["dollarVolume"] = stocks["averageDailyVolume3Month"] * stocks["regularMarketPrice"]
    print(f"Yahoo: {len(stocks)} actively traded US listings")
    return stocks.set_index("ticker")


# ---------------------------------------------------------------- selection (no network)

def is_business(listings):
    """True for each listing that is the ordinary share of a company with a business."""
    name = listings["name"].fillna("")
    shares = ~name.str.contains(NOT_SHARES) | (name.str.contains(REAL_SHARES) & ~name.str.contains("Warrant", case=False))
    shell = name.str.contains(SHELLS) | listings["industry"].eq("Blank Checks")
    return shares & ~shell & ~name.str.contains(FUNDS) & ~listings.index.str.contains("^", regex=False)


def add_listed(core, quotes, listings):
    """The core plus every other company that Yahoo has a price and a size for.

    core    ticker, company and source, from choose_core
    quotes  Yahoo's quotes by ticker
    """
    rows = []
    for ticker in listings.index[is_business(listings)].difference(core["ticker"]):
        quote = quotes.get(ticker) or {}
        price, shares = to_number(quote.get("regularMarketPrice")), to_number(quote.get("averageDailyVolume3Month"))
        if quote.get("quoteType") == "EQUITY" and quote.get("currency") == "USD" and price and to_number(quote.get("marketCap")):
            company = tidy_name(quote.get("longName") or quote.get("shortName") or "")
            rows.append({"ticker": ticker, "company": company, "source": LISTED, "traded": price * (shares or 0)})
    more = pd.DataFrame(rows, columns=["ticker", "company", "source", "traded"]).sort_values("traded", ascending=False, kind="stable")
    # Core names come partly from the S&P 500 file, so Yahoo's name decides whether a company is already there.
    named = {tidy_name((quotes.get(ticker) or {}).get("longName") or "").lower() for ticker in core["ticker"]}
    names = more["company"].str.lower()
    more = more[names.eq("") | ~(names.isin(named) | names.duplicated())]
    return pd.concat([core, more.drop(columns="traded")], ignore_index=True)


def choose_core(members, traded, listings, size=CORE_SIZE):
    """Pick the core. Returns a frame with ticker, company and source.

    members   {ticker: [index names]}
    traded    by ticker: longName, quoteType, financialCurrency, dollarVolume
    listings  by ticker: name, country
    """
    stocks = traded.join(listings, how="left")
    # An index member can be missing from Yahoo's screen, for example when few shares trade.
    stocks = stocks.reindex(stocks.index.union(list(members)))
    # A blank name is filled from Yahoo by fetch_data.py.
    stocks["company"] = stocks["longName"].fillna("").map(tidy_name)
    stocks["isMember"] = stocks.index.isin(list(members))

    description = stocks["name"].fillna("")
    can_top_up = (
        stocks["quoteType"].eq("EQUITY")
        & stocks["country"].eq("United States")
        & stocks["financialCurrency"].eq("USD")
        & ~description.str.contains(r"Depositary|Preferred|Fund\b|Notes due|Warrant", case=False)
    )
    stocks = stocks[stocks["isMember"] | can_top_up].copy()

    # Index members first, then by money traded. The first row of each company is the one kept.
    stocks = stocks.sort_values(["isMember", "dollarVolume"], ascending=False, kind="stable")
    same_company = stocks["company"].ne("") & stocks.duplicated("company")
    dropped = stocks.index[same_company & stocks["isMember"]].tolist()
    if dropped:
        print("Left out as second share classes: " + ", ".join(dropped))
    stocks = stocks[~same_company]

    chosen = stocks.head(max(size, int(stocks["isMember"].sum()))).copy()
    chosen["source"] = ["; ".join(members.get(ticker, [MOST_TRADED])) for ticker in chosen.index]
    return chosen.rename_axis("ticker").reset_index()[["ticker", "company", "source"]]


def main():
    try:
        members = read_index_members()
        details = read_sp500_details()
        listings = read_listings()
        core = choose_core(members, read_traded_stocks(), listings)
        if not wait_for_yahoo():
            raise ConnectionError("Yahoo isn't answering")
        wanted = listings.index[is_business(listings)].union(core["ticker"])
        universe = add_listed(core, fetch_quotes(list(wanted)), listings)
        if len(universe) < FEWEST_LISTED:
            raise ValueError(f"Only {len(universe)} companies were found, expected at least {FEWEST_LISTED}.")
    except Exception as exc:
        print(f"\nNOT SAVED: {type(exc).__name__}: {exc}\ntickers.csv was left untouched.")
        return 1

    official = universe["ticker"].map(details["Security"])
    universe["company"] = official.fillna(universe["company"])
    # Blank sectors are filled from Yahoo by fetch_data.py.
    universe["sector"] = universe["ticker"].map(details["GICS Sector"]).fillna("")
    universe = universe[["ticker", "company", "sector", "source"]].sort_values("ticker")

    with open(TICKERS_FILE, "w", encoding="utf-8", newline="") as file:
        file.write(HEADER.format(count=len(universe), date=f"{pd.Timestamp.now():%Y-%m-%d}"))
        universe.to_csv(file, index=False)
    count = universe["source"].value_counts()
    print(f"\nSaved {len(universe)} stocks: {len(universe) - count[MOST_TRADED] - count[LISTED]} index members, "
          f"{count[MOST_TRADED]} added by trading volume and {count[LISTED]} other companies.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

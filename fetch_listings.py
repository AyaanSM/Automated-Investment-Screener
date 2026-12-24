"""Finds companies that started trading in the past year, and ones expected soon. Takes about ten minutes.

Usage:  python fetch_listings.py

Writes  data/new_listings.csv      companies that began trading in the past year, with their first and latest prices
        data/listing_prices.csv.gz their daily closes
        data/coming_listings.csv   companies on the calendar for the coming weeks

Yahoo's calendar mixes new companies with new funds, companies that only moved exchange, and blank-check
companies. A company counts as new here when its first price ever is within a few days of its calendar date
and Yahoo describes it as a stock in a real industry. Offer prices are missing from the calendar, so returns
start at the first day's close. That leaves out any first-day jump, which only buyers in the offering got.
"""

import datetime
import sys
import time

import pandas as pd
import yfinance as yf

import fetch_data as source

DAYS_BACK, DAYS_AHEAD = 365, 45
PAGE = 100
# Funds, blank-check companies and extra share classes, recognised by name.
NOT_COMPANIES = (
    r"(?i)\betfs?\b|\btrust\b|\bfunds?\b|portfolios?\b|when.issued|ex.distribution|\bunits?\b|warrants?\b|\brights?\b|"
    r"acquisition|merger corp|\bspac\b|\bseries\b|\bnotes?\b|preferred|proshares|direxion|ishares|bank of montreal|"
    r"global markets holdings|dimensions group|capital corp"
)
# What Yahoo adds after a company's name.
SHARE_WORDS = (
    r"(?i)\s*\(to be renamed.*?\)|\s+(class [a-z] )?(common|ordinary) (stock|shares?).*$|\s+american deposit[ao]ry shares.*$"
)
DAYS_APART = 7  # between the calendar date and the first price
BLANK_CHECK = "Shell Companies"
COLUMNS = ["ticker", "company", "sector", "industry", "listed", "firstClose", "lastClose", "highestClose", "marketCap", "days"]


def fetch_calendar(today):
    start, end = today - datetime.timedelta(days=DAYS_BACK), today + datetime.timedelta(days=DAYS_AHEAD)
    calendar, pages = yf.Calendars(start=start, end=end), []
    for offset in range(0, 5000, PAGE):
        page = calendar.get_ipo_info_calendar(limit=PAGE, offset=offset)
        if page is None or page.empty:
            break
        pages.append(page)
        if len(page) < PAGE:
            break
    if not pages:
        return pd.DataFrame(columns=["ticker", "company", "date"])
    table = pd.concat(pages).reset_index()
    return pd.DataFrame({
        "ticker": table["Symbol"], "company": table["Company"], "exchange": table["Exchange"],
        "date": pd.to_datetime(table["Date"], utc=True).dt.tz_localize(None).dt.normalize(),
    }).dropna(subset=["ticker", "company", "date"]).drop_duplicates("ticker")


def keep_companies(calendar):
    kept = calendar[~calendar["company"].str.contains(NOT_COMPANIES, regex=True)].copy()
    kept["company"] = kept["company"].str.replace(SHARE_WORDS, "", regex=True).str.strip()
    return kept


def fetch_closes(tickers):
    frames = []
    for start in range(0, len(tickers), source.PRICE_BATCH_SIZE):
        frames.append(source.download_closes(tickers[start:start + source.PRICE_BATCH_SIZE], period="2y"))
        time.sleep(source.REQUEST_DELAY)
    prices = pd.concat([frame for frame in frames if not frame.empty], axis=1).sort_index()
    prices.index = pd.to_datetime(prices.index).tz_localize(None)
    return source.drop_unfinished_day(prices)


def newly_traded(prices, dates):
    """Tickers whose first price ever is close to their calendar date. prices must start well before the dates."""
    first = prices.apply(lambda column: column.first_valid_index())
    gap = (pd.to_datetime(first) - dates.reindex(first.index)).abs()
    return first[gap <= pd.Timedelta(days=DAYS_APART)].index.tolist()


def describe(ticker, company, closes):
    info = source.fetch_info(ticker) or {}
    if info.get("quoteType") != "EQUITY" or info.get("industry") in (None, BLANK_CHECK):
        return None
    closes = closes.dropna()
    return {
        "ticker": ticker, "company": company, "sector": source.YAHOO_TO_GICS.get(info.get("sector"), info.get("sector")),
        "industry": info["industry"], "listed": closes.index[0], "firstClose": closes.iloc[0], "lastClose": closes.iloc[-1],
        "highestClose": closes.max(), "marketCap": source.to_number(info.get("marketCap")), "days": len(closes),
    }


def main():
    today = pd.Timestamp.now(tz="America/New_York").date()
    calendar = keep_companies(fetch_calendar(today))
    past = calendar[calendar["date"] <= pd.Timestamp(today)]
    if len(past) < 50:
        print(f"NOT SAVED: the calendar gave only {len(past)} past listings. The old files were left alone.")
        return 1
    # An extra year of prices shows which "new" names had been trading all along.
    prices = fetch_closes(past["ticker"].tolist())
    found = newly_traded(prices, past.set_index("ticker")["date"])
    names, rows = past.set_index("ticker")["company"], []
    print(f"{len(found)} of {len(past)} names really are new", flush=True)
    for ticker in found:
        row = describe(ticker, names[ticker], prices[ticker])
        if row:
            rows.append(row)
        time.sleep(source.REQUEST_DELAY)
    listings = pd.DataFrame(rows, columns=COLUMNS).sort_values("listed", ascending=False)
    if len(listings) < 20:
        print(f"NOT SAVED: only {len(listings)} listings could be described. The old files were left alone.")
        return 1
    source.save_csv(listings, source.DATA_DIR / "new_listings.csv", index=False)
    closes = prices[listings["ticker"]].dropna(how="all").rename_axis("date").round(3)
    closes.to_csv(source.DATA_DIR / "listing_prices.csv.gz", compression={"method": "gzip", "mtime": 0})
    coming = calendar[calendar["date"] > pd.Timestamp(today)].sort_values("date")
    source.save_csv(coming, source.DATA_DIR / "coming_listings.csv", index=False)
    print(f"Saved {len(listings)} new listings and {len(coming)} expected ones")
    return 0


if __name__ == "__main__":
    sys.exit(main())

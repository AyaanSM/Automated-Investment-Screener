"""Data ingestion: the only file that talks to Yahoo Finance.

Usage:  python fetch_data.py

Reads   tickers.csv
Writes  data/stock_data.csv  one row of fundamentals per ticker
        data/prices.csv      one year of daily adjusted closes, one column per ticker
        data/breadth.csv     how many stocks took part in each day's moves, over the same year
        data/monthly_prices.csv.gz  ten years of month-end adjusted closes, plus SPY
        data/monthly_closes.csv.gz  the same months at the price that was quoted, adjusted for splits only
        data/commodities.csv one year of daily futures prices for raw materials

Units in stock_data.csv
    returnOnEquity, operatingMargins, revenueGrowth, dividendYield   decimals (0.15 = 15%)
    debtToEquity                                                     ratio (1.5 = 1.5x)
    marketCap, freeCashflow                                          US dollars
The columns after dividendYield are listed in EXTRA_FIELDS. They come from the same Yahoo response, so
they add no requests: shares and margins are decimals, dates are YYYY-MM-DD, money is in US dollars.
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

import countries
from price_signals import YEAR, breadth
from relative_returns import price_only
from screener_engine import LISTED

BASE_DIR = Path(__file__).resolve().parent
TICKERS_FILE = BASE_DIR / "tickers.csv"
DATA_DIR = BASE_DIR / "data"

REQUEST_DELAY = 0.1  # seconds between calls
RATE_LIMIT_WAITS = (15, 45, 90)  # seconds to back off when Yahoo returns "too many requests"
# Yahoo often refuses the first request of a run for a few minutes, so wait longer before giving up.
YAHOO_READY_WAITS = (15, 30, 60, 120, 240, 300)
PRICE_BATCH_SIZE = 25
PRICE_THREADS = 4  # price requests at the same time, which is eight times as fast as one after another
COMMODITIES = {
    "CL=F": "Crude oil", "NG=F": "Natural gas", "RB=F": "Gasoline", "GC=F": "Gold", "SI=F": "Silver",
    "PL=F": "Platinum", "HG=F": "Copper", "ALI=F": "Aluminum", "HRC=F": "Steel", "LBR=F": "Lumber",
    "ZC=F": "Corn", "ZW=F": "Wheat", "ZS=F": "Soybeans", "KC=F": "Coffee", "CC=F": "Cocoa",
    "SB=F": "Sugar", "CT=F": "Cotton", "LE=F": "Cattle", "HE=F": "Hogs",
}
SHORT_HISTORY = 0.8  # retry a stock with less than this share of the usual number of trading days
PAYOUT_DAYS, PAYOUT_DROP = 15, 0.03  # a diversified fund this far behind the others in one day has paid something out
MAX_FAILURES_IN_A_ROW = 10  # Yahoo is blocking us at this point, so pause and check
MAX_PAUSES = 3  # give up for good after this many blocks in one run
MIN_COVERAGE = 0.9  # below this share of the core stocks, keep the old files instead of saving

# This script prints its own messages, so silence yfinance's much longer ones.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# Column name: Yahoo's name for it.
EXTRA_FIELDS = {
    "price": "currentPrice",
    "grossMargins": "grossMargins",
    "profitMargins": "profitMargins",
    "returnOnAssets": "returnOnAssets",
    "earningsGrowth": "earningsQuarterlyGrowth",  # net income, latest quarter vs. a year earlier
    "currentRatio": "currentRatio",
    "payoutRatio": "payoutRatio",
    "insiderShare": "heldPercentInsiders",
    "institutionShare": "heldPercentInstitutions",
    "shortShare": "shortPercentOfFloat",
    "averageVolume": "averageVolume",  # shares a day over three months
    "averageVolume10d": "averageVolume10days",
    "allTimeHigh": "allTimeHigh",
    "sharesOutstanding": "sharesOutstanding",
    "analystTarget": "targetMeanPrice",
    "analystCount": "numberOfAnalystOpinions",
    "yearHigh": "fiftyTwoWeekHigh",
    "yearLow": "fiftyTwoWeekLow",
    "employees": "fullTimeEmployees",
}
# Plain facts about the company, for the top of its page.
TEXT_FIELDS = {
    "website": "website", "city": "city", "state": "state", "country": "country", "exchange": "fullExchangeName",
}
# These set the share price or market value, in dollars, against the company's own accounts.
DOLLAR_FIELDS = {
    "priceToSales": "priceToSalesTrailing12Months",
    "evToEbitda": "enterpriseToEbitda",
    "enterpriseValue": "enterpriseValue",
    "totalCash": "totalCash",
    "totalDebt": "totalDebt",
    "totalRevenue": "totalRevenue",
    "ebitda": "ebitda",
    "trailingEps": "trailingEps",
    "forwardEps": "forwardEps",
}
DATE_FIELDS = {
    "lastQuarter": "mostRecentQuarter",
    "lastEarnings": "earningsTimestamp",
    "nextEarnings": "earningsTimestampStart",
}
STOCK_COLUMNS = [
    "ticker", "company", "sector", "marketCap", "forwardPE", "trailingPE", "pegRatio",
    "priceToBook", "debtToEquity", "returnOnEquity", "operatingMargins", "revenueGrowth",
    "freeCashflow", "beta", "dividendYield", "industry", *EXTRA_FIELDS, *DOLLAR_FIELDS, *DATE_FIELDS,
    "nextEarningsIsEstimate", "listedSince", *TEXT_FIELDS,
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
    for col in ("company", "sector", "source"):
        if col not in df.columns:
            df[col] = ""
    df = df[["ticker", "company", "sector", "source"]].apply(lambda col: col.str.strip())
    df["ticker"] = df["ticker"].str.upper().str.replace(".", "-", regex=False)
    return df[df["ticker"] != ""].drop_duplicates("ticker").reset_index(drop=True)


def core_of(tickers):
    """Those of the tickers that are index members or heavily traded. See build_universe.py."""
    universe = load_universe()
    listed = set(universe.loc[universe["source"] == LISTED, "ticker"])
    return [ticker for ticker in tickers if ticker not in listed]


def enough(found, wanted, share=MIN_COVERAGE):
    """Whether a download is complete enough to replace the old file.

    Only the core counts. Among the smallest companies, many have no estimates, no filings or no trades, so a gap
    there doesn't mean that a source was down.
    """
    core = core_of(wanted)
    return len(set(core) & set(found)) >= share * len(core)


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
        # More than the share costs is a payout from before a reverse split, or in another currency.
        return rate / price if rate <= price else None
    # No dividend fields at all means the company does not pay one.
    return first_number(info, "trailingAnnualDividendYield") or 0.0


def believable_multiple(number):
    """A P/E between 0 and 1 would mean that the company earns more in a year than it costs.

    Among tiny companies it nearly always means that Yahoo's profit per share is from before a reverse split.
    """
    return None if number is not None and 0 < number < 1 else number


def to_date(seconds, zone=countries.US.zone):
    """A Unix time as the calendar date where the stock trades, or None."""
    seconds = to_number(seconds)
    if seconds is None:
        return None
    return pd.Timestamp(seconds, unit="s", tz="UTC").tz_convert(zone).strftime("%Y-%m-%d")


def parse_info(ticker, info, company="", sector=""):
    """Turn Yahoo's raw info dictionary into one clean row."""
    yahoo_sector = info.get("sector") or ""
    debt_to_equity = first_number(info, "debtToEquity")
    # A few foreign companies, such as ASML, report in another currency than their US share price.
    # Dividing one by the other gives nonsense, so these two metrics are left blank for them.
    country = countries.of(ticker)
    same_currency = info.get("financialCurrency") in (None, country.currency)
    return {
        "ticker": ticker,
        "company": company or info.get("longName") or info.get("shortName") or ticker,
        "sector": sector or YAHOO_TO_GICS.get(yahoo_sector, yahoo_sector) or "Unknown",
        "marketCap": first_number(info, "marketCap"),
        "forwardPE": believable_multiple(first_number(info, "forwardPE")),
        "trailingPE": believable_multiple(first_number(info, "trailingPE")),
        "pegRatio": first_number(info, "pegRatio", "trailingPegRatio"),
        "priceToBook": first_number(info, "priceToBook") if same_currency else None,
        # Yahoo reports debt/equity as a percentage: 150 means 1.5x.
        "debtToEquity": None if debt_to_equity is None else debt_to_equity / 100,
        "returnOnEquity": first_number(info, "returnOnEquity"),
        "operatingMargins": first_number(info, "operatingMargins"),
        "revenueGrowth": first_number(info, "revenueGrowth"),
        "freeCashflow": first_number(info, "freeCashflow") if same_currency else None,
        "beta": first_number(info, "beta"),
        "dividendYield": dividend_yield(info),
        "industry": info.get("industry") or None,
        **{name: first_number(info, field) for name, field in EXTRA_FIELDS.items()},
        **{name: first_number(info, field) if same_currency else None for name, field in DOLLAR_FIELDS.items()},
        **{name: to_date(info.get(field), country.zone) for name, field in DATE_FIELDS.items()},
        "nextEarningsIsEstimate": bool(info.get("isEarningsDateEstimate")),
        "listedSince": to_date((to_number(info.get("firstTradeDateMilliseconds")) or math.nan) / 1000, country.zone),
        **{name: str(info.get(field) or "").strip() or None for name, field in TEXT_FIELDS.items()},
    }


def fetch_info(ticker):
    """Return Yahoo's info dictionary, or None on failure. Never raises."""
    for wait in (*RATE_LIMIT_WAITS, None):
        try:
            info = yf.Ticker(ticker).info or {}
            if to_number(info.get("marketCap")) is None:
                print("    skipped: Yahoo returned no fundamentals")
                return None
            if info.get("currency") not in (None, countries.of(ticker).currency):
                print(f"    skipped: trades in {info['currency']}, not {countries.of(ticker).currency}")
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


def without_shells(stocks):
    """Leaves out listed companies that only hold cash while they look for a business to buy. Their price hardly moves,
    so they would fill every list of calm stocks."""
    core = stocks["ticker"].isin(core_of(stocks["ticker"]))
    return stocks[core | stocks["industry"].ne("Shell Companies")].reset_index(drop=True)


def download_closes(tickers, interval="1d", dividends=True, **span):
    """Closes for a batch, for a span such as period="2y" or start=date. Empty on failure.

    Always adjusted for splits. With dividends, earlier prices are also lowered by what was paid out since,
    which is right for returns and wrong for comparing a price with that year's earnings.
    """
    try:
        raw = yf.download(
            tickers, interval=interval, auto_adjust=dividends, progress=False, threads=PRICE_THREADS, **span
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


def drop_unfinished_day(prices, country=countries.US):
    """Remove today's row while the market may still be open, since it is not a close yet."""
    now = pd.Timestamp.now(tz=country.zone)
    closed = now >= pd.Timestamp.combine(now.date(), country.closes).tz_localize(country.zone) + pd.Timedelta(minutes=15)
    return prices if closed else prices[prices.index < now.strftime("%Y-%m-%d")]


def hide_unrecorded_payouts(prices):
    """Blank a mutual fund's last days when its price fell by a payout that Yahoo hasn't recorded yet.

    Funds pay out their gains each December. The price drops by the payout that day, but Yahoo adjusts for it days
    later, and until then the fund seems to have lost up to a fifth of its value. Mutual fund tickers have five
    letters and end in X.
    """
    funds = [t for t in prices if len(t) == 5 and t.endswith("X")]
    if not funds or prices.shape[1] < PRICE_BATCH_SIZE:
        return prices
    prices = prices.copy()
    moves = prices.iloc[-PAYOUT_DAYS - 1:].pct_change(fill_method=None).iloc[1:]
    fell = moves[funds].sub(moves.median(axis=1), axis=0) < -PAYOUT_DROP
    for ticker in fell.columns[fell.any()]:
        prices.loc[fell.index[fell[ticker]][0]:, ticker] = math.nan
        print(f"    {ticker}: last days left out, because a payout isn't recorded yet")
    return prices


def fetch_prices(tickers, period="1y", country=countries.US):
    """Daily closes, one column per ticker."""
    frames = []
    for start in range(0, len(tickers), PRICE_BATCH_SIZE):
        batch = tickers[start:start + PRICE_BATCH_SIZE]
        print(f"Prices {start + 1}-{start + len(batch)} of {len(tickers)}", flush=True)
        frames.append(download_closes(batch, period=period))
        time.sleep(REQUEST_DELAY)

    # Give anything the batches missed or cut short one more try.
    days = {ticker: count for frame in frames for ticker, count in frame.count().items()}
    usual = max(days.values(), default=0)
    short = [t for t in tickers if days.get(t, 0) < SHORT_HISTORY * usual]
    for start in range(0, len(short), PRICE_BATCH_SIZE):
        batch = short[start:start + PRICE_BATCH_SIZE]
        print(f"Retrying prices for {', '.join(batch)}", flush=True)
        retry = download_closes(batch, period=period)
        time.sleep(REQUEST_DELAY)
        # Recent listings really do have a short history, so only a longer answer replaces the first.
        longer = [t for t in retry if retry[t].count() > days.get(t, 0)]
        if longer:
            frames = [frame.drop(columns=longer, errors="ignore") for frame in frames] + [retry[longer]]

    frames = [frame for frame in frames if not frame.empty]
    if not frames:
        return pd.DataFrame()
    prices = pd.concat(frames, axis=1).sort_index()
    prices.index = pd.to_datetime(prices.index).strftime("%Y-%m-%d")
    prices.index.name = "date"
    prices.columns.name = None
    prices = hide_unrecorded_payouts(drop_unfinished_day(prices, country))
    return prices[[t for t in tickers if t in prices.columns]].round(4)


def fetch_monthly(tickers, dividends=True, country=countries.US):
    """Ten years of month-end closes, with the fund that stands for the market. Stocks that fail are left out."""
    wanted = [*tickers, country.benchmark]
    start_date = f"{pd.Timestamp.now() - pd.DateOffset(years=10, months=3):%Y-%m-%d}"  # ten full years, with room
    frames = []
    for start in range(0, len(wanted), PRICE_BATCH_SIZE):
        frames.append(download_closes(wanted[start:start + PRICE_BATCH_SIZE], "1mo", dividends, start=start_date))
        time.sleep(REQUEST_DELAY)
    frames = [frame for frame in frames if not frame.empty]
    if not frames:
        return pd.DataFrame()
    monthly = pd.concat(frames, axis=1).sort_index()
    # Yahoo dates a month by its first day, and the last row is the month so far.
    ends = pd.to_datetime(monthly.index).tz_localize(None).to_period("M")
    monthly = monthly.groupby(ends).last()
    monthly = monthly[monthly.index < pd.Timestamp.now().to_period("M")]
    monthly.index = monthly.index.to_timestamp("M").strftime("%Y-%m-%d")
    monthly.index.name, monthly.columns.name = "date", None
    return monthly[[ticker for ticker in wanted if ticker in monthly]].round(3)


def fetch_commodities():
    closes = download_closes(list(COMMODITIES), period="1y").rename(columns=COMMODITIES)
    if closes.empty:
        return closes
    closes.index = pd.to_datetime(closes.index).strftime("%Y-%m-%d")
    closes.index.name, closes.columns.name = "date", None
    closes = drop_unfinished_day(closes).dropna(axis=1, how="all")
    return closes[[name for name in COMMODITIES.values() if name in closes]].round(4)


def save_daily_prices(prices, folder=DATA_DIR):
    """The daily closes, and how many core stocks took part in each day's moves. prices holds two years."""
    counts = breadth(prices[core_of(prices.columns)].set_axis(pd.to_datetime(prices.index)))
    counts.index = prices.index
    save_csv(prices.iloc[-YEAR:], folder / "prices.csv", index=True)
    save_csv(counts.iloc[-YEAR:].round(4), folder / "breadth.csv", index=True)


def save_price_returns(prices, folder=DATA_DIR, country=countries.US):
    """The change in price without dividends, over the same days as the returns that price_signals.py measures.

    Those start where the market fund's saved closes start, so call this after fund_prices.csv is saved.
    """
    days, tickers, frames = prices.index[-YEAR:], list(prices.columns), []
    if (folder / "fund_prices.csv").exists():
        market = pd.read_csv(folder / "fund_prices.csv", index_col="date")[country.benchmark].dropna()
        days = days[days >= market.index[0]]
    for start in range(0, len(tickers), PRICE_BATCH_SIZE):
        frames.append(download_closes(tickers[start:start + PRICE_BATCH_SIZE], dividends=False, start=days[0]))
        time.sleep(REQUEST_DELAY)
    frames = [frame for frame in frames if not frame.empty]
    if not enough([ticker for frame in frames for ticker in frame], tickers):
        print("Kept the old price returns: too few stocks answered")
        return
    closes = pd.concat(frames, axis=1)
    closes.index = pd.to_datetime(closes.index).strftime("%Y-%m-%d")
    closes = closes.reindex(days)
    # A day that was missing in the other download is left out here too, so that both cover the same days.
    closes = closes.where(prices.loc[days, closes.columns].notna())
    returns = price_only(closes.set_axis(pd.to_datetime(days))).reindex([ticker for ticker in tickers if ticker in closes])
    returns.index.name = "ticker"
    save_csv(returns.round(6), folder / "price_returns.csv", index=True)


def save_commodities():
    commodities = fetch_commodities()
    if commodities.shape[1] >= MIN_COVERAGE * len(COMMODITIES):
        save_csv(commodities, DATA_DIR / "commodities.csv", index=True)
    else:
        print("Kept the old commodity prices: too few answered")


def save_monthly(tickers, folder=DATA_DIR, country=countries.US):
    for name, dividends in (("monthly_prices", True), ("monthly_closes", False)):
        monthly = fetch_monthly(tickers, dividends, country)
        if monthly.shape[1] >= MIN_COVERAGE * len(tickers):
            # mtime=0 makes identical data give an identical file.
            monthly.to_csv(folder / f"{name}.csv.gz", compression={"method": "gzip", "mtime": 0})
        else:
            print(f"Kept the old {name}: too few stocks answered")


def save_market_files(prices, tickers):
    """Everything that is worked out from prices. prices holds two years."""
    save_daily_prices(prices)
    save_price_returns(prices)
    save_monthly(tickers)
    save_commodities()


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
    stocks = without_shells(fetch_fundamentals(universe))
    # Only the second year is saved. The first is there for the averages and yearly highs.
    prices = fetch_prices(stocks["ticker"].tolist(), "2y") if len(stocks) else pd.DataFrame()

    if not enough(stocks["ticker"], universe["ticker"]) or not enough(prices.columns, universe["ticker"]):
        print(
            f"\nNOT SAVED: got fundamentals for {len(stocks)} and prices for {prices.shape[1]} "
            f"of {len(universe)} tickers. Any existing files in data/ were left untouched. "
            "Yahoo is probably blocking requests for now, so try again in an hour. "
            "If it keeps failing, check the symbols in tickers.csv."
        )
        return 1

    DATA_DIR.mkdir(exist_ok=True)
    save_csv(stocks, DATA_DIR / "stock_data.csv", index=False)
    save_market_files(prices, stocks["ticker"].tolist())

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

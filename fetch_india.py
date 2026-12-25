"""Collects the data for India: 500 companies, with the same file and column names as the US data.

Usage:  python fetch_india.py                 everything, in about 40 minutes
        python fetch_india.py companies ...   only the named steps, from STEPS

Writes  data/in/   which git leaves out. Yahoo's terms and the National Stock Exchange's both ask for permission before
                   their data is shown to others, so nothing here belongs in the public repository or its releases.

The companies are those of the Nifty 500 index, as listed on Wikipedia (CC BY-SA 4.0). Amounts are in rupees, and
statements in millions of rupees. Yahoo's figures for a company that reports in another currency, such as Infosys, are
worked out again from its converted statements, because Yahoo divides rupees by dollars.
"""

import io
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from yfinance.data import YfData

import countries
import fetch_bars
import fetch_data as source
import fetch_estimates
import fetch_volume
import forensic_checks as forensic
import indian_markets
import price_bars
import yahoo_statements

INDIA = countries.INDIA
MOST_APART = 5  # Yahoo's yearly sales against the last reported year's. Beyond this, it has mixed up thousands or units
WRONG_DAY = 1.8  # a close this many times the usual one of its week, or that small a part of it, is a mistake
EPS_APART = 2.5  # the same for profit per share, where a different way of counting can explain a smaller gap
RUPEES_FROM = 10  # a statement this many times the sales in dollars is in rupees, which are about ninety to the dollar
FOLDER = source.DATA_DIR / INDIA.folder
LIST_URL = "https://en.wikipedia.org/wiki/NIFTY_500"
INDEX = "Nifty 500"
AGENT = {"User-Agent": "stock-screener/1.0"}
AT_ONCE = 4
WAITS = (3, 10, 30)
TABLES = ("income_stmt", "quarterly_income_stmt", "balance_sheet", "quarterly_balance_sheet", "cashflow")
RATE = "INR=X"
SECTORS = {  # by the index's own industry, for the few companies whose sector Yahoo doesn't know
    "Financial Services": "Financials", "Capital Goods": "Industrials", "Healthcare": "Health Care", "Services": "Industrials",
    "Automobile and Auto Components": "Consumer Discretionary", "Consumer Services": "Consumer Discretionary",
    "Fast Moving Consumer Goods": "Consumer Staples", "Information Technology": "Information Technology", "Chemicals": "Materials",
    "Metals & Mining": "Materials", "Power": "Utilities", "Oil Gas & Consumable Fuels": "Energy", "Construction": "Industrials",
    "Consumer Durables": "Consumer Discretionary", "Construction Materials": "Materials", "Realty": "Real Estate",
    "Telecommunication": "Communication Services", "Textiles": "Consumer Discretionary",
    "Media Entertainment & Publication": "Communication Services",
}


def rupees(amount):
    return countries.money(abs(amount), INDIA)


# ---------------------------------------------------------------- the companies


def read_list(page):
    """The index's companies from Wikipedia's page."""
    for table in pd.read_html(io.StringIO(page)):
        table = table.astype(str)
        if "Symbol" in table.iloc[0].tolist():
            table = table.iloc[1:].set_axis(table.iloc[0], axis=1)
        if {"Company Name", "Symbol"} <= set(table.columns):
            break
    else:
        raise ValueError("Wikipedia's page has no table of companies any more")
    symbols = table["Symbol"].str.strip().str.upper()
    listed = pd.DataFrame({"ticker": symbols + INDIA.suffix, "company": table["Company Name"].str.strip(), "sector": "", "source": INDEX,
                           "industry": table["Industry"].str.strip()})
    return listed[~symbols.str.startswith("DUMMY")].drop_duplicates("ticker").reset_index(drop=True)


def save_list():
    listed = read_list(requests.get(LIST_URL, headers=AGENT, timeout=30).text)
    if not 480 <= len(listed) <= 520:
        raise ValueError(f"The list has {len(listed)} companies instead of about 500")
    source.save_csv(listed, FOLDER / "tickers.csv", index=False)
    return listed


def load_list():
    return pd.read_csv(FOLDER / "tickers.csv", keep_default_na=False)


# ---------------------------------------------------------------- companies: figures and statements


def fetch_company(ticker):
    """Yahoo's answers about one company, or None. Never raises."""
    for wait in (*WAITS, None):
        try:
            stock = yf.Ticker(ticker)
            info = stock.info or {}
            if source.to_number(info.get("marketCap")) is None or info.get("currency") != INDIA.currency:
                raise ValueError("no figures in rupees")
            tables = {name: getattr(stock, name) for name in TABLES}
            if tables["income_stmt"].empty and wait:
                raise ValueError("no statements")
            return {"info": info, "splits": stock.splits, **tables}
        except Exception as error:
            if wait is None:
                print(f"    {ticker} skipped: {type(error).__name__}: {error}", flush=True)
                return None
            time.sleep(wait)
    return None


def fetch_rates():
    """Rupees for one dollar, by day."""
    closes = yf.Ticker(RATE).history(period="6y")["Close"].dropna()
    return closes.set_axis(closes.index.tz_localize(None).normalize())


def refigure(row, periods):
    """The ratios that Yahoo gets wrong, or the app leaves out, for a company that reports in another currency."""
    years, latest = (periods[periods["kind"].eq(kind)] for kind in ("year", "ttm"))
    sheet = periods[periods["assets"].notna()].tail(1)
    if years.empty or sheet.empty:
        return row
    now, sheet = (latest if len(latest) else years).iloc[-1], sheet.iloc[0]
    million = yahoo_statements.MILLION
    value, cash = row["marketCap"], np.nansum([sheet["cash"], sheet["shortInvestments"]]) * million
    ebitda = (now["operatingIncome"] + now["depreciation"]) * million
    over = lambda top, bottom: top / bottom if bottom > 0 else None  # noqa: E731
    return row | {
        "priceToBook": over(value, sheet["equity"] * million), "totalRevenue": now["revenue"] * million, "ebitda": ebitda,
        "totalDebt": sheet["debt"] * million, "totalCash": cash, "enterpriseValue": value + sheet["debt"] * million - cash,
        "evToEbitda": over(value + sheet["debt"] * million - cash, ebitda), "priceToSales": over(value, now["revenue"] * million),
        "trailingEps": now["eps"], "freeCashflow": (years["operatingCash"] - years["capitalSpending"].fillna(0)).iloc[-1] * million,
    }


def mend_per_share(row, periods):
    """Yahoo's figures for each share, corrected where its profit per share is far from the one in the company's reports.

    Right after a split Yahoo counts the new shares in some figures and the old ones in others, which gave Bosch a P/E of 3
    instead of 65. All of its figures for each share are then off by the same number of times.
    """
    latest = periods.loc[periods["kind"].eq("ttm"), "eps"].dropna()
    given = row["trailingEps"]
    if not len(latest) or not given or given <= 0 or latest.iloc[-1] <= 0:
        return row
    times = given / latest.iloc[-1]
    if 1 / EPS_APART <= times <= EPS_APART:
        return row
    row = row | {"trailingEps": latest.iloc[-1], "trailingPE": row["price"] / latest.iloc[-1]}
    if times > MOST_APART:
        row |= {name: row[name] and row[name] * times for name in ("forwardPE", "priceToBook")}
        row["forwardEps"] = row["forwardEps"] and row["forwardEps"] / times
    return row


def is_far_off(sales, periods):
    """Whether Yahoo's sales for the past year can't be right, as for Adani Enterprises, where they were a thirtieth."""
    years = periods.loc[periods["kind"].eq("year"), "revenue"].dropna()
    if not len(years) or not sales or years.iloc[-1] <= 0:
        return False
    ratio = years.iloc[-1] * yahoo_statements.MILLION / sales
    return not 1 / MOST_APART <= ratio <= MOST_APART


def already_in_rupees(answer):
    """Whether the statements of a company marked as reporting in dollars came in rupees, as for HCL Technologies.

    Yahoo's sales for the past year follow the mark, so statements in rupees are about ninety times as large.
    """
    income, sales = answer["income_stmt"], source.to_number(answer["info"].get("totalRevenue"))
    if "Total Revenue" not in income.index or not sales:
        return False
    years = income.loc["Total Revenue"].dropna()
    return bool(len(years)) and years.iloc[0] / sales > RUPEES_FROM


def describe(item, answer, rates):
    """(row of figures, statements, long-term measures, flags or None) for one company."""
    info = answer["info"]
    row = source.parse_info(item.ticker, info, "", item.sector)
    if row["sector"] == "Unknown":
        row["sector"] = SECTORS.get(getattr(item, "industry", ""), "Unknown")
    foreign = info.get("financialCurrency") not in (None, INDIA.currency)
    financial = row["sector"] == "Financials"
    periods = yahoo_statements.build(
        *(answer[name] for name in TABLES), splits=answer["splits"], rates=rates if foreign and not already_in_rupees(answer) else None,
        quoted_shares=row["sharesOutstanding"] or np.nan, financial=financial,
    )
    if foreign:
        row = refigure(row, periods) if info["financialCurrency"] == "USD" else row
        periods = periods if info["financialCurrency"] == "USD" else periods.iloc[:0]
    elif not financial and is_far_off(row["totalRevenue"], periods):
        row = refigure(row, periods)
    row = mend_per_share(row, periods)
    if not row["priceToSales"] and (row["totalRevenue"] or 0) > 0:
        row["priceToSales"] = row["marketCap"] / row["totalRevenue"]
    return row, periods.assign(ticker=item.ticker), {"ticker": item.ticker, **yahoo_statements.measures(periods, financial)}, \
        yahoo_statements.red_flags(periods, row["sector"], rupees)


def flag_rows(ticker, periods, results):
    """(summary row, rows for the raised flags), as forensic_checks.examine() makes them."""
    blank = dict.fromkeys(forensic.SUMMARY_COLUMNS, "") | {"ticker": ticker, "status": "unavailable", "flags": 0, "high": 0}
    if results is None:
        return blank, []
    day = periods.loc[periods["kind"].eq("year"), "periodEnd"].iloc[-1]
    names = lambda *ends: "; ".join(name for name, result in results.items() if result.outcome in ends)  # noqa: E731
    raised = {name: result for name, result in results.items() if result.raised}
    skipped = names(forensic.SKIPPED)
    summary = blank | {
        "status": "partial" if skipped else "checked", "flags": len(raised), "high": sum(result.outcome == forensic.HIGH for result in raised.values()),
        "checksRun": names(forensic.HIGH, forensic.WATCH, forensic.CLEAR), "checksSkipped": skipped, "notApplicable": names(forensic.NOT_APPLICABLE),
        "periodEnd": day,
    }
    return summary, [{
        "ticker": ticker, "flag": name, "severity": result.outcome, "title": forensic.CHECKS[name].title, "detail": result.detail,
        "value": round(result.value, 4), "since": "", "periodEnd": day, "filed": "",
    } for name, result in raised.items()]


def save_companies(fetch=fetch_company):
    listed, rates = save_list(), fetch_rates()
    if not source.wait_for_yahoo():
        return "Yahoo is refusing all requests"
    items = list(listed.itertuples(index=False))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        answers = list(pool.map(lambda item: fetch(item.ticker), items))
    found = [(item, answer) for item, answer in zip(items, answers) if answer]
    if len(found) < source.MIN_COVERAGE * len(items):
        return f"only {len(found)} of {len(items)} companies answered"
    rows, statements, measures, summaries, flags = [], [], [], [], []
    for item, answer in found:
        row, periods, measured, results = describe(item, answer, rates)
        summary, raised = flag_rows(item.ticker, periods, results)
        rows.append(row)
        statements.append(periods)
        measures.append(measured)
        summaries.append(summary)
        flags += raised
    source.save_csv(pd.DataFrame(rows, columns=source.STOCK_COLUMNS), FOLDER / "stock_data.csv", index=False)
    table = pd.concat([periods for periods in statements if len(periods)]).sort_values("ticker", kind="stable")
    table[["ticker", *table.columns.drop("ticker")]].to_parquet(FOLDER / "statements.parquet", index=False, row_group_size=2000)
    pd.DataFrame(measures).to_csv(FOLDER / "long_term.csv", index=False, float_format="%.6g")
    source.save_csv(pd.DataFrame(summaries), FOLDER / "forensic_summary.csv", index=False)
    source.save_csv(pd.DataFrame(flags, columns=forensic.FLAG_COLUMNS), FOLDER / "forensic_flags.csv", index=False)
    print(f"Saved {len(rows)} companies, {table['ticker'].nunique()} with statements and {len(flags)} red flags")
    return None


# ---------------------------------------------------------------- the other steps


def tickers():
    return pd.read_csv(FOLDER / "stock_data.csv", keep_default_na=False, usecols=["ticker"])["ticker"].tolist()


def save_prices():
    wanted = tickers()
    prices = source.fetch_prices(wanted, "2y", INDIA)
    funds = source.fetch_prices(list(indian_markets.FUNDS), "1y", INDIA)
    if prices.shape[1] < source.MIN_COVERAGE * len(wanted) or INDIA.benchmark not in funds:
        return f"got prices for {prices.shape[1]} of {len(wanted)} stocks"
    source.save_daily_prices(prices, FOLDER)
    source.save_csv(funds, FOLDER / "fund_prices.csv", index=True)
    source.save_price_returns(prices, FOLDER, INDIA)
    source.save_monthly(wanted, FOLDER, INDIA)
    return None


def save_volume():
    wanted, frames = tickers(), []
    for start in range(0, len(wanted), source.PRICE_BATCH_SIZE):
        days = fetch_volume.download_days(wanted[start:start + source.PRICE_BATCH_SIZE], INDIA)
        frames.append(fetch_volume.measure_all(days))
        time.sleep(source.REQUEST_DELAY)
    found = pd.concat(frames)
    if len(found) < source.MIN_COVERAGE * len(wanted):
        return f"got volume for {len(found)} of {len(wanted)} stocks"
    source.save_csv(found.round(4), FOLDER / "volume.csv", index=True)
    return None


def save_estimates():
    params = {"modules": "earningsTrend,assetProfile", "corsDomain": "finance.yahoo.com", "formatted": "false"}

    def read(ticker):
        answer = fetch_estimates.ask(lambda: YfData().get(fetch_estimates.URL.format(ticker), params=params, timeout=20), WAITS)
        found = ((answer or {}).get("quoteSummary") or {}).get("result")
        return fetch_estimates.parse(ticker, found[0]) if found else None

    wanted = tickers()
    with ThreadPoolExecutor(AT_ONCE) as pool:
        rows = [row for row in pool.map(read, wanted) if row]
    if len(rows) < source.MIN_COVERAGE * len(wanted):
        return f"got estimates for {len(rows)} of {len(wanted)} stocks"
    pd.DataFrame(rows, columns=fetch_estimates.COLUMNS).to_csv(FOLDER / "estimates.csv", index=False, float_format="%.6g")
    return None


def drop_wrong_days(bars):
    """Leaves out days on which Yahoo's price is a multiple or a fraction of the price just before and after.

    Its older Indian prices have days that miss an adjustment for a split, such as December 19 and 20, 2019 for the Nifty 50 fund.
    A real jump or crash stays, because the days after it are at the new price.
    """
    bars = bars.sort_values(["ticker", "date"], ignore_index=True)
    usual = bars.groupby("ticker")["close"].transform(lambda closes: closes.rolling(7, center=True, min_periods=4).median())
    return bars[(bars["close"] / usual).between(1 / WRONG_DAY, WRONG_DAY)]


def save_bars():
    wanted = [*tickers(), *indian_markets.NAMES]
    daily = fetch_bars.fetch_all(wanted, fetch_bars.DAILY)
    intraday = fetch_bars.fetch_all(wanted, fetch_bars.INTRADAY)
    if daily is None or intraday is None:
        return "too few price bars"
    daily["date"] = pd.to_datetime(daily["date"]).dt.tz_localize(None)
    daily = source.drop_unfinished_day(daily.set_index("date").sort_index(), INDIA).reset_index()
    daily = drop_wrong_days(daily)
    fetch_bars.save(daily, FOLDER / price_bars.LOCAL_FILE.name)
    intraday["date"] = pd.to_datetime(intraday["date"], utc=True)
    fetch_bars.save(intraday, FOLDER / price_bars.LOCAL_INTRADAY.name)
    return None


STEPS = {"companies": save_companies, "prices": save_prices, "volume": save_volume, "estimates": save_estimates, "bars": save_bars}


def main():
    FOLDER.mkdir(parents=True, exist_ok=True)
    chosen, failed = sys.argv[1:] or list(STEPS), False
    for name in chosen:
        print(f"== {name}", flush=True)
        problem = STEPS[name]()
        if problem:
            print(f"NOT SAVED: {problem}. The old files were left alone.")
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

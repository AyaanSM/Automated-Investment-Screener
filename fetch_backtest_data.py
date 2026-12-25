"""Data ingestion for the backtest: the only file that talks to the SEC and the price history API.

Usage:  python fetch_backtest_data.py

Sources, all free and without an API key
    SEC EDGAR companyfacts   company filings, each number with its filing date
    fja05680/sp500 (GitHub)  who was in the S&P 500 on each date (MIT license)
    Yahoo Finance            daily prices, dividends, splits and the 13-week Treasury bill rate

Reads   data/sp500_companies.csv        sector and SEC number of past and present members
                                        (past members from github.com/datasets/s-and-p-500-companies)
Writes  data/strategy_values.csv.gz  daily value of every tested strategy, SPY and the equal-weight index
        data/strategy_results.csv    returns, risk and the five checks for each, with the rules that were run
        data/strategy_holdings.csv   what each strategy held after every quarter
        data/backtest_coverage.csv   how many index members had usable data on each date

Downloads are kept in .cache/ (not committed) so an interrupted run can continue.
The SEC asks automated tools to identify themselves: set SEC_USER_AGENT to your own
"name email" before running this yourself.
"""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

import point_in_time as pit
import screener_engine as screener
import strategy_test
import technical_engine as technical
from settings import BLENDS, FUNDAMENTAL, MIXED, TECHNICAL, tested_rules

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = BASE_DIR / ".cache"
COMPANIES_FILE = DATA_DIR / "sp500_companies.csv"

START = "2011-12-31"  # first rebalance date
BENCHMARK = "SPY"
TBILL = "^IRX"  # 13-week Treasury bill yield, in percent
PRICE_START = 1230768000  # January 2009, in seconds: two years before the first beta and a year before the first trend
BETA_DAYS = 504  # two years
MIN_PRICE_DAYS = 200  # history needed to measure beta
MIN_MARKET_CAP = 5e8  # no S&P 500 member is smaller; below this the share count is wrong
# Tickers whose prices on Yahoo belong to a different company before the date given.
WRONG_PRICES = {
    "WRK": "2100-01-01",  # filed under Smurfit Kappa, a different company until 2024
    "EP": "2100-01-01",  # El Paso, then Empire Petroleum
    "SUN": "2100-01-01",  # Sunoco, then the partnership that kept its name
    "CPWR": "2100-01-01",  # Compuware
    "IR": "2020-03-03",  # the older Ingersoll-Rand, now Trane Technologies
}
# Companies that moved to a new SEC number, such as Google to Alphabet, with the numbers they filed under before.
FORMER_CIKS = {
    1841666: (6769,), 1701605: (808362,), 2012383: (1364742,), 1739940: (701221,), 1744489: (1001039,),
    1652044: (1288776,), 1571949: (1174746,), 1613103: (64670,), 1730168: (1441634, 1649338), 2058873: (1478242,),
    2115436: (34088,), 1681459: (1135152,), 1585364: (820096,), 1996862: (1144519,), 1792044: (69499, 1623613),
    2041610: (813828,), 1751788: (29915,),
}

SEC_HEADERS = {"User-Agent": os.environ.get("SEC_USER_AGENT", "fundamental-screener-research")}
YAHOO_HEADERS = {"User-Agent": "Mozilla/5.0"}
MEMBERS_URL = "https://raw.githubusercontent.com/fja05680/sp500/HEAD/"
RETRY_WAITS = (0, 5, 20, 45)


def download(url, headers, cache_name):
    """Return the response text, from .cache/ when present. None means the source has no such item."""
    path = CACHE_DIR / cache_name
    if path.exists():
        return path.read_text(encoding="utf-8") or None
    problem = None
    for wait in RETRY_WAITS:
        time.sleep(wait)
        try:
            response = requests.get(url, headers=headers, timeout=60)
        except requests.RequestException as exc:
            problem = type(exc).__name__
            continue
        time.sleep(0.25)
        if response.status_code in (200, 404):
            text = response.text if response.status_code == 200 else ""
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, path)
            return text or None
        problem = f"HTTP {response.status_code}"
    raise RuntimeError(f"{url} failed: {problem}")


# ------------------------------------------------------------------ index members


def load_members():
    """(membership intervals, ticker renames, current components)."""
    def read(name):
        text = download(MEMBERS_URL + quote(name), {}, "members/" + name.replace("/", "_"))
        path = CACHE_DIR / "members" / name.replace("/", "_")
        if text is None:
            raise RuntimeError(f"{name} is missing from fja05680/sp500")
        return pd.read_csv(path, dtype=str, keep_default_na=False)

    intervals = read("S&P 500 Ticker Intervals.csv")
    changes = read("inputs/sp500_changes.csv")
    current = read("S&P 500 Current Components.csv")
    renames = changes[(changes["reason"] == "rename") & (changes["action"] == "remove")]
    return intervals, renames.sort_values("date"), current


def members_on(intervals, date):
    day = f"{date:%Y-%m-%d}"
    left = intervals["end_date"]
    return intervals[(intervals["start_date"] <= day) & ((left == "") | (left > day))]


def latest_ticker(ticker, date, renames):
    """Follow renames after the date, such as FB to META."""
    day = f"{date:%Y-%m-%d}"
    for row in renames[renames["date"] > day].itertuples():
        if row.ticker == ticker:
            ticker = row.related
    return ticker


# ------------------------------------------------------------------ prices


def load_prices(ticker):
    """(split-adjusted close, total-return close, split ratios), or None if Yahoo has nothing."""
    symbol = ticker.replace(".", "-")
    text = download(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}"
        f"?period1={PRICE_START}&period2={int(time.time()) // 86400 * 86400 + 86400}&interval=1d&events=div,split",
        YAHOO_HEADERS, f"prices/{symbol}.json",
    )
    result = (json.loads(text)["chart"]["result"] or [None])[0] if text else None
    if not result or not result.get("timestamp"):
        return None
    zone = result["meta"]["exchangeTimezoneName"]

    def to_days(stamps):
        stamps = pd.to_datetime(list(stamps), unit="s", utc=True)
        return stamps.tz_convert(zone).tz_localize(None).normalize()

    days = to_days(result["timestamp"])
    close = pd.Series(result["indicators"]["quote"][0]["close"], index=days, dtype=float)
    adjusted = pd.Series(result["indicators"]["adjclose"][0]["adjclose"], index=days, dtype=float)
    events = list(result.get("events", {}).get("splits", {}).values())
    splits = pd.Series(
        [e["numerator"] / e["denominator"] for e in events],
        index=to_days([e["date"] for e in events]), dtype=float,
    )
    keep = close.notna() & adjusted.notna() & ~days.duplicated(keep="last")
    return close[keep], adjusted[keep], splits


def beta(returns, market):
    """Beta to SPY from daily returns."""
    returns = returns.reindex(market.index)
    if returns.count() < MIN_PRICE_DAYS:
        return np.nan
    return returns.cov(market) / market[returns.notna()].var()


# ------------------------------------------------------------------ filings


def load_facts(cik):
    """Tidy facts for one company, with what it filed under earlier numbers, or None if there are none."""
    parts = [facts for number in (*FORMER_CIKS.get(cik, ()), cik) if (facts := _facts_of(number)) is not None]
    # A former number often lives on as a subsidiary, so its filings count only until the next number's first.
    ends = [part["filed"].min() for part in parts[1:]] + [pd.Timestamp.max]
    return pd.concat([part[part["filed"] < end] for part, end in zip(parts, ends)]) if parts else None


def _facts_of(cik):
    path = CACHE_DIR / "facts" / f"{cik}.csv.gz"
    if not path.exists():
        raw_name = f"sec/facts-{cik}.json"
        text = download(
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", SEC_HEADERS, raw_name
        )
        if text is None:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        pit.tidy_facts(json.loads(text)).to_csv(path, index=False)
        (CACHE_DIR / raw_name).unlink()  # several MB each, and no longer needed
    return pd.read_csv(path, parse_dates=["start", "end", "filed"])


def load_companies(current):
    """Sector, industry and SEC company number for every past and present member, by ticker.

    The index file only describes today's members, so data/sp500_companies.csv remembers those that
    have left. New members are added to it on every run.
    """
    fresh = current.set_axis(current["Symbol"]).rename(columns={
        "Security": "company", "GICS Sector": "sector", "GICS Sub-Industry": "industry", "CIK": "cik",
    })[["company", "sector", "industry", "cik"]]
    known = pd.read_csv(COMPANIES_FILE, dtype=str, keep_default_na=False, index_col="ticker")
    companies = pd.concat([known[~known.index.isin(fresh.index)], fresh]).sort_index()
    companies.index.name = "ticker"
    return companies


# ------------------------------------------------------------------ putting it together


def try_each(function, items, workers):
    """Run function over items in parallel. A failed item becomes None and is reported."""
    def attempt(item):
        try:
            return function(item)
        except Exception as exc:
            print(f"    {item}: {exc}", flush=True)
            return None

    with ThreadPoolExecutor(workers) as pool:
        return dict(zip(items, pool.map(attempt, items)))


def snapshots_for(job):
    """One company's metrics on each (date, close) pair."""
    cik, closes, splits = job
    facts = load_facts(cik)
    return {date: pit.snapshot(facts, date, close, splits) for date, close in closes}


def mixes_prices(rules):
    """Whether a strategy that goes by company figures looks at the price trend too."""
    return "blend" in rules or bool(rules["weights"][-1]) or rules.get("rank_by") == "halfTrend"


def save_results(snapshots, closes, coverage):
    """Run every strategy and save what the app shows. The prices and past figures behind it stay in .cache/."""
    strategies = tested_rules() | {name: {"blend": parts} for name, parts in BLENDS.items()}
    values, holdings, results = strategy_test.run_tests(snapshots, closes, coverage, strategies)
    DATA_DIR.mkdir(exist_ok=True)
    gzip = {"method": "gzip", "mtime": 0}  # identical data gives an identical file
    values.index.name = "date"
    values.map("{:.5f}".format).to_csv(DATA_DIR / "strategy_values.csv.gz", compression=gzip)
    results.index.name = "name"
    # The rules are saved too, so that a test can tell when they were changed and not run again.
    tested = technical.RULES | strategies
    results["rules"] = [json.dumps(tested.get(name)) for name in results.index]
    results["kind"] = [
        TECHNICAL if name in technical.RULES else None if name not in strategies
        else MIXED if mixes_prices(strategies[name]) else FUNDAMENTAL for name in results.index
    ]
    results.round(5).to_csv(DATA_DIR / "strategy_results.csv")
    pd.DataFrame([
        {"name": name, "date": f"{date:%Y-%m-%d}", "tickers": " ".join(picks)}
        for name, by_date in holdings.items() for date, picks in by_date.items()
    ]).to_csv(DATA_DIR / "strategy_holdings.csv", index=False)
    tested = pd.to_datetime(coverage["date"])
    quarters = tested.dt.month.isin([3, 6, 9, 12]) & (tested >= strategy_test.first_date(coverage))
    coverage[quarters].to_csv(DATA_DIR / "backtest_coverage.csv", index=False)
    print(results[["cagr", "firstReturn", "secondReturn", "passed"]].to_string())


def main():
    intervals, renames, current = load_members()
    spy = load_prices(BENCHMARK)
    bill = load_prices(TBILL)
    equal = load_prices(strategy_test.EQUAL_FUND)
    funds = {name: load_prices(name) for name in technical.FUNDS}
    if spy is None or bill is None or equal is None or None in funds.values():
        print("NOT SAVED: no SPY, fund or Treasury bill prices.")
        return 1
    days = spy[1].index
    # Every month end, not only quarters, so that the tests can also trade a month or two later.
    month_ends = pd.Series(days, index=days).groupby(days.to_period("M")).last()
    dates = [d for d in month_ends if d >= pd.Timestamp(START) - pd.Timedelta(days=3) and d < days[-1]]
    if dates and dates[-1].to_period("M") == days[-1].to_period("M"):
        dates = dates[:-1]  # the current month has not ended

    members = {
        date: [
            (row.ticker, latest_ticker(row.ticker, date, renames), row.company)
            for row in members_on(intervals, date).itertuples()
        ]
        for date in dates
    }
    tickers = sorted({latest for rows in members.values() for _, latest, _ in rows})
    print(f"{len(dates)} rebalance dates, {len(tickers)} companies. Downloading prices")
    prices = try_each(load_prices, tickers, workers=3)

    companies = load_companies(current)
    ciks = {t: int(cik) for t, cik in companies["cik"].items() if cik}

    def cik_of(ticker, latest):
        # The ticker of the time comes first: a merged company can file under a new number.
        return ciks.get(ticker) or ciks.get(latest)

    needed = sorted({
        cik for rows in members.values() for ticker, latest, _ in rows
        if prices[latest] and (cik := cik_of(ticker, latest))
    })
    print(f"Downloading {len(needed)} companies' filings from the SEC")
    filings = try_each(load_facts, needed, workers=3)

    market = spy[1].pct_change()
    returns = {t: p[1].pct_change() for t, p in prices.items() if p}
    adjusted = pd.DataFrame({t: p[1] for t, p in prices.items() if p}).reindex(days)

    # Rebuilding the statements is the slow part, so it runs once per company, on every core.
    wanted = {}
    for date in dates:
        for ticker, latest, _ in members[date]:
            cik, history = cik_of(ticker, latest), prices[latest]
            if history and filings.get(cik) is not None and date in history[0].index:
                wanted.setdefault((cik, latest), []).append((date, history[0][date]))
    jobs = [(cik, closes, prices[latest][2]) for (cik, latest), closes in wanted.items()]
    print(f"Rebuilding statements for {len(jobs)} companies")
    with ProcessPoolExecutor() as pool:
        rebuilt = dict(zip(wanted, pool.map(snapshots_for, jobs, chunksize=8)))

    rows, coverage = [], []
    for date in dates:
        seen, counts, missing = set(), {"noPrice": 0, "noFilings": 0, "badShares": 0}, []
        trend = screener.price_trend(adjusted.loc[:date].iloc[-screener.TREND_DAYS - 1:])
        for ticker, latest, company in members[date]:
            history = prices.get(latest)
            if (
                history is None or date not in history[0].index
                or f"{date:%Y-%m-%d}" < WRONG_PRICES.get(ticker, "")
            ):
                counts["noPrice"] += 1
                missing.append(company)
                continue
            cik = cik_of(ticker, latest)
            if cik in seen:
                continue  # a second share class of the same company
            row = rebuilt.get((cik, latest), {}).get(date)
            if row is None or not np.isfinite([row["marketCap"], row["trailingPE"]]).all():
                counts["noFilings"] += 1
                continue
            if row["marketCap"] < MIN_MARKET_CAP:
                counts["badShares"] += 1
                continue
            seen.add(cik)
            profile = companies.loc[ticker if ticker in companies.index else latest]
            if profile["sector"] == "Financials" and "Bank" in profile["industry"]:
                # Deposits make both figures meaningless; the live data leaves them blank too.
                row["debtToEquity"] = row["freeCashflow"] = np.nan
            rows.append({
                "date": f"{date:%Y-%m-%d}", "ticker": latest, "company": company,
                "sector": profile["sector"], **row, "beta": beta(returns[latest], market.loc[:date].iloc[-BETA_DAYS:]),
                "trend": trend[latest],
            })
        coverage.append({
            "date": f"{date:%Y-%m-%d}", "members": len(members[date]), "used": len(seen),
            **counts, "missingCompanies": "; ".join(missing),
        })
        print(coverage[-1]["date"], len(seen), "of", len(members[date]), counts, flush=True)

    snapshots, coverage = pd.DataFrame(rows), pd.DataFrame(coverage)
    if snapshots.empty or (coverage["used"] / coverage["members"]).max() < strategy_test.FEWEST_COVERED:
        print("NOT SAVED: too few companies had data. Existing files were left untouched.")
        return 1

    held = sorted(snapshots["ticker"].unique())
    closes = pd.DataFrame({t: prices[t][1] for t in held})
    closes[BENCHMARK] = spy[1]
    closes[strategy_test.EQUAL_FUND] = equal[1]
    for name, fund in funds.items():
        closes[name] = fund[1]
    closes = closes.reindex(days[days >= dates[0] - pd.Timedelta(days=400)])  # a year more, for the first trends
    # The bill yield is annual and in percent; the previous day's yield is earned today.
    daily = (1 + bill[1] / 100) ** (1 / 252) - 1
    closes["cash"] = daily.reindex(closes.index, method="ffill").shift(1).fillna(0).round(8)
    now = pd.Timestamp.now(tz="America/New_York")
    if closes.index[-1].date() == now.date() and now.hour < 17:
        closes = closes.iloc[:-1]  # today's session has not closed
    closes.index.name = "date"
    companies.to_csv(COMPANIES_FILE)
    print(f"Testing the strategies on {len(snapshots)} rows and {len(closes)} days of prices")
    save_results(snapshots, closes, coverage)
    return 0


if __name__ == "__main__":
    sys.exit(main())

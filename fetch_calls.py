"""When each company reported its latest quarters, what it earned against the forecast, and when its call was, from Yahoo.

Usage:  python fetch_calls.py            every US company, about 40 minutes
        python fetch_calls.py in         every Indian company
        python fetch_calls.py --recent   only those whose results were due in the past days, for the daily run
        python fetch_calls.py in --recent
        python fetch_calls.py --missing  only those that have no row yet, to finish a run that Yahoo cut short

Reads   tickers.csv and data/stock_data.csv, or the ones in data/in/
Writes  data/calls.csv      one row per company and quarter, the newest last
        data/next_call.csv  one row per company: the last call Yahoo knows and the next results

Yahoo keeps four quarters. Older rows in calls.csv are kept, so the history grows with time, and whatever a
cut-short run collected is saved.
"""

import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from yfinance.data import YfData

import countries
import fetch_data as source
from fetch_india import Pause
from fetch_market import ask

URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/{}"
PARAMS = {"modules": "earnings,earningsHistory,calendarEvents", "corsDomain": "finance.yahoo.com", "formatted": "false"}
QUARTERS = ["ticker", "periodEnd", "reported", "eps", "forecast", "currency", "revenue", "profit", "revenueCurrency"]
COMPANIES = ["ticker", "callTime", "nextResults", "nextIsEstimate"]
KEEP = 12  # quarters per company
AT_ONCE = 3
ATTEMPTS = 4
REFUSED = 60  # seconds that every thread waits after Yahoo refuses one
RECENT_DAYS = 10
MOST_FAILURES = 30  # in a row, after which Yahoo is taken to be refusing


def _raw(value):
    return source.to_number(value.get("raw") if isinstance(value, dict) else value)


def _day(stamp):
    """A period's last day. Yahoo writes it as midnight in Greenwich."""
    return None if stamp is None else f"{pd.Timestamp(stamp, unit='s'):%Y-%m-%d}"


def _first(values):
    return _raw(values[0]) if values else None


def parse(ticker, result):
    """(quarter rows, company row) from Yahoo's answer about one company."""
    earnings, coming = result.get("earnings") or {}, (result.get("calendarEvents") or {}).get("earnings") or {}
    # Forecasts can be in another currency than the accounts, as with foreign companies listed in New York.
    currencies = {_day(_raw(row.get("quarter"))): row.get("currency") for row in (result.get("earningsHistory") or {}).get("history") or []}
    money = {row.get("fiscalQuarter"): row for row in (earnings.get("financialsChart") or {}).get("quarterly") or []}
    rows = []
    for quarter in (earnings.get("earningsChart") or {}).get("quarterly") or []:
        end, reported = _day(_raw(quarter.get("periodEndDate"))), _raw(quarter.get("reportedDate"))
        if end is None or reported is None:
            continue
        sums = money.get(quarter.get("fiscalQuarter")) or {}
        rows.append({
            "ticker": ticker, "periodEnd": end, "reported": int(reported), "eps": _raw(quarter.get("actual")), "forecast": _raw(quarter.get("estimate")),
            "currency": currencies.get(end) or "", "revenue": _raw(sums.get("revenue")), "profit": _raw(sums.get("earnings")),
            "revenueCurrency": earnings.get("financialCurrency") or "",
        })
    call, following = _first(coming.get("earningsCallDate")), _first(coming.get("earningsDate"))
    return rows, {
        "ticker": ticker, "callTime": None if call is None else int(call), "nextResults": None if following is None else int(following),
        "nextIsEstimate": bool(coming.get("isEarningsDateEstimate", True)),
    }


def merged(old, new):
    """The saved rows with the new ones in their place, at most KEEP quarters each."""
    table = pd.concat([old, new], ignore_index=True) if len(old) else new
    table = table.drop_duplicates(["ticker", "periodEnd"], keep="last").sort_values(["ticker", "periodEnd"])
    return table.groupby("ticker", sort=False).tail(KEEP)


def due(folder, tickers, today):
    """The companies whose results were due in the past days, or whose saved date has come."""
    stocks = pd.read_csv(folder / "stock_data.csv", keep_default_na=False, usecols=["ticker", "nextEarnings", "lastEarnings"])
    saved = folder / "next_call.csv"
    dates = [stocks.set_index("ticker")[name] for name in ("nextEarnings", "lastEarnings")]
    if saved.exists():
        dates.append(pd.to_datetime(pd.read_csv(saved, keep_default_na=False, na_values=[""]).set_index("ticker")["nextResults"], unit="s"))
    near = set()
    for days in dates:
        ago = (today - pd.to_datetime(days, errors="coerce").dt.normalize()).dt.days
        near |= set(ago[ago.between(-1, RECENT_DAYS)].index)
    return [ticker for ticker in tickers if ticker in near]


def collect(tickers):
    """{ticker: Yahoo's answer}. Stops asking once Yahoo refuses many companies in a row."""
    failed, done, lock, refused = [0], [0], threading.Lock(), Pause(REFUSED)

    def read(ticker):
        for _ in range(ATTEMPTS):
            if failed[0] >= MOST_FAILURES:
                return None
            refused.wait()
            answer = ask(lambda: YfData().get(URL.format(ticker), params=PARAMS, timeout=20), ())
            found = ((answer or {}).get("quoteSummary") or {}).get("result")
            if found:
                break
            refused.start()
        with lock:
            failed[0], done[0] = 0 if found else failed[0] + 1, done[0] + 1
            if done[0] % 250 == 0:
                print(f"  {done[0]} of {len(tickers)}", flush=True)
        return parse(ticker, found[0]) if found else None

    with ThreadPoolExecutor(AT_ONCE) as pool:
        return {ticker: answer for ticker, answer in zip(tickers, pool.map(read, tickers)) if answer}


def main():
    country = countries.INDIA if "in" in sys.argv[1:] else countries.US
    folder = source.DATA_DIR / country.folder
    listed = source.load_universe() if country is countries.US else pd.read_csv(folder / "tickers.csv", comment="#", keep_default_na=False)
    everyone = list(listed["ticker"])
    tickers = everyone
    if "--recent" in sys.argv[1:]:
        tickers = due(folder, everyone, pd.Timestamp.now(tz=country.zone).tz_localize(None).normalize())
    elif "--missing" in sys.argv[1:] and (folder / "next_call.csv").exists():
        saved = set(pd.read_csv(folder / "next_call.csv", keep_default_na=False)["ticker"])
        tickers = [ticker for ticker in everyone if ticker not in saved]
    print(f"Asking Yahoo about the results of {len(tickers)} companies", flush=True)
    found = collect(tickers)
    files = {"calls": (QUARTERS, [row for rows, _ in found.values() for row in rows]), "next_call": (COMPANIES, [row for _, row in found.values()])}
    for name, (columns, rows) in files.items():
        path, table = folder / f"{name}.csv", pd.DataFrame(rows, columns=columns)
        old = pd.read_csv(path, keep_default_na=False, na_values=[""]) if path.exists() else pd.DataFrame(columns=columns)
        old = old[old["ticker"].isin(everyone)]
        if name == "calls":
            table = merged(old, table)
        else:
            table = pd.concat([old[~old["ticker"].isin(table["ticker"])], table], ignore_index=True).sort_values("ticker")
        for column in ("reported", "callTime", "nextResults"):
            if column in table:
                table[column] = table[column].astype("Int64")
        table.to_csv(path, index=False, float_format="%.6g")
        print(f"{name}: {len(table)} rows for {table['ticker'].nunique()} companies")
    print(f"{len(found)} of {len(tickers)} companies answered")
    return int(len(found) < source.MIN_COVERAGE * len(tickers))


if __name__ == "__main__":
    sys.exit(main())

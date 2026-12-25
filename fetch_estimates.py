"""What analysts expect for this fiscal year and the next, and who runs each company, from Yahoo.

Usage:  python fetch_estimates.py

Reads   tickers.csv
Writes  data/estimates.csv    one row per stock

Yahoo gives two years ahead. A third year is only sold (by FactSet, LSEG and others), so the page shows the
last full year next to these two. Forecasts in another currency than the share price are left out.
"""

import sys
import time

import pandas as pd
from yfinance.data import YfData

import countries
import fetch_data as source
from fetch_market import ask

ESTIMATES_FILE = source.DATA_DIR / "estimates.csv"
URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/{}"
YEARS = {"0y": "this", "+1y": "next"}
COLUMNS = ["ticker", "chief", "lastSales", "lastEps", *(f"{year}{name}" for year in YEARS.values() for name in ("End", "Sales", "Eps", "Analysts"))]
CHIEF = ("ceo", "chief executive officer", "co-ceo")


def _raw(part, name):
    value = (part or {}).get(name)
    return source.to_number(value.get("raw") if isinstance(value, dict) else value)


def chief(officers):
    """The name of the chief executive, without a title in front."""
    for officer in officers or []:
        title = f" {officer.get('title', '').lower()} "
        if any(f" {word}" in title for word in CHIEF) and not any(word in title for word in ("former", "division", "ceo of", "officer of", "deputy")):
            name = " ".join(officer.get("name", "").split())
            for prefix in ("Mr. ", "Ms. ", "Mrs. ", "Dr. ", "Sir "):
                name = name.removeprefix(prefix)
            return name
    return ""


def parse(ticker, result):
    currency = countries.of(ticker).currency
    row = {"ticker": ticker, "chief": chief((result.get("assetProfile") or {}).get("companyOfficers"))}
    for trend in (result.get("earningsTrend") or {}).get("trend") or []:
        year = YEARS.get(trend.get("period"))
        if not year:
            continue
        sales, earnings = trend.get("revenueEstimate") or {}, trend.get("earningsEstimate") or {}
        row[f"{year}End"] = trend.get("endDate")
        if sales.get("revenueCurrency", currency) == currency:
            row[f"{year}Sales"] = _raw(sales, "avg")
        if earnings.get("earningsCurrency", currency) == currency:
            row[f"{year}Eps"] = _raw(earnings, "avg")
        row[f"{year}Analysts"] = _raw(earnings, "numberOfAnalysts") or _raw(sales, "numberOfAnalysts")
        if year == "this":
            row["lastSales"] = _raw(sales, "yearAgoRevenue") if f"{year}Sales" in row else None
            row["lastEps"] = _raw(earnings, "yearAgoEps") if f"{year}Eps" in row else None
    return row


def main():
    tickers = list(source.load_universe()["ticker"])
    params = {"modules": "earningsTrend,assetProfile", "corsDomain": "finance.yahoo.com", "formatted": "false"}
    rows, failed = [], 0
    print(f"Asking Yahoo for estimates on {len(tickers)} stocks")
    for ticker in tickers:
        waits = (5, 20, 60) if failed < 3 else ()
        answer = ask(lambda: YfData().get(URL.format(ticker), params=params, timeout=20), waits)
        found = ((answer or {}).get("quoteSummary") or {}).get("result")
        failed = 0 if found else failed + 1
        if failed >= source.MAX_FAILURES_IN_A_ROW:
            break
        if found:
            rows.append(parse(ticker, found[0]))
        time.sleep(source.REQUEST_DELAY)
    if not source.enough([row["ticker"] for row in rows], tickers):
        print(f"NOT SAVED: only {len(rows)} stocks answered. The existing file was left untouched.")
        return 1
    table = pd.DataFrame(rows, columns=COLUMNS)
    table.to_csv(ESTIMATES_FILE, index=False, float_format="%.6g")
    print(f"Saved {len(table)} stocks\n{table.notna().mean().round(2).to_string()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

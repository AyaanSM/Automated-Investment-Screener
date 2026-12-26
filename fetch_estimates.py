"""What analysts expect of each company, who runs it and who owns it, from Yahoo.

Usage:  python fetch_estimates.py

Reads   tickers.csv
Writes  data/estimates.csv        one row per stock: forecasts for two quarters and two years, price targets and ratings
        data/holders.csv.gz       the ten largest funds and the insiders who hold shares, by name
        data/forecast_changes.csv how those forecasts moved in 90 days, and how many analysts raised or cut theirs in 30
        data/ownership.csv.gz     the share that insiders and institutions hold, one row per stock and quarter

Everything comes in one answer per stock, so the four files cost no more requests than one.

Yahoo gives two years ahead. A third year is only sold (by FactSet, LSEG and others), so the page shows the
last full year next to these two. Forecasts in another currency than the share price are left out.
Yahoo only gives today's ownership, so the quarters in ownership.csv.gz add up from December 2026 on. Institutions
report 45 days after a quarter ends, which is why a run counts towards the last quarter that ended 45 days before it.
"""

import re
import sys
import time

import pandas as pd
from yfinance.data import YfData

import countries
import fetch_data as source
import forecast_changes
import ownership_engine as ownership
from fetch_market import ask

ESTIMATES_FILE = source.DATA_DIR / "estimates.csv"
URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/{}"
CHANGES_FILE = source.DATA_DIR / "forecast_changes.csv"
HOLDERS_FILE = source.DATA_DIR / "holders.csv.gz"
OWNERSHIP_FILE = source.DATA_DIR / "ownership.csv.gz"
PARAMS = {
    "modules": "earningsTrend,assetProfile,financialData,recommendationTrend,majorHoldersBreakdown,fundOwnership,insiderHolders",
    "corsDomain": "finance.yahoo.com", "formatted": "false",
}
YEARS = {"0y": "this", "+1y": "next"}
QUARTERS = {"0q": "soon", "+1q": "later"}  # the quarter to be reported next, and the one after it
PER_PERIOD = ("End", "Sales", "Eps", "Analysts", "SalesLow", "SalesHigh", "EpsLow", "EpsHigh")
COLUMNS = [
    "ticker", "chief", "lastSales", "lastEps", *(f"{period}{name}" for period in (*YEARS.values(), *QUARTERS.values()) for name in PER_PERIOD),
    *(f"{quarter}{name}" for quarter in QUARTERS.values() for name in ("SalesAgo", "EpsAgo")), "thisEps90",
    "targetLow", "targetMean", "targetHigh", "targetAnalysts", "buys", "holds", "sells",
]
FUND, INSIDER = "Fund", "Insider"
HOLDER_COLUMNS = ["ticker", "group", "holder", "role", "reported", "shares", "share", "change"]
OWNERSHIP_COLUMNS = ["ticker", "quarter", "insiders", "institutions", "institutionCount"]
MOST_HOLDERS = 10
REPORTING_DAYS = 45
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


def _fund_name(name):
    """The fund without the family it is filed under, as in VANGUARD INDEX FUNDS-Vanguard 500 Index Fund."""
    family, _, fund = str(name).partition("-")
    name = " ".join((fund if fund and re.search(r"(?i)\b(funds?|fd|trust|series|portfolios?|group|shares|inc)\b", family) else str(name)).split())
    return ownership.tidy_name(name) if name.isupper() else name


def _person(name):
    """Nilekani (Nandan M), as Yahoo writes Indian names, turned into Nandan M Nilekani."""
    found = re.fullmatch(r"(.+) \((.+)\)", name)
    return f"{found[2]} {found[1]}" if found else name


def parse(ticker, result):
    currency = countries.of(ticker).currency
    row = {"ticker": ticker, "chief": chief((result.get("assetProfile") or {}).get("companyOfficers"))}
    for trend in (result.get("earningsTrend") or {}).get("trend") or []:
        period = {**YEARS, **QUARTERS}.get(trend.get("period"))
        if not period:
            continue
        sales, earnings = trend.get("revenueEstimate") or {}, trend.get("earningsEstimate") or {}
        row[f"{period}End"] = trend.get("endDate")
        same = {"Sales": sales.get("revenueCurrency", currency) == currency, "Eps": earnings.get("earningsCurrency", currency) == currency}
        for name, part in (("Sales", sales), ("Eps", earnings)):
            if same[name]:
                row |= {f"{period}{name}": _raw(part, "avg"), f"{period}{name}Low": _raw(part, "low"), f"{period}{name}High": _raw(part, "high")}
        row[f"{period}Analysts"] = _raw(earnings, "numberOfAnalysts") or _raw(sales, "numberOfAnalysts")
        ago = _raw(sales, "yearAgoRevenue") if same["Sales"] else None, _raw(earnings, "yearAgoEps") if same["Eps"] else None
        if period == "this":
            row["lastSales"], row["lastEps"] = ago
            row["thisEps90"] = _raw(trend.get("epsTrend"), "90daysAgo") if same["Eps"] else None
        elif period in QUARTERS.values():
            row[f"{period}SalesAgo"], row[f"{period}EpsAgo"] = ago
    # Price targets come in the currency the share trades in.
    money = result.get("financialData") or {}
    row |= {"targetLow": _raw(money, "targetLowPrice"), "targetMean": _raw(money, "targetMeanPrice"), "targetHigh": _raw(money, "targetHighPrice"), "targetAnalysts": _raw(money, "numberOfAnalystOpinions")}
    now = next((part for part in (result.get("recommendationTrend") or {}).get("trend") or [] if part.get("period") == "0m"), None)
    if now:
        row |= {"buys": now.get("strongBuy", 0) + now.get("buy", 0), "holds": now.get("hold", 0), "sells": now.get("sell", 0) + now.get("strongSell", 0)}
    return row


def parse_changes(ticker, result):
    """This and next year's forecast now and 90 days ago, as a row of forecast_changes.COLUMNS, or None without one."""
    row = {}
    for trend in (result.get("earningsTrend") or {}).get("trend") or []:
        year = YEARS.get(trend.get("period"))
        path, moves = trend.get("epsTrend") or {}, trend.get("epsRevisions") or {}
        if not year or path.get("epsTrendCurrency", countries.of(ticker).currency) != countries.of(ticker).currency:
            continue
        if year == "this":
            row["thisEnd"] = trend.get("endDate")
        # Yahoo writes a missing forecast as exactly 0
        row |= {f"{year}Now": _raw(path, "current") or None, f"{year}90": _raw(path, "90daysAgo") or None, f"{year}Analysts": _raw(trend.get("earningsEstimate"), "numberOfAnalysts"),
                f"{year}Raised": _raw(moves, "upLast30days"), f"{year}Cut": _raw(moves, "downLast30days")}
    return {"ticker": ticker, **row} if any(row.get(f"{year}90") for year in YEARS.values()) else None


def save_changes(results, folder):
    found = [row for ticker, result in results.items() if (row := parse_changes(ticker, result))]
    pd.DataFrame(found, columns=forecast_changes.COLUMNS).to_csv(folder / CHANGES_FILE.name, index=False, float_format="%.6g")


def parse_holders(ticker, result):
    """The largest funds, then the insiders, as rows of HOLDER_COLUMNS."""
    rows = []
    for part in ((result.get("fundOwnership") or {}).get("ownershipList") or [])[:MOST_HOLDERS]:
        rows.append({
            "ticker": ticker, "group": FUND, "holder": _fund_name(part.get("organization", "")), "reported": (part.get("reportDate") or {}).get("fmt"),
            "shares": _raw(part, "position"), "share": _raw(part, "pctHeld"), "change": _raw(part, "pctChange"),
        })
    people = [
        {
            "ticker": ticker, "group": INSIDER, "holder": _person(ownership.tidy_name(part.get("name", ""))), "role": "" if part.get("relation") in (None, "UNREPORTED") else part["relation"],
            "reported": (part.get("positionDirectDate") or {}).get("fmt"), "shares": _raw(part, "positionDirect"),
        }
        for part in (result.get("insiderHolders") or {}).get("holders") or []
    ]
    people = [part for part in people if part["shares"]]
    return rows + sorted(people, key=lambda part: -part["shares"])[:MOST_HOLDERS]


def quarter_of(day):
    """The quarter that ownership known on a day belongs to: the last one that ended REPORTING_DAYS before."""
    return ((pd.Timestamp(day) - pd.Timedelta(days=REPORTING_DAYS) + pd.Timedelta(days=1)).to_period("Q").start_time - pd.Timedelta(days=1)).normalize()


def parse_ownership(ticker, result, day):
    held = result.get("majorHoldersBreakdown") or {}
    row = {"insiders": _raw(held, "insidersPercentHeld"), "institutions": _raw(held, "institutionsPercentHeld"), "institutionCount": _raw(held, "institutionsCount")}
    return {"ticker": ticker, "quarter": f"{quarter_of(day):%Y-%m-%d}", **row} if row["institutions"] is not None else None


def save(results, folder, day):
    """Writes the four files from {ticker: answer}. Quarters saved before are kept."""
    # mtime=0 makes identical data give an identical file.
    packed = {"index": False, "float_format": "%.6g", "compression": {"method": "gzip", "mtime": 0}}
    table = pd.DataFrame([parse(ticker, result) for ticker, result in results.items()], columns=COLUMNS)
    table.to_csv(folder / ESTIMATES_FILE.name, index=False, float_format="%.6g")
    save_changes(results, folder)
    holders = [row for ticker, result in results.items() for row in parse_holders(ticker, result)]
    pd.DataFrame(holders, columns=HOLDER_COLUMNS).to_csv(folder / HOLDERS_FILE.name, **{**packed, "float_format": "%.12g"})
    file = folder / OWNERSHIP_FILE.name
    earlier = pd.read_csv(file, keep_default_na=False, na_values=[""]) if file.exists() else pd.DataFrame(columns=OWNERSHIP_COLUMNS)
    found = [row for ticker, result in results.items() if (row := parse_ownership(ticker, result, day))]
    kept = pd.concat([earlier, pd.DataFrame(found, columns=OWNERSHIP_COLUMNS)] if len(earlier) else [pd.DataFrame(found, columns=OWNERSHIP_COLUMNS)])
    kept.drop_duplicates(["ticker", "quarter"], keep="last").sort_values(["ticker", "quarter"]).to_csv(file, **packed)
    return table


def main():
    tickers = list(source.load_universe()["ticker"])
    results, failed = {}, 0
    print(f"Asking Yahoo for estimates on {len(tickers)} stocks")
    for ticker in tickers:
        waits = (5, 20, 60) if failed < 3 else ()
        answer = ask(lambda: YfData().get(URL.format(ticker), params=PARAMS, timeout=20), waits)
        found = ((answer or {}).get("quoteSummary") or {}).get("result")
        failed = 0 if found else failed + 1
        if failed >= source.MAX_FAILURES_IN_A_ROW:
            break
        if found:
            results[ticker] = {name: found[0].get(name) for name in PARAMS["modules"].split(",")}
        time.sleep(source.REQUEST_DELAY)
    if not source.enough(list(results), tickers):
        print(f"NOT SAVED: only {len(results)} stocks answered. The existing files were left untouched.")
        return 1
    table = save(results, source.DATA_DIR, pd.Timestamp.now(tz="America/New_York").tz_localize(None))
    print(f"Saved {len(table)} stocks\n{table.notna().mean().round(2).to_string()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

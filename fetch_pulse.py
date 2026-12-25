"""The newest filings, insider trades and foreign money for Market pulse. Runs on GitHub after every US trading day.

Usage:  python fetch_pulse.py [filings] [trades] [flows]     all three without a name, in about half an hour

Writes  data/pulse_filings.csv.gz   what companies told the SEC in the past month (SEC, public domain)
        data/pulse_trades.csv.gz    insiders' open-market buys and sales of the past month (Yahoo Finance)
        data/foreign_flows.csv      what people outside the US bought and sold there, by month (US Treasury, public domain)

The weekly refresh collects longer histories of the same filings and trades. These files are small, because they are
replaced every day and Git keeps every version. Each one stays as it was when its source doesn't answer.
"""

import functools
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import fetch_data as source
import fetch_macro
import fetch_ownership
import filings_engine
import market_pulse as pulse
import ownership_engine as ownership
import sec_filings
from fetch_forensic_data import DOWNLOADS, MIN_COVERAGE, RECORD_URL

FILINGS_FILE = source.DATA_DIR / "pulse_filings.csv.gz"
TRADES_FILE = source.DATA_DIR / "pulse_trades.csv.gz"
FLOWS_FILE = source.DATA_DIR / "foreign_flows.csv"
INSIDER_FORMS = ("4", "4/A")
ASK_AGAIN_DAYS = 5  # Yahoo can be a few days behind the SEC, so a company with a new insider report is asked this long
PRESS = "https://home.treasury.gov/news/press-releases"
RELEASE_NAME = "Treasury International Capital Data for"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
FLOWS = {"Equities, net": "stocks", "Treasury Bonds & Notes, net": "government", "Corporate Bonds, net": "companies"}


def today():
    return pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()


def save_packed(table, path):
    # mtime=0 makes identical data give an identical file
    table.to_csv(path, index=False, float_format="%.6g", compression={"method": "gzip", "mtime": 0})


# ---------------------------------------------------------------- filings

def insider_reports(record, since):
    """Whether any insider reported a trade since that day, from a company's list of filings."""
    recent = (record or {}).get("filings", {}).get("recent", {})
    return any(form in INSIDER_FORMS and filed >= since for form, filed in zip(recent.get("form", []), recent.get("filingDate", [])))


def read_company(job, day):
    """(the past month's filings, whether insiders reported lately), or None on failure."""
    ticker, cik = job
    try:
        record = sec_filings.get_json(RECORD_URL.format(cik))
    except Exception as error:
        print(f"    {ticker}: {type(error).__name__}: {error}", flush=True)
        return None
    since = f"{day - pd.Timedelta(days=pulse.MONTH):%Y-%m-%d}"
    rows = [row for row in filings_engine.tidy_filings(ticker, cik, record, day) if row["filed"] >= since]
    return rows, insider_reports(record, f"{day - pd.Timedelta(days=ASK_AGAIN_DAYS):%Y-%m-%d}")


def read_companies():
    """{ticker: read_company's answer} for every stock, or None if too many failed. Both steps need it, so it is read once."""
    ciks, wanted = sec_filings.load_ciks(), source.load_universe()["ticker"]
    jobs = [(ticker, ciks[ticker]) for ticker in wanted if ticker in ciks]
    if read_company(jobs[0], today()) is None:
        return None
    with ThreadPoolExecutor(DOWNLOADS) as pool:
        found = dict(zip((ticker for ticker, _ in jobs), pool.map(functools.partial(read_company, day=today()), jobs)))
    found = {ticker: answer for ticker, answer in found.items() if answer is not None}
    return found if source.enough(found, wanted, MIN_COVERAGE) else None


read_companies = functools.cache(read_companies)


def save_filings():
    found = read_companies()
    if found is None:
        return "the SEC didn't answer for enough companies"
    table = pd.DataFrame([row for rows, _ in found.values() for row in rows], columns=filings_engine.COLUMNS)
    save_packed(table.sort_values(["filed", "ticker"], ascending=[False, True], kind="stable"), FILINGS_FILE)
    print(f"{len(table)} filings through {table['filed'].max()}")
    return None


# ---------------------------------------------------------------- insider trades

def merge_trades(old, new, asked, day):
    """The past month's trades: the new ones for the companies asked, and the old ones for the others."""
    kept = pd.concat([pd.DataFrame(new, columns=ownership.TRADE_COLUMNS), old[~old["ticker"].isin(asked)]], ignore_index=True)
    kept = kept[kept["date"] >= f"{day - pd.Timedelta(days=pulse.MONTH):%Y-%m-%d}"]
    return kept.sort_values(["date", "ticker", "value"], ascending=[False, True, False], kind="stable")


def newest_trades():
    """What is on file: the daily list, or the weekly one if a refresh has replaced it since."""
    files = [pd.read_csv(path, keep_default_na=False, na_values=[""]) for path in (TRADES_FILE, fetch_ownership.TRADES_FILE) if path.exists()]
    if not files:
        return pd.DataFrame(columns=ownership.TRADE_COLUMNS)
    if len(files) == 1:
        return files[0]
    daily, weekly = files
    # A company is in whichever list has its newer trade
    last = pd.concat([daily.groupby("ticker")["date"].max(), weekly.groupby("ticker")["date"].max()], axis=1, keys=["daily", "weekly"]).fillna("")
    from_weekly = last.index[last["weekly"] > last["daily"]]
    return pd.concat([daily[~daily["ticker"].isin(from_weekly)], weekly[weekly["ticker"].isin(from_weekly)]], ignore_index=True)


def save_trades():
    found = read_companies()
    if found is None:
        return "the SEC didn't say which insiders reported"
    asked = [ticker for ticker, (_, reported) in found.items() if reported]
    if not source.wait_for_yahoo():
        return "Yahoo is refusing requests"
    trades, answered = [], []
    for ticker in asked:
        answer = fetch_ownership.fetch(ticker, today())
        if answer is not None:
            trades += answer[0]
            answered.append(ticker)
        time.sleep(source.REQUEST_DELAY)
    if asked and len(answered) < MIN_COVERAGE * len(asked):
        return f"Yahoo answered for {len(answered)} of {len(asked)} companies"
    table = merge_trades(newest_trades(), trades, answered, today())
    save_packed(table, TRADES_FILE)
    print(f"{len(table)} trades through {table['date'].max()}, after asking about {len(asked)} companies")
    return None


# ---------------------------------------------------------------- foreign money

def plain_cells(raw):
    """A table's rows as lists of texts, without the empty cells."""
    rows = []
    for row in re.split(r"</tr>", raw):
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", cell)).replace("&nbsp;", " ").replace("&amp;", "&").replace("\xa0", " ").strip() for cell in re.split(r"</t[dh]>", row)]
        rows.append([cell for cell in cells if cell])
    return rows


def read_release(page):
    """One announcement as a table with a row for each of its newest four months and one for the past year, in billions of dollars.

    Foreigners' net purchases come in two parts, by private investors and by governments, which are added up here.
    """
    named = re.search(r"\(TIC\) data for (\w+) (\d{4})", re.sub(r"&nbsp;|\xa0", " ", page))
    table = re.search(r"<table.*?</table>", page, re.S)
    if not named or not table:
        return pd.DataFrame()
    last = pd.Timestamp(f"1 {named[1]} {named[2]}")
    months = [last - pd.DateOffset(months=back) for back in (3, 2, 1, 0)]
    rows = plain_cells(table[0])
    if not any(row[-4:] == [MONTHS[month.month - 1] for month in months] for row in rows):
        raise ValueError("the Treasury's table has other columns than before")
    parts = {name: [] for name in FLOWS.values()}
    for row in rows:
        name = next((ours for theirs, ours in FLOWS.items() if theirs in row), None)
        if name:
            parts[name].append([float(value.replace(",", "")) for value in row[-5:]])
    if any(len(found) != 2 for found in parts.values()):
        raise ValueError("the Treasury's table has other rows than before")
    return pd.DataFrame({"month": [f"{month:%Y-%m}" for month in (last, *months)], "span": ["year", *["month"] * 4], **{name: [round(a + b, 1) for a, b in zip(*found)] for name, found in parts.items()}})


def save_flows():
    """Only the newest announcement is kept. The Treasury corrects older months by hundreds of billions without listing them again:
    the months as first announced added up to $683 billion for the year through October 2026, and its own total was $399 billion."""
    # There is one a month, so on most days the page with the newest press releases has none or a known one
    found = re.findall(rf'href="?/news/press-releases/(\w+)/?"?[^>]*>{RELEASE_NAME}', fetch_macro.get(PRESS).decode())
    if not found:
        return None if FLOWS_FILE.exists() else "no announcement found"
    table = read_release(fetch_macro.get(f"{PRESS}/{found[0]}/").decode())
    if table.empty:
        return f"could not read {found[0]}"
    source.save_csv(table, FLOWS_FILE, index=False)
    print(f"foreign money through {table['month'].max()}")
    return None


STEPS = {"filings": save_filings, "trades": save_trades, "flows": save_flows}


def main():
    failed = False
    for name in sys.argv[1:] or list(STEPS):
        print(f"== {name}", flush=True)
        try:
            problem = STEPS[name]()
        except Exception as error:
            problem = f"{type(error).__name__}: {error}"
        if problem:
            print(f"NOT SAVED: {problem}. The old file was left alone.")
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

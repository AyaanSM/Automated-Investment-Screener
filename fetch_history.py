"""Data ingestion for the yearly charts on each stock's page.

Usage:  python fetch_history.py

Source  SEC EDGAR companyfacts, read through sec_filings.py
Writes  data/company_history.csv.gz  one row per ticker and fiscal year, in US dollars. A ticker with
                                     no usable filings has no rows.
"""

import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import pandas as pd

import company_history
import sec_filings

HISTORY_FILE = Path(__file__).resolve().parent / "data" / "company_history.csv.gz"
MIN_COVERAGE = 0.85  # below this share of tickers, keep the old file instead of saving
# Companies that moved to a new SEC number, with the old one, which still holds their past filings.
FORMER_CIKS = {"XOM": 34088}


def load_filings(job):
    """Download one company's filings into the cache. Returns an error message, or None."""
    ticker, ciks = job
    try:
        for cik in ciks:
            sec_filings.load_facts(cik, company_history.TAGS)
    except Exception as exc:
        return f"{ticker}: {type(exc).__name__}: {exc}"
    return None


def build(job):
    ticker, ciks, today = job
    facts = [sec_filings.load_facts(cik, company_history.TAGS) for cik in ciks]
    facts = [table for table in facts if table is not None and not table.empty]
    if not facts:
        return None
    history = company_history.yearly_history(pd.concat(facts, ignore_index=True), today)
    history.insert(0, "ticker", ticker)
    return history


def main():
    ciks = {
        ticker: [int(cik), *([FORMER_CIKS[ticker]] if ticker in FORMER_CIKS else [])]
        for ticker, cik in sec_filings.load_ciks().items() if cik
    }
    print(f"Reading filings for {len(ciks)} companies")
    # The SEC allows ten requests a second, and three at a time stays well below that.
    with ThreadPoolExecutor(3) as pool:
        problems = dict(zip(ciks, pool.map(load_filings, ciks.items())))
    for problem in filter(None, problems.values()):
        print(f"    {problem}")

    today = pd.Timestamp.now().normalize()
    jobs = [(ticker, numbers, today) for ticker, numbers in ciks.items() if not problems[ticker]]
    with ProcessPoolExecutor() as pool:
        tables = [table for table in pool.map(build, jobs, chunksize=8) if table is not None and len(table)]
    if len(tables) < MIN_COVERAGE * len(ciks):
        print(f"NOT SAVED: only {len(tables)} of {len(ciks)} companies had yearly figures. "
              "The existing file was left untouched.")
        return 1
    # mtime=0 makes identical data give an identical file.
    pd.concat(tables).to_csv(HISTORY_FILE, index=False, compression={"method": "gzip", "mtime": 0})
    print(f"Saved the yearly figures of {len(tables)} companies to {HISTORY_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

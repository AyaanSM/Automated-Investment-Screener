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


def load_filings(job):
    """Download one company's filings into the cache. Returns an error message, or None."""
    ticker, cik = job
    try:
        sec_filings.load_facts(cik, company_history.TAGS)
    except Exception as exc:
        return f"{ticker}: {type(exc).__name__}: {exc}"
    return None


def build(job):
    """One company's yearly figures, or None. A filing that can't be read never stops the run."""
    ticker, cik, today = job
    try:
        facts = sec_filings.load_facts(cik, company_history.TAGS)
        if facts is None:
            return None
        history = company_history.yearly_history(facts, today)
    except Exception as exc:
        print(f"    {ticker}: {type(exc).__name__}: {exc}", flush=True)
        return None
    history.insert(0, "ticker", ticker)
    return history


def main():
    ciks = sec_filings.load_ciks()
    print(f"Reading filings for {len(ciks)} companies")
    # Problems here return 0, so that a weekly refresh still saves the market data it fetched before this.
    problem = load_filings(next(iter(ciks.items())))
    if problem:
        print(f"NOT SAVED: the SEC can't be reached ({problem}). The existing file was left untouched.")
        return 0
    # The SEC allows ten requests a second, and three at a time stays well below that.
    with ThreadPoolExecutor(3) as pool:
        problems = dict(zip(ciks, pool.map(load_filings, ciks.items())))
    for problem in filter(None, problems.values()):
        print(f"    {problem}")

    today = pd.Timestamp.now().normalize()
    jobs = [(ticker, cik, today) for ticker, cik in ciks.items() if not problems[ticker]]
    with ProcessPoolExecutor() as pool:
        tables = [table for table in pool.map(build, jobs, chunksize=8) if table is not None and len(table)]
    if len(tables) < MIN_COVERAGE * len(ciks):
        print(f"NOT SAVED: only {len(tables)} of {len(ciks)} companies had yearly figures. "
              "The existing file was left untouched.")
        return 0
    # mtime=0 makes identical data give an identical file.
    pd.concat(tables).to_csv(HISTORY_FILE, index=False, compression={"method": "gzip", "mtime": 0})
    print(f"Saved the yearly figures of {len(tables)} companies to {HISTORY_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

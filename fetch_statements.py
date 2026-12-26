"""Data ingestion for the financial statements on each stock's page.

Usage:  python fetch_statements.py

Source  SEC EDGAR companyfacts, read through sec_filings.py
Reads   data/stock_data.csv, for earnings per share and share counts that show a very recent split
Writes  data/statements.parquet  one row per ticker and period, in millions of dollars. A ticker with no
                                 usable filings has no rows.
        data/statements_more.parquet  the same for the companies outside the core. It is published with the price
                                 files instead of committed, because a new copy every week would fill the repository.
        data/stock_data.csv  gains the free cash flow that Yahoo leaves blank for some companies, such as Nike
"""

import os
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import pandas as pd

import sec_filings
import statements
from fetch_data import DATA_DIR, core_of, enough

STATEMENTS_FILE = DATA_DIR / "statements.parquet"
MORE_FILE = DATA_DIR / "statements_more.parquet"
MIN_COVERAGE = 0.85  # below this share of the core stocks, keep the old file instead of saving


def load_filings(job):
    """Download one company's filings into the cache. Returns an error message, or None."""
    ticker, cik = job
    try:
        sec_filings.load_facts(cik, statements.TAGS)
    except Exception as exc:
        return f"{ticker}: {type(exc).__name__}: {exc}"
    return None


def build(job):
    """One company's statements, or None. A filing that can't be read never stops the run."""
    ticker, cik, today, quoted_eps, quoted_shares = job
    try:
        facts = sec_filings.load_facts(cik, statements.TAGS)
        if facts is None:
            return None
        periods = statements.build(facts, today, quoted_eps, quoted_shares)
    except Exception as exc:
        print(f"    {ticker}: {type(exc).__name__}: {exc}", flush=True)
        return None
    periods.insert(0, "ticker", ticker)
    return periods


def fill_cash_flow(everything):
    """Work out the free cash flow that Yahoo didn't give. Banks and insurers stay blank, because it says little about them."""
    path = DATA_DIR / "stock_data.csv"
    stocks = pd.read_csv(path, dtype=str, keep_default_na=False)
    known = stocks["ticker"].map(statements.free_cash_flow(everything))
    blank = stocks["freeCashflow"].eq("") & stocks["sector"].ne("Financials") & known.notna()
    stocks.loc[blank, "freeCashflow"] = known[blank].map("{:.1f}".format)
    temporary = path.with_suffix(".tmp")
    stocks.to_csv(temporary, index=False)
    os.replace(temporary, path)
    print(f"Added the free cash flow of {blank.sum()} companies to {path}")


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
    quoted = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False, na_values=[""]).set_index("ticker")
    quoted = quoted[["trailingEps", "sharesOutstanding"]].reindex(list(ciks))
    jobs = [(ticker, cik, today, *quoted.loc[ticker]) for ticker, cik in ciks.items() if not problems[ticker]]
    with ProcessPoolExecutor() as pool:
        tables = [table for table in pool.map(build, jobs, chunksize=8) if table is not None and len(table)]
    if not enough([table["ticker"].iloc[0] for table in tables], list(ciks), MIN_COVERAGE):
        print(f"NOT SAVED: only {len(tables)} of {len(ciks)} companies had statements. "
              "The existing file was left untouched.")
        return 0
    # Sorted by ticker, so that a page can read one company without loading the rest.
    everything = pd.concat(tables).sort_values("ticker", kind="stable")
    core = everything["ticker"].isin(core_of(ciks))
    for path, rows in ((STATEMENTS_FILE, everything[core]), (MORE_FILE, everything[~core])):
        rows.to_parquet(path, index=False, compression="zstd", row_group_size=5000)
        print(f"Saved the statements of {rows['ticker'].nunique()} companies to {path}")
    fill_cash_flow(everything)
    return 0


if __name__ == "__main__":
    sys.exit(main())

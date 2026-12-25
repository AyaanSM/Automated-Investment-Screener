"""Data for the scans and the Filings page, from the SEC.

Usage:  python fetch_sec_scans.py

Reads   tickers.csv, data/stock_data.csv (for sectors), data/company_ciks.csv
Writes  data/long_term.csv      one row per stock: growth over years, latest quarter, quality scores
        data/filings.csv.gz     one row per notable filing of the past few months
        data/reports.csv.gz     one row per annual report, quarterly report and results announcement

The math is in long_term.py and filings_engine.py. If the SEC can't be reached, the old files are kept
and the script still ends normally, so that it never holds up the rest of a data refresh.
"""

import functools
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import pandas as pd

import filings_engine
import long_term
import sec_filings
from fetch_data import DATA_DIR, enough, load_universe
from fetch_forensic_data import DOWNLOADS, MIN_COVERAGE, RECORD_URL

LONG_TERM_FILE = DATA_DIR / "long_term.csv"
FILINGS_FILE = DATA_DIR / "filings.csv.gz"
REPORTS_FILE = DATA_DIR / "reports.csv.gz"


def download(job, today):
    """Put one company's numbers in the day's cache and return (filing rows, report rows), or None on failure."""
    ticker, cik = job
    try:
        sec_filings.load_facts(cik, long_term.TAGS)
        record = sec_filings.get_json(RECORD_URL.format(cik))
        return filings_engine.tidy_filings(ticker, cik, record, today), filings_engine.tidy_reports(ticker, cik, record)
    except Exception as error:
        print(f"    {ticker}: {type(error).__name__}: {error}", flush=True)
        return None


def summarize(job, date):
    ticker, sector, cik = job
    try:
        facts = sec_filings.load_facts(cik, long_term.TAGS)
        row = None if facts is None else long_term.summarize(facts, date, sector)
    except Exception as error:
        print(f"    {ticker}: {type(error).__name__}: {error}", flush=True)
        row = None
    return {"ticker": ticker, **row} if row else None


def main():
    universe = load_universe()
    sectors = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False).set_index("ticker")["sector"]
    ciks = sec_filings.load_ciks()
    wanted = [(ticker, ciks[ticker]) for ticker in universe["ticker"] if ticker in ciks]
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()

    print(f"Downloading filings for {len(wanted)} stocks from the SEC")
    if download(wanted[0], today) is None:
        print("NOT SAVED: the SEC can't be reached. Existing files were left untouched.")
        return 0
    with ThreadPoolExecutor(DOWNLOADS) as pool:
        found = dict(zip((ticker for ticker, _ in wanted), pool.map(functools.partial(download, today=today), wanted)))
    ready = {ticker: rows for ticker, rows in found.items() if rows is not None}
    if not enough(ready, universe["ticker"], MIN_COVERAGE):
        print("NOT SAVED: too many downloads failed. Existing files were left untouched.")
        return 0
    filings = pd.DataFrame([row for rows, _ in ready.values() for row in rows], columns=filings_engine.COLUMNS)
    filings = filings.sort_values(["filed", "ticker"], ascending=[False, True], kind="stable")

    print("Working out the long-term numbers")
    jobs = [(ticker, sectors.get(ticker, ""), ciks[ticker]) for ticker in ready]
    with ProcessPoolExecutor() as pool:
        # Today's filings count, so measure as of tomorrow.
        measure = functools.partial(summarize, date=today + pd.Timedelta(days=1))
        rows = [row for row in pool.map(measure, jobs, chunksize=8) if row]
    if not enough([row["ticker"] for row in rows], universe["ticker"], MIN_COVERAGE):
        print(f"NOT SAVED: only {len(rows)} stocks had numbers. Existing files were left untouched.")
        return 0
    table = pd.DataFrame(rows, columns=["ticker", *long_term.COLUMNS])
    table.to_csv(LONG_TERM_FILE, index=False, float_format="%.6g")
    reports = pd.DataFrame([row for _, rows in ready.values() for row in rows], columns=filings_engine.REPORT_COLUMNS)
    for path, rows in ((FILINGS_FILE, filings), (REPORTS_FILE, reports)):
        # mtime=0 makes identical data give an identical file.
        rows.to_csv(path, index=False, compression={"method": "gzip", "mtime": 0})
    print(f"Saved {len(table)} stocks and {len(filings)} filings to {DATA_DIR}")
    print(table.notna().mean().round(2).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())

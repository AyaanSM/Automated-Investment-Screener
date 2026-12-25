"""Checks every stock in tickers.csv for accounting red flags, using filings from the SEC.

Usage:  python fetch_forensic_data.py

Reads   tickers.csv, data/stock_data.csv (for sectors), data/company_ciks.csv
Writes  data/forensic_flags.csv    one row per raised flag
        data/forensic_summary.csv  one row per stock: which checks ran, and how many flags it has
        data/company_ciks.csv      gains the SEC number of any stock that is new to the list

The math is in forensic_checks.py. If the SEC can't be reached, the old files are kept and the script
still ends normally, so that it never holds up the rest of a data refresh.
"""

import functools
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import pandas as pd

import forensic_checks as forensic
import sec_filings
from fetch_data import DATA_DIR, enough, load_universe

FLAGS_FILE = DATA_DIR / "forensic_flags.csv"
SUMMARY_FILE = DATA_DIR / "forensic_summary.csv"
# The SEC's own ticker list refuses anonymous scripts, so this copy (MIT license) suggests a number
# and the company's SEC record confirms it.
SUGGESTIONS_URL = (
    "https://raw.githubusercontent.com/jadchaar/sec-cik-mapper/main/mappings/stocks/ticker_to_cik.json"
)
RECORD_URL = "https://data.sec.gov/submissions/CIK{:010d}.json"
DOWNLOADS = 3
MIN_COVERAGE = 0.85  # below this share of the core stocks, keep the old files instead of saving


def add_missing_numbers(tickers):
    """Look up the SEC number of stocks that data/company_ciks.csv doesn't list yet."""
    known = pd.read_csv(sec_filings.CIK_FILE, dtype=str, keep_default_na=False)
    missing = sorted(set(tickers) - set(known.loc[known["cik"] != "", "ticker"]))
    if not missing:
        return
    suggestions = sec_filings.get_json(SUGGESTIONS_URL, headers={}) or {}
    found = []
    for ticker in missing:
        cik = suggestions.get(ticker)
        record = sec_filings.get_json(RECORD_URL.format(int(cik))) if cik else None
        if record and ticker in record.get("tickers", []):
            found.append({"ticker": ticker, "cik": str(int(cik)), "previousCik": ""})
        else:
            print(f"    {ticker}: no SEC number found. Add it to {sec_filings.CIK_FILE.name} by hand.")
    if found:
        found = pd.DataFrame(found)
        known = pd.concat([known[~known["ticker"].isin(found["ticker"])], found]).sort_values("ticker")
        known.to_csv(sec_filings.CIK_FILE, index=False)


def download(job):
    """Fill the day's cache, so that the checks can run on every core without the network."""
    ticker, cik = job
    try:
        sec_filings.load_facts(cik, forensic.TAGS)
        return True
    except Exception as error:
        print(f"    {ticker}: {error}", flush=True)
        return False


def examine(job, today):
    ticker, sector, cik = job
    try:
        facts = sec_filings.load_facts(cik, forensic.TAGS) if cik else None
        return forensic.examine(ticker, facts, today, sector)
    except Exception as error:
        print(f"    {ticker}: {type(error).__name__}: {error}", flush=True)
        return forensic.examine(ticker, None, today, sector)


def main():
    universe = load_universe()
    try:
        # Yahoo's file fills in the sectors that tickers.csv leaves blank.
        sectors = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False).set_index("ticker")["sector"]
        universe["sector"] = universe["ticker"].map(sectors).fillna(universe["sector"])
    except FileNotFoundError:
        pass

    try:
        add_missing_numbers(universe["ticker"])
    except RuntimeError as error:
        print(f"New stocks not looked up: {error}")
    ciks = sec_filings.load_ciks()
    wanted = [(ticker, ciks[ticker]) for ticker in universe["ticker"] if ticker in ciks]

    print(f"Downloading filings for {len(wanted)} of {len(universe)} stocks from the SEC")
    try:
        sec_filings.load_facts(wanted[0][1], forensic.TAGS)
    except (RuntimeError, IndexError) as error:
        print(f"NOT SAVED: the SEC can't be reached ({error}). Existing files were left untouched.")
        return 0
    with ThreadPoolExecutor(DOWNLOADS) as pool:
        ready = dict(zip((ticker for ticker, _ in wanted), pool.map(download, wanted)))
    if not enough([ticker for ticker, done in ready.items() if done], universe["ticker"], MIN_COVERAGE):
        print("NOT SAVED: too many downloads failed. Existing files were left untouched.")
        return 0

    print("Running the checks")
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    jobs = [
        (row.ticker, row.sector, ciks[row.ticker] if ready.get(row.ticker) else None)
        for row in universe.itertuples()
    ]
    with ProcessPoolExecutor() as pool:
        reports = list(pool.map(functools.partial(examine, today=today), jobs, chunksize=8))

    summary = pd.DataFrame([row for row, _ in reports])
    summary["cik"] = summary["ticker"].map(ciks).astype("Int64")
    summary = summary[forensic.SUMMARY_COLUMNS]
    flags = pd.DataFrame([flag for _, rows in reports for flag in rows], columns=forensic.FLAG_COLUMNS)
    if not enough(summary.loc[summary["status"].ne("unavailable"), "ticker"], universe["ticker"], MIN_COVERAGE):
        print("NOT SAVED: too few stocks could be checked. Existing files were left untouched.")
        return 0
    flags.to_csv(FLAGS_FILE, index=False)
    summary.to_csv(SUMMARY_FILE, index=False)
    print(f"Saved {len(flags)} flags on {summary['flags'].gt(0).sum()} stocks to {DATA_DIR}")
    print(summary["status"].value_counts().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())

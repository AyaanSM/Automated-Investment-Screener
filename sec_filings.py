"""Company filings from the SEC, shared by every script that needs them.

load_ciks()             ticker to SEC company number, for the stocks in tickers.csv
load_facts(cik, tags)   that company's reported numbers as one tidy table
load_record(cik)        the list of everything it filed lately

Downloads are kept in .cache/ for the day, so when several scripts run in one refresh each company
is downloaded once. The SEC's data service leaves out some reports, and sec_reports.py adds those from the
filings themselves. Those are on www.sec.gov, which only answers with SEC_USER_AGENT set. The SEC asks automated tools to identify themselves: set SEC_USER_AGENT to your
own "name email" before running this yourself.
"""

import datetime
import functools
import gzip
import json
import os
import shutil
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pandas as pd
import requests

import point_in_time as pit
import sec_reports

BASE_DIR = Path(__file__).resolve().parent
CIK_FILE = BASE_DIR / "data" / "company_ciks.csv"
CACHE_DIR = BASE_DIR / ".cache" / "companyfacts"
RECORD_DIR = BASE_DIR / ".cache" / "submissions"

SEC_HEADERS = {"User-Agent": os.environ.get("SEC_USER_AGENT") or "fundamental-screener-research"}
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
RECORD_URL = "https://data.sec.gov/submissions/CIK{:010d}.json"
RETRY_WAITS = (0, 5, 20, 45)
MOST_FAILURES = 5  # after this many reports that couldn't be opened, the rest are left for the next run
_failures = []


def load_ciks(path=CIK_FILE):
    """{ticker: company number}. Stocks whose number isn't known are left out."""
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    return {row.ticker: int(row.cik) for row in rows.itertuples() if row.cik}


@functools.cache
def _earlier_numbers():
    """{company number: the one it filed under before}, for companies that became a new legal entity.

    Without this a reorganized company, such as ExxonMobil in 2026, looks like it has no past.
    """
    rows = pd.read_csv(CIK_FILE, dtype=str, keep_default_na=False)
    return {int(row.cik): int(row.previousCik) for row in rows.itertuples() if row.previousCik}


def _get(url, headers=SEC_HEADERS):
    """The response, or None when the source has no such item."""
    problem = None
    for wait in RETRY_WAITS:
        time.sleep(wait)
        try:
            response = requests.get(url, headers=headers, timeout=60)
        except requests.RequestException as error:
            problem = type(error).__name__
            continue
        time.sleep(0.25)  # with a few workers, this stays under the SEC's 10 requests a second
        if response.status_code == 404:
            return None
        if response.status_code == 200:
            return response
        problem = f"HTTP {response.status_code}"
    raise RuntimeError(f"{url} failed: {problem}")


def get_json(url, headers=SEC_HEADERS):
    """The parsed response, or None when the source has no such item."""
    response = _get(url, headers)
    return None if response is None else response.json()


def _once_a_day(folder, cik, download):
    """What download() returns for a company, kept in the folder for the rest of the day."""
    today = folder / f"{datetime.date.today():%Y-%m-%d}"
    path = today / f"{cik}.json.gz"
    if path.exists():
        with gzip.open(path, "rt", encoding="utf-8") as file:
            return json.load(file)
    if not today.exists():
        shutil.rmtree(folder, ignore_errors=True)  # earlier days are out of date
        today.mkdir(parents=True, exist_ok=True)
    found = download()
    temporary = path.with_suffix(".tmp")
    with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=4) as file:
        json.dump(found, file)
    os.replace(temporary, path)
    return found


def load_record(cik):
    """The SEC's submissions JSON for a company, or None."""
    return _once_a_day(RECORD_DIR, cik, lambda: get_json(RECORD_URL.format(cik)))


def _add_missing_reports(cik, facts):
    """Add recent reports that companyfacts lacks. One that can't be read is left out, so the older figures stay."""
    for report in sec_reports.missing(facts, load_record(cik), datetime.date.today()):
        if len(_failures) >= MOST_FAILURES:
            return
        try:
            answer = _get(report.url)
            count = sec_reports.add(facts, answer.content, report) if answer is not None else 0
            print(f"    {cik}: read {count} figures from the {report.form} of {report.filed}", flush=True)
        except (RuntimeError, ValueError, ElementTree.ParseError) as error:
            _failures.append(report.url)
            print(f"    {cik}: {report.form} of {report.filed} not read: {error}", flush=True)


def _company_facts(cik):
    """The SEC's companyfacts JSON, with the reports missing from it added."""
    def download():
        facts = get_json(FACTS_URL.format(cik))
        if facts and os.environ.get("SEC_USER_AGENT"):
            _add_missing_reports(cik, facts)
        return facts

    return _once_a_day(CACHE_DIR, cik, download)


def load_facts(cik, tags=None):
    """Tidy facts (tag, start, end, filed, val) for one company, or None if the SEC has none.

    tags is a set of us-gaap tag names. Without it you get the ones point_in_time uses.
    """
    wanted = None if tags is None else {**pit.USED_TAGS, "us-gaap": set(tags)}
    numbers = [cik, _earlier_numbers().get(cik)]
    tables = [
        pit.tidy_facts(facts, wanted) for number in numbers if number and (facts := _company_facts(number))
    ]
    tables = [table for table in tables if not table.empty]
    return pd.concat(tables, ignore_index=True) if tables else None

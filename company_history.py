"""Yearly figures for one company, taken from its SEC filings.

Pure logic: no Streamlit, no network, no file access. The input is the tidy table that
point_in_time.tidy_facts() makes from the SEC's companyfacts JSON.

This is a view of the past as it is known today, so restated years use the restated number. That
is right for reading a trend and wrong for a backtest, which must use point_in_time.snapshot().

Known gaps, which are also listed in the app:
- Companies that don't file US GAAP numbers in dollars have no history here.
- A year is left blank when a company used an unusual tag, rather than guessed.
- After a change of fiscal year end, only the years since the change are shown.
"""

import numpy as np
import pandas as pd

import point_in_time as pit

YEARS = 6
MAX_AGE = 550  # days; a last annual report older than this means the company stopped filing
METRICS = {
    "netIncome": pit.NET_INCOME,
    "operatingIncome": pit.OPERATING_INCOME,
    "operatingCashflow": pit.OPERATING_CASH,
}
TAGS = set(pit.REVENUE + pit.CAPEX + pit.EQUITY).union(*METRICS.values())
COLUMNS = [
    "fiscalYearEnd", "revenue", "operatingIncome", "netIncome", "operatingCashflow",
    "capitalSpending", "equity",
]


def _is_year(fact):
    return fact.start is not None and 350 <= fact.end - fact.start <= 380


def fiscal_year_ends(known):
    """Day counts of the fiscal year ends, newest first, one year apart without gaps.

    Some companies, mostly utilities, also report twelve months ending in each quarter. A real
    fiscal year starts on the same day as a six or nine month year-to-date period.
    """
    facts = [fact for tag in TAGS for fact in known.get(tag, []) if fact.start is not None]
    years = {(fact.start, fact.end) for fact in facts if _is_year(fact)}
    year_starts = {fact.start for fact in facts if 170 <= fact.end - fact.start <= 290}
    confirmed = {end for start, end in years if start in year_starts}
    candidates = sorted(confirmed or {end for _, end in years}, reverse=True)
    every_end = sorted({end for _, end in years}, reverse=True)
    ends = candidates[:1]
    while ends and len(ends) < YEARS:
        before = [end for end in every_end if 350 <= ends[-1] - end <= 380]
        if not before:
            break
        # Prefer an end date confirmed as a fiscal year, then the one closest to a year earlier.
        ends.append(min(before, key=lambda end: (end not in confirmed, abs(ends[-1] - end - pit.YEAR))))
    return ends


def _yearly(facts, end):
    match = [fact.val for fact in facts if _is_year(fact) and abs(fact.end - end) <= pit.TOLERANCE]
    return match[-1] if match else np.nan


def _first(known, tags, end):
    """The first tag with a figure for the year. Tags are ordered from most to least standard."""
    values = (_yearly(known.get(tag, []), end) for tag in tags)
    return next((value for value in values if np.isfinite(value)), np.nan)


def _balance(known, tags, end):
    for tag in tags:
        for fact in reversed(known.get(tag, [])):
            if fact.start is None and abs(fact.end - end) <= pit.TOLERANCE:
                return fact.val
    return np.nan


def yearly_history(facts, today):
    """One row per fiscal year, oldest first. Empty when the filings hold no recent annual figures."""
    known = pit.known_on(facts, pd.Timestamp(today) + pd.Timedelta(days=1))
    ends = fiscal_year_ends(known)
    if not ends or ends[0] < pit.day(today) - MAX_AGE:
        return pd.DataFrame(columns=COLUMNS)
    capex = pit.pooled(known, pit.CAPEX)["pooled"]
    rows = []
    for end in reversed(ends):
        # A single line of business can carry a revenue tag too, and the total is the largest.
        revenue = [_yearly(known.get(tag, []), end) for tag in pit.REVENUE]
        rows.append({
            "fiscalYearEnd": f"{pd.Timestamp.fromordinal(end):%Y-%m-%d}",
            "revenue": max((value for value in revenue if np.isfinite(value)), default=np.nan),
            **{name: _first(known, tags, end) for name, tags in METRICS.items()},
            "capitalSpending": _yearly(capex, end),
            "equity": _balance(known, pit.EQUITY, end),
        })
    history = pd.DataFrame(rows, columns=COLUMNS)
    return history[history[["revenue", "netIncome"]].notna().any(axis=1)].reset_index(drop=True)

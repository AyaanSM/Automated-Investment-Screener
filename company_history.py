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
EARLY = 250  # days; a year's figure is normally repeated only in the next annual report
SPIKE = 50  # a year this many times both its neighbors is a units mistake
REAL_BUSINESS = 5e7  # dollars; sales this large don't fall to exactly zero, so a zero is a filing mistake
PARTIAL = 0.8  # a revenue tag below this share of the total covers only part of the business
MAX_AGE = 550  # days; a last annual report older than this means the company stopped filing
METRICS = {
    "netIncome": pit.NET_INCOME,
    "operatingIncome": pit.OPERATING_INCOME,
    "operatingCashflow": pit.OPERATING_CASH,
}
# Banks tag their total in many ways, but nearly all of them report these two parts of it.
BANK_REVENUE = ("InterestIncomeExpenseNet", "NoninterestIncome")
TAGS = set(pit.REVENUE + BANK_REVENUE + pit.CAPEX + pit.EQUITY).union(*METRICS.values())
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


def drop_mislabeled(facts):
    """Remove quarterly figures that a later quarterly report labels as the full year.

    They show up as a "restatement" filed within months that changes the figure by more than half.
    """
    facts = facts.sort_values("filed", kind="stable", ignore_index=True)
    period = facts.groupby(["tag", "start", "end"])
    first_filed, first = period["filed"].transform("first"), period["val"].transform("first")
    early = (facts["filed"] - first_filed).dt.days.between(1, EARLY)
    is_year = (facts["end"] - facts["start"]).dt.days.between(350, 380)
    return facts[~(is_year & early & ((facts["val"] - first).abs() > first.abs() / 2))]


def yearly_revenue(known, ends):
    """Total revenue for each fiscal year end, blank where only part of it can be read."""
    parts = [[_yearly(known.get(tag, []), end) for end in ends] for tag in BANK_REVENUE]
    if np.isfinite(parts).all():
        return np.sum(parts, axis=0)

    # A single line of business can carry a revenue tag too, and the total is the largest.
    by_tag = np.array([[_yearly(known.get(tag, []), end) for end in ends] for tag in pit.REVENUE])
    filled = np.where(np.isfinite(by_tag), by_tag, -np.inf)
    total = filled.max(axis=0)
    # A tag seen beside a much larger one is not the total in the years when it stands alone.
    partial = (np.isfinite(by_tag) & (total > 0) & (by_tag < PARTIAL * total)).any(axis=1)
    total = np.where(partial[filled.argmax(axis=0)] | np.isinf(total), np.nan, total)
    for i in range(len(total)):
        neighbors = total[[j for j in (i - 1, i + 1) if 0 <= j < len(total)]]
        neighbors = neighbors[np.isfinite(neighbors)]
        if len(neighbors) == 2 and neighbors.min() > 0 and total[i] > SPIKE * neighbors.max():
            total[i] = np.nan
        if i and total[i] == 0 and total[i - 1] > REAL_BUSINESS:
            total[i] = np.nan
    return total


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
    known = pit.known_on(drop_mislabeled(facts), pd.Timestamp(today) + pd.Timedelta(days=1))
    ends = fiscal_year_ends(known)
    if not ends or ends[0] < pit.day(today) - MAX_AGE:
        return pd.DataFrame(columns=COLUMNS)
    capex = pit.pooled(known, pit.CAPEX)["pooled"]
    ends = ends[::-1]
    rows = []
    for end, revenue in zip(ends, yearly_revenue(known, ends)):
        rows.append({
            "fiscalYearEnd": f"{pd.Timestamp.fromordinal(end):%Y-%m-%d}",
            "revenue": revenue,
            **{name: _first(known, tags, end) for name, tags in METRICS.items()},
            "capitalSpending": _yearly(capex, end),
            "equity": _balance(known, pit.EQUITY, end),
        })
    history = pd.DataFrame(rows, columns=COLUMNS)
    return history[history[["revenue", "netIncome"]].notna().any(axis=1)].reset_index(drop=True)

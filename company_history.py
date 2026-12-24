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
REAL_BUSINESS = 5e7  # dollars; sales this large don't fall to exactly zero, so a zero is a filing mistake
PARTIAL = 0.5  # a revenue tag below this share of the total covers only part of the business
AGREES = 0.2  # two revenue tags within this much of each other measure the same thing
MAX_AGE = 550  # days; a last annual report older than this means the company stopped filing
METRICS = {
    "netIncome": pit.NET_INCOME,
    "operatingIncome": pit.OPERATING_INCOME,
    "operatingCashflow": pit.OPERATING_CASH,
}
# Banks tag their total in many ways, but nearly all of them report these two parts of it.
BANK_REVENUE = ("InterestIncomeExpenseNet", "NoninterestIncome")
# Rent, premiums and interest are parts of revenue, so a "total" below one of them isn't the total.
PIECES = ("OperatingLeaseLeaseIncome", "PremiumsEarnedNet", "InterestIncomeExpenseNet")
REVENUE = pit.REVENUE + ("RegulatedAndUnregulatedOperatingRevenue", "RegulatedOperatingRevenue")
TAGS = set(REVENUE + BANK_REVENUE + PIECES + pit.CAPEX + pit.EQUITY).union(*METRICS.values())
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
    """Total revenue for each fiscal year end, blank where only part of it can be read.

    Tags measure different things, such as sales before or after excise taxes. Switching between them
    would look like growth, so one tag supplies the whole series and others only fill its gaps.
    """
    def by_year(tag):
        return np.array([_yearly(known.get(tag, []), end) for end in ends], dtype=float)

    bank = sum(by_year(tag) for tag in BANK_REVENUE)
    if np.isfinite(bank).all():
        return bank

    def too_small(values, other, share):
        """More than one year far below another figure. A single year is more likely a filing mistake."""
        return (values < share * other).sum() >= 2

    series = {tag: by_year(tag) for tag in REVENUE}
    stated, pieces = series[REVENUE[0]], [by_year(tag) for tag in PIECES]
    for tag, values in series.items():
        # A tag far below the stated total, or below one of its own pieces, covers one line of business.
        other_in_use = any(np.nansum(other) > 0 for other in series.values())
        unused = np.nansum(values) == 0 and other_in_use
        if unused or too_small(values, stated, PARTIAL) or any(too_small(values, p, 0.9) for p in pieces):
            series[tag] = np.full(len(ends), np.nan)
    # At equal coverage the order of REVENUE decides, which puts the stated total first.
    ordered = sorted(series.values(), key=lambda values: -np.isfinite(values).sum())
    total = ordered[0].copy()
    for other in ordered[1:]:
        ratio = other / np.where(total > 0, total, np.nan)
        ratio = ratio[np.isfinite(ratio)]
        if (np.abs(ratio - 1) <= AGREES).all():
            total = np.where(np.isfinite(total), total, other)
    for i in range(1, len(total)):
        if total[i] == 0 and total[i - 1] > REAL_BUSINESS:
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

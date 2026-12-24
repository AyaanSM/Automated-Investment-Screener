"""Rebuild a company's fundamentals as an investor could have known them on a past date.

Pure logic: no Streamlit, no network, no file access. The input is the "facts" section of the SEC's
companyfacts JSON, where every number carries the date its filing was submitted ("filed").

The rule that prevents look-ahead bias: a number is visible on a date only if it was filed BEFORE
that date. If a company later restated the number, the older version is used until the restatement
was itself filed.

Known gaps, which are also listed in the app:
- Analyst forecasts are not in SEC filings, so forward P/E is replaced by trailing P/E and the PEG
  ratio is left blank (the scoring then gives every stock the same neutral PEG score).
- Companies choose their own XBRL tags. Each metric tries several common tags and stays blank
  when none fits, rather than guessing.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

MAX_STATEMENT_AGE = 200  # days; older statements mean the company stopped reporting
MAX_DEBT_AGE = 400  # days; some companies break out long-term debt only once a year
MOST_SHARES = 3e10  # no US company has more; a higher count is a units mistake
YEAR = 365
TOLERANCE = 10  # days of slack when matching period ends (52/53-week fiscal years)

REVENUE = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "RevenuesNetOfInterestExpense",
)
NET_INCOME = ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss")
OPERATING_INCOME = ("OperatingIncomeLoss",)
OPERATING_CASH = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
)
CAPEX = (
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",
    "PaymentsForCapitalImprovements",
    "PaymentsToAcquireOilAndGasPropertyAndEquipment",
    "PaymentsToAcquireOilAndGasProperty",
    "PaymentsForConstructionInProcess",
    "PaymentsToAcquireOtherProductiveAssets",
    "PaymentsForProceedsFromProductiveAssets",
)
EQUITY = (
    "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
)
DEBT_NONCURRENT = (
    "LongTermDebtNoncurrent",
    "LongTermDebtAndCapitalLeaseObligations",
    "LongTermNotesPayable",
    "SeniorLongTermNotes",
    "ConvertibleLongTermNotesPayable",
)
DEBT_CURRENT_PORTION = (
    "LongTermDebtCurrent",
    "LongTermDebtAndCapitalLeaseObligationsCurrent",
    "NotesPayableCurrent",
    "ConvertibleNotesPayableCurrent",
)
DEBT_SHORT = ("ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings")
DEBT_ALL_CURRENT = ("DebtCurrent",)
DEBT_WITH_CURRENT = (
    "LongTermDebt",
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
)
DEBT_TOTAL = ("DebtLongtermAndShorttermCombinedAmount", "DebtAndCapitalLeaseObligations")
DEBT_LONG = DEBT_TOTAL + DEBT_NONCURRENT + DEBT_WITH_CURRENT
DEBT_TAGS = DEBT_LONG + DEBT_CURRENT_PORTION + DEBT_SHORT + DEBT_ALL_CURRENT
# Signs of borrowing, used only to tell a debt-free company from one whose debt can't be read.
INTEREST = (
    "InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestPaidNet",
    "InterestPaid",
)
BORROWING = (
    "RepaymentsOfLongTermDebt", "RepaymentsOfDebt", "RepaymentsOfSeniorDebt", "RepaymentsOfNotesPayable",
    "ProceedsFromIssuanceOfLongTermDebt", "ProceedsFromIssuanceOfDebt",
    "ProceedsFromIssuanceOfSeniorLongTermDebt", "RepaymentsOfDebtMaturingInMoreThanThreeMonths",
    "ProceedsFromRepaymentsOfShortTermDebt",
    "ProceedsFromRepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess",
)
DILUTED_SHARES = (
    "WeightedAverageNumberOfDilutedSharesOutstanding",
    "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    "WeightedAverageNumberOfSharesOutstandingBasic",
)
COVER_SHARES = "EntityCommonStockSharesOutstanding"

USED_TAGS = {
    "us-gaap": set(
        REVENUE + NET_INCOME + OPERATING_INCOME + OPERATING_CASH + CAPEX + EQUITY + DEBT_TAGS
        + INTEREST + BORROWING + DILUTED_SHARES
    ),
    "dei": {COVER_SHARES},
}
COLUMNS = ["tag", "start", "end", "filed", "val"]


def tidy_facts(companyfacts, wanted=None):
    """Flatten the SEC's nested JSON into one table holding only the wanted tags.

    wanted maps a taxonomy to a set of tags. The default is the tags used in this file.
    """
    rows = []
    for taxonomy, tags in (wanted or USED_TAGS).items():
        for tag, body in companyfacts.get("facts", {}).get(taxonomy, {}).items():
            if tag not in tags:
                continue
            for unit, entries in body.get("units", {}).items():
                if unit not in ("USD", "shares"):
                    continue
                # Proxy statements repeat net income in a pay table, sometimes with the wrong sign or
                # units, and would otherwise replace the audited figure as the newest version.
                rows += [
                    (tag, e.get("start"), e["end"], e["filed"], e["val"]) for e in entries
                    if "14A" not in e.get("form", "")
                ]
    facts = pd.DataFrame(rows, columns=COLUMNS)
    for col in ("start", "end", "filed"):
        facts[col] = pd.to_datetime(facts[col])
    facts["val"] = facts["val"].astype(float)
    return facts


class Fact(NamedTuple):
    """One reported number. Dates are day counts, which keeps the date math fast."""

    start: int | None  # None for balance-sheet items
    end: int
    filed: int
    val: float


def day(date):
    return pd.Timestamp(date).toordinal()


def known_on(facts, date):
    """Facts filed strictly before the date, by tag, keeping the newest version of each period.

    Each tag's facts are sorted by period end, oldest first.
    """
    visible = facts[facts["filed"] < pd.Timestamp(date)].sort_values("filed", kind="stable")
    newest = {}
    for tag, start, end, filed, val in zip(*(visible[col] for col in COLUMNS)):
        start = None if pd.isna(start) else start.toordinal()
        newest[tag, start, end.toordinal()] = (filed.toordinal(), val)
    known = {}
    for (tag, start, end), (filed, val) in newest.items():
        known.setdefault(tag, []).append(Fact(start, end, filed, val))
    for rows in known.values():
        rows.sort(key=lambda fact: fact.end)
    return known


def _near(a, b):
    return abs(a - b) <= TOLERANCE


def twelve_months_to(periods, end):
    """Total for the twelve months ending on (about) the given day, or NaN.

    Uses the annual figure when the year ends there. Otherwise: last full year, plus this year to
    date, minus the same stretch of the year before.
    """
    def year_ending(target):
        return next((f for f in reversed(annual) if _near(f.end, target)), None)

    annual = [f for f in periods if 350 <= f.end - f.start <= 380]
    match = year_ending(end)
    if match:
        return match.val

    # The year-to-date figure is the longest partial period that starts right after a full year.
    partial = [f for f in periods if f.end - f.start < 350 and _near(f.end, end)]
    for ytd in sorted(partial, key=lambda f: f.start):
        full = year_ending(ytd.start)
        before = [
            f for f in periods if _near(f.end, ytd.end - YEAR) and _near(f.start, ytd.start - YEAR)
        ]
        if full and before:
            return full.val + ytd.val - before[-1].val
    return np.nan


def freshest(known, tags, date):
    """Each tag's facts, most recent period first. Ties keep the order of tags; old ones are dropped."""
    current = [
        known[tag] for tag in tags
        if known.get(tag) and known[tag][-1].end >= day(date) - MAX_STATEMENT_AGE
    ]
    return sorted(current, key=lambda rows: -rows[-1].end)


def trailing_year(known, tags, date):
    """(latest twelve months, twelve months before that) from the freshest tag that allows it."""
    for rows in freshest(known, tags, date):
        periods = [f for f in rows if f.start is not None]
        if not periods:
            continue
        end = periods[-1].end
        latest = twelve_months_to(periods, end)
        if np.isfinite(latest):
            return latest, twelve_months_to(periods, end - YEAR)
    return np.nan, np.nan


def total_revenue(known, date):
    """(latest twelve months, twelve months before that), taking the largest tag in each year.

    Companies often tag one line of business with a revenue tag too, and the total is the largest.
    """
    # A few companies also tag a balance as revenue, which has no start date and adds up to nothing.
    current = [[f for f in rows if f.start is not None] for rows in freshest(known, REVENUE, date)]
    current = [rows for rows in current if rows]
    if not current:
        return np.nan, np.nan
    end = current[0][-1].end
    years = []
    for target in (end, end - YEAR):
        totals = [twelve_months_to(rows, target) for rows in current]
        years.append(max((total for total in totals if np.isfinite(total)), default=np.nan))
    return tuple(years)


def pooled(known, tags):
    """One tag's worth of facts built from several interchangeable ones, earlier tags first.

    Some companies use one capital spending tag in annual reports and another in quarterly ones.
    """
    merged = {}
    for tag in tags:
        for fact in known.get(tag, []):
            merged.setdefault((fact.start, fact.end), fact)
    return {"pooled": sorted(merged.values(), key=lambda fact: fact.end)}


def capital_spending(known, date):
    return trailing_year(pooled(known, CAPEX), ["pooled"], date)[0]


def balance(known, tags, date):
    """(latest balance, balance a year earlier) from the freshest tag."""
    for rows in freshest(known, tags, date):
        earlier = [f.val for f in rows if _near(f.end, rows[-1].end - YEAR)]
        return rows[-1].val, earlier[-1] if earlier else np.nan
    return np.nan, np.nan


def looks_debt_free(known, date, equity):
    """True when recent filings show no borrowing and interest is under 1% of equity."""
    recent = day(date) - MAX_DEBT_AGE

    def largest(tags):
        return max((abs(f.val) for t in tags for f in known.get(t, []) if f.end >= recent), default=0)

    has_debt = any(f.val > 0 and f.end >= recent for tag in DEBT_TAGS for f in known.get(tag, []))
    return equity > 0 and not has_debt and not largest(BORROWING) and largest(INTEREST) < equity / 100


def total_debt(known, date, equity=np.nan):
    """Interest-bearing debt, zero for a company that shows no sign of any, or NaN if unclear.

    Uses the newest balance sheet that states long-term debt. Short-term debt alone is never taken
    as the total, because that would make a heavy borrower look safe.
    """
    dates = [
        fact.end for tag in DEBT_LONG for fact in known.get(tag, [])
        if fact.end >= day(date) - MAX_DEBT_AGE
    ]
    if not dates:
        return 0.0 if looks_debt_free(known, date, equity) else np.nan
    sheet = {
        tag: fact.val for tag in DEBT_TAGS for fact in known.get(tag, []) if fact.end == max(dates)
    }

    def first(tags):
        return next((sheet[tag] for tag in tags if tag in sheet), None)

    total, noncurrent = first(DEBT_TOTAL), first(DEBT_NONCURRENT)
    short, all_current = first(DEBT_SHORT) or 0.0, first(DEBT_ALL_CURRENT)
    if total is not None:
        return total
    if noncurrent is None:
        return first(DEBT_WITH_CURRENT) + short
    if all_current is not None:
        return noncurrent + all_current
    return noncurrent + (first(DEBT_CURRENT_PORTION) or 0.0) + short


def share_count(known, date):
    """(shares outstanding, day whose split basis they are on), or (NaN, None).

    The cover-page count is freshest, but companies with several share classes often report it
    per class, which the SEC's API leaves out. The diluted average covers all classes, so it is
    the check on the cover page and the fallback.
    """
    def current(tag):
        rows = known.get(tag)
        usable = rows and rows[-1].end >= day(date) - MAX_STATEMENT_AGE and rows[-1].val > 0
        return rows[-1] if usable else None

    cover = current(COVER_SHARES)
    average = next((fact for tag in DILUTED_SHARES if (fact := current(tag))), None)
    if cover:
        ratio = 1 if average is None else cover.val / average.val
        if 0.8 <= ratio <= 1.25:
            return cover.val, cover.end
        if not 0.01 <= ratio <= 100:
            # One of the two was filed in the wrong units, such as millions instead of single shares.
            small, large = sorted((cover, average), key=lambda fact: fact.val)
            right = large if large.val <= MOST_SHARES else small
            return right.val, right.end if right is cover else right.filed
    if average:
        return average.val, average.filed
    return np.nan, None


def is_share_split(ratio):
    """True for real splits such as 4:1, 3:2 or 1:8. Yahoo also lists spin-offs as odd ratios."""
    for bottom in (1, 2, 3, 4, 5):
        for value in (ratio * bottom, bottom / ratio):
            if abs(value - round(value)) < 1e-6 and round(value) >= 1:
                return True
    return False


def market_cap(close, date, shares, shares_as_of, splits):
    """Market value on the date.

    close is adjusted for every later split and spin-off, so those are undone first to get the
    price that was actually quoted. Shares are moved forward for real splits only.
    shares_as_of is a day count, as share_count() returns it.
    splits is a Series of ratios (4.0 for 4:1) indexed by date.
    """
    if shares_as_of is None:
        return np.nan
    date = pd.Timestamp(date)
    quoted = close * splits[splits.index > date].prod()
    between = splits[(splits.index > pd.Timestamp.fromordinal(shares_as_of)) & (splits.index <= date)]
    return quoted * shares * between[between.map(is_share_split)].prod()


def _ratio(top, bottom):
    return top / bottom if np.isfinite(top) and np.isfinite(bottom) and bottom != 0 else np.nan


def snapshot(facts, date, close, splits):
    """One row of screening metrics, in the same units as data/stock_data.csv."""
    known = known_on(facts, date)
    revenue, revenue_before = total_revenue(known, date)
    income, _ = trailing_year(known, NET_INCOME, date)
    operating, _ = trailing_year(known, OPERATING_INCOME, date)
    cash, _ = trailing_year(known, OPERATING_CASH, date)
    capex = capital_spending(known, date)
    equity, equity_before = balance(known, EQUITY, date)
    average_equity = np.nanmean([equity, equity_before]) if np.isfinite(equity) else np.nan
    cap = market_cap(close, date, *share_count(known, date), splits)
    return {
        "marketCap": cap,
        "trailingPE": _ratio(cap, income),
        "priceToBook": _ratio(cap, equity),
        "debtToEquity": _ratio(total_debt(known, date, equity), equity),
        "returnOnEquity": _ratio(income, average_equity) if average_equity > 0 else np.nan,
        "operatingMargins": _ratio(operating, revenue) if revenue > 0 else np.nan,
        "revenueGrowth": revenue / revenue_before - 1 if revenue_before > 0 else np.nan,
        "freeCashflow": cash - capex,
    }

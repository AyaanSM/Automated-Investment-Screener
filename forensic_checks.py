"""Six accounting red flags, worked out from a company's own SEC filings.

Pure logic: no Streamlit, no network, no file access. The input is the tidy facts table from
point_in_time.tidy_facts(), so any data provider that fills the same columns will work.

A flag is a question to ask, not proof of anything. Each check compares reported numbers with fixed
limits, and honest companies cross them for ordinary reasons. Known limits, also listed in the app:
- The limits are judgment calls. They haven't been tested for predicting returns or fraud.
- Acquisitions bring in receivables, inventory and new shares at once, but sales only from the
  closing date, so they can raise three of the flags.
- A company that loses money can't raise cash_gap, negative_fcf or other_income, which all start
  from a reported profit.
- Financials are only checked for share dilution. Lending makes the other figures mean something else.
- Companies choose their own XBRL tags. A check that can't find its numbers is reported as skipped,
  never as passed.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

import point_in_time as pit

HIGH, WATCH = "high", "watch"

# How a check can end when it raises nothing.
CLEAR = "clear"
SKIPPED = "skipped"  # the numbers couldn't be read
NOT_APPLICABLE = "not applicable"  # the check makes no sense for this company

CASH_SHARE = 0.6  # operating cash flow below this share of profit
CASH_GAP_ASSETS = 0.02  # and the gap is at least this share of total assets
FCF_MARGIN = -0.01  # free cash flow below this share of revenue
BUILDUP, BUILDUP_HIGH = 0.20, 0.40  # balance beyond what a year of sales growth explains, in decimals
EXCESS, EXCESS_HIGH = 0.02, 0.05  # the same excess as a share of yearly revenue
DILUTION = 0.05  # yearly growth in the share count
MOST_DILUTION = 2.0  # above this it is a listing, a merger or a units mistake
OTHER_INCOME, OTHER_INCOME_HIGH = 0.25, 0.50  # share of pretax profit from outside operations

BORROW_TO_BUILD = ("Utilities", "Real Estate")
RECENT_LISTING_DAYS = 550  # share counts jump when a company lists, so wait until that has passed
LOOKBACK_DAYS = 730  # how far back to look for the filing that first raised a flag

ASSETS = ("Assets",)
RECEIVABLES = (
    "AccountsReceivableNetCurrent",
    "ReceivablesNetCurrent",
    "AccountsNotesAndLoansReceivableNetCurrent",
    "AccountsAndOtherReceivablesNetCurrent",
    "AccountsReceivableNet",
)
INVENTORY = (
    "InventoryNet",
    "InventoryNetOfAllowancesCustomerAdvancesAndProgressBillings",
    "InventoryFinishedGoods",
    "RetailRelatedInventoryMerchandise",
)
PRETAX_INCOME = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxes",
)
# Basic, not diluted: the diluted count jumps by itself when a company swings from loss to profit.
BASIC_SHARES = (
    "WeightedAverageNumberOfSharesOutstandingBasic",
    "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
)

TAGS = set(
    pit.REVENUE + pit.NET_INCOME + pit.OPERATING_INCOME + pit.OPERATING_CASH + pit.CAPEX
    + ASSETS + RECEIVABLES + INVENTORY + PRETAX_INCOME + BASIC_SHARES
)


class Check(NamedTuple):
    title: str
    rule: str  # when it is raised, for the Methodology tab
    innocent: str  # the most common harmless explanation


CHECKS = {
    "cash_gap": Check(
        "Profit isn't turning into cash",
        f"Operating cash flow is under {CASH_SHARE:.0%} of net income over twelve months, and the gap is at "
        f"least {CASH_GAP_ASSETS:.0%} of total assets. High if operations used cash, or if it is the second year "
        "in a row.",
        "A one-time tax benefit or accounting gain, or customers who pay after year end.",
    ),
    "negative_fcf": Check(
        "Profitable, but spending more cash than it makes",
        "Net income is positive and free cash flow is negative, two years in a row, and the first red flag wasn't "
        "raised. Utilities and real estate are left out, because they normally borrow to build and buy.",
        "Heavy investment in new plants, stores or data centers.",
    ),
    "receivables": Check(
        "Unpaid bills are growing faster than sales",
        f"Receivables are at least {BUILDUP:.0%} larger than a year of sales growth explains, and the extra is "
        f"at least {EXCESS:.0%} of yearly sales. High at {BUILDUP_HIGH:.0%} and {EXCESS_HIGH:.0%}.",
        "An acquisition, or a large order billed just before the quarter ended.",
    ),
    "inventory": Check(
        "Unsold stock is growing faster than sales",
        f"Inventory is at least {BUILDUP:.0%} larger than a year of sales growth explains, and the extra is "
        f"at least {EXCESS:.0%} of yearly sales. High at {BUILDUP_HIGH:.0%} and {EXCESS_HIGH:.0%}.",
        "An acquisition, or stocking up before a product launch.",
    ),
    "dilution": Check(
        "Existing owners are being diluted",
        f"The average share count grew at least {DILUTION:.0%} in a year. High if it did so two years in a row.",
        "Shares issued to pay for an acquisition.",
    ),
    "other_income": Check(
        "Much of the profit came from outside the business",
        f"At least {OTHER_INCOME:.0%} of pretax profit came from items below operating income, such as "
        f"investment gains, interest or asset sales. High at {OTHER_INCOME_HIGH:.0%}.",
        "Interest on a large cash pile, or income from a joint venture.",
    ),
}


class Result(NamedTuple):
    """How one check ended. outcome is HIGH, WATCH, CLEAR, SKIPPED or NOT_APPLICABLE."""

    outcome: str
    value: float = np.nan
    detail: str = ""

    @property
    def raised(self):
        return self.outcome in (HIGH, WATCH)


def money(amount):
    """$1.2B, $340M or $0.5M. The sign is dropped, because the sentence around it says which way."""
    amount = abs(amount)
    if amount >= 999.5e6:
        return f"${amount / 1e9:,.1f}B"
    return f"${amount / 1e6:,.0f}M" if amount >= 9.5e6 else f"${amount / 1e6:,.1f}M"


def _finite(*values):
    return bool(np.isfinite(values).all())


# ------------------------------------------------------------------ reading the statements


def _quarter_to(periods, end):
    """Total for the quarter ending on (about) the given day, or NaN.

    Annual reports often leave out the fourth quarter, so it can also be the difference between two
    totals that start on the same day.
    """
    ending = [f for f in periods if abs(f.end - end) <= pit.TOLERANCE]
    direct = [f for f in ending if 80 <= f.end - f.start <= 100]
    if direct:
        return direct[-1].val
    for total in ending:
        for before in periods:
            if abs(before.start - total.start) <= pit.TOLERANCE and 80 <= total.end - before.end <= 100:
                return total.val - before.val
    # The last quarter of a company with three quarters of 12 weeks and one of 16 or 17, such as PepsiCo
    for total in ending:
        for before in periods:
            if abs(before.start - total.start) <= pit.TOLERANCE and 100 < total.end - before.end <= 125 and (total.end - before.end) % 7 == 0:
                return total.val - before.val
    return np.nan


def _growth(now, before):
    return now / before - 1 if _finite(now, before) and before > 0 else np.nan


def sales_growth(known, date):
    """Yearly growth of the latest quarter or the latest twelve months, whichever is faster.

    A balance sheet reflects the latest quarter, so comparing it only with twelve-month sales would
    flag every company whose growth is speeding up.
    """
    rates = [_growth(*pit.total_revenue(known, date))]
    quarters = []
    for rows in pit.freshest(known, pit.REVENUE, date):
        periods = [f for f in rows if f.start is not None]
        if periods:
            end = periods[-1].end
            now, before = _quarter_to(periods, end), _quarter_to(periods, end - pit.YEAR)
            if _finite(now, before):
                quarters.append((now, before))
    if quarters:
        rates.append(_growth(*max(quarters)))  # the largest revenue tag is the total
    rates = [rate for rate in rates if np.isfinite(rate)]
    return max(rates) if rates else np.nan


def share_growth(known, date):
    """Growth of the average basic share count over a year, or NaN.

    Both numbers come from the newest filing that shows them, which restates the earlier one after a
    stock split. That keeps a split from looking like dilution.
    """
    for rows in pit.freshest(known, BASIC_SHARES, date):
        latest = [f for f in rows if f.start is not None and f.end == rows[-1].end and f.end - f.start >= 80]
        for now in sorted(latest, key=lambda f: f.end - f.start):
            for before in rows:
                same_length = before.start is not None and all(
                    abs(a - b - pit.YEAR) <= pit.TOLERANCE
                    for a, b in ((now.end, before.end), (now.start, before.start))
                )
                if same_length and before.val > 0 and before.filed == now.filed:
                    return now.val / before.val - 1
    return np.nan


# ------------------------------------------------------------------ the checks


def check_cash_gap(income, cash, assets, money=money):
    """income and cash are (latest twelve months, twelve months before). money writes an amount, for another currency."""
    if not _finite(income[0], cash[0], assets):
        return Result(SKIPPED)
    if income[0] <= 0:
        return Result(CLEAR)
    share = cash[0] / income[0]
    if share >= CASH_SHARE or income[0] - cash[0] < CASH_GAP_ASSETS * assets:
        return Result(CLEAR, share)
    if cash[0] <= 0:
        return Result(HIGH, share, (
            f"It reported {money(income[0])} of profit over twelve months, while its operations used "
            f"{money(cash[0])} of cash."
        ))
    detail = (
        f"Of {money(income[0])} in profit over twelve months, only {money(cash[0])} arrived as cash "
        f"from operations ({share:.0%})"
    )
    repeated = _finite(income[1], cash[1]) and income[1] > 0 and cash[1] / income[1] < CASH_SHARE
    if repeated:
        return Result(HIGH, share, f"{detail}. The year before was also below {CASH_SHARE:.0%}.")
    return Result(WATCH, share, f"{detail}.")


def check_negative_fcf(income, cash, capex, revenue, money=money):
    if not _finite(*income, *cash, *capex, revenue):
        return Result(SKIPPED)
    now, before = cash[0] - capex[0], cash[1] - capex[1]
    margin = now / revenue if revenue > 0 else np.nan
    if min(income) <= 0 or before >= 0 or not margin < FCF_MARGIN:
        return Result(CLEAR, margin)
    return Result(WATCH, margin, (
        f"It reported {money(income[0])} of profit over twelve months, but spent {money(now)} more cash than "
        f"it made after investments. The year before it was {money(before)}."
    ))


def check_buildup(balance, revenue, growth, noun, money=money):
    """Receivables or inventory growing ahead of sales. balance is (latest, a year earlier)."""
    now, before = balance
    if not _finite(now, before, revenue, growth) or before <= 0 or revenue <= 0 or growth <= -1:
        return Result(SKIPPED)
    # Compared as a ratio, because 15 points matter at 5% growth and mean little at 400%.
    explained = before * (1 + growth)
    rate, buildup, excess = now / before - 1, now / explained - 1, (now - explained) / revenue
    if buildup < BUILDUP or excess < EXCESS:
        return Result(CLEAR, buildup)
    sales = f"sales grew {growth:.0%}" if growth >= 0.005 else (
        f"sales fell {-growth:.0%}" if growth <= -0.005 else "sales were flat"
    )
    outcome = HIGH if buildup >= BUILDUP_HIGH and excess >= EXCESS_HIGH else WATCH
    return Result(outcome, buildup, (
        f"{noun} grew {rate:.0%} in a year to {money(now)}, while {sales}."
    ))


def check_dilution(growth, growth_before):
    if not np.isfinite(growth) or growth > MOST_DILUTION:
        return Result(SKIPPED)
    if growth < DILUTION:
        return Result(CLEAR, growth)
    detail = f"The average share count grew {growth:.0%} in a year"
    if np.isfinite(growth_before) and DILUTION <= growth_before <= MOST_DILUTION:
        return Result(HIGH, growth, f"{detail}, after {growth_before:.0%} the year before.")
    return Result(WATCH, growth, f"{detail}.")


def check_other_income(pretax, operating, money=money):
    if not _finite(pretax, operating):
        return Result(SKIPPED)
    if pretax <= 0:
        return Result(CLEAR)
    other = pretax - operating
    share = other / pretax
    if share < OTHER_INCOME:
        return Result(CLEAR, share)
    if operating <= 0:
        return Result(HIGH, share, (
            f"It reported {money(pretax)} of pretax profit over twelve months, but the business itself lost "
            f"{money(operating)}."
        ))
    return Result(HIGH if share >= OTHER_INCOME_HIGH else WATCH, share, (
        f"{money(other)} of its {money(pretax)} pretax profit over twelve months ({share:.0%}) came from outside "
        "its operations."
    ))


def _same_period(known, tag_groups, date):
    """True when every group's newest twelve months end together, so they can be compared."""
    ends = []
    for tags in tag_groups:
        rows = pit.freshest(known, tags, date)
        if not rows:
            return False
        ends.append(rows[0][-1].end)
    return max(ends) - min(ends) <= pit.TOLERANCE


def run_checks(facts, date, sector):
    """{check id: Result}, using only what had been filed before the date.

    Returns None when the company has no recent income statement.
    """
    date = pd.Timestamp(date)
    known = pit.known_on(facts, date)
    if not pit.freshest(known, pit.NET_INCOME, date):
        return None
    results = dict.fromkeys(CHECKS, Result(NOT_APPLICABLE))

    if (date - facts["filed"].min()).days < RECENT_LISTING_DAYS:
        results["dilution"] = Result(SKIPPED)
    else:
        year_ago = date - pd.Timedelta(days=pit.YEAR)
        results["dilution"] = check_dilution(
            share_growth(known, date), share_growth(pit.known_on(facts, year_ago), year_ago)
        )
    if sector == "Financials":
        return results

    revenue, _ = pit.total_revenue(known, date)
    growth = sales_growth(known, date)
    income = pit.trailing_year(known, pit.NET_INCOME, date)
    cash = pit.trailing_year(known, pit.OPERATING_CASH, date)
    capex = pit.trailing_year(pit.pooled(known, pit.CAPEX), ["pooled"], date)

    if _same_period(known, (pit.NET_INCOME, pit.OPERATING_CASH), date):
        results["cash_gap"] = check_cash_gap(income, cash, pit.balance(known, ASSETS, date)[0])
        if sector not in BORROW_TO_BUILD:
            result = check_negative_fcf(income, cash, capex, revenue)
            # Cash that never arrived explains both flags, so it only counts once.
            results["negative_fcf"] = Result(CLEAR, result.value) if results["cash_gap"].raised else result
    else:
        results["cash_gap"] = Result(SKIPPED)
        if sector not in BORROW_TO_BUILD:
            results["negative_fcf"] = Result(SKIPPED)

    for name, tags, noun in (
        ("receivables", RECEIVABLES, "Money owed by customers"), ("inventory", INVENTORY, "Inventory")
    ):
        # Many companies have no inventory, and some shops have next to no receivables.
        if pit.freshest(known, tags, date):
            results[name] = check_buildup(pit.balance(known, tags, date), revenue, growth, noun)

    if _same_period(known, (PRETAX_INCOME, pit.OPERATING_INCOME), date):
        results["other_income"] = check_other_income(
            pit.trailing_year(known, PRETAX_INCOME, date)[0],
            pit.trailing_year(known, pit.OPERATING_INCOME, date)[0],
        )
    else:
        results["other_income"] = Result(SKIPPED)
    return results


# ------------------------------------------------------------------ one company's report


FLAG_COLUMNS = ["ticker", "flag", "severity", "title", "detail", "value", "since", "periodEnd", "filed"]
SUMMARY_COLUMNS = [
    "ticker", "cik", "status", "flags", "high", "checksRun", "checksSkipped", "notApplicable", "periodEnd",
    "filed",
]


def _raised_since(facts, today, sector, names):
    """For each raised flag, the date of the filing that started its current unbroken run."""
    filings = sorted(
        (d for d in facts["filed"].unique() if (today - d).days <= LOOKBACK_DAYS), reverse=True
    )
    since, open_flags = {name: filings[0] for name in names}, set(names)
    for filed in filings:
        if not open_flags:
            break
        results = run_checks(facts, filed + pd.Timedelta(days=1), sector) or {}
        for name in list(open_flags):
            result = results.get(name)
            if result is None or result.outcome == SKIPPED:
                continue  # unknown, so it neither extends nor ends the run
            if result.raised:
                since[name] = filed
            else:
                open_flags.discard(name)
    return since


def examine(ticker, facts, today, sector):
    """(summary row, list of flag rows) for one company. facts may be None."""
    blank = {
        "ticker": ticker, "status": "unavailable", "flags": 0, "high": 0, "checksRun": "",
        "checksSkipped": "", "notApplicable": "", "periodEnd": "", "filed": "",
    }
    today = pd.Timestamp(today)
    tomorrow = today + pd.Timedelta(days=1)  # today's filings count
    results = None if facts is None else run_checks(facts, tomorrow, sector)
    if results is None:
        return blank, []

    known = pit.known_on(facts, tomorrow)
    latest = pit.freshest(known, pit.NET_INCOME, tomorrow)[0][-1]
    period, filed = (f"{pd.Timestamp.fromordinal(d):%Y-%m-%d}" for d in (latest.end, latest.filed))
    raised = {name: result for name, result in results.items() if result.raised}
    since = _raised_since(facts, today, sector, list(raised))
    flags = [
        {
            "ticker": ticker, "flag": name, "severity": result.outcome, "title": CHECKS[name].title,
            "detail": result.detail, "value": round(result.value, 4), "since": f"{since[name]:%Y-%m-%d}",
            "periodEnd": period, "filed": filed,
        }
        for name, result in raised.items()
    ]
    flags.sort(key=lambda flag: flag["severity"] != HIGH)

    def ending(*outcomes):
        return [name for name, result in results.items() if result.outcome in outcomes]

    ran, skipped = ending(HIGH, WATCH, CLEAR), ending(SKIPPED)
    return blank | {
        "status": "unavailable" if not ran else "partial" if skipped else "checked",
        "flags": len(flags), "high": sum(flag["severity"] == HIGH for flag in flags),
        "checksRun": "; ".join(ran), "checksSkipped": "; ".join(skipped),
        "notApplicable": "; ".join(ending(NOT_APPLICABLE)), "periodEnd": period, "filed": filed,
    }, flags

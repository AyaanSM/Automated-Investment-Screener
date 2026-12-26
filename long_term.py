"""Long-run numbers for one company, worked out from its SEC filings, for the scans.

Pure logic: no Streamlit, no network, no file access. The input is the tidy facts table from
point_in_time.tidy_facts(), so any data provider that fills the same columns will work.

Everything is measured over twelve months ending with the latest filed quarter, and compared with the
same twelve months in earlier years. This is the past as it is known today, including restatements.
That is right for screening today's companies and wrong for a backtest, which must use
point_in_time.snapshot().

Known limits, also listed in the app:
- A number that can't be read from the filings is left blank, never guessed, and a blank fails a scan.
- Growth from or to a loss has no meaning, so it is blank.
- Acquisitions and spin-offs move sales, debt and share counts without the business itself changing.
"""

import numpy as np
import pandas as pd

import forensic_checks as forensic
import point_in_time as pit

LONGEST = 10  # years looked back
MIN_YEARS = 5  # fewest measured years for the "every year" columns
MAX_YEARLY_SHARE_CHANGE = 2.0  # above this it is a listing, a merger or a units mistake

CURRENT_ASSETS = ("AssetsCurrent",)
CURRENT_LIABILITIES = ("LiabilitiesCurrent",)
FIXED_ASSETS = (
    "PropertyPlantAndEquipmentNet",
    "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
)
GROSS_PROFIT = ("GrossProfit",)
COST_OF_SALES = ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold")
LONG_DEBT = pit.DEBT_NONCURRENT + pit.DEBT_WITH_CURRENT

TAGS = set(
    pit.USED_TAGS["us-gaap"] | forensic.TAGS
    | {*CURRENT_ASSETS, *CURRENT_LIABILITIES, *FIXED_ASSETS, *GROSS_PROFIT, *COST_OF_SALES}
)

COLUMNS = [
    "periodEnd", "revenueGrowth3y", "revenueGrowth5y", "revenueGrowth10y", "incomeGrowth5y", "averageIncome10y",
    "weakestSalesGrowth", "weakestRoe", "yearsMeasured", "positiveFcfYears", "fcfYearsMeasured",
    "quarterSales", "quarterSalesGrowth", "quarterIncome", "quarterIncomeYearAgo", "quarterIncomeGrowth",
    "quarterMargin", "quarterMarginChange", "salesSpeedup", "operatingIncome", "roce", "returnOnCapital",
    "debtChange1y", "debtChange3y", "fixedAssetGrowth1y", "fixedAssetGrowth3y", "shareChange1y",
    "shareChange3y", "piotroski",
]


def _finite(*values):
    return bool(np.isfinite(values).all())


def _ratio(top, bottom):
    return top / bottom if _finite(top, bottom) and bottom > 0 else np.nan


def _growth(now, before, years=1):
    """Growth per year, or NaN unless both ends are positive."""
    return (now / before) ** (1 / years) - 1 if _finite(now, before) and now > 0 and before > 0 else np.nan


def _periods(known, tags):
    return [[fact for fact in known.get(tag, []) if fact.start is not None] for tag in tags]


def _first(values):
    return next((value for value in values if np.isfinite(value)), np.nan)


def _back(end, years):
    return end - round(365.25 * years)


def _year_total(known, tags, end):
    """Twelve months ending on the day, from the first tag that has them."""
    return _first(pit.twelve_months_to(rows, end) for rows in _periods(known, tags))


def _largest_total(known, tags, end, measure=pit.twelve_months_to):
    """Like _year_total, but the largest tag: one line of business can carry a sales tag too."""
    values = [measure(rows, end) for rows in _periods(known, tags)]
    return max((value for value in values if np.isfinite(value)), default=np.nan)


def _balance_on(known, tags, end):
    for tag in tags:
        for fact in reversed(known.get(tag, [])):
            if fact.start is None and abs(fact.end - end) <= pit.TOLERANCE:
                return fact.val
    return np.nan


def _balance_change(known, tags, end, years):
    """Growth of a balance over some years, from the first tag that has both dates.

    Two tags can cover different things, so a change is never measured from one tag to another.
    """
    for tag in tags:
        now, before = (_balance_on(known, (tag,), _back(end, back)) for back in (0, years))
        if _finite(now, before) and before > 0:
            return now / before - 1
    return np.nan


def _change(now, before):
    return now / before - 1 if _finite(now, before) and before > 0 else np.nan


def piotroski_score(now, before, share_change):
    """The nine-point score of Joseph Piotroski (2000), or NaN unless all nine tests can be run.

    now and before are dicts for the latest twelve months and the twelve before: income, cash, assets,
    longDebt, currentAssets, currentLiabilities, grossProfit and sales. One change from the paper:
    returns use the assets at the end of each year, because the start isn't always available.
    """
    needed = [*now.values(), *before.values(), share_change]
    if not _finite(*needed) or min(
        now["assets"], before["assets"], now["sales"], before["sales"], now["currentLiabilities"],
        before["currentLiabilities"],
    ) <= 0:
        return np.nan

    def per(item, base, data):
        return data[item] / data[base]

    return sum((
        now["income"] > 0,
        now["cash"] > 0,
        per("income", "assets", now) > per("income", "assets", before),
        now["cash"] > now["income"],
        per("longDebt", "assets", now) <= per("longDebt", "assets", before),
        per("currentAssets", "currentLiabilities", now) > per("currentAssets", "currentLiabilities", before),
        share_change <= 0,
        per("grossProfit", "sales", now) > per("grossProfit", "sales", before),
        per("sales", "assets", now) > per("sales", "assets", before),
    ))


def _share_changes(facts, date):
    """(change over one year, change over three), each year measured within one filing.

    Comparing within a filing keeps a stock split from looking like new shares.
    """
    total, first = 1.0, np.nan
    for years in range(3):
        then = date - pd.Timedelta(days=round(365.25 * years))
        change = forensic.share_growth(pit.known_on(facts, then), then)
        if not np.isfinite(change) or change > MAX_YEARLY_SHARE_CHANGE:
            return first, np.nan
        total *= 1 + change
        first = change if years == 0 else first
    return first, total - 1


def summarize(facts, date, sector):
    """One dict with every name in COLUMNS, or None when the company has no recent income statement."""
    date = pd.Timestamp(date)
    known = pit.known_on(facts, date)
    fresh = pit.freshest(known, pit.NET_INCOME, date)
    if not fresh:
        return None
    end = fresh[0][-1].end
    out = dict.fromkeys(COLUMNS, np.nan)
    out["periodEnd"] = f"{pd.Timestamp.fromordinal(end):%Y-%m-%d}"
    capex = pit.pooled(known, pit.CAPEX)

    sales, income, cash, spending, equity = [], [], [], [], []
    for years in range(LONGEST + 1):
        day = _back(end, years)
        sales.append(_largest_total(known, pit.REVENUE, day))
        income.append(_year_total(known, pit.NET_INCOME, day))
        cash.append(_year_total(known, pit.OPERATING_CASH, day))
        spending.append(_year_total(capex, ["pooled"], day))
        equity.append(_balance_on(known, pit.EQUITY, day))

    for years in (3, 5, 10):
        out[f"revenueGrowth{years}y"] = _growth(sales[0], sales[years], years)
    out["incomeGrowth5y"] = _growth(income[0], income[5], 5)
    out["averageIncome10y"] = float(np.mean(income[:10]))  # losses count too, and a missing year leaves it blank

    # "Every year" columns stop at the first gap, so a hole in the record can't hide a bad year.
    steps = []
    for now, before, profit, book in zip(sales, sales[1:], income, equity):
        if not _finite(now, before, profit, book) or before <= 0:
            break
        steps.append((now / before - 1, profit / book if book > 0 else np.nan))
    out["yearsMeasured"] = len(steps)
    if len(steps) >= MIN_YEARS:
        out["weakestSalesGrowth"] = min(step[0] for step in steps)
        roe = [step[1] for step in steps]
        out["weakestRoe"] = min(roe) if _finite(*roe) else np.nan
    flows = []
    for made, spent in zip(cash, spending):
        if not _finite(made, spent):
            break
        flows.append(made - spent)
    out["fcfYearsMeasured"], out["positiveFcfYears"] = len(flows), sum(flow > 0 for flow in flows)

    # The latest quarter against the same quarter a year earlier.
    quarter = forensic._quarter_to
    q_sales = [_largest_total(known, pit.REVENUE, _back(end, back), quarter) for back in (0, 1)]
    q_income = [_first(quarter(rows, _back(end, b)) for rows in _periods(known, pit.NET_INCOME)) for b in (0, 1)]
    q_profit = [_first(quarter(rows, _back(end, b)) for rows in _periods(known, pit.OPERATING_INCOME)) for b in (0, 1)]
    margins = [_ratio(profit, sale) for profit, sale in zip(q_profit, q_sales)]
    # Above 100% the two numbers don't describe the same thing, so neither the margin nor its change is used.
    margins = [margin if margin <= 1 else np.nan for margin in margins]
    out["quarterSales"], out["quarterSalesGrowth"] = q_sales[0], _change(*q_sales)
    out["quarterIncome"], out["quarterIncomeYearAgo"] = q_income
    out["quarterIncomeGrowth"] = _growth(*q_income)
    out["quarterMargin"], out["quarterMarginChange"] = margins[0], margins[0] - margins[1]
    # Positive when the latest quarter grew faster than the last twelve months as a whole.
    out["salesSpeedup"] = out["quarterSalesGrowth"] - _change(sales[0], sales[1])

    shares = _share_changes(facts, date)
    if (date - facts["filed"].min()).days >= forensic.RECENT_LISTING_DAYS:
        out["shareChange1y"], out["shareChange3y"] = shares

    if sector == "Financials":
        return out  # deposits and lending make the debt and capital measures below meaningless

    fixed = _balance_on(known, FIXED_ASSETS, end)
    for years in (1, 3):
        out[f"fixedAssetGrowth{years}y"] = _balance_change(known, FIXED_ASSETS, end, years)

    debts = []
    for years in (0, 1, 3):
        then = date - pd.Timedelta(days=round(365.25 * years))
        debts.append(pit.total_debt(pit.known_on(facts, then), then, equity[years]))
    # A company with almost no debt can double it without that meaning anything, so compare with equity too.
    out["debtChange1y"], out["debtChange3y"] = (_change(debts[0], then) for then in debts[1:])

    operating = _year_total(known, pit.OPERATING_INCOME, end)
    current = [_balance_on(known, CURRENT_ASSETS, _back(end, y)) for y in (0, 1)]
    owed = [_balance_on(known, CURRENT_LIABILITIES, _back(end, y)) for y in (0, 1)]
    out["operatingIncome"] = operating
    if equity[0] > 0:
        out["roce"] = _ratio(operating, equity[0] + debts[0])
    working = max(current[0] - owed[0], 0) if _finite(current[0], owed[0]) else np.nan
    out["returnOnCapital"] = _ratio(operating, fixed + working)

    years = []
    for back in (0, 1):
        day = _back(end, back)
        cost = _largest_total(known, COST_OF_SALES, day)
        gross = _year_total(known, GROSS_PROFIT, day)
        long_debt = _balance_on(known, LONG_DEBT, day)
        years.append({
            "income": income[back], "cash": cash[back], "assets": _balance_on(known, forensic.ASSETS, day),
            "longDebt": 0.0 if not np.isfinite(long_debt) and debts[back] == 0 else long_debt,
            "currentAssets": current[back], "currentLiabilities": owed[back],
            "grossProfit": gross if np.isfinite(gross) else sales[back] - cost, "sales": sales[back],
        })
    out["piotroski"] = piotroski_score(*years, shares[0])
    return out

"""A company's statements and what is worked out from them, for a country without free access to its filings.

Pure logic: no Streamlit, no network and no file access. The input is Yahoo's tables, one row per line and one column per
period. build() returns the same columns as statements.build() makes from SEC filings, so the stock page, the charts
and the scans read both alike. measures() and red_flags() fill the columns of long_term.py and forensic_checks.py.

Assumptions and known gaps:
- Yahoo has about four fiscal years and five to seven quarters. Anything that needs more years stays blank.
- When one quarter of a finished fiscal year is missing, it is the year less the other three.
- Quarters that are still missing in the middle keep an empty row, so that growth never compares the wrong quarters.
- A company that reports in another currency is converted at the average rate of each period, and its balances at the rate
  of the day. Growth in such a company includes the change in the exchange rate.
- Yahoo sorts every company's lines into its own scheme, so a figure can differ from the one in the annual report.
"""

import numpy as np
import pandas as pd

import forensic_checks as forensic
import long_term
import statements
from statements import LATEST, MILLION, QUARTER, YEAR

FLOWS = {  # our name: Yahoo's names, best first
    "revenue": ("Total Revenue", "Operating Revenue"),
    "operatingIncome": ("Operating Income",),
    "costOfSales": ("Cost Of Revenue", "Reconciled Cost Of Revenue"),
    "research": ("Research And Development",),
    "selling": ("Selling General And Administration",),
    "depreciation": ("Reconciled Depreciation", "Depreciation And Amortization"),
    "interest": ("Interest Expense",),
    "pretax": ("Pretax Income",),
    "tax": ("Tax Provision",),
    "netIncome": ("Net Income",),
    "commonIncome": ("Net Income Common Stockholders",),
    "netInterestIncome": ("Net Interest Income",),
    "operatingCash": ("Operating Cash Flow",),
    "investingCash": ("Investing Cash Flow",),
    "financingCash": ("Financing Cash Flow",),
    "stockPay": ("Stock Based Compensation",),
    "capitalSpending": ("Capital Expenditure",),
    "acquisitions": ("Purchase Of Business",),
    "dividends": ("Cash Dividends Paid",),
    "buybacks": ("Repurchase Of Capital Stock",),
}
CASH_FLOWS = ("operatingCash", "investingCash", "financingCash", "stockPay", "capitalSpending", "acquisitions", "dividends", "buybacks")
COSTS = ("capitalSpending", "acquisitions", "dividends", "buybacks", "interest", "depreciation")  # always positive here
BALANCES = {
    "assets": ("Total Assets",),
    "equity": ("Stockholders Equity",),
    "currentAssets": ("Current Assets",),
    "currentLiabilities": ("Current Liabilities",),
    "cash": ("Cash And Cash Equivalents", "Cash Cash Equivalents And Federal Funds Sold"),
    "receivables": ("Accounts Receivable", "Receivables"),
    "inventory": ("Inventory",),
    "property": ("Net PPE",),
    "goodwill": ("Goodwill",),
    "intangibles": ("Other Intangible Assets",),
    "construction": ("Construction In Progress",),
    "shortInvestments": ("Other Short Term Investments",),
    "longInvestments": ("Investments And Advances", "Investmentin Financial Assets"),
    "loans": ("Net Loan",),
    "payables": ("Accounts Payable",),
    "deposits": ("Total Deposits",),
    "minority": ("Minority Interest",),
}
SHARES = ("Diluted Average Shares", "Basic Average Shares")
LONG_DEBT = ("Long Term Debt",)
QUARTER_DAYS = 91
SPLIT_MATCH = 0.12  # a share count also moves for other reasons between two reports
LEASES = ("Capital Lease Obligations",)


def _line(table, names, scale=None):
    """One line of a table by date, from the first name that has a value in each period."""
    out = pd.Series(np.nan, index=table.columns, dtype=float)
    for name in names:
        if name in table.index:
            out = out.fillna(pd.to_numeric(table.loc[name], errors="coerce"))
    return out if scale is None else out * scale


def _dated(table):
    """The table with plain dates as columns, oldest first."""
    if table is None or table.empty:
        return pd.DataFrame()
    table = table[~table.index.duplicated()]
    return table.set_axis(pd.DatetimeIndex(pd.to_datetime(table.columns)).tz_localize(None).normalize(), axis=1).sort_index(axis=1)


def _month(date):
    return date.to_period("M")


def _average_rate(rates, end, months):
    """The average exchange rate over the months that end on a date, or 1 without rates."""
    if rates is None:
        return 1.0
    span = rates[(rates.index > end - pd.DateOffset(months=months)) & (rates.index <= end)]
    return float(span.mean())


def _day_rate(rates, end):
    return 1.0 if rates is None else float(rates[rates.index <= end].iloc[-1])


def _flows(income, cash, rates, months):
    """Every flow, one row per period."""
    ends = income.columns.union(cash.columns) if len(cash) else income.columns
    scale = pd.Series({end: _average_rate(rates, end, months) for end in ends}, dtype=float)
    empty = pd.DataFrame(columns=ends, dtype=float)
    out = pd.DataFrame({
        name: _line((cash if len(cash) else empty) if name in CASH_FLOWS else income, names).reindex(ends) * scale for name, names in FLOWS.items()
    }, index=ends)
    out[list(COSTS)] = out[list(COSTS)].abs()
    out["shares"] = _line(income, SHARES).reindex(ends)
    return out


def _balances(sheet, rates):
    if sheet.empty:
        return pd.DataFrame(columns=[*BALANCES, "leased", "paidIn", "debt", "longDebt"], index=pd.DatetimeIndex([]), dtype=float)
    scale = pd.Series({end: _day_rate(rates, end) for end in sheet.columns}, dtype=float)
    out = pd.DataFrame({name: _line(sheet, names, scale) for name, names in BALANCES.items()}, index=sheet.columns)
    out["leased"] = np.nan  # Yahoo counts leased property in Net PPE
    paid = [_line(sheet, ("Capital Stock", "Common Stock"), scale), _line(sheet, ("Additional Paid In Capital",), scale)]
    out["paidIn"] = pd.concat(paid, axis=1).sum(axis=1, min_count=1)
    # Yahoo leaves the line out when a company owes nothing. Only trust that where the sheet itself is filled in.
    leases = _line(sheet, LEASES, scale).fillna(0)
    debt = _line(sheet, ("Total Debt",), scale) - leases
    out["debt"] = debt.clip(lower=0).where(debt.notna(), out["assets"] * 0)
    out["longDebt"] = _line(sheet, LONG_DEBT, scale).fillna(out["assets"] * 0)
    return out[out["assets"].notna()]


def _fill_quarters(quarters, years):
    """The quarters without gaps, and one missing figure in a finished year worked out from the other three."""
    quarters = quarters[quarters[["revenue", "netIncome"]].notna().any(axis=1)]
    if quarters.empty:
        return quarters
    months = {_month(end): end for end in quarters.index}
    first, last = _month(quarters.index[0]), _month(quarters.index[-1])
    wanted = [last - 3 * back for back in range((last - first).n // 3, -1, -1)]
    quarters = quarters.reindex([months.get(month, month.to_timestamp("M").normalize()) for month in wanted])
    flows = [name for name in FLOWS if name not in CASH_FLOWS]
    for end, year in years.iterrows():
        inside = [day for day in quarters.index if 0 <= (_month(end) - _month(day)).n <= 9]
        if len(inside) < 4:
            continue
        for name in flows:
            values = quarters.loc[inside, name]
            if values.isna().sum() == 1 and np.isfinite(year[name]):
                rest = year[name] - values.sum()
                # Yahoo sometimes sorts a line differently in the year, and then the difference isn't a quarter.
                usual = values.abs().median()
                if name not in ("revenue", "costOfSales") or 0.4 * usual <= rest <= 2.5 * usual:
                    quarters.loc[values.index[values.isna()], name] = rest
    return quarters


def _adjust_for_splits(shares, splits):
    """Older share counts on today's basis. Yahoo has adjusted some companies' and not others', so the jump decides."""
    shares = shares.copy()
    for day, ratio in splits.items():
        before, after = shares[shares.index < day].dropna(), shares[shares.index >= day].dropna()
        if ratio <= 0 or before.empty or after.empty:
            continue
        if abs(after.iloc[0] / before.iloc[-1] / ratio - 1) <= SPLIT_MATCH and abs(ratio - 1) > 2 * SPLIT_MATCH:
            shares[shares.index < day] *= ratio
    return shares


def _late_split(shares, quoted):
    """A split after the last report, seen as a share count that today's is a whole multiple of."""
    if shares.empty or not np.isfinite(quoted) or shares.iloc[-1] <= 0:
        return 1.0
    ratio = quoted / shares.iloc[-1]
    whole = round(ratio * 2) / 2
    return whole if whole >= 1.5 and abs(ratio / whole - 1) <= SPLIT_MATCH / 3 else 1.0


def build(income, quarterly_income, sheet, quarterly_sheet, cash, splits=None, rates=None, quoted_shares=np.nan, financial=False):
    """Every period of one company, oldest first, in millions. The columns are those of statements.build(), plus longDebt.

    splits is a series of ratios by day. rates is a series of exchange rates by day for a company that reports in another currency.
    """
    income, quarterly_income, sheet, quarterly_sheet, cash = map(_dated, (income, quarterly_income, sheet, quarterly_sheet, cash))
    columns = [*statements.COLUMNS, "longDebt"]
    if income.empty:
        return pd.DataFrame(columns=columns)
    years = _flows(income, cash, rates, 12)
    years = years[years[["revenue", "netIncome"]].notna().any(axis=1)]
    if years.empty:
        return pd.DataFrame(columns=columns)
    quarters = _fill_quarters(_flows(quarterly_income, pd.DataFrame(), rates, 3), years) if len(quarterly_income) else years.iloc[:0]

    if len(quarters) and quarters.index[-1] < years.index[-1]:
        quarters = quarters.iloc[:0]  # Yahoo stopped updating them, and an old quarter would pass for the latest one

    counts = pd.concat([years["shares"].rename(YEAR), quarters["shares"].rename(QUARTER)], axis=1, sort=True)
    joined = counts[QUARTER].fillna(counts[YEAR])
    split_days = pd.Series(dtype=float) if splits is None or not len(splits) else splits.set_axis(pd.DatetimeIndex(splits.index).tz_localize(None).normalize())
    late = _late_split(joined.dropna(), quoted_shares)
    for frame in (years, quarters):
        frame["shares"] = _adjust_for_splits(frame["shares"], split_days) * late

    years = years.join(_balances(sheet, rates))
    newer = _balances(quarterly_sheet, rates)
    newer = newer[newer.index > years.index[-1]].tail(1)
    quarters = quarters.join(newer) if len(newer) else quarters
    frames = [years.assign(kind=YEAR), quarters.assign(kind=QUARTER)]
    recent = quarters.tail(4)
    if len(recent) == 4 and quarters.index[-1] > years.index[-1]:
        total = recent[list(FLOWS)].sum(min_count=4)
        frames.append(total.to_frame().T.set_axis([quarters.index[-1]]).assign(shares=recent["shares"].iloc[-1], kind=LATEST))
    out = pd.concat([frame.astype({"kind": object}) for frame in frames if len(frame)])
    common = out["commonIncome"].fillna(out["netIncome"]).astype(float)
    out["eps"] = common / out["shares"].where(out["shares"] > 0)
    # A bank's interest is its raw material, which the tables show in their own way.
    out["isBank"] = bool(financial and years["interest"].notna().any() and years["netInterestIncome"].notna().any() and "Operating Income" not in income.index)
    out.insert(0, "periodEnd", [f"{end:%Y-%m-%d}" for end in out.index])
    out = out.reindex(columns=columns).reset_index(drop=True)
    amounts = [name for name in columns if name not in ("kind", "periodEnd", "isBank", "eps")]
    out[amounts] = (out[amounts].astype(float) / MILLION).round(3)
    out["eps"] = out["eps"].round(4)
    return out


# ---------------------------------------------------------------- what the scans use


def _growth(now, before, years=1):
    return (now / before) ** (1 / years) - 1 if np.isfinite([now, before]).all() and now > 0 and before > 0 else np.nan


def _change(now, before):
    return now / before - 1 if np.isfinite([now, before]).all() and before > 0 else np.nan


def _over(top, bottom):
    return top / bottom if np.isfinite([top, bottom]).all() and bottom > 0 else np.nan


def _at(frame, back, name):
    """A figure some rows before the last, or NaN."""
    return float(frame[name].iloc[-1 - back]) if len(frame) > back else np.nan


def measures(periods, financial):
    """The columns of long_term.COLUMNS, from build(). Growth over years runs between fiscal years, not twelve-month stretches."""
    out = dict.fromkeys(long_term.COLUMNS, np.nan)
    years, quarters, latest = (periods[periods["kind"].eq(kind)] for kind in (YEAR, QUARTER, LATEST))
    if years.empty:
        return out
    newest = quarters if len(quarters) else years
    out["periodEnd"] = newest["periodEnd"].iloc[-1]
    out["revenueGrowth3y"] = _growth(_at(years, 0, "revenue"), _at(years, 3, "revenue"), 3)
    steps = [_change(_at(years, back, "revenue"), _at(years, back + 1, "revenue")) for back in range(len(years) - 1)]
    out["yearsMeasured"] = int(np.isfinite(steps).sum())
    free = years["operatingCash"] - years["capitalSpending"].fillna(0)
    out["fcfYearsMeasured"] = int(free.notna().sum())  # positiveFcfYears stays blank: it counts eleven years, and Yahoo has about four

    for name, column in (("quarterSales", "revenue"), ("quarterIncome", "netIncome")):
        out[name] = _at(quarters, 0, column) * MILLION
    out["quarterIncomeYearAgo"] = _at(quarters, 4, "netIncome") * MILLION
    out["quarterSalesGrowth"] = _change(_at(quarters, 0, "revenue"), _at(quarters, 4, "revenue"))
    out["quarterIncomeGrowth"] = _growth(_at(quarters, 0, "netIncome"), _at(quarters, 4, "netIncome"))
    margins = [_over(_at(quarters, back, "operatingIncome"), _at(quarters, back, "revenue")) for back in (0, 4)]
    margins = [margin if margin <= 1 else np.nan for margin in margins]
    out["quarterMargin"], out["quarterMarginChange"] = margins[0], margins[0] - margins[1]
    if len(latest):
        out["salesSpeedup"] = out["quarterSalesGrowth"] - _change(_at(latest, 0, "revenue"), _at(years, 0, "revenue"))
    for back in (1, 3):
        change = _change(_at(years, 0, "shares"), _at(years, back, "shares"))
        out[f"shareChange{back}y"] = change if not change > long_term.MAX_YEARLY_SHARE_CHANGE * back else np.nan
    if financial:
        return out

    for back in (1, 3):
        out[f"fixedAssetGrowth{back}y"] = _change(_at(years, 0, "property"), _at(years, back, "property"))
        out[f"debtChange{back}y"] = _change(_at(years, 0, "debt"), _at(years, back, "debt"))
    operating = _at(latest, 0, "operatingIncome") if len(latest) else _at(years, 0, "operatingIncome")
    out["operatingIncome"] = operating * MILLION
    equity, working = _at(years, 0, "equity"), _at(years, 0, "currentAssets") - _at(years, 0, "currentLiabilities")
    if equity > 0:
        out["roce"] = _over(operating, equity + _at(years, 0, "debt"))
    out["returnOnCapital"] = _over(operating, _at(years, 0, "property") + max(working, 0) if np.isfinite(working) else np.nan)
    points = [{
        "income": _at(years, back, "netIncome"), "cash": _at(years, back, "operatingCash"), "assets": _at(years, back, "assets"),
        "longDebt": _at(years, back, "longDebt"), "currentAssets": _at(years, back, "currentAssets"),
        "currentLiabilities": _at(years, back, "currentLiabilities"), "grossProfit": _at(years, back, "revenue") - _at(years, back, "costOfSales"),
        "sales": _at(years, back, "revenue"),
    } for back in (0, 1)]
    out["piotroski"] = long_term.piotroski_score(*points, out["shareChange1y"])
    return out


def red_flags(periods, sector, money=forensic.money):
    """{check: Result} for the latest fiscal year, or None without one. The rules are those of forensic_checks.py.

    The US side checks the latest twelve months. Yahoo has too few quarterly balance sheets and no quarterly cash flows
    for that here, so a flag can be up to a year older.
    """
    years = periods[periods["kind"].eq(YEAR)]
    if len(years) < 2 or not np.isfinite(_at(years, 0, "netIncome")):
        return None
    results = dict.fromkeys(forensic.CHECKS, forensic.Result(forensic.NOT_APPLICABLE))
    pair = lambda name: tuple(_at(years, back, name) * MILLION for back in (0, 1))  # noqa: E731
    grown = [_change(_at(years, back, "shares"), _at(years, back + 1, "shares")) for back in (0, 1)]
    results["dilution"] = forensic.check_dilution(*grown)
    if sector == "Financials":
        return results
    income, cash, spending, revenue = pair("netIncome"), pair("operatingCash"), pair("capitalSpending"), pair("revenue")
    results["cash_gap"] = forensic.check_cash_gap(income, cash, pair("assets")[0], money)
    if sector not in forensic.BORROW_TO_BUILD:
        found = forensic.check_negative_fcf(income, cash, spending, revenue[0], money)
        results["negative_fcf"] = forensic.Result(forensic.CLEAR, found.value) if results["cash_gap"].raised else found
    for name, noun in (("receivables", "Money owed by customers"), ("inventory", "Inventory")):
        if np.isfinite(pair(name)[0]):
            results[name] = forensic.check_buildup(pair(name), revenue[0], _change(*revenue), noun, money)
    results["other_income"] = forensic.check_other_income(pair("pretax")[0], pair("operatingIncome")[0], money)
    return results

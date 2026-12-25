"""The ratios of one company over the years, in groups, for the Ratios tab of its page.

Pure logic: no Streamlit, no network, no file access. Whatever the Fundamental side of the chart shows as well comes
from fundamentals.py, so that the two can't disagree. Only the ratios that the chart leaves out are worked out here.
"""

import numpy as np
import pandas as pd

import fundamentals
import statement_tables as tables
from statement_tables import DAYS, PER_SHARE, PERCENT, TIMES, Row, Table
from statements import LATEST, QUARTER, YEAR

# Four groups are the chart's own, so that visitors find the same thing under the same name.
EARNS, SAFETY = fundamentals.GROUPS["quality"], fundamentals.GROUPS["safety"]
VALUE, OWNERS = fundamentals.GROUPS["value"], fundamentals.GROUPS["owners"]
GROWTH, MAIN = "Growth", "Main ratios"  # the main ones are the six that Screener.in shows
SHEET = [  # the balance sheet, which the last twelve months take from the newest quarter
    "assets", "equity", "currentAssets", "currentLiabilities", "cash", "receivables", "inventory", "shortInvestments", "longInvestments", "loans", "payables", "deposits", "debt",
]


def with_latest(periods):
    """The fiscal years, and the last twelve months if they are newer."""
    years, quarters, latest = (tables.pick(periods, kind) for kind in (YEAR, QUARTER, LATEST))
    if latest.empty or (len(years) and latest["periodEnd"].iloc[-1] <= years["periodEnd"].iloc[-1]):
        return years
    newest = latest.tail(1).reset_index(drop=True)
    if len(quarters) and quarters["periodEnd"].iloc[-1] == newest["periodEnd"].iloc[0]:
        newest[SHEET] = newest[SHEET].combine_first(quarters.tail(1).reset_index(drop=True)[SHEET])
    return pd.concat([years, newest], ignore_index=True)


def _when_reported(months, ends):
    """The monthly values at the first month-end by which each year's results were out."""
    out = []
    for end in pd.to_datetime(ends):
        known = end + pd.Timedelta(days=tables.REPORT_LAG)
        near = months[(months.index >= known) & (months.index < known + pd.Timedelta(days=40))]
        out.append(near.iloc[0] if len(near) else pd.Series(np.nan, index=months.columns))
    return pd.DataFrame(out).reset_index(drop=True)


def ratio_table(periods, closes=None, sector="", now=None):
    """Every ratio by fiscal year, then for the last twelve months.

    closes are month-end prices without dividends. now holds today's multiples by the names in fundamentals.MEASURES,
    for the last column, with roe over the last twelve months, and marketCap in the currency of the statements.
    """
    frame = with_latest(periods)
    if frame.empty:
        return Table([], [], [])
    financial = sector == fundamentals.FINANCIALS
    lines, basis, _ = tables.earnings(frame)
    over = tables._over
    shared = fundamentals._by_period(frame, financial)
    sales, cost = lines["sales"], frame["costOfSales"].where(frame["costOfSales"] > 0)
    ended = frame["kind"].eq(LATEST)  # overlaps the last full year, so growth on it would mislead

    def grew(values):
        return tables._growth(values).mask(ended)

    # What a lender or insurer owes and holds is its business, so these say nothing about its safety.
    usual = pd.Series(not (financial or basis == "bank"), index=frame.index)
    debtors, inventory, payables = (over(frame[name], by) * 365 for name, by in (("receivables", sales), ("inventory", cost), ("payables", cost)))
    # A company without inventory still has a cycle. One without a cost of sales has none that can be measured.
    cycle = debtors + inventory.fillna(0) - payables

    value = pd.DataFrame(index=frame.index, columns=["pe", "ps", "pb", "evEbitda", "pfcf", "dividendYield"], dtype=float)
    months = fundamentals._by_month(periods, closes, financial) if closes is not None and len(closes.dropna()) else pd.DataFrame()
    if len(months):
        value.update(_when_reported(months[list(value.columns)], frame["periodEnd"]))
    if ended.iloc[-1]:
        now = now or {}
        value.iloc[-1] = [now.get(name, np.nan) for name in value.columns]
        if pd.notna(now.get("roe", np.nan)):
            shared.loc[shared.index[-1], "roe"] = now["roe"]
        value.loc[value.index[-1], "pfcf"] = over([now.get("marketCap", np.nan)], [shared["freeCash"].iloc[-1]]).iloc[0]
    for table, name in ((value, "dividendYield"), (shared, "dividendPerShare")):  # a row of zeros says nothing
        if not (table[name] > 0).any():
            table[name] = np.nan

    def group(name, *rows):
        return [row._replace(group=name) for row in rows]

    def known(key, label="", strong=False, extra=""):
        """A ratio that the chart shows as well, under the same name."""
        measure = fundamentals.MEASURES[key]
        percent = measure.unit == fundamentals.PERCENT
        unit = {fundamentals.PERCENT: PERCENT, fundamentals.TIMES: TIMES, fundamentals.PER_SHARE: PER_SHARE}[measure.unit]
        values = value[key] if key in value else shared[key]
        return Row(label or f"{measure.name}{' %' if percent else ''}", values, unit, strong, about=measure.about.rstrip(".") + extra)

    rows = [
        *group(MAIN,
            Row("Debtor Days", debtors.where(usual), DAYS, about="Days of sales that customers still owe"),
            Row("Inventory Days", inventory.where(usual), DAYS, about="Days that products wait before they are sold"),
            Row("Days Payable", payables.where(usual), DAYS, about="Days the company takes to pay suppliers"),
            Row("Cash Conversion Cycle", cycle.where(usual), DAYS, strong=True, about="Days between paying suppliers and being paid by customers. Below zero, customers pay first"),
            Row("Working Capital Days", (over(frame["currentAssets"] - frame["currentLiabilities"], sales) * 365).where(usual), DAYS, about="Money tied up in running the business, in days of sales"),
            known("roce", "ROCE %", strong=True),
        ),
        *group(EARNS,
            known("grossMargin"), known("operatingMargin", extra=". Unlike OPM %, it counts depreciation as a cost"), known("netMargin"),
            known("roe", "ROE %", strong=True), known("roa"),
            known("freeCashMargin"), known("cashFromProfit"), known("assetTurnover"),
        ),
        *group(GROWTH,
            Row("Sales growth %", grew(sales), PERCENT, about="Change in sales from the year before"),
            Row("Operating income growth %", grew(lines["ebit"]), PERCENT, about="Change in operating income from the year before. Blank from or to a loss"),
            Row("EPS growth %", grew(frame["eps"]), PERCENT, strong=True, about="Change in earnings per share from the year before. Blank from or to a loss"),
            Row("Free cash flow growth %", grew(shared["freeCash"]), PERCENT, about="Change in free cash flow from the year before. Blank from or to a negative year"),
            Row("Book value growth %", grew(shared["equity"]), PERCENT, about="Change in book value from the year before"),
        ),
        *group(SAFETY,
            known("debtToEquity", strong=True), known("netDebtToEbitda"), known("interestCover", strong=True), known("currentRatio"), known("quickRatio"), known("equityToAssets"),
            Row("Loans to deposits %", over(frame["loans"], frame["deposits"]).where(~usual), PERCENT, about="How much of its customers' deposits a bank has lent out"),
        ),
        *group(VALUE, known("pe", strong=True), known("ps"), known("pb"), known("evEbitda"), known("pfcf"), known("dividendYield")),
        *group(OWNERS, known("eps", strong=True), known("freeCashPerShare"), known("bookPerShare"), known("dividendPerShare"), known("payout")),
    ]
    notes = []
    if value.notna().any(axis=None):
        notes.append("Under \"Is the price high?\", each year uses the price soon after its results came out" + (", and the last column uses today's price." if ended.iloc[-1] else "."))
    return Table(tables._columns(frame), tables._rows(*rows), notes)

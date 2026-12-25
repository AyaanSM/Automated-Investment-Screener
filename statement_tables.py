"""Turns one company's statements into the tables, growth rates and remarks on its page.

Pure logic: no Streamlit, no network, no file access. The input is one company's rows from statements.build().

How the income statement is laid out, so that every column adds up:
    Sales - Expenses = Operating Profit
    Operating Profit + Other Income - Interest - Depreciation = Profit before tax
US companies report operating income after depreciation, so depreciation is added back to get Operating
Profit and taken out of Expenses. Other Income is whatever is left between the reported lines.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

from statements import LATEST, QUARTER, YEAR

MONEY, PERCENT, PER_SHARE, DAYS, SHARES = "money", "percent", "per share", "days", "shares"
REPORT_LAG = 45  # days from a period's end until most companies have reported it
MOST_PE = 200  # a multiple above this only says that profit was close to zero
FEW_YEARS = 3


class Row(NamedTuple):
    label: str
    values: list
    unit: str = MONEY
    strong: bool = False
    parts: tuple = ()  # rows shown when this one is opened
    about: str = ""


class Table(NamedTuple):
    columns: list  # period ends, plus "TTM"
    rows: list
    notes: list


def _known(values):
    return bool(np.isfinite(np.asarray(values, dtype=float)).any())


def _rows(*rows):
    """Rows and parts that have at least one figure."""
    return [
        row._replace(values=[float(v) for v in row.values], parts=tuple(_rows(*row.parts)))
        for row in rows if row is not None and _known(row.values)
    ]


def _over(top, bottom):
    bottom = pd.Series(bottom).astype(float)
    return pd.Series(top).astype(float) / bottom.where(bottom > 0)


def _growth(values, back=1):
    """Change from the period before. Blank from or to a loss, where a rate has no meaning."""
    before = values.shift(back)
    return (values / before - 1).where((before > 0) & (values > 0))


def _usually(values):
    """Whether a company reports an item at all, judged by its latest periods."""
    return bool(values.tail(4).notna().mean() >= 0.5)


def pick(periods, kind):
    return periods[periods["kind"].eq(kind)].reset_index(drop=True)


def _columns(frame):
    return ["TTM" if kind == LATEST else end for kind, end in zip(frame["kind"], frame["periodEnd"])]


# ---------------------------------------------------------------- the four statements


def earnings(frame):
    """The lines between sales and profit, one row per period, on the basis explained above."""
    out = pd.DataFrame(index=frame.index)
    interest = frame["interest"]
    if len(frame) and frame["isBank"].tail(4).any():
        out["sales"] = frame["revenue"] + interest.fillna(0)
        out["interest"] = interest
        out["operating"] = frame["pretax"]
        out["expenses"] = frame["revenue"] - frame["pretax"]
        out["ebit"], out["ebitda"] = np.nan, np.nan
        out["depreciation"], out["other"] = np.nan, np.nan
        return out, "bank", False
    has_operating, has_depreciation = _usually(frame["operatingIncome"]), _usually(frame["depreciation"])
    ebit = frame["operatingIncome"] if has_operating else frame["pretax"] + interest.fillna(0)
    out["sales"], out["interest"], out["ebit"] = frame["revenue"], interest, ebit
    out["depreciation"] = frame["depreciation"] if has_depreciation else np.nan
    out["operating"] = ebit + out["depreciation"] if has_depreciation else ebit
    out["ebitda"] = out["operating"] if has_depreciation else np.nan
    out["expenses"] = out["sales"] - out["operating"]
    out["other"] = frame["pretax"] - ebit + interest.fillna(0) if has_operating else np.nan
    return out, "operating" if has_operating else "pretax", has_depreciation


def _is_yearly(frame):
    return bool(len(frame) and frame["kind"].isin([YEAR, LATEST]).all())


def income_table(frame):
    lines, basis, has_depreciation = earnings(frame)
    sales, operating, pretax, profit = lines["sales"], lines["operating"], frame["pretax"], frame["netIncome"]
    yearly = _is_yearly(frame)
    growth = _growth(sales, 1 if yearly else 4)
    profit_growth = _growth(profit, 1 if yearly else 4)
    if yearly and frame["kind"].iloc[-1] == LATEST:
        growth.iloc[-1] = profit_growth.iloc[-1] = np.nan  # twelve months overlap the last full year
    tax = (frame["tax"] / pretax).where(pretax > 0)
    costs = lines["expenses"]
    named = [("Cost of sales", frame["costOfSales"]), ("Research and development", frame["research"]),
             ("Selling and administration", frame["selling"])]
    named = [(name, values) for name, values in named if _usually(values)]
    rest = costs - sum((values.fillna(0) for _, values in named), pd.Series(0.0, index=frame.index))
    parts = [Row(name, values) for name, values in named]
    if parts:
        parts.append(Row("Everything else, less depreciation", rest, about="What is left. Negative when the lines above include depreciation, which has its own row"))
    between = pretax - frame["tax"] - profit
    payout = (frame["dividends"] / profit).where(profit > 0)
    by = "Growth %" if yearly else "Growth on a year earlier %"
    if basis == "bank":
        rows = _rows(
            Row("Revenue", sales, parts=(Row(by, growth, PERCENT),), about="Interest earned plus fees"),
            Row("Interest", lines["interest"], about="Paid on deposits and debt"),
            Row("Expenses", costs, about="Running costs and money set aside for bad loans"),
            Row("Profit before tax", pretax, strong=True),
            Row("Margin %", _over(pretax, sales), PERCENT),
            Row("Tax %", tax, PERCENT),
            Row("Net Profit", profit, strong=True, parts=(Row(by, profit_growth, PERCENT),)),
            Row("EPS in $", frame["eps"], PER_SHARE),
            Row("Dividend Payout %", payout, PERCENT) if yearly else None,
        )
        return Table(_columns(frame), rows, [])
    rows = _rows(
        Row("Sales", sales, parts=(Row(by, growth, PERCENT),)),
        Row("Expenses", costs, parts=tuple(parts)),
        Row("Operating Profit", operating, strong=True, about="Before interest, tax and depreciation" if has_depreciation else ""),
        Row("OPM %", _over(operating, sales), PERCENT, about="Operating profit as a share of sales"),
        Row("Other Income", lines["other"], about="Gains, interest earned and one-offs outside the main business"),
        Row("Interest", lines["interest"]),
        Row("Depreciation", lines["depreciation"]),
        Row("Profit before tax", pretax, strong=True),
        Row("Tax %", tax, PERCENT),
        Row("Net Profit", profit, strong=True, parts=(
            Row(by, profit_growth, PERCENT),
            Row("Minority share and other items", -between.where(between.abs() > 0.05), about="Between profit after tax and what belongs to shareholders"),
        )),
        Row("EPS in $", frame["eps"], PER_SHARE),
        Row("Dividend Payout %", payout, PERCENT) if yearly else None,
    )
    notes = []
    if basis == "pretax":
        notes.append("This company doesn't report operating income, so Operating Profit includes other income.")
    elif not _usually(frame["interest"]):
        notes.append("Interest isn't reported on its own, so Other Income is net of it.")
    if not has_depreciation:
        notes.append("Depreciation isn't reported on its own, so it is part of Expenses.")
    return Table(_columns(frame), rows, notes)


def balance_table(periods):
    """Fiscal years, then the latest quarter if it is newer."""
    frame = pd.concat([pick(periods, YEAR), pick(periods, QUARTER).tail(1)], ignore_index=True)
    frame = frame[frame["assets"].notna()].drop_duplicates("periodEnd").reset_index(drop=True)
    if frame.empty:
        return Table([], [], [])
    zero = lambda name: frame[name].fillna(0)  # noqa: E731
    equity, assets, debt = frame["equity"], frame["assets"], frame["debt"]
    # Parts larger than the whole were filed in the wrong units.
    equity = equity.where(equity <= assets * 1.001)
    debt = debt.where(~(debt > (assets - equity) * 1.001))
    has_debt = _usually(debt)
    other_liabilities = assets - equity - debt.fillna(0)
    paid = frame["paidIn"]

    building = frame["construction"].where(frame["construction"] <= frame["property"])
    building = building if _usually(building) else building * np.nan
    plant = frame["property"] - building.fillna(0)
    fixed = zero("property") - building.fillna(0) + zero("goodwill") + zero("intangibles") + zero("leased")
    fixed = fixed.where(fixed + building.fillna(0) <= assets, 0)
    invested = zero("shortInvestments") + zero("longInvestments")
    invested = invested.where(invested > 0, frame["allInvestments"])
    other = assets - fixed - building.fillna(0) - invested.fillna(0)
    invested = invested.where(other >= 0)  # two tags can cover the same holdings, and then the parts don't fit
    other = assets - fixed - building.fillna(0) - invested.fillna(0)
    listed = zero("cash") + zero("receivables") + zero("inventory") + zero("loans")
    owed = zero("payables") + zero("deposits") + zero("minority")
    rows = _rows(
        Row("Equity Capital", paid, about="Paid in by shareholders when the company issued shares"),
        Row("Reserves" if _known(paid) else "Equity", equity - paid if _known(paid) else equity,
            about="Profits kept, less buybacks. Negative when more was paid out than earned"),
        Row("Borrowings", debt, about="Short-term and long-term debt, without operating leases"),
        Row("Other Liabilities", other_liabilities, parts=(
            Row("Unpaid bills", frame["payables"]), Row("Customer deposits", frame["deposits"]),
            Row("Minority interest", frame["minority"]),
            Row("Everything else", (other_liabilities - owed).where(other_liabilities - owed >= 0)),
        )),
        Row("Total Liabilities", assets, strong=True, about="Equity included, so it equals Total Assets"),
        Row("Fixed Assets", fixed.where(fixed > 0), parts=(
            Row("Property and equipment", plant), Row("Goodwill", frame["goodwill"]),
            Row("Patents, brands and similar", frame["intangibles"]), Row("Leased property", frame["leased"]),
        )),
        Row("CWIP", building, about="Capital work in progress: plants and buildings not finished yet"),
        Row("Investments", invested, about="Securities and stakes in other companies"),
        Row("Other Assets", other, parts=(
            Row("Cash", frame["cash"]), Row("Unpaid by customers", frame["receivables"]),
            Row("Inventory", frame["inventory"]), Row("Loans", frame["loans"]),
            Row("Everything else", (other - listed).where(other - listed >= 0)),
        )),
        Row("Total Assets", assets, strong=True),
    )
    notes = [] if has_debt else ["Debt can't be read from the filings, so Other Liabilities includes any."]
    return Table(_columns(frame), rows, notes)


def cash_table(frame, sector):
    lines, basis, _ = earnings(frame)
    operating, investing, financing = frame["operatingCash"], frame["investingCash"], frame["financingCash"]
    spending = frame["capitalSpending"]
    # Customer deposits run through a bank's cash flow, so it says nothing about its earnings.
    financial = sector == "Financials" or basis == "bank"
    zero = lambda name: frame[name].fillna(0)  # noqa: E731
    rows = _rows(
        Row("Cash from Operating Activity", operating, parts=(
            Row("Net profit", frame["netIncome"]), Row("Depreciation", frame["depreciation"]), Row("Pay in shares", frame["stockPay"]),
            Row("Working capital and other", operating - zero("netIncome") - zero("depreciation") - zero("stockPay")),
        )),
        Row("Cash from Investing Activity", investing, parts=(
            Row("Buildings and equipment", -spending), Row("Companies bought", -frame["acquisitions"]),
            Row("Investments and other", investing + zero("capitalSpending") + zero("acquisitions")),
        )),
        Row("Cash from Financing Activity", financing, parts=(
            Row("Dividends paid", -frame["dividends"]), Row("Shares bought back", -frame["buybacks"]),
            Row("Debt and other", financing + zero("dividends") + zero("buybacks")),
        )),
        Row("Net Cash Flow", operating + investing + financing, strong=True, about="Before the effect of exchange rates"),
        None if financial else Row("Free Cash Flow", operating - spending, strong=True, about="Operating cash less buildings and equipment"),
        None if financial else Row("CFO/OP %", _over(operating, lines["operating"]), PERCENT, about="Share of the operating profit that arrived as cash"),
    )
    notes = ["Free cash flow is left out, because customer money distorts it for financial companies."] if financial else []
    return Table(_columns(frame), rows, notes)


def ratio_table(frame):
    lines, basis, _ = earnings(frame)
    sales, cost = lines["sales"], frame["costOfSales"].where(frame["costOfSales"] > 0)
    if basis == "bank":
        rows = _rows(
            Row("ROE %", _over(frame["netIncome"], frame["equity"]), PERCENT, strong=True),
            Row("Return on assets %", _over(frame["netIncome"], frame["assets"]), PERCENT),
            Row("Equity to assets %", _over(frame["equity"], frame["assets"]), PERCENT),
            Row("Loans to deposits %", _over(frame["loans"], frame["deposits"]), PERCENT),
        )
        return Table(_columns(frame), rows, [])
    debtors = _over(frame["receivables"], sales) * 365
    inventory = _over(frame["inventory"], cost) * 365
    payables = _over(frame["payables"], cost) * 365
    # A company without inventory still has a cycle. One without a cost of sales has none that can be measured.
    cycle = debtors + inventory.fillna(0) - payables
    rows = _rows(
        Row("Debtor Days", debtors, DAYS, about="Days of sales that customers still owe"),
        Row("Inventory Days", inventory, DAYS, about="Days that products wait before they are sold"),
        Row("Days Payable", payables, DAYS, about="Days the company takes to pay suppliers"),
        Row("Cash Conversion Cycle", cycle, DAYS, strong=True, about="Days between paying suppliers and being paid by customers. Below zero, customers pay first"),
        Row("Working Capital Days", _over(frame["currentAssets"] - frame["currentLiabilities"], sales) * 365, DAYS,
            about="Money tied up in running the business, in days of sales"),
        Row("ROCE %", _over(lines["ebit"], frame["equity"] + frame["debt"]), PERCENT, strong=True,
            about="Yearly operating profit as a share of all the money put in, by owners and lenders"),
    )
    return Table(_columns(frame), rows, [])


def share_table(periods):
    frame = pick(periods, YEAR)
    rows = _rows(
        Row("Shares, millions", frame["shares"], SHARES, strong=True, about="How many shares the company is divided into, averaged over the year"),
        Row("Change %", frame["shares"].pct_change(fill_method=None), PERCENT),
        Row("Spent on buybacks", frame["buybacks"]),
        Row("Paid as dividends", frame["dividends"]),
    )
    return Table(_columns(frame), rows, [])


# ---------------------------------------------------------------- growth boxes


def compound(values, years):
    """Growth per year over the last so many years, or NaN unless both ends are positive."""
    if len(values) <= years or not (values.iloc[-1] > 0 and values.iloc[-1 - years] > 0):
        return np.nan
    return (values.iloc[-1] / values.iloc[-1 - years]) ** (1 / years) - 1


def _latest_growth(periods, column):
    """The last four quarters against the four before."""
    quarters = pick(periods, QUARTER)[column]
    if len(quarters) < 8 or quarters.tail(8).isna().any():
        return np.nan
    now, before = quarters.tail(4).sum(), quarters.tail(8).head(4).sum()
    return now / before - 1 if now > 0 and before > 0 else np.nan


def growth_boxes(periods, closes, price):
    """{box title: [(label, rate)]}. closes are month-end prices without dividends, price is the latest."""
    years = pick(periods, YEAR)
    sales = years["revenue"]
    roe = _over(years["netIncome"], years["equity"])
    closes = closes.dropna()

    def price_rate(span):
        then = closes[closes.index <= pd.Timestamp.now() - pd.DateOffset(years=span)]
        return (price / then.iloc[-1]) ** (1 / span) - 1 if len(then) and price > 0 else np.nan

    def average(count):
        return roe.tail(count).mean() if len(roe) >= count and roe.tail(count).notna().all() else np.nan

    spans = (10, 5, 3)
    return {
        "Compounded Sales Growth": [*((f"{n} Years", compound(sales, n)) for n in spans), ("Last 12 months", _latest_growth(periods, "revenue"))],
        "Compounded Profit Growth": [*((f"{n} Years", compound(years["netIncome"], n)) for n in spans), ("Last 12 months", _latest_growth(periods, "netIncome"))],
        "Stock Price CAGR": [(f"{n} Year{'s' if n > 1 else ''}", price_rate(n)) for n in (*spans, 1)],
        "Return on Equity": [*((f"{n} Years", average(n)) for n in spans), ("Last Year", average(1))],
    }


# ---------------------------------------------------------------- pros and cons


def pros_and_cons(periods, row):
    """Two lists of plain sentences from fixed rules. row is the stock's line in the scan table.

    The limits are common rules of thumb. They haven't been tested for predicting returns.
    """
    years = pick(periods, YEAR)
    good, bad = [], []
    if years.empty:
        return good, bad
    lines, basis, _ = earnings(years)
    last = years.iloc[-1]
    financial = row["sector"] == "Financials" or basis == "bank"
    profit, sales, shares, debt = years["netIncome"], years["revenue"], years["shares"], years["debt"]

    if last["equity"] <= 0:
        bad.append("The company owes more than it owns, so equity is negative.")
    elif not financial and np.isfinite(last["debt"]):
        if last["debt"] < 0.1 * last["equity"]:
            good.append("Almost free of debt.")
        elif last["debt"] > 2 * last["equity"]:
            bad.append(f"Debt is {last['debt'] / last['equity']:.1f} times equity.")
    if not financial and len(debt) > 3 and debt.iloc[-4] > 0 and np.isfinite(last["debt"]) and debt.iloc[-4] > 0.1 * last["equity"]:
        change = last["debt"] / debt.iloc[-4] - 1
        if change < -0.25:
            good.append(f"Cut its debt by {-change:.0%} in three years.")
        elif change > 0.5:
            bad.append(f"Debt is up {change:.0%} in three years.")

    rate = compound(profit, 5)
    if rate >= 0.15:
        good.append(f"Profit grew {rate:.0%} a year over the last 5 years.")
    elif rate < 0:
        bad.append(f"Profit shrank {-rate:.0%} a year over the last 5 years.")
    if profit.iloc[-1] < 0:
        bad.append("Made a loss in its last fiscal year.")
    rate = compound(sales, 5)
    if rate >= 0.15:
        good.append(f"Sales grew {rate:.0%} a year over the last 5 years.")
    elif rate < 0.05:
        bad.append(f"Sales {'shrank' if rate < 0 else 'grew only'} {abs(rate):.0%} a year over the last 5 years.")

    roe = _over(profit, years["equity"]).tail(FEW_YEARS)
    if len(roe) == FEW_YEARS and roe.notna().all():
        if roe.min() >= 0.15:
            good.append(f"Good return on equity: {roe.mean():.0%} on average over 3 years.")
        elif 0 <= roe.mean() < 0.08:
            bad.append(f"Low return on equity: {roe.mean():.0%} on average over 3 years.")

    if not financial:
        free = (years["operatingCash"] - years["capitalSpending"]).tail(10)
        if len(free) >= 5 and free.notna().all():
            if (free > 0).all():
                good.append(f"Free cash flow was positive in each of the last {len(free)} years.")
            elif (free.tail(3) < 0).all():
                bad.append("Free cash flow was negative in each of the last 3 years.")
        cover = lines["ebit"].iloc[-1] / last["interest"] if last["interest"] > 0 else np.nan
        if cover < 3 and profit.iloc[-1] >= 0:
            bad.append(f"Operating income covers its interest only {max(cover, 0):.1f} times.")
        other = lines["other"].iloc[-1] / last["pretax"] if last["pretax"] > 0 else np.nan
        if other > 0.3:
            bad.append(f"{min(other, 1):.0%} of last year's pretax profit came from outside its main business.")
        debtors = (_over(years["receivables"], sales) * 365).tail(4)
        if len(debtors) == 4 and debtors.iloc[-1] - debtors.iloc[0] > 20:
            bad.append(f"Customers take longer to pay: debtor days went from {debtors.iloc[0]:.0f} to {debtors.iloc[-1]:.0f} in three years.")

    if len(shares) > 5 and shares.iloc[-1] < 0.9 * shares.iloc[-6]:
        good.append(f"Has {1 - shares.iloc[-1] / shares.iloc[-6]:.0%} fewer shares than 5 years ago, so each share owns more.")
    elif len(shares) > 3 and shares.iloc[-1] > 1.15 * shares.iloc[-4]:
        bad.append(f"Has {shares.iloc[-1] / shares.iloc[-4] - 1:.0%} more shares than 3 years ago, which dilutes owners.")
    payout = (years["dividends"] / profit).where(profit > 0).tail(FEW_YEARS)
    if row["dividendYield"] >= 0.02 and len(payout) == FEW_YEARS and payout.notna().all():
        if payout.max() <= 0.75:
            good.append(f"Pays a {row['dividendYield']:.1%} dividend from {payout.mean():.0%} of its profit.")
        elif payout.iloc[-1] > 1:
            bad.append("Paid more in dividends last year than it earned.")
    if row["priceToBook"] > 8:
        bad.append(f"The stock trades at {row['priceToBook']:.1f} times book value.")
    return good, bad


# ---------------------------------------------------------------- valuation over time


def valuation_history(periods, closes):
    """Month-end P/E, price to book, market cap to sales and EV/EBITDA.

    Each month uses the twelve months that had been reported by then, taken as 45 days after a period ends.
    Before the quarters on file begin, that is the last full year. closes must leave dividends out.
    """
    years, quarters = pick(periods, YEAR), pick(periods, QUARTER)
    known = []
    for frame, count in ((years, 1), (quarters, 4)):
        lines = earnings(frame)[0]
        total = pd.DataFrame({"eps": frame["eps"], "sales": lines["sales"], "ebitda": lines["ebitda"]}).rolling(count).sum()
        total["shares"], total["end"] = frame["shares"], pd.to_datetime(frame["periodEnd"])
        known.append(total.dropna(subset=["eps"], how="all"))
    known = pd.concat(known).sort_values("end", kind="stable").drop_duplicates("end")
    sheets = pd.concat([years, quarters.tail(1)]).dropna(subset=["assets"])
    sheets = pd.DataFrame({
        "end": pd.to_datetime(sheets["periodEnd"]), "equity": sheets["equity"],
        "netDebt": sheets["debt"] - sheets["cash"].fillna(0) - sheets["shortInvestments"].fillna(0) - sheets["longInvestments"].fillna(0),
    }).drop_duplicates("end").sort_values("end")
    out = pd.DataFrame({"date": closes.dropna().index, "close": closes.dropna().to_numpy()})
    if known.empty or out.empty:
        return pd.DataFrame(columns=["pe", "pb", "ps", "evEbitda"], index=pd.DatetimeIndex([]))
    for table in (known, sheets):
        table = table.assign(date=(table["end"] + pd.Timedelta(days=REPORT_LAG)).astype(out["date"].dtype)).drop(columns="end")
        out = pd.merge_asof(out, table, on="date", tolerance=pd.Timedelta(days=500))
    value = out["close"] * out["shares"]
    result = pd.DataFrame({
        "pe": _over(out["close"], out["eps"]), "pb": _over(value, out["equity"]), "ps": _over(value, out["sales"]),
        "evEbitda": _over(value + out["netDebt"], out["ebitda"]),
    })
    result["pe"] = result["pe"].where(result["pe"] <= MOST_PE)
    result["evEbitda"] = result["evEbitda"].where(result["evEbitda"].between(0, MOST_PE))
    return result.set_axis(pd.DatetimeIndex(out["date"]))

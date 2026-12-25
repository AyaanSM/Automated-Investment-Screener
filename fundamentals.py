"""One company's results over time, as the measures behind the Fundamental side of the chart.

Pure logic: no Streamlit, no network, no file access. trends() takes the company's rows from statements.build() and
its month-end prices without dividends, and returns plain lists that go to the browser.

Amounts are in dollars, rates are parts of one, and a value that can't be known or would mean nothing is left out.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

import statement_tables as tables
from statements import LATEST, QUARTER, YEAR

MONEY, PER_SHARE, PERCENT, TIMES, SHARES = "money", "perShare", "percent", "times", "shares"
MOST_PEG = 10  # above this, growth was close to zero
GROWTH_YEARS = 3  # behind the PEG, long enough for one odd year not to decide it
SHORTEST = 3  # points that make a trend
MOST_COVER = 1000  # above this, interest is a rounding error
FINANCIALS = "Financials"
OF_A_YEAR = ("roe", "roce", "roa", "assetTurnover", "netDebtToEbitda")  # a quarter's results against everything put in would look four times off
SHEET = ["assets", "equity", "debt", "cash", "shortInvestments", "longInvestments", "currentAssets", "currentLiabilities", "inventory"]


class Measure(NamedTuple):
    name: str
    group: str
    unit: str
    about: str
    monthly: bool = False  # follows the share price, so there is a value for every month


GROUPS = {
    "growth": "Sales and profit", "value": "Is the price high?", "quality": "How well it earns", "safety": "Safety", "owners": "For shareholders",
}
MEASURES = {
    "revenue": Measure("Revenue", "growth", MONEY, "Everything customers paid the company. Also called sales."),
    "grossProfit": Measure("Gross profit", "growth", MONEY, "Revenue less what the products themselves cost to make or buy."),
    "ebitda": Measure("EBITDA", "growth", MONEY, "Profit before interest, tax and the wear of buildings and equipment. The stock page calls it Operating Profit."),
    "operatingIncome": Measure("Operating income", "growth", MONEY, "Profit from the business itself, before interest and tax."),
    "netIncome": Measure("Net profit", "growth", MONEY, "What is left for shareholders after every cost and tax."),
    "eps": Measure("Earnings per share", "growth", PER_SHARE, "Net profit divided by the number of shares. Also called EPS."),
    "freeCash": Measure("Free cash flow", "growth", MONEY, "Cash the business brought in, less what it spent on buildings and equipment."),
    "pe": Measure("P/E", "value", TIMES, "Share price divided by a year's earnings per share. 20 means paying $20 for each $1 of yearly profit.", True),
    "peg": Measure("PEG", "value", TIMES, f"P/E divided by how fast earnings per share grew each year over the last {GROWTH_YEARS} years. "
                   "Near 1, the price is in line with that growth. Other sites often use growth that analysts expect, so theirs can differ.", True),
    "ps": Measure("Price to sales", "value", TIMES, "Value of the whole company divided by a year's revenue. Useful when there is no profit yet.", True),
    "pb": Measure("Price to book", "value", TIMES, "Value of the whole company divided by its book value, which is what it owns less what it owes.", True),
    "evEbitda": Measure("EV to EBITDA", "value", TIMES, "Price of the whole company, debt included, divided by its yearly EBITDA.", True),
    "pfcf": Measure("Price to free cash", "value", TIMES, "Value of the whole company divided by a year's free cash flow.", True),
    "dividendYield": Measure("Dividend yield", "value", PERCENT, "A year's dividends as a share of the price.", True),
    "grossMargin": Measure("Gross margin", "quality", PERCENT, "Part of each dollar of revenue left after making or buying the products."),
    "operatingMargin": Measure("Operating margin", "quality", PERCENT, "Part of each dollar of revenue left after the costs of running the business."),
    "netMargin": Measure("Net margin", "quality", PERCENT, "Part of each dollar of revenue that ends up as profit."),
    "roe": Measure("Return on equity", "quality", PERCENT, "A year's profit as a share of the shareholders' average money in the company over that year. Buybacks and debt can push it very high."),
    "roce": Measure("Return on capital", "quality", PERCENT, "A year's operating income as a share of all the money put in, by owners and lenders."),
    "roa": Measure("Return on assets", "quality", PERCENT, "A year's profit as a share of everything the company owns."),
    "freeCashMargin": Measure("Free cash flow margin", "quality", PERCENT, "Part of each dollar of revenue that ends up as free cash."),
    "cashFromProfit": Measure("Cash from profit", "quality", PERCENT, "Cash the business brought in as a share of net profit. Well below 100% for years can be a warning sign."),
    "assetTurnover": Measure("Asset turnover", "quality", TIMES, "A year's revenue for each dollar of what the company owns."),
    "equity": Measure("Book value", "safety", MONEY, "What the company owns less what it owes."),
    "debt": Measure("Debt", "safety", MONEY, "Money borrowed, short term and long term, without leases."),
    "cash": Measure("Cash and investments", "safety", MONEY, "Cash, and investments that could be sold."),
    "debtToEquity": Measure("Debt to equity", "safety", TIMES, "Debt divided by book value. Above 1, lenders have put in more than owners."),
    "currentRatio": Measure("Current ratio", "safety", TIMES, "What comes in within a year divided by the bills due within a year. Below 1 can mean money is tight."),
    "quickRatio": Measure("Quick ratio", "safety", TIMES, "The current ratio without products that still have to be sold."),
    "interestCover": Measure("Interest cover", "safety", TIMES, "How many times operating income pays the interest on debt. Below 3 leaves little room for a bad year."),
    "netDebtToEbitda": Measure("Net debt to EBITDA", "safety", TIMES, "Years of EBITDA it would take to pay off the debt, after using cash and investments. Below zero, the company has more of those than debt."),
    "equityToAssets": Measure("Equity to assets", "safety", PERCENT, "Share of the company paid for with the owners' money. Higher is safer."),
    "bookPerShare": Measure("Book value per share", "owners", PER_SHARE, "Book value divided by the number of shares."),
    "dividendPerShare": Measure("Dividends per share", "owners", PER_SHARE, "Cash paid out for each share."),
    "payout": Measure("Dividend payout", "owners", PERCENT, "Share of the net profit paid out as dividends."),
    "freeCashPerShare": Measure("Free cash flow per share", "owners", PER_SHARE, "Free cash flow divided by the number of shares."),
    "buybacks": Measure("Share buybacks", "owners", MONEY, "Money spent on buying back its own shares."),
    "shares": Measure("Number of shares", "owners", SHARES, "Fewer shares over time means each one owns more of the company."),
}


def _by_period(frame, financial):
    """Every measure that comes with the reports, one row per period."""
    lines, basis, _ = tables.earnings(frame)
    over, sales, shares = tables._over, lines["sales"], frame["shares"]
    cost = frame["costOfSales"].where(frame["costOfSales"] > 0)
    gross, free = sales - cost, frame["operatingCash"] - frame["capitalSpending"].fillna(0)
    if basis == "bank":
        gross = gross * np.nan
    if financial or basis == "bank":  # customers' money distorts it
        free = free * np.nan
    equity = frame["equity"].where(frame["equity"] <= frame["assets"] * 1.001)  # larger than the whole means the wrong units
    held = frame["cash"].fillna(0) + frame["shortInvestments"].fillna(0) + frame["longInvestments"].fillna(0)
    out = pd.DataFrame({
        "revenue": sales, "grossProfit": gross, "ebitda": lines["ebitda"], "operatingIncome": lines["ebit"], "netIncome": frame["netIncome"], "eps": frame["eps"], "freeCash": free,
        "grossMargin": over(gross, sales), "operatingMargin": over(lines["ebit"], sales), "netMargin": over(frame["netIncome"], sales),
        "roe": tables.return_on_equity(frame, equity), "roce": over(lines["ebit"], equity + frame["debt"]), "roa": over(frame["netIncome"], frame["assets"]),
        "equity": equity, "debt": frame["debt"], "cash": held.where(frame["cash"].notna()), "debtToEquity": over(frame["debt"], equity), "currentRatio": over(frame["currentAssets"], frame["currentLiabilities"]),
        "bookPerShare": equity / shares.where(shares > 0), "dividendPerShare": frame["dividends"] / shares.where(shares > 0), "buybacks": frame["buybacks"], "shares": shares,
        "freeCashMargin": over(free, sales), "cashFromProfit": over(frame["operatingCash"], frame["netIncome"]), "assetTurnover": over(sales, frame["assets"]),
        "quickRatio": over(frame["currentAssets"] - frame["inventory"].fillna(0), frame["currentLiabilities"]),
        "interestCover": over(lines["ebit"], frame["interest"]).pipe(lambda cover: cover.where(cover.abs() <= MOST_COVER)),
        "netDebtToEbitda": over(frame["debt"] - held, lines["ebitda"]), "equityToAssets": over(equity, frame["assets"]),
        "payout": over(frame["dividends"], frame["netIncome"]), "freeCashPerShare": free / shares.where(shares > 0),
    }, index=frame.index)
    if basis == "bank" or financial:
        out[["cash", "debtToEquity", "currentRatio", "roce", "cashFromProfit", "assetTurnover", "quickRatio", "interestCover", "netDebtToEbitda"]] = np.nan  # a bank's debt is its raw material
    for name, column in out.items():
        if MEASURES[name].unit in (MONEY, SHARES):
            out[name] = column * 1e6
    return out


def _known_by(periods, financial):
    """What the last twelve months had been, for each date by which it was known."""
    parts = []
    for kind, count in ((YEAR, 1), (QUARTER, 4)):
        frame = tables.pick(periods, kind)
        rows = _by_period(frame, financial)[["revenue", "eps", "freeCash"]].rolling(count).sum()
        rows["dividends"] = (frame["dividends"].fillna(0) / frame["shares"].where(frame["shares"] > 0)).rolling(count).sum()
        rows["shares"], rows["end"] = frame["shares"] * 1e6, pd.to_datetime(frame["periodEnd"])
        parts.append(rows.dropna(subset=["eps"]))
    known = pd.concat(parts).sort_values("end", kind="stable").drop_duplicates("end").reset_index(drop=True)
    known["epsGrowth"] = [_growth_before(known, at) for at in known.index]
    known["date"] = known["end"] + pd.Timedelta(days=tables.REPORT_LAG)
    return known


def _growth_before(known, at):
    """Yearly growth of earnings per share up to one row, or NaN where a loss makes it meaningless."""
    now = known.loc[at]
    earlier = known[known["end"] <= now["end"] - pd.DateOffset(years=GROWTH_YEARS) + pd.Timedelta(days=20)]
    if earlier.empty:
        return np.nan
    then = earlier.iloc[-1]
    years = (now["end"] - then["end"]).days / 365.25
    if years > GROWTH_YEARS + 1.1 or not (now["eps"] > 0 and then["eps"] > 0):
        return np.nan
    return (now["eps"] / then["eps"]) ** (1 / years) - 1


def _by_month(periods, closes, financial):
    values, known = tables.valuation_history(periods, closes), _known_by(periods, financial)
    if values.empty or known.empty:
        return pd.DataFrame()
    dates = pd.DataFrame({"date": closes.dropna().index, "close": closes.dropna().to_numpy()})
    known["date"] = known["date"].astype(dates["date"].dtype)
    row = pd.merge_asof(dates, known.drop(columns="end"), on="date", tolerance=pd.Timedelta(days=500)).set_index("date")
    growth, over = 100 * row["epsGrowth"], tables._over
    out = values.assign(peg=over(values["pe"], growth), pfcf=over(row["close"] * row["shares"], row["freeCash"]), dividendYield=(row["dividends"] / row["close"]))
    out["peg"], out["pfcf"] = out["peg"].where(out["peg"] <= MOST_PEG), out["pfcf"].where(out["pfcf"] <= tables.MOST_PE)
    if not (out["dividendYield"] > 0).any():
        out["dividendYield"] = np.nan
    # For the parts below the price on the Technical side
    return out.assign(yearSales=row["revenue"], yearEps=row["eps"])


def _plain(values):
    return [float(f"{value:.6g}") if np.isfinite(value) else None for value in values.astype(float)]


def _seconds(dates):
    return pd.DatetimeIndex(dates).as_unit("s").astype("int64").tolist()


def trends(periods, closes, sector=""):
    """The measures of one company for the browser, or None if there are no statements to show.

    {"yearly" and "quarterly": {"t": period ends, "latest": whether the last one is the last 12 months, "values": {measure: list}},
     "monthly": {"t": month ends, "values": {measure: list}}}
    """
    if periods.empty:
        return None
    financial = sector == FINANCIALS
    years, quarters, latest = (tables.pick(periods, kind) for kind in (YEAR, QUARTER, LATEST))
    newer = len(latest) and (years.empty or latest["periodEnd"].iloc[-1] > years["periodEnd"].iloc[-1])
    if newer:
        newest = latest.tail(1).reset_index(drop=True)
        if len(quarters):  # the last balance sheet comes with the last quarter
            newest[SHEET] = newest[SHEET].combine_first(quarters.tail(1).reset_index(drop=True)[SHEET])
        years = pd.concat([years, newest], ignore_index=True)
    out = {}
    for name, frame in (("yearly", years), ("quarterly", quarters)):
        values = _by_period(frame, financial) if len(frame) else pd.DataFrame()
        kept = {key: _plain(column) for key, column in values.items() if column.notna().sum() >= SHORTEST and column.abs().sum() > 0}
        out[name] = {"t": _seconds(pd.to_datetime(frame["periodEnd"])), "latest": bool(name == "yearly" and newer), "values": kept}
    for key in OF_A_YEAR:
        out["quarterly"]["values"].pop(key, None)
    months = _by_month(periods, closes, financial) if closes is not None and len(closes.dropna()) else pd.DataFrame()
    out["monthly"] = {
        "t": _seconds(months.index) if len(months) else [],
        "values": {key: _plain(column) for key, column in months.items() if column.notna().sum() >= SHORTEST},
    }
    return out if any(part["values"] for part in out.values()) else None

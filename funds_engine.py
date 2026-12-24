"""Returns, risk and cost of popular funds, and ready-made searches over them.

Pure logic: no Streamlit, no network and no file access. Returns include dividends and are after the fund's own
costs, but before taxes and sales charges. Funds that closed are missing, which flatters the group.
"""

import pandas as pd

FACTS = ("kind", "category", "expenseRatio", "yield", "assets", "bondShare")  # columns of funds.csv only this page uses
YEARS = (3, 5, 10)
RISK_YEARS = 5
MIN_STOCKS = 0.8  # a fund with less than this in stocks isn't compared with SPY's risk
SCANS = {
    "All": "Every fund, largest first.",
    "Beat SPY for 5 years": "Returned more than SPY over the past five years. Most were in one lucky corner of the market, so look at what they hold.",
    "Cheapest": "Costs at most 0.05% a year, or $5 on every $10,000.",
    "Highest income": "Pays out at least 3% a year. Some of that can come from giving up growth.",
    "Steadier than SPY": "At least 80% in stocks, with smaller swings and a smaller worst fall than SPY over five years.",
    "Earned their higher cost": "Costs at least 0.4% a year and still beat SPY over ten years, after costs.",
}
CHEAP, INCOME, COSTLY = 0.0005, 0.03, 0.004


def _ago(monthly, years):
    """Closes from exactly `years` before the last month-end. Blank for funds that are younger."""
    target = monthly.index.max().to_period("M") - 12 * years
    match = monthly[monthly.index.to_period("M") == target]
    return match.iloc[0] if len(match) else pd.Series(float("nan"), index=monthly.columns)


def measure(funds, daily, monthly, holdings):
    """One row per fund, indexed by ticker."""
    out = funds.drop_duplicates("ticker").set_index("ticker", drop=False)
    filled = daily.ffill()
    out["return1y"] = (filled.iloc[-1] / filled.iloc[0] - 1).where(daily.iloc[:5].notna().any())
    for years in YEARS:
        out[f"return{years}y"] = (monthly.iloc[-1] / _ago(monthly, years)) ** (1 / years) - 1
    window = monthly.iloc[-12 * RISK_YEARS - 1:]
    whole = window.notna().all() & (len(window) == 12 * RISK_YEARS + 1)
    out["swings"] = (window.pct_change(fill_method=None).std() * 12 ** 0.5).where(whole)
    out["worstFall"] = (window / window.cummax() - 1).min().where(whole)
    out["topTen"] = holdings.groupby("fund")["weight"].sum()
    return out


def pick(table, name, benchmark="SPY"):
    base = table.loc[benchmark]
    if name == "Beat SPY for 5 years":
        return table[table["return5y"] > base["return5y"]].sort_values("return5y", ascending=False)
    if name == "Cheapest":
        return table[table["expenseRatio"] <= CHEAP].sort_values(["expenseRatio", "assets"], ascending=[True, False])
    if name == "Highest income":
        return table[table["yield"] >= INCOME].sort_values("yield", ascending=False)
    if name == "Steadier than SPY":
        calm = (table["swings"] < base["swings"]) & (table["worstFall"] > base["worstFall"]) & (table["stockShare"] >= MIN_STOCKS)
        return table[calm].sort_values("swings")
    if name == "Earned their higher cost":
        return table[(table["expenseRatio"] >= COSTLY) & (table["return10y"] > base["return10y"])].sort_values("return10y", ascending=False)
    return table.sort_values("assets", ascending=False)


def holders(table, holdings, ticker):
    """Funds with this stock among their ten largest holdings, biggest share first."""
    weights = holdings[holdings["ticker"].eq(ticker)].set_index("fund")["weight"]
    found = table[table.index.isin(weights.index)].copy()
    found["weight"] = weights
    return found.sort_values("weight", ascending=False)

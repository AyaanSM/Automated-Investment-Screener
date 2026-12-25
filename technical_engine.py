"""Strategies that choose by price alone. No Streamlit, no network and no file access.

Prices are daily closes with dividends included, one column per stock or fund. Everything is measured on the last row
passed in, so a test passes the prices up to a date and the app passes the latest ones.
The rules are those of docs/strategy-test-rules-2.md and -3.md, fixed before they were tested. Don't tune them to the results.
"""

import numpy as np
import pandas as pd

import screener_engine as engine

YEAR, HALF, MONTH = 252, 126, 21
SHORT_AVERAGE, LONG_AVERAGE = 50, 200
BRAKE_MONTHS = 10
SECTOR_FUNDS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]  # the nine that opened in 1998
MARKET, ABROAD, BONDS = "SPY", "EFA", "AGG"
FUNDS = [*SECTOR_FUNDS, ABROAD, BONDS]  # what a test needs besides SPY

# How each strategy chooses. "by" is a column of measure(), and "holds" None means every stock above zero.
# A strategy with "funds" owns funds and no stocks. "brake" sells everything while the market is below its average.
RULES = {
    "Trend": {"by": "yearTrend", "highest": True, "holds": 20, "every": "quarter"},
    "Near the High": {"by": "nearHigh", "highest": True, "holds": 20, "every": "quarter"},
    "Six-Month Trend": {"by": "halfTrend", "highest": True, "holds": 20, "every": "quarter"},
    "Smooth Trend": {"by": "smoothTrend", "highest": True, "holds": 20, "every": "quarter"},
    "Balanced Trend": {"by": "balancedTrend", "highest": True, "holds": 20, "every": "quarter"},
    "Calm Stocks": {"by": "volatility", "highest": False, "holds": 20, "every": "quarter"},
    "Golden Cross": {"by": "goldenCross", "highest": True, "holds": None, "every": "quarter"},
    "Trend with a Brake": {"by": "yearTrend", "highest": True, "holds": 20, "every": "month", "brake": True},
    "Market Switch": {"funds": [MARKET], "holds": 1, "every": "month", "brake": True},
    "Sector Leaders": {"funds": SECTOR_FUNDS, "holds": 3, "every": "quarter"},
    "Strongest Market": {"funds": [MARKET, ABROAD, BONDS], "holds": 1, "every": "month"},
}


def measure(prices):
    """The numbers the strategies rank stocks by, one row per ticker. Blank without enough history."""
    prices = prices.iloc[-1 - YEAR:].ffill(limit=5)
    enough = prices.count() >= engine.SHORTEST_TREND
    last, year = prices.iloc[-1], prices.iloc[-YEAR:]
    volatility = year.pct_change(fill_method=None).std() * np.sqrt(YEAR)
    trend = engine.price_trend(prices)
    half = prices.iloc[-1 - MONTH] / prices.iloc[-1 - HALF] - 1 if len(prices) > HALF else np.nan
    steady = pd.DataFrame({"year": trend / volatility, "half": half / volatility}).where(enough, axis=0)
    return pd.DataFrame({
        "yearTrend": trend, "halfTrend": half, "smoothTrend": trend / volatility,
        # The average place on both trends among the stocks passed in, from 0 to 1.
        "balancedTrend": steady.rank(pct=True).mean(axis=1, skipna=False), "nearHigh": last / year.max(),
        "volatility": volatility,
        "goldenCross": prices.iloc[-SHORT_AVERAGE:].mean() / prices.iloc[-LONG_AVERAGE:].mean() - 1,
    }).where(enough)


def rank(measured, name):
    """The stocks a strategy considers, best first."""
    rules = RULES[name]
    values = measured[rules["by"]].dropna()
    if rules["holds"] is None:
        values = values[values > 0]
    return values.sort_values(ascending=not rules["highest"], kind="stable").index.tolist()


def above_average(market):
    """Whether the market is above the average of its last ten month-end closes, today's included."""
    months = market.dropna().resample("ME").last().iloc[-BRAKE_MONTHS:]
    return bool(len(months) == BRAKE_MONTHS and months.iloc[-1] > months.mean())


def choose_funds(name, funds, cash):
    """The funds a strategy owns now. An empty list means Treasury bills. cash holds the daily return on those."""
    if name == "Sector Leaders":
        trend = engine.price_trend(funds[SECTOR_FUNDS])
        return trend.sort_values(ascending=False, kind="stable").index[:RULES[name]["holds"]].tolist()
    if name == "Market Switch":
        return [MARKET] if above_average(funds[MARKET]) else []
    recent = funds[[MARKET, ABROAD]].ffill().iloc[-1 - YEAR:]
    gain = recent.iloc[-1] / recent.iloc[0] - 1
    if gain[MARKET] < (1 + cash.iloc[-YEAR:]).prod() - 1:
        return [BONDS]
    return [MARKET if gain[MARKET] >= gain[ABROAD] else ABROAD]

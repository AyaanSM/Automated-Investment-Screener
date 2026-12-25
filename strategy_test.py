"""Decides which strategies may be described as having beaten the S&P 500. No Streamlit, network or files.

The rules were written down in docs/strategy-test-rules.md before any result was seen, and this file applies them
as written. Each strategy is run by backtest_engine.py on three calendars: trading after each quarter ends, and one
and two months later, because a lead that depends on the month of trading is luck.
"""

import numpy as np
import pandas as pd

import backtest_engine as backtest

SPLIT = pd.Timestamp("2018-12-31")  # the first period ends here and the second begins
FEWEST_COVERED = 0.80  # share of index members with usable data at the first test date
COST_BPS, DOUBLE_COST_BPS = 10, 20
EQUAL_FUND = "RSP"  # a real fund that owns the S&P 500 in equal amounts
EQUAL_FUND_FEE = 0.0020
CHECKS = {
    "firstPeriod": "Ahead of SPY in the first period",
    "secondPeriod": "Ahead of SPY in the second period",
    "afterAllowance": "Still ahead with doubled costs, after an allowance for missing companies",
    "otherMonths": "Still ahead when it trades one or two months later",
}


def first_date(coverage):
    """The first quarter end at which enough index members have usable data."""
    dates = pd.to_datetime(coverage["date"])
    enough = coverage["used"] / coverage["members"] >= FEWEST_COVERED
    return dates[enough & dates.dt.month.isin([3, 6, 9, 12])].min()


def calendar(snapshots, start, months_later=0):
    """The snapshots a strategy trades on: one a quarter, from the start or a month or two later."""
    dates = pd.to_datetime(snapshots["date"])
    return snapshots[(dates >= start) & ((dates.dt.month - months_later) % 3 == 0)]


def yearly_return(values, start=None, end=None):
    values = values.loc[start:end].dropna()
    years = (values.index[-1] - values.index[0]).days / 365.25
    return (values.iloc[-1] / values.iloc[0]) ** (1 / years) - 1


def windows_ahead(values, benchmark, months=36):
    """Share of all stretches of this many months, one starting each month, that ended ahead of the benchmark."""
    monthly = pd.concat([values, benchmark], axis=1).resample("ME").last()
    growth = (monthly / monthly.shift(months)).dropna()
    return (growth.iloc[:, 0] > growth.iloc[:, 1]).mean()


def run_tests(snapshots, prices, coverage, strategies, top_n=20):
    """(values, holdings, results) for every strategy.

    values    daily value of each strategy on the main calendar, of SPY and of the equal-weight index
    holdings  {strategy: {date: tickers}} on the main calendar
    results   one row per portfolio: returns by period, risk, the four checks and "passed"
    """
    start = first_date(coverage)
    stocks = prices.drop(columns=EQUAL_FUND)
    runs = {
        later: backtest.run_backtest(calendar(snapshots, start, later), stocks, strategies, top_n, COST_BPS)
        for later in (0, 1, 2)
    }
    costly = backtest.run_backtest(calendar(snapshots, start), stocks, strategies, top_n, DOUBLE_COST_BPS)
    values, results = runs[0]["values"], runs[0]["metrics"].copy()
    spy = values[backtest.BENCHMARK]
    fund = prices[EQUAL_FUND].reindex(values.index).ffill()
    allowance = yearly_return(values[backtest.UNIVERSE]) - (yearly_return(fund) + EQUAL_FUND_FEE)
    results["allowance"] = allowance
    for name in values:
        results.loc[name, "firstReturn"] = yearly_return(values[name], end=SPLIT)
        results.loc[name, "secondReturn"] = yearly_return(values[name], start=SPLIT)
        if name == backtest.BENCHMARK:
            continue
        results.loc[name, "windowsAhead"] = windows_ahead(values[name], spy)
        results.loc[name, "costlyReturn"] = yearly_return(costly["values"][name])
        others = []
        for later in (1, 2):
            other = runs[later]["values"]
            others.append(yearly_return(other[name]) - yearly_return(other[backtest.BENCHMARK]))
        results.loc[name, "worstOtherGap"] = min(others)
    market = results.loc[backtest.BENCHMARK]
    results["firstPeriod"] = results["firstReturn"] > market["firstReturn"]
    results["secondPeriod"] = results["secondReturn"] > market["secondReturn"]
    results["afterAllowance"] = results["costlyReturn"] - max(allowance, 0) > market["cagr"]
    results["otherMonths"] = results["worstOtherGap"] > 0
    results["passed"] = results[list(CHECKS)].all(axis=1)
    results.loc[[backtest.BENCHMARK, backtest.UNIVERSE], [*CHECKS, "passed"]] = False
    return values, runs[0]["holdings"], results

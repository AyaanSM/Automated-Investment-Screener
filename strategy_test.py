"""Decides which strategies may be described as having beaten the S&P 500. No Streamlit, network or files.

The rules were written down in docs/strategy-test-rules.md before any result was seen, and this file applies them
as written. Each strategy is run by backtest_engine.py on three calendars: trading after each quarter ends, and one
and two months later, because a lead that depends on the month of trading is luck. Strategies that trade every month
wait one and two weeks instead. docs/strategy-test-rules-2.md adds the technical strategies, and -3.md the mixes and a
fifth check on the years before the first test date.
"""

import numpy as np
import pandas as pd

import backtest_engine as backtest
import technical_engine as technical

SPLIT = pd.Timestamp("2018-12-31")  # the first period ends here and the second begins
FEWEST_COVERED = 0.80  # share of index members with usable data at the first test date
COST_BPS, DOUBLE_COST_BPS = 10, 20
EQUAL_FUND = "RSP"  # a real fund that owns the S&P 500 in equal amounts
EQUAL_FUND_FEE = 0.0020
CHECKS = {
    "firstPeriod": "Ahead of SPY in the first period",
    "secondPeriod": "Ahead of SPY in the second period",
    "afterAllowance": "Still ahead with doubled costs, after an allowance for missing companies",
    "otherMonths": "Still ahead when it trades later",
    "earlyYears": "Ahead in the years before, which no earlier test had used",
}
WAITS = (5, 10)  # trading days, for strategies that trade every month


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


def longest_behind(values, benchmark):
    """Months from the furthest lead over the benchmark until the next one, at its longest. A wait that is still going on counts."""
    lead = pd.concat([values, benchmark], axis=1).resample("ME").last().pipe(lambda both: both.iloc[:, 0] / both.iloc[:, 1])
    return int((lead < lead.cummax()).groupby((lead == lead.cummax()).cumsum()).sum().max())


def worst_window(values, benchmark, months=36):
    """Yearly return minus the benchmark's in the stretch of this many months, one starting each month, where that was lowest."""
    monthly = pd.concat([values, benchmark], axis=1).resample("ME").last()
    yearly = (monthly / monthly.shift(months)).dropna() ** (12 / months)
    return (yearly.iloc[:, 0] - yearly.iloc[:, 1]).min()


def with_half_trend(snapshots, prices):
    """The snapshots with each stock's six-month trend on the day, for the strategies that mix it with company figures."""
    parts = []
    for date, rows in snapshots.groupby("date"):
        measured = technical.measure(prices.loc[:date, rows["ticker"].tolist()].iloc[-technical.YEAR - 1:])
        parts.append(rows.assign(halfTrend=measured["halfTrend"].reindex(rows["ticker"]).to_numpy()))
    return pd.concat(parts)


def technical_picks(name, snapshots, prices, start, months_later=0):
    """{date: tickers} for one technical strategy. It chooses among the stocks in snapshots, so it can't see the future."""
    rules = technical.RULES[name]
    monthly = rules["every"] == "month"
    dates = pd.to_datetime(snapshots["date"])
    picks, chosen = {}, None
    for date, rows in snapshots[dates >= start].groupby("date"):
        date = pd.Timestamp(date)
        new_quarter = (date.month - months_later) % 3 == 0
        if not (monthly or new_quarter):
            continue
        # A little over a year is all any rule looks back on.
        past = prices.loc[:date].iloc[-330:]
        if "funds" in rules:
            now = technical.choose_funds(name, past, past["cash"])
        else:
            if new_quarter:
                chosen = technical.rank(technical.measure(past[rows["ticker"].tolist()]), name)[: rules["holds"]]
            now = chosen if not rules.get("brake") or technical.above_average(past[technical.MARKET]) else []
        # Between quarters nothing is traded unless the choice changed.
        if new_quarter or now != picks[max(picks)]:
            picks[date] = now
    return picks


def run_tests(snapshots, prices, coverage, strategies, top_n=20):
    """(values, holdings, results) for every strategy: those passed in and the technical ones.

    values    daily value of each strategy on the main calendar, of SPY and of the equal-weight index
    holdings  {strategy: {date: tickers}} on the main calendar
    results   one row per portfolio: returns by period, risk, the five checks and "passed"
    prices needs the funds in technical_engine.FUNDS too, and a year of prices before the first snapshot.
    A strategy that is a blend of others comes after them, also when they are technical.
    """
    start = first_date(coverage)
    dates = pd.to_datetime(snapshots["date"])
    earliest = dates[dates.dt.month % 3 == 0].min()
    snapshots = with_half_trend(snapshots, prices)
    blends = {name: rules for name, rules in strategies.items() if "blend" in rules}
    strategies = {name: rules for name, rules in strategies.items() if name not in blends}
    stocks = prices.drop(columns=EQUAL_FUND)
    monthly = [name for name, rules in technical.RULES.items() if rules["every"] == "month"]
    funds_only = [name for name, rules in technical.RULES.items() if "funds" in rules]

    def with_technical(later, names, start=start):
        return {
            name: {
                "picks": technical_picks(name, snapshots, prices, start, later),
                "max_weight": 1.0 if name in funds_only else backtest.MAX_WEIGHT,
            } for name in names
        }

    def run(later, chosen, cost=COST_BPS, wait=0, start=start):
        return backtest.run_backtest(calendar(snapshots, start, later), stocks, chosen, top_n, cost, wait)

    quarterly = [name for name in technical.RULES if name not in monthly]
    everything = strategies | with_technical(0, technical.RULES) | blends
    main = run(0, everything)
    # The same choices again, so they needn't be worked out twice.
    chosen = {
        name: {"picks": picks, "max_weight": everything[name].get("max_weight", backtest.MAX_WEIGHT)}
        for name, picks in main["holdings"].items()
    }
    costly = run(0, chosen, DOUBLE_COST_BPS)
    later_runs = [run(later, strategies | with_technical(later, quarterly) | blends) for later in (1, 2)]
    waiting_runs = [run(0, {name: chosen[name] for name in monthly}, wait=days) for days in WAITS]

    long = run(0, strategies | with_technical(0, technical.RULES, earliest) | blends, start=earliest)

    values, results = main["values"], main["metrics"].copy()
    spy = values[backtest.BENCHMARK]
    fund = prices[EQUAL_FUND].reindex(values.index).ffill()
    allowance = yearly_return(values[backtest.UNIVERSE]) - (yearly_return(fund) + EQUAL_FUND_FEE)
    results["allowance"] = allowance
    results.loc[funds_only, "allowance"] = 0.0  # funds are not missing any companies
    for name in values:
        results.loc[name, "firstReturn"] = yearly_return(values[name], end=SPLIT)
        results.loc[name, "secondReturn"] = yearly_return(values[name], start=SPLIT)
        if name == backtest.BENCHMARK:
            continue
        results.loc[name, "windowsAhead"] = windows_ahead(values[name], spy)
        results.loc[name, "costlyReturn"] = yearly_return(costly["values"][name])
        others = [run["values"] for run in (waiting_runs if name in monthly else later_runs)]
        results.loc[name, "worstOtherGap"] = min(
            yearly_return(other[name]) - yearly_return(other[backtest.BENCHMARK]) for other in others
        )
    early = long["values"].loc[:start]
    early_fund = prices[EQUAL_FUND].reindex(early.index).ffill()
    results["earlyReturn"] = pd.Series({name: yearly_return(early[name]) for name in early})
    early_allowance = results.loc[backtest.UNIVERSE, "earlyReturn"] - (yearly_return(early_fund) + EQUAL_FUND_FEE)
    results["earlyAllowance"] = early_allowance
    results.loc[funds_only, "earlyAllowance"] = 0.0
    for column, name in {"cagr": "longReturn", "sharpe": "longSharpe", "maxDrawdown": "longDrawdown", "tStatVsSPY": "longTStat"}.items():
        results[name] = long["metrics"][column]
    for name in results.index.drop(backtest.BENCHMARK):
        both = long["values"][name], long["values"][backtest.BENCHMARK]
        results.loc[name, "longestBehind"], results.loc[name, "worstThreeYears"] = longest_behind(*both), worst_window(*both)
    market = results.loc[backtest.BENCHMARK]
    results["firstPeriod"] = results["firstReturn"] > market["firstReturn"]
    results["secondPeriod"] = results["secondReturn"] > market["secondReturn"]
    results["afterAllowance"] = results["costlyReturn"] - results["allowance"].clip(lower=0) > market["cagr"]
    results["otherMonths"] = results["worstOtherGap"] > 0
    results["earlyYears"] = results["earlyReturn"] - results["earlyAllowance"].clip(lower=0) > market["earlyReturn"]
    results.loc[~results.index.isin(funds_only), "earlyYears"] &= results["earlyReturn"] > results.loc[backtest.UNIVERSE, "earlyReturn"]
    results["passed"] = results[list(CHECKS)].all(axis=1)
    results.loc[[backtest.BENCHMARK, backtest.UNIVERSE], [*CHECKS, "passed"]] = False
    return values, main["holdings"], results


def best_first(results):
    """Strategy names of one kind in the order of docs/strategy-test-rules-3.md: most checks passed, then the Sharpe ratio since 2011."""
    count = results[list(CHECKS)].astype(int).sum(axis=1)
    return results.assign(count=count).sort_values(["count", "longSharpe"], ascending=False).index.tolist()

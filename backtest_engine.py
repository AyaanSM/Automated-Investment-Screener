"""Backtest math. No Streamlit, no network and no file access, so Stage 2 can import it as is.

The strategies are scored and filtered by screener_engine, the same code the live screener uses.

How a test runs
- On each rebalance date the presets are applied to fundamentals already filed by that date.
- Trades happen at the NEXT trading day's close, because the signal uses that day's close.
- The top stocks are held in equal amounts until the next rebalance. No stock gets more than
  MAX_WEIGHT; when too few pass, the rest sits in Treasury bills.
- Each trade costs cost_bps of the amount traded. Taxes are not modeled.

Limits a reader must know (the app shows these too)
- Survivorship: companies that were bought or went bankrupt have no free price history, so they
  are missing. coverage() reports how many. The equal-weight benchmark has the same gap, which
  makes it the fairer comparison than SPY.
- The presets were designed recently, with knowledge of how these years went.
- A few years is a small sample. active_t_stat shows whether a gap could easily be luck.
"""

import numpy as np
import pandas as pd

import screener_engine as screener

TRADING_DAYS = 252
MAX_WEIGHT = 0.10
BENCHMARK = "SPY"
UNIVERSE = "Equal-weight S&P 500"


def pick_stocks(snapshot, filters, weights, top_n, rank_by=None, shortlist=None):
    """Tickers a strategy would have chosen from one date's snapshot, best first."""
    # Past analyst forecasts are not free, so trailing P/E stands in for forward P/E.
    # Every row is a company that was in the S&P 500 on the date.
    data = snapshot.assign(forwardPE=snapshot["trailingPE"], pegRatio=np.nan, indexes="S&P 500")
    return screener.run_strategy(data, filters, weights, rank_by, shortlist)["ticker"].head(top_n).tolist()


def simulate(picks_by_date, prices, cash_returns, cost_bps=10, max_weight=MAX_WEIGHT, wait=0):
    """Daily portfolio value (starting at 1.0) and the share of the portfolio traded each time.

    picks_by_date maps each signal date to a list of tickers, where one named twice gets twice the money.
    prices are total-return closes.
    wait trades that many days later than the day after the signal.
    """
    days = prices.index
    trades = {}
    for date, picks in sorted(picks_by_date.items()):
        position = days.searchsorted(pd.Timestamp(date), side="right") + wait
        if position < len(days):
            trades[position] = picks
    starts = sorted(trades)
    if not starts:
        raise ValueError("No rebalance date falls inside the price history.")

    cash_growth = (1 + cash_returns.reindex(days).fillna(0)).cumprod()
    value, weights = 1.0, pd.Series(dtype=float)
    pieces, turnover = [], {}
    for start, stop in zip(starts, [*starts[1:], len(days) - 1]):
        window = prices.iloc[start : stop + 1]
        # A stock with no price on the trading day cannot be bought.
        held = [t for t in trades[start] if t in window and pd.notna(window[t].iloc[0])]
        share = min(1 / len(held), max_weight) if held else 0.0
        target = pd.Series(share, index=held, dtype=float).groupby(level=0, sort=False).sum()
        held = target.index.tolist()
        traded = target.sub(weights, fill_value=0).abs().sum()
        turnover[days[start]] = traded
        value *= 1 - traded * cost_bps / 10_000

        # If a price series ends mid-period, its last price is kept until the next rebalance.
        growth = window[held].ffill() / window[held].iloc[0]
        cash = (1 - target.sum()) * cash_growth.iloc[start : stop + 1] / cash_growth.iloc[start]
        parts = growth * target
        total = parts.sum(axis=1) + cash
        pieces.append((total * value).iloc[0 if not pieces else 1 :])
        weights = parts.iloc[-1] / total.iloc[-1]
        value *= total.iloc[-1]
    return pd.concat(pieces), pd.Series(turnover)


def drawdown(values):
    """Loss from the highest value so far, as a negative decimal."""
    return values / values.cummax() - 1


def performance(values, cash_returns):
    """Headline numbers for one daily value series."""
    returns = values.pct_change().dropna()
    excess = returns - cash_returns.reindex(returns.index).fillna(0)
    years = (values.index[-1] - values.index[0]).days / 365.25
    return {
        "cagr": (values.iloc[-1] / values.iloc[0]) ** (1 / years) - 1,
        "volatility": returns.std() * np.sqrt(TRADING_DAYS),
        "sharpe": excess.mean() / excess.std() * np.sqrt(TRADING_DAYS),
        "maxDrawdown": drawdown(values).min(),
        "growthOf1": values.iloc[-1] / values.iloc[0],
    }


def active_t_stat(values, benchmark):
    """t-statistic of monthly log returns minus the benchmark's. Within about +/-2, luck fits too.

    Log returns give the t-statistic the same sign as the gap in yearly compound return.
    """
    both = np.log(pd.concat([values, benchmark], axis=1))
    # The starting day is added so that the first month counts too.
    monthly = pd.concat([both.iloc[[0]], both.resample("ME").last()]).diff().dropna()
    gap = monthly.iloc[:, 0] - monthly.iloc[:, 1]
    return gap.mean() / (gap.std() / np.sqrt(len(gap)))


def run_backtest(snapshots, prices, strategies, top_n=20, cost_bps=10, wait=0):
    """Test every strategy against SPY and against the equal-weight universe.

    snapshots   one row per rebalance date and stock, from fetch_backtest_data.py
    prices      daily total-return closes with SPY and a "cash" column of daily T-bill returns
    strategies  {name: {"filters": {...}, "weights": (value, quality, growth, risk, trend)}}
                with "rank_by" and "shortlist" as in screener_engine.run_strategy,
                or {name: {"blend": [names]}} for equal parts of strategies that come before it,
                or, when chosen elsewhere, {name: {"picks": {date: tickers}, "max_weight": 1.0}}
    wait        trading days to wait after the day a trade would normally happen

    Returns a dictionary: values (daily, one column each), metrics (one row each), holdings.
    """
    cash = prices["cash"]
    stocks = prices.drop(columns="cash")
    by_date = {pd.Timestamp(date): rows for date, rows in snapshots.groupby("date")}

    values, turnover, holdings = {}, {}, {}
    for name, rules in strategies.items():
        if "picks" in rules:
            holdings[name] = rules["picks"]
        elif "blend" in rules:
            # Every part names the same number of stocks, so putting the lists together gives each part the same money.
            holdings[name] = {date: [t for part in rules["blend"] for t in holdings[part][date]] for date in by_date}
        else:
            holdings[name] = {
                date: pick_stocks(rows, rules["filters"], rules["weights"], top_n, rules.get("rank_by"), rules.get("shortlist"))
                for date, rows in by_date.items()
            }
        values[name], turnover[name] = simulate(
            holdings[name], stocks, cash, cost_bps, rules.get("max_weight", MAX_WEIGHT), wait
        )
    everyone = {date: rows["ticker"].tolist() for date, rows in by_date.items()}
    values[UNIVERSE], turnover[UNIVERSE] = simulate(everyone, stocks, cash, cost_bps, 1.0, wait)
    values = pd.DataFrame(values)
    spy = stocks[BENCHMARK].reindex(values.index).ffill()
    values[BENCHMARK] = spy / spy.iloc[0]

    metrics = pd.DataFrame({name: performance(values[name], cash) for name in values}).T
    for name in values:
        if name != BENCHMARK:
            metrics.loc[name, "tStatVsSPY"] = active_t_stat(values[name], values[BENCHMARK])
        if name not in (BENCHMARK, UNIVERSE):
            metrics.loc[name, "tStatVsUniverse"] = active_t_stat(values[name], values[UNIVERSE])
            metrics.loc[name, "avgHoldings"] = np.mean([len(p) for p in holdings[name].values()])
        if name in turnover:
            # Leave out the first purchase. Halved, so 1.0 means the whole portfolio was replaced.
            yearly = turnover[name].iloc[1:].mean() / 2 * len(turnover[name]) / (
                (values.index[-1] - values.index[0]).days / 365.25
            )
            metrics.loc[name, "turnover"] = yearly
    return {"values": values, "metrics": metrics, "holdings": holdings}

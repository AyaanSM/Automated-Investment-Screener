"""Price measures for every stock at once, and the health of the market as a whole.

Pure logic: no Streamlit, no network and no file access. Prices are daily adjusted closes, one column
per ticker, so highs and lows are closing prices adjusted for dividends, not the intraday extremes a
broker shows.
"""

import numpy as np
import pandas as pd

from screener_engine import rank_against

WEEK, MONTH, QUARTER, HALF, YEAR = 5, 21, 63, 126, 252
BIG_MOVE = 0.04  # a one-day move that usually takes heavy buying or selling
RSI_DAYS = 14
MIN_YEAR = 240  # trading days needed before a year's high, low or return is reported
SHORT_AVERAGES = (20, 50, 200)


def _return_over(prices, days):
    """Return over the last `days` trading days, NaN for a stock without prices that far back."""
    if len(prices) <= days:
        days = len(prices) - 1
        if days < MIN_YEAR:
            return pd.Series(np.nan, index=prices.columns)
    return prices.iloc[-1] / prices.iloc[-1 - days] - 1


def relative_strength_index(prices, days=RSI_DAYS):
    """Wilder's RSI for the last day: 0 to 100, high after steady gains and low after steady losses."""
    moves = prices.diff().iloc[1:]
    smooth = {"alpha": 1 / days, "min_periods": days, "adjust": False}
    gains = moves.clip(lower=0).ewm(**smooth).mean().iloc[-1]
    losses = (-moves.clip(upper=0)).ewm(**smooth).mean().iloc[-1]
    return 100 * gains / (gains + losses).where(lambda total: total > 0)


def _days_since(happened):
    """Trading days since each column was last True. 0 means the last day, NaN means never."""
    position = np.where(happened.any(), happened.iloc[::-1].to_numpy().argmax(axis=0), np.nan)
    return pd.Series(position, index=happened.columns, dtype=float)


def measure(prices, market, core=None):
    """One row per ticker. market is the benchmark's closes. All returns are decimals.

    core is the tickers that strength is ranked against. Without it, every stock counts.
    """
    if market.notna().any():  # start both on the same day, so returns against the market cover the same dates
        prices = prices[prices.index >= market.first_valid_index()]
    prices = prices.ffill(limit=5).copy()  # in one block, which is many times faster with thousands of columns
    last = prices.iloc[-1]
    year = prices.iloc[-YEAR:]
    long_enough = year.count() >= MIN_YEAR
    returns = prices.pct_change(fill_method=None)
    average50, average200 = (prices.rolling(days).mean() for days in (50, 200))
    above, known = average50 > average200, average200.notna()
    crossed = above.ne(above.shift(fill_value=False)) & known & known.shift(fill_value=False)
    out = pd.DataFrame({
        "return1d": _return_over(prices, 1), "return1w": _return_over(prices, WEEK),
        "return1m": _return_over(prices, MONTH), "return3m": _return_over(prices, QUARTER),
        "return6m": _return_over(prices, HALF), "return1y": _return_over(prices, YEAR),
        "belowHigh": 1 - last / year.max(), "aboveLow": last / year.min() - 1,
        "sinceHigh": _days_since(year.eq(year.max())),
        "sinceLow": _days_since(year.eq(year.min())),
        "overAverage50": last / average50.iloc[-1] - 1, "overAverage200": last / average200.iloc[-1] - 1,
        "average50Over200": average50.iloc[-1] / average200.iloc[-1] - 1,
        "average200Slope": average200.iloc[-1] / average200.iloc[-1 - MONTH] - 1 if len(prices) > MONTH else np.nan,
        "sinceGoldenCross": _days_since(crossed & above),
        "sinceDeathCross": _days_since(crossed & ~above),
        "rsi": relative_strength_index(prices),
        "volatility": returns.iloc[-YEAR:].std() * YEAR ** 0.5,
    })
    for name in ("belowHigh", "aboveLow", "sinceHigh", "sinceLow", "return1y"):
        out[name] = out[name].where(long_enough)
    out["volatility"] = out["volatility"].where(returns.count() >= QUARTER)

    market = market.reindex(prices.index).ffill().to_frame("market")
    for name, days in (("3m", QUARTER), ("6m", HALF), ("1y", YEAR)):
        out[f"vsMarket{name}"] = out[f"return{name}"] - _return_over(market, days).iloc[0]
    # Strength: how the stock's returns rank among the core, with the latest quarter counting double.
    blend = 2 * out["return3m"] + out["return6m"] + out["return1y"]
    out["strength"] = rank_against(blend, blend.index.isin(blend.index if core is None else core)) * 100
    out.index.name = "ticker"
    return out


def add_sector_gap(signals, sectors, core=None):
    """Return minus the median return of the core stocks in the stock's own sector."""
    out = signals.copy()
    sectors = sectors.reindex(out.index)
    counted = out.index.isin(out.index if core is None else core)
    for name in ("3m", "1y"):
        medians = out[counted].groupby(sectors[counted])[f"return{name}"].median()
        out[f"vsSector{name}"] = out[f"return{name}"] - sectors.map(medians)
    return out


def return_since(prices, dates):
    """Return from the last close before each ticker's date to the latest close."""
    dates = pd.to_datetime(dates[dates.index.isin(prices.columns)].dropna())
    values = prices[dates.index].to_numpy(dtype=float)
    if not values.size:
        return pd.Series(dtype=float)
    # For each day, the row of the last close up to then, or -1 before a stock's first one
    rows = np.maximum.accumulate(np.where(np.isnan(values), -1, np.arange(len(values))[:, None]), axis=0)
    first, column = prices.index.searchsorted(dates.to_numpy()), np.arange(len(dates))  # the first day from the date on
    before, last = np.where(first > 0, rows[np.maximum(first - 1, 0), column], -1), rows[-1]
    known = (before >= 0) & (last >= first)
    return pd.Series(values[last, column] / values[before, column] - 1, index=dates.index, dtype=float)[known]


def over_old_high(monthly, last):
    """Distance of the latest close from the best month-end of the 3 years before the last quarter.

    monthly holds month-end adjusted closes and last the latest daily ones.
    """
    monthly = monthly.reindex(columns=last.index)
    now = monthly.index.max()
    window = monthly[(monthly.index > now - pd.DateOffset(months=39)) & (monthly.index <= now - pd.DateOffset(months=3))]
    return (last / window.max() - 1).where(window.count() >= 35).rename("overOldHigh")


# ---------------------------------------------------------------- the whole market


def breadth(prices):
    """How many stocks take part in the market's moves, one row per day.

    Feed it more history than you want to show: the first 200 days have no 200-day average yet, and
    yearly highs need a year.
    """
    prices = prices.ffill(limit=5)
    moves = prices.pct_change(fill_method=None)
    out = pd.DataFrame(index=prices.index)
    for days in SHORT_AVERAGES:
        average = prices.rolling(days).mean()
        known = average.notna().sum(axis=1)
        out[f"above{days}"] = (prices > average).sum(axis=1) / known.where(known > 0)
    out["up4"] = moves.ge(BIG_MOVE).sum(axis=1)
    out["down4"] = moves.le(-BIG_MOVE).sum(axis=1)
    window = prices.rolling(YEAR, min_periods=MIN_YEAR)
    out["highs"] = prices.ge(window.max()).where(window.count() >= MIN_YEAR).sum(axis=1)
    out["lows"] = prices.le(window.min()).where(window.count() >= MIN_YEAR).sum(axis=1)
    out["stocks"] = prices.notna().sum(axis=1)
    return out


def group_strength(table, by, least=5):
    """Medians per sector or industry. table has the scan columns. Small groups are left out."""
    grouped = table.groupby(by)
    out = pd.DataFrame({
        "stocks": grouped.size(),
        "strength": grouped["strength"].median(),
        **{name: grouped[name].median() for name in ("return1w", "return1m", "return3m", "return6m", "return1y")},
        "above200": grouped["overAverage200"].apply(lambda over: over.gt(0).sum() / max(over.notna().sum(), 1)),
        "revenueGrowth": grouped["quarterSalesGrowth"].median(),
        "incomeGrowth": grouped["quarterIncomeGrowth"].median(),
        "forwardPE": grouped["forwardPE"].apply(lambda pe: pe[pe > 0].median()),
    })
    return out[out["stocks"] >= least].sort_values("strength", ascending=False)


# ---------------------------------------------------------------- comparing and custom indexes


def growth_of_100(prices):
    """Each column rebased to 100 on the first day that every column has a price."""
    shared = prices.ffill(limit=5).dropna()
    return shared / shared.iloc[0] * 100 if len(shared) else shared


def build_index(prices, weights):
    """Value of 100 split by the weights on the first shared day, then left alone."""
    held = growth_of_100(prices[list(weights.index)])
    return held @ (weights / weights.sum())


def performance(values, per_year=YEAR):
    """Total return, volatility and worst fall for each column of values."""
    returns = values.pct_change(fill_method=None)
    return pd.DataFrame({
        "return": values.iloc[-1] / values.iloc[0] - 1,
        "volatility": returns.std() * per_year ** 0.5,
        "worstFall": (values / values.cummax() - 1).min(),
    })


def yearly_table(monthly):
    """Return for each calendar year, from month-end closes. The current year runs to the last month-end."""
    ends = monthly.ffill().groupby(monthly.index.year).last()
    out = ends.pct_change(fill_method=None).iloc[1:]
    return out.where(ends.shift().iloc[1:].notna())

"""Price bars for the Charts page: weekly bars, moving averages and RSI over time.

Pure logic: no Streamlit, no network and no file access. Bars have the columns open, high, low, close and
volume, one row per trading day, adjusted for splits and dividends.
"""

import pandas as pd

AVERAGES = {"Day": (20, 50, 200), "Week": (10, 40)}  # 10 and 40 weeks are about 50 and 200 days
RSI_BARS = 14


def weekly(bars):
    """One bar per calendar week, dated by its last trading day. The last week may be unfinished."""
    week = bars.index.to_period("W-FRI")
    out = bars.groupby(week).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    out.index = pd.DatetimeIndex(bars.index.to_series().groupby(week).last().to_numpy(), name=bars.index.name)
    return out


def average(closes, count):
    """Mean of the last `count` closes. Blank until there are enough of them."""
    return closes.rolling(count).mean()


def rsi(closes, count=RSI_BARS):
    """Wilder's RSI for every bar: 0 to 100, high after steady gains."""
    moves = closes.diff()
    smooth = {"alpha": 1 / count, "min_periods": count, "adjust": False}
    gains = moves.clip(lower=0).iloc[1:].ewm(**smooth).mean()
    losses = (-moves.clip(upper=0)).iloc[1:].ewm(**smooth).mean()
    total = gains + losses
    return (100 * gains / total.where(total > 0)).reindex(closes.index)


def missing_days(dates):
    """Weekdays without a bar, such as holidays, so that a chart can close the gap."""
    return pd.bdate_range(dates.min(), dates.max()).difference(dates)


def describe(closes):
    """What the last close looks like against the past year, as plain facts."""
    last, year = closes.iloc[-1], closes.iloc[-252:]
    facts = {"last": last, "belowHigh": 1 - last / year.max(), "aboveLow": last / year.min() - 1, "fullYear": len(closes) >= 240}
    for count in (50, 200):
        level = average(closes, count).iloc[-1]
        facts[f"over{count}"] = last / level - 1 if pd.notna(level) else None
    return facts

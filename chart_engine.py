"""Plain facts about a price: its moving averages and how far it is from its high.

The Charts page draws its own indicators, in chart_tool/indicators.js.

Pure logic: no Streamlit, no network and no file access. Bars have the columns open, high, low, close and
volume, one row per trading day, adjusted for splits and dividends.
"""

import pandas as pd

def average(closes, count):
    """Mean of the last `count` closes. Blank until there are enough of them."""
    return closes.rolling(count).mean()


def describe(closes):
    """What the last close looks like against the past year, as plain facts."""
    last, year = closes.iloc[-1], closes.iloc[-252:]
    facts = {"last": last, "belowHigh": 1 - last / year.max(), "aboveLow": last / year.min() - 1, "fullYear": len(closes) >= 240}
    for count in (50, 200):
        level = average(closes, count).iloc[-1]
        facts[f"over{count}"] = last / level - 1 if pd.notna(level) else None
    return facts

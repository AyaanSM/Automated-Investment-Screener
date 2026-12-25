"""What each market did over a day, a month and a year, from the daily bars behind the charts."""

import pandas as pd
import streamlit as st

import countries
import tool_data as data

STALE = pd.Timedelta(days=12)  # a market without a close for this long has no recent change to show


def measure(closes, last_day):
    """The last close and the changes up to it, or None. closes has a price per day, and last_day is the newest day of any market."""
    closes = closes.dropna()
    if len(closes) < 2 or closes.index[-1] < last_day - STALE:
        return None
    last, end = closes.iloc[-1], closes.index[-1]

    def since(day):
        before = closes[closes.index <= day]
        # The close has to be from around that day, or the change would cover a longer time than it says
        return float(last / before.iloc[-1] - 1) if len(before) and before.index[-1] >= day - STALE else None

    return {
        "price": float(last), "day": float(last / closes.iloc[-2] - 1), "week": since(end - pd.DateOffset(weeks=1)), "month": since(end - pd.DateOffset(months=1)),
        "year_to_date": since(pd.Timestamp(end.year - 1, 12, 31)), "year": since(end - pd.DateOffset(years=1)),
    }


def changes(symbol):
    """Changes up to the last close, or None for a market without recent prices. Funds count the payouts they made."""
    return _changes(symbol, data.bars_version())


@st.cache_data(show_spinner=False, ttl="30m", max_entries=400)
def _changes(symbol, version):
    bars, market = data.load_bars(symbol), data.load_bars(countries.US.benchmark)
    return measure(bars["close"].iloc[-400:], market.index[-1]) if len(bars) and len(market) else None


def against(first, second, years=3):
    """How a first fund grew compared with a second one, starting at 1."""
    return _against(first, second, years, data.bars_version())


@st.cache_data(show_spinner=False, ttl="30m", max_entries=20)
def _against(first, second, years, version):
    both = pd.concat([data.load_bars(first).get("close"), data.load_bars(second).get("close")], axis=1, keys=["first", "second"]).dropna()
    both = both[both.index >= both.index[-1] - pd.DateOffset(years=years)] if len(both) else both
    return (both["first"] / both["second"]) / (both["first"] / both["second"]).iloc[0] if len(both) else pd.Series(dtype=float)

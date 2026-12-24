"""Trading volume, opening gaps and breakouts for one stock, from its daily history.

Pure logic: no Streamlit, no network and no file access. Volume counts shares and is adjusted for splits
by the source. "Highest in five years" means just that: older records aren't looked at.
"""

import numpy as np
import pandas as pd

WEEK, MONTH, QUARTER = 5, 21, 63
BIG_MOVE = 0.04    # a one-day rise that usually takes heavy buying
HEAVY = 1.5        # shares traded against the 50-day average before that day
RECENT = 10        # trading days in which a big day still counts as new
MIN_HISTORY = 252  # trading days needed before a volume record means anything

COLUMNS = [
    "date", "openGap", "dayVolume", "weekVolumeRecord", "monthVolumeRecord", "bigUpDays", "bigDownDays",
    "upVolumeShare", "highestInDays", "volumeTrend", "daysMeasured",
]


def measure(daily):
    """One stock's signals as a dictionary, or None without enough prices. daily has Open, Close and Volume.

    openGap            opening price against the close before it
    dayVolume          the last day's shares against the 50 days before it (1 is normal)
    weekVolumeRecord   the last 5 days' volume against the busiest earlier 5 days (1 or more is a record)
    monthVolumeRecord  the same for 21 days
    bigUpDays          of the last 10 days, those up 4% or more on at least 1.5 times the usual volume
    bigDownDays        the same for falls
    upVolumeShare      share of the last 50 days' volume that traded on days when the price rose
    highestInDays      trading days since it last closed higher. The whole history if it never did
    volumeTrend        last 21 days' average volume against the 63 days before them
    """
    daily = daily.dropna(subset=["Close"])
    if len(daily) <= MONTH:
        return None
    close, volume = daily["Close"], daily["Volume"].astype(float)
    moves = close.pct_change(fill_method=None)
    usual = volume.rolling(50, min_periods=MONTH).mean().shift()
    heavy = volume / usual.where(usual > 0)

    def record(days):
        totals = volume.rolling(days).sum()
        earlier = totals.iloc[:-days].max()  # leaves out windows that share a day with the latest one
        return totals.iloc[-1] / earlier if len(daily) >= MIN_HISTORY and earlier > 0 else np.nan

    last = slice(-RECENT, None)
    window, rose = volume.iloc[-50:], moves.iloc[-50:] > 0
    higher = np.flatnonzero(close.to_numpy()[:-1] > close.iloc[-1])
    before = volume.iloc[-MONTH - QUARTER:-MONTH].mean()
    return {
        "date": daily.index[-1].strftime("%Y-%m-%d"),
        "openGap": daily["Open"].iloc[-1] / close.iloc[-2] - 1,
        "dayVolume": heavy.iloc[-1],
        "weekVolumeRecord": record(WEEK),
        "monthVolumeRecord": record(MONTH),
        "bigUpDays": int((moves.iloc[last].ge(BIG_MOVE) & heavy.iloc[last].ge(HEAVY)).sum()),
        "bigDownDays": int((moves.iloc[last].le(-BIG_MOVE) & heavy.iloc[last].ge(HEAVY)).sum()),
        "upVolumeShare": window[rose].sum() / window.sum() if window.sum() > 0 else np.nan,
        "highestInDays": len(daily) - 1 - int(higher[-1]) if len(higher) else len(daily) - 1,
        "volumeTrend": volume.iloc[-MONTH:].mean() / before if before > 0 else np.nan,
        "daysMeasured": len(daily),
    }


def measure_all(histories):
    """One row per ticker from {ticker: daily history}."""
    rows = {ticker: found for ticker, daily in histories.items() if (found := measure(daily))}
    out = pd.DataFrame.from_dict(rows, orient="index", columns=COLUMNS)
    out.index.name = "ticker"
    return out

"""How analysts moved their profit forecasts over the past 90 days. No Streamlit, no network and no file access.

The number is about the next twelve months, a mix of two fiscal years by how much of the first is left. This year's
forecast alone would say little in December, when most of the year has been reported.

Both ends of a change come from the same series at Yahoo (epsTrend). Its other average, the one on the stock page, is
counted in another way: Reliance stood at 68 there and at 38 here on 2026-12-26, so mixing the two makes up changes.

Limits: Yahoo keeps no history past 90 days, so whether such a change says anything about later returns can't be tested here.
A blank means that a change would mislead: no forecast 90 days ago, a loss expected then, or a profit close to zero, where a
few cents are a change of hundreds of percent.
"""

import numpy as np
import pandas as pd

COLUMNS = ["ticker", "thisEnd", "thisNow", "this90", "thisAnalysts", "thisRaised", "thisCut", "nextNow", "next90", "nextAnalysts", "nextRaised", "nextCut"]
LEAST_PROFIT = 0.005  # of the share price
STALE = 100  # days since the end of the year they forecast. Yahoo has stopped following such a company


def measure(table, prices, today):
    """{forecastChange, forecastAnalysts, analystsRaising, analystsCutting} per ticker. prices is each ticker's newest one.

    The analysts are those of the fiscal year that weighs most. forecastChange stops at -1, which means that a loss is now expected.
    """
    names = ["forecastChange", "forecastAnalysts", "analystsRaising", "analystsCutting"]
    if table.empty:
        return pd.DataFrame(columns=names, dtype=float)
    table = table.drop_duplicates("ticker").set_index("ticker")
    left = (pd.to_datetime(table["thisEnd"], errors="coerce") - pd.Timestamp(today)).dt.days
    table, left = table[left >= -STALE], left[left >= -STALE]
    share = (left / 365.25).clip(0, 1)

    def mixed(this, following):
        return (table[this] * share).where(share > 0, 0) + (table[following] * (1 - share)).where(share < 1, 0)

    now, before = mixed("thisNow", "nextNow"), mixed("this90", "next90")
    known = before > LEAST_PROFIT * prices.reindex(table.index)
    out = pd.DataFrame({"forecastChange": (now / before - 1).where(known).clip(lower=-1)})
    for name, part in zip(names[1:], ("Analysts", "Raised", "Cut")):
        out[name] = np.where(share >= 0.5, table[f"this{part}"], table[f"next{part}"]).astype(float)
    return out

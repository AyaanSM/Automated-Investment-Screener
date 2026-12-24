"""How newly listed companies have done since their first day.

Pure logic: no Streamlit, no network and no file access. Returns start at the first day's close, because the
offer price isn't in the data. Someone who got shares in the offering usually did better than this.
"""

import pandas as pd

NEAR_HIGH = 0.10
FELL_HARD = -0.40
SETTLED_DAYS = 20  # trading days before a return says much
FILTERS = ("All", "Above first day", "Beating SPY", "Near their high", "Fell hard", "Largest")
LARGE = 10e9


def measure(listings, market):
    """Adds returns to the listings. market is SPY's daily closes."""
    out = listings.copy()
    out["listed"] = pd.to_datetime(out["listed"])
    out["sinceFirst"] = out["lastClose"] / out["firstClose"] - 1
    out["belowHigh"] = 1 - out["lastClose"] / out["highestClose"]
    market = market.dropna()
    start = pd.Series(market.asof(out["listed"]).to_numpy(), index=out.index)  # the close on that day or the last before it
    out["market"] = market.iloc[-1] / start - 1
    out["vsMarket"] = out["sinceFirst"] - out["market"]
    return out


def pick(table, name):
    if name == "Above first day":
        return table[table["sinceFirst"] > 0].sort_values("sinceFirst", ascending=False)
    if name == "Beating SPY":
        return table[table["vsMarket"] > 0].sort_values("vsMarket", ascending=False)
    if name == "Near their high":
        return table[(table["belowHigh"] <= NEAR_HIGH) & (table["days"] >= SETTLED_DAYS)].sort_values("belowHigh")
    if name == "Fell hard":
        return table[table["sinceFirst"] <= FELL_HARD].sort_values("sinceFirst")
    if name == "Largest":
        return table[table["marketCap"] >= LARGE].sort_values("marketCap", ascending=False)
    return table.sort_values("listed", ascending=False)


def summary(table):
    """The typical result, using only companies that have traded for about a month."""
    settled = table[(table["days"] >= SETTLED_DAYS) & table["vsMarket"].notna()]
    if settled.empty:
        return None
    return {
        "count": len(settled), "median": settled["sinceFirst"].median(),
        "ahead": int((settled["vsMarket"] > 0).sum()), "marketMedian": settled["market"].median(),
    }

"""The math behind one stock's page. No Streamlit, no network and no file access.

Everything here explains numbers that screener_engine.py already produced, using its own functions,
so the page can never disagree with the leaderboard.
"""

import numpy as np
import pandas as pd

import screener_engine as engine

STRONG, WEAK = 70, 30  # pillar scores that count as a strength or a weakness
MIN_YEARS = 3  # fewest years that make a trend
LATE_START = 10  # days; prices that begin later than this belong to a recent listing


def explain_score(stocks, ticker, weights):
    """(pillars, metrics) for one stock, ranked against every row of stocks.

    pillars: score, weight and points per pillar. The points add up to the composite score.
    metrics: value, percentile (NaN when the value is missing, which scores a neutral 50) and the
    median of the stock's sector.
    """
    # Same step as compute_composite_score, but unrounded, so the parts add up.
    ranks = engine.metric_percentiles(stocks)
    values = stocks.assign(fcfYield=engine.fcf_yield(stocks))
    chosen = stocks["ticker"].eq(ticker)
    peers = values[values["sector"].eq(values.loc[chosen, "sector"].iloc[0])]

    pillars, metrics = [], []
    for (pillar, parts), weight in zip(engine.PILLAR_METRICS.items(), engine.normalize_weights(*weights)):
        score = 0.0
        for name, count in parts.items():
            rank = float(ranks.loc[chosen, name].iloc[0])
            value = values.loc[chosen, name].iloc[0]
            score += rank * count / sum(parts.values())
            metrics.append({
                "pillar": pillar, "metric": name, "value": value,
                "percentile": rank if pd.notna(value) else np.nan,
                "sectorMedian": peers[name].median(),
            })
        pillars.append({"pillar": pillar, "score": score, "weight": weight, "points": score * weight})
    return pd.DataFrame(pillars), pd.DataFrame(metrics)


def strengths_and_weaknesses(pillars):
    """Pillars well above and well below the middle, most extreme first."""
    ordered = pillars.sort_values("score", ascending=False)
    strong = ordered.loc[ordered["score"] >= STRONG, "pillar"].tolist()
    weak = ordered.loc[ordered["score"] <= WEAK, "pillar"].tolist()[::-1]
    return strong, weak


def correlations_with(prices, ticker):
    """Correlation of daily returns with every other stock, highest first."""
    if ticker not in prices or prices[ticker].count() <= engine.MIN_RETURN_DAYS:
        return pd.Series(dtype=float)
    returns = prices.pct_change(fill_method=None)
    found = returns.drop(columns=ticker).corrwith(returns[ticker])
    shared = returns.drop(columns=ticker).notna().mul(returns[ticker].notna(), axis=0).sum()
    return found[shared >= engine.MIN_RETURN_DAYS].dropna().sort_values(ascending=False)


def price_change(prices, ticker):
    """(total return over the saved prices, first day if they start late, else None).

    The return is NaN when there are too few days to say anything.
    """
    closes = prices[ticker].dropna() if ticker in prices else pd.Series(dtype=float)
    if len(closes) <= engine.MIN_RETURN_DAYS:
        return np.nan, None
    listed_late = closes.index[0] > prices.index[0] + pd.Timedelta(days=LATE_START)
    return closes.iloc[-1] / closes.iloc[0] - 1, closes.index[0] if listed_late else None


def add_trend_ratios(history):
    """Add free cash flow, margins and return on equity to the yearly figures."""
    out = history.sort_values("fiscalYearEnd").reset_index(drop=True)
    revenue = out["revenue"].where(out["revenue"] > 0)
    equity = out["equity"].where(out["equity"] > 0)
    out["freeCashflow"] = out["operatingCashflow"] - out["capitalSpending"]
    out["operatingMargin"] = out["operatingIncome"] / revenue
    out["netMargin"] = out["netIncome"] / revenue
    # Year-end equity, because the year before the first one shown isn't available to average with.
    out["returnOnEquity"] = out["netIncome"] / equity
    return out


def yearly_growth(history, column):
    """(compound growth per year, number of years), or (NaN, 0) when it can't be measured.

    Growth from or to a loss has no meaning, so both ends must be positive.
    """
    known = history.dropna(subset=[column])
    if len(known) < MIN_YEARS:
        return np.nan, 0
    first, last = known.iloc[0], known.iloc[-1]
    if first[column] <= 0 or last[column] <= 0:
        return np.nan, 0
    days = pd.Timestamp(last["fiscalYearEnd"]) - pd.Timestamp(first["fiscalYearEnd"])
    years = round(days.days / 365.25)
    return (last[column] / first[column]) ** (1 / years) - 1, years

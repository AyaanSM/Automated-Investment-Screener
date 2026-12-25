"""The math behind one stock's page. No Streamlit, no network and no file access.

Everything here explains numbers that screener_engine.py already produced, using its own functions,
so the page can never disagree with the leaderboard.
"""

import numpy as np
import pandas as pd

import screener_engine as engine



def explain_score(stocks, ticker, weights):
    """(pillars, metrics) for one stock, ranked against the core of stocks.

    pillars: score, weight and points per pillar. The points add up to the composite score.
    metrics: value, percentile (NaN when the value is missing, which scores a neutral 50) and the
    median of the core stocks in its sector.
    """
    # Same step as compute_composite_score, but unrounded, so the parts add up.
    ranks = engine.metric_percentiles(stocks)
    values = stocks.assign(fcfYield=engine.fcf_yield(stocks))
    chosen = stocks["ticker"].eq(ticker)
    peers = values[engine.in_core(stocks) & values["sector"].eq(values.loc[chosen, "sector"].iloc[0])]

    pillars, metrics = [], []
    for (pillar, parts), weight in zip(engine.PILLAR_METRICS.items(), engine.normalize_weights(*weights)):
        if not set(parts) <= set(values):
            continue  # the trend is only measured in the tests of strategies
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


def correlations_with(prices, ticker):
    """Correlation of daily returns with every other stock, highest first."""
    if ticker not in prices or prices[ticker].count() <= engine.MIN_RETURN_DAYS:
        return pd.Series(dtype=float)
    returns = prices.pct_change(fill_method=None)
    found = returns.drop(columns=ticker).corrwith(returns[ticker])
    shared = returns.drop(columns=ticker).notna().mul(returns[ticker].notna(), axis=0).sum()
    return found[shared >= engine.MIN_RETURN_DAYS].dropna().sort_values(ascending=False)

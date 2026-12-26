"""Screening math. No Streamlit, no network and no file access, so Stage 2 can import it as is.

Units: returnOnEquity and revenueGrowth are decimals (0.15 = 15%), debtToEquity is a ratio (1.5x).
"""

import numpy as np
import pandas as pd

PILLARS = ("valueScore", "qualityScore", "growthScore", "riskScore", "trendScore")
MIN_RETURN_DAYS = 60  # fewest shared trading days needed to report a correlation
TREND_DAYS, SKIPPED_DAYS = 252, 21  # the past year without its latest month
SHORTEST_TREND = 240  # days of history below which a trend is left blank


FILTERS = ("max_pe", "max_de", "min_roe", "min_rev_growth", "require_positive_fcf", "sp500_only", "core_only")


LISTED = "Listed"  # how tickers.csv marks a company that is on an exchange but not part of the core


def in_core(df):
    """True for each index member and heavily traded stock. A table that doesn't say, such as a test's, is all core."""
    return df["indexes"].ne(LISTED) if "indexes" in df else pd.Series(True, index=df.index)


def in_sp500(df):
    """True for each member of the S&P 500. indexes lists what a stock belongs to, such as "S&P 500; Dow 30"."""
    return df["indexes"].fillna("").map(lambda text: "S&P 500" in text.split("; "))


def check_hard_filters(df, max_pe, max_de, min_roe, min_rev_growth, require_positive_fcf, sp500_only=False, core_only=False):
    """One True/False column per rule that is switched on, named as in FILTERS.

    Pass None for any limit to switch that rule off. min_roe and min_rev_growth are decimals.

    Missing data fails a rule, because it cannot be verified. The one exception is Financials with
    no debt/equity or free cash flow: Yahoo does not report them for most banks, where deposits
    make both figures meaningless.
    """
    checks = pd.DataFrame(index=df.index)
    is_financial = df["sector"].eq("Financials")

    if max_pe is not None:
        # A negative P/E means expected losses, not a cheap stock.
        checks["max_pe"] = df["forwardPE"].gt(0) & df["forwardPE"].le(max_pe)
    if max_de is not None:
        # Negative debt/equity means negative shareholder equity.
        within_limit = df["debtToEquity"].ge(0) & df["debtToEquity"].le(max_de)
        checks["max_de"] = within_limit | (is_financial & df["debtToEquity"].isna())
    if min_roe is not None:
        checks["min_roe"] = df["returnOnEquity"].ge(min_roe)
    if min_rev_growth is not None:
        checks["min_rev_growth"] = df["revenueGrowth"].ge(min_rev_growth)
    if require_positive_fcf:
        checks["require_positive_fcf"] = df["freeCashflow"].gt(0) | (
            is_financial & df["freeCashflow"].isna()
        )
    if sp500_only:
        checks["sp500_only"] = in_sp500(df)
    if core_only:
        checks["core_only"] = in_core(df)
    return checks


def apply_hard_filters(df, max_pe, max_de, min_roe, min_rev_growth, require_positive_fcf, sp500_only=False, core_only=False):
    """Keep only the stocks that pass every rule. See check_hard_filters for the rules."""
    checks = check_hard_filters(df, max_pe, max_de, min_roe, min_rev_growth, require_positive_fcf, sp500_only, core_only)
    return df[checks.all(axis=1)].copy()


def rank_against(values, core):
    """Each value's rank from 0 to 1 among the core ones, where 1 is the highest. Missing values stay missing.

    A stock in the core gets the same rank as in a list of the core alone. Any other stock gets the rank it
    would have if it joined.
    """
    values = values.astype(float)
    known = np.sort(values[core].dropna().to_numpy())
    if not len(known):
        return pd.Series(np.nan, index=values.index)
    below, through = np.searchsorted(known, values, side="left"), np.searchsorted(known, values, side="right")
    # Equal values share the middle of their places, as in pandas. A newcomer adds no place of its own.
    ranks = pd.Series((below + through + 1) / 2 / len(known), index=values.index)
    return ranks.clip(upper=1).where(values.notna())


def _percentile(series, core, higher_is_better=True):
    """Percentile rank from 0 to 100, where 100 is best. Missing values get a neutral 50."""
    values = series.astype(float)
    return rank_against(values if higher_is_better else -values, core).mul(100).fillna(50.0)


def _multiple_percentile(series, core):
    """Rank a valuation multiple: lower is better, but zero or negative counts as the worst."""
    values = series.astype(float)
    return _percentile(values.mask(values <= 0, np.inf), core, higher_is_better=False)


def price_trend(prices):
    """Each stock's return over the past twelve months, leaving out the latest one, as a decimal.

    prices holds daily closes with dividends included. The latest month is left out because short-term
    moves tend to reverse, which is how studies of momentum measure it.
    """
    prices = prices.ffill(limit=5)
    if len(prices) <= SHORTEST_TREND:
        return pd.Series(np.nan, index=prices.columns)
    return prices.iloc[-1 - SKIPPED_DAYS] / prices.iloc[max(-1 - TREND_DAYS, -len(prices))] - 1


def normalize_weights(w_val, w_qual, w_growth, w_risk, w_trend=0):
    """Scale the five weights to sum to 1. All zeros means equal weights."""
    weights = np.array([w_val, w_qual, w_growth, w_risk, w_trend], dtype=float)
    if not np.isfinite(weights).all() or (weights < 0).any():
        raise ValueError("Weights must be zero or positive numbers.")
    if weights.sum() == 0:
        return np.full(len(weights), 1 / len(weights))
    return weights / weights.sum()


# What each pillar is made of, and how much each metric counts within it.
PILLAR_METRICS = {
    "valueScore": {"forwardPE": 1, "pegRatio": 1, "priceToBook": 1, "fcfYield": 1},
    "qualityScore": {"returnOnEquity": 1, "operatingMargins": 1},
    "growthScore": {"revenueGrowth": 1},
    # Beta counts double: it measures how much the stock itself moves.
    "riskScore": {"beta": 2, "debtToEquity": 1},
    "trendScore": {"trend": 1},
}


def fcf_yield(df):
    return df["freeCashflow"] / df["marketCap"].where(df["marketCap"] > 0)


def metric_percentiles(df):
    """Every scored metric as a 0-100 rank against the core stocks passed in, where 100 is best.

    The core is the 1,200 index members and most-traded stocks. Ranking against every listed company instead would
    let thousands of tiny ones, many without profits, decide what a good score is.
    """
    core = in_core(df)
    debt = df["debtToEquity"].mask(df["debtToEquity"] < 0, np.inf)
    return pd.DataFrame({
        "forwardPE": _multiple_percentile(df["forwardPE"], core),
        "pegRatio": _multiple_percentile(df["pegRatio"], core),
        "priceToBook": _multiple_percentile(df["priceToBook"], core),
        "fcfYield": _percentile(fcf_yield(df), core),
        "returnOnEquity": _percentile(df["returnOnEquity"], core),
        "operatingMargins": _percentile(df["operatingMargins"], core),
        "revenueGrowth": _percentile(df["revenueGrowth"], core),
        "beta": _percentile(df["beta"], core, higher_is_better=False),
        "debtToEquity": _percentile(debt, core, higher_is_better=False),
        "trend": _percentile(df["trend"] if "trend" in df else pd.Series(np.nan, index=df.index), core),
    })


def compute_composite_score(df, w_val, w_qual, w_growth, w_risk, w_trend=0):
    """Add five pillar scores and a 0-100 compositeScore, sorted best first.

    Score the full universe first and filter afterwards. Ranks are relative to the core stocks passed in,
    so this keeps a stock's score steady while the filters change.
    """
    out = df.copy()
    ranks = metric_percentiles(out)
    for pillar, metrics in PILLAR_METRICS.items():
        out[pillar] = sum(ranks[name] * count for name, count in metrics.items()) / sum(metrics.values())

    weights = normalize_weights(w_val, w_qual, w_growth, w_risk, w_trend)
    out["compositeScore"] = sum(out[pillar] * w for pillar, w in zip(PILLARS, weights))
    out[[*PILLARS, "compositeScore"]] = out[[*PILLARS, "compositeScore"]].round(1)
    return out.sort_values(
        ["compositeScore", "marketCap"], ascending=False, kind="stable"
    ).reset_index(drop=True)


# The four pillars count the same, so the BullKnight score doesn't depend on the strategy a visitor looked at last.
OFFHERD_WEIGHTS = (25, 25, 25, 25)


def offherd_score(df):
    """Every stock with its one fixed score as compositeScore, sorted best first."""
    return compute_composite_score(df, *OFFHERD_WEIGHTS)


# Strategies that go by one figure instead of the score. True means that the highest number comes first.
# The last five come from technical_engine.measure, joined to the stocks beforehand.
FIGURES = {
    "fcfYield": True, "revenueGrowth": True, "trailingPE": False,
    "yearTrend": True, "halfTrend": True, "smoothTrend": True, "balancedTrend": True, "volatility": False,
}


def rank_by_figure(df, figure):
    """Sort by one figure, kept as rankedBy, and make compositeScore its 0-100 rank. Stocks without it are left out.

    A P/E at or below zero means a loss, so it counts as missing.
    """
    values = fcf_yield(df) if figure == "fcfYield" else df[figure].astype(float)
    if figure == "trailingPE":
        values = values.where(values > 0)
    values = values.dropna().sort_values(ascending=not FIGURES[figure], kind="stable")
    score = _percentile(values, in_core(df).loc[values.index], FIGURES[figure]).round(1)
    return df.loc[values.index].assign(rankedBy=values, compositeScore=score).reset_index(drop=True)


def run_strategy(df, filters, weights, rank_by=None, shortlist=None):
    """The stocks that pass a strategy's rules, best first, from its entry in settings.preset_rules.

    shortlist is (figure, count): only that many of the stocks that pass, the best by the figure, go on to be ranked by
    rank_by. The figure None means the score.
    """
    if filters.get("core_only"):
        df = df[in_core(df)]  # ranks only compare with the core, so nothing changes except the time it takes
    ranked = compute_composite_score(df, *weights)
    if shortlist:
        figure, count = shortlist
        first = rank_by_figure(ranked, figure) if figure else ranked
        ranked = apply_hard_filters(first, **filters).head(count)
    if rank_by:
        ranked = rank_by_figure(ranked, rank_by)
    return apply_hard_filters(ranked, **filters)


def compute_correlation_matrix(prices_df, top_tickers):
    """Pairwise correlation of daily returns. Tickers with too little price history are left out."""
    available = [
        ticker for ticker in top_tickers
        if ticker in prices_df.columns and prices_df[ticker].count() > MIN_RETURN_DAYS
    ]
    returns = prices_df[available].pct_change(fill_method=None)
    return returns.corr(min_periods=MIN_RETURN_DAYS)


def correlation_with(returns, one):
    """(correlation of every column of returns with the series one, days they share), over the days both have.

    The same as DataFrame.corrwith, which takes a second for 5,000 stocks where this takes a twentieth of that.
    """
    values, other = returns.to_numpy(dtype=float), one.reindex(returns.index).to_numpy(dtype=float)[:, None]
    shared = ~np.isnan(values) & ~np.isnan(other)
    days = shared.sum(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        gaps, other_gaps = (np.where(shared, part, 0.0) for part in (values, other))
        gaps -= np.where(shared, gaps.sum(axis=0) / days, 0.0)
        other_gaps -= np.where(shared, other_gaps.sum(axis=0) / days, 0.0)
        found = (gaps * other_gaps).sum(axis=0) / np.sqrt((gaps ** 2).sum(axis=0) * (other_gaps ** 2).sum(axis=0))
    found = np.where((days > 1) & np.isfinite(found), np.clip(found, -1, 1), np.nan)
    return pd.Series(found, index=returns.columns), pd.Series(days, index=returns.columns)


def flag_concentration_risk(corr_matrix, threshold=0.75):
    """List each pair whose correlation is above the threshold, highest first."""
    tickers = list(corr_matrix.columns)
    values = corr_matrix.to_numpy()
    pairs = [
        (tickers[i], tickers[j], float(values[i, j]))
        for i in range(len(tickers))
        for j in range(i + 1, len(tickers))
        if values[i, j] > threshold
    ]
    pairs.sort(key=lambda pair: pair[2], reverse=True)
    return pd.DataFrame(pairs, columns=["ticker_a", "ticker_b", "correlation"])

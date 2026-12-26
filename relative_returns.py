"""How every stock did against SPY, over the same dates, for nine periods from a week to ten years.

Pure logic: no Streamlit, no network and no file access. All returns include dividends. Periods up to a
year use daily closes. Longer ones run from the month-end nearest to that many years ago to the latest
close, and are given as an average per year.

Limits worth knowing:
- Survivorship bias. The stock list is today's, so companies that failed or shrank away are missing. The
  further back a period reaches, the more this flatters the share of stocks that beat SPY.
- A past lead is a description, not a forecast. repeat_rate() measures how often leaders led again.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

import price_signals as signals
from screener_engine import correlation_with

BENCHMARK = "SPY"
YEARS_COUNTED = 5  # stretches of twelve months behind "Years ahead of SPY"
MIN_DAYS = 200     # trading days needed before capture and correlation are reported
MIN_PAIRS = 5      # back-to-back windows needed before repeat_rate says anything


class Period(NamedTuple):
    label: str
    title: str      # reads after "over"
    column: str     # stock's return
    gap: str        # points ahead of SPY
    days: int = 0   # trading days, for daily periods
    years: int = 0  # for periods measured from month-ends
    months: int = 0  # window length for repeat_rate, 0 when ten years hold too few to say


PERIODS = {
    "1w": Period("1 week", "the past week", "return1w", "vsMarket1w", days=signals.WEEK),
    "1m": Period("1 month", "the past month", "return1m", "vsMarket1m", days=signals.MONTH, months=1),
    "3m": Period("3 months", "the past 3 months", "return3m", "vsMarket3m", days=signals.QUARTER, months=3),
    "6m": Period("6 months", "the past 6 months", "return6m", "vsMarket6m", days=signals.HALF, months=6),
    "ytd": Period("This year", "this calendar year", "returnYtd", "vsMarketYtd"),
    "1y": Period("1 year", "the past year", "return1y", "vsMarket1y", days=signals.YEAR, months=12),
    "3y": Period("3 years", "the past 3 years", "return3y", "vsMarket3y", years=3),
    "5y": Period("5 years", "the past 5 years", "return5y", "vsMarket5y", years=5),
    "10y": Period("10 years", "the past 10 years", "return10y", "vsMarket10y", years=10),
}


class Span(NamedTuple):
    start: pd.Timestamp
    end: pd.Timestamp
    market: float  # SPY's return, per year for periods over a year


def _same_dates(prices, market):
    """Daily closes of the stocks and SPY over the days both files cover, with short gaps filled."""
    market = market.dropna()
    prices = prices[(prices.index >= market.index[0]) & (prices.index <= market.index[-1])].ffill(limit=5)
    return prices, market.reindex(prices.index).ffill()


def _match_scale(monthly, prices, market):
    """Month-end closes restated to the daily files' dividend adjustment.

    The daily closes are refreshed more often. After a dividend the source lowers every earlier price, so
    without this a long return would miss the dividends paid since the monthly file was made.
    """
    daily = prices.assign(**{BENCHMARK: market})
    shared = [day for day in monthly.index if daily.index[0] <= day <= daily.index[-1]]
    if not shared:
        return monthly
    factor = daily[daily.index <= shared[-1]].iloc[-1] / monthly.loc[shared[-1]]
    return monthly * factor.reindex(monthly.columns).replace([np.inf, -np.inf], np.nan).fillna(1)


def _start_row(index, period):
    """Position of the close a daily period starts from, or None if the history is too short."""
    if period.days:
        days = min(period.days, len(index) - 1)
        return len(index) - 1 - days if days == period.days or days >= signals.MIN_YEAR else None
    before = np.flatnonzero(index.year < index[-1].year)
    return int(before[-1]) if len(before) else None


def price_only(closes):
    """Each stock's change in price alone, over the periods on a stock's page. closes must leave dividends out.

    With the same dates as the saved prices, the gap to the returns in against_market is what dividends added.
    """
    out, closes = pd.DataFrame(index=closes.columns), closes.ffill(limit=5)
    for key in ("1m", "3m", "6m", "ytd", "1y"):
        row = _start_row(closes.index, PERIODS[key])
        returns = closes.iloc[-1] / closes.iloc[row] - 1 if row is not None else np.nan
        out[f"price{PERIODS[key].column[6:]}"] = returns
    out["price1y"] = out["price1y"].where(closes.iloc[-signals.YEAR:].count() >= signals.MIN_YEAR)
    return out


def against_market(prices, monthly, market):
    """(one row per ticker with each return and its gap to SPY, the Span of each period).

    A stock without a price at the start of a period has no number for it. A period that the saved
    history doesn't cover is left out of the spans.
    """
    out, spans = pd.DataFrame(index=prices.columns), {}
    for period in PERIODS.values():
        out[period.column], out[period.gap] = np.nan, np.nan
    if not market.notna().any():
        return out, spans
    prices, market = _same_dates(prices, market)
    last, end = prices.iloc[-1], prices.index[-1]
    if BENCHMARK in monthly and len(monthly):
        monthly = _match_scale(monthly, prices, market)
    long_enough = prices.iloc[-signals.YEAR:].count() >= signals.MIN_YEAR

    for key, period in PERIODS.items():
        if period.years:
            if BENCHMARK not in monthly or not len(monthly):
                continue
            target = end - pd.DateOffset(years=period.years)
            row = int(np.abs(monthly.index - target).argmin())
            start = monthly.index[row]
            if abs(start - target) > pd.Timedelta(days=20):
                continue
            power = 365.25 / (end - start).days
            then, market_then = monthly.iloc[row].reindex(prices.columns), monthly[BENCHMARK].iloc[row]
        else:
            row = _start_row(prices.index, period)
            if row is None:
                continue
            start, power = prices.index[row], 1
            then, market_then = prices.iloc[row], market.iloc[row]
        returns = (last / then) ** power - 1
        if key == "1y":
            returns = returns.where(long_enough)
        market_return = (market.iloc[-1] / market_then) ** power - 1
        if np.isnan(market_return):
            continue
        spans[key] = Span(start, end, float(market_return))
        out[period.column], out[period.gap] = returns, returns - market_return
    return out, spans


def steadiness(prices, monthly, market):
    """How each stock behaved when the market moved: capture, correlation and long-run consistency."""
    out = pd.DataFrame(index=prices.columns, columns=[
        "correlationMarket", "downCapture", "upCapture", "returnInFall", "yearsAhead", "worstFall5y",
    ], dtype=float)
    if not market.notna().any():
        return out
    daily, benchmark = _same_dates(prices, market)
    moves, market_moves = daily.pct_change(fill_method=None), benchmark.pct_change(fill_method=None)
    enough = moves.count() >= MIN_DAYS
    out["correlationMarket"] = correlation_with(moves, market_moves)[0].where(enough)
    for name, days in (("downCapture", market_moves < 0), ("upCapture", market_moves > 0)):
        if days.any():
            out[name] = (moves[days].mean() / market_moves[days].mean()).where(enough)
    fall = market_fall(market)
    if fall and fall.start in daily.index and fall.end in daily.index:
        out["returnInFall"] = daily.loc[fall.end] / daily.loc[fall.start] - 1

    if BENCHMARK in monthly and len(monthly) > 12 * YEARS_COUNTED:
        window = monthly.iloc[-12 * YEARS_COUNTED - 1:]
        years = window.iloc[::12].pct_change(fill_method=None).iloc[1:]
        full = window.notna().all().reindex(prices.columns, fill_value=False)
        ahead = years.gt(years[BENCHMARK], axis=0).sum()
        out["yearsAhead"] = ahead.reindex(prices.columns).where(full).astype(float)
        out["worstFall5y"] = (1 - window / window.cummax()).max().reindex(prices.columns).where(full)
    return out


def market_fall(market):
    """SPY's deepest fall from a high in the daily history, as a Span, or None if it never fell."""
    market = market.dropna()
    if not len(market):
        return None
    drop = market / market.cummax() - 1
    if drop.min() >= 0:
        return None
    low = drop.idxmin()
    return Span(market[:low].idxmax(), low, float(drop.min()))


class Repeat(NamedTuple):
    leaders: float  # share of stocks ahead of SPY in one window that were ahead again in the next
    others: float   # the same share among stocks that were behind
    pairs: int      # pairs of back-to-back windows this averages over


def repeat_rate(monthly, months):
    """Did stocks that beat SPY go on to beat it again? Averaged over back-to-back windows, None if there are too few.

    Uses today's stock list, so both shares are flattered. The gap between them is the part to read.
    """
    if not months or BENCHMARK not in monthly:
        return None
    ends = monthly.iloc[::-1].iloc[::months].iloc[::-1]
    returns = ends.pct_change(fill_method=None).iloc[1:]
    stocks = returns.drop(columns=BENCHMARK).to_numpy(dtype=float)  # plain arrays, as pandas is slow at thousands of small steps
    ahead, listed = stocks > returns[[BENCHMARK]].to_numpy(dtype=float), ~np.isnan(stocks)
    leaders, others = [], []
    for before, after in zip(range(len(ends) - 2), range(1, len(ends) - 1)):
        known = listed[before] & listed[after]
        led = ahead[before][known]
        if led.sum() < 20 or (~led).sum() < 20:
            continue
        leaders.append(ahead[after][known][led].mean())
        others.append(ahead[after][known][~led].mean())
    if len(leaders) < MIN_PAIRS:
        return None
    return Repeat(float(np.mean(leaders)), float(np.mean(others)), len(leaders))

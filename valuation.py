"""Valuation calculators and money-weighted returns. No Streamlit, no network and no file access.

Rates are decimals. Every result depends entirely on the assumptions put in, and small changes to the
discount rate or the final growth rate move a valuation a lot. That is a limit of the method itself.
"""

import numpy as np
import pandas as pd

LOWEST_GROWTH, HIGHEST_GROWTH = -0.5, 1.0  # range searched for the growth a price implies


def present_value(cash, growth, years, discount, final_growth):
    """Value today of free cash flow that grows for some years, then at final_growth forever."""
    if discount <= final_growth:
        raise ValueError("The return you want must be higher than the growth after that.")
    grown = cash * (1 + growth) ** np.arange(1, years + 1)
    value = (grown / (1 + discount) ** np.arange(1, years + 1)).sum()
    final = grown[-1] * (1 + final_growth) / (discount - final_growth)
    return float(value + final / (1 + discount) ** years)


def implied_growth(market_value, cash, years, discount, final_growth):
    """Yearly growth in free cash flow that would justify the market value: a DCF run backwards.

    Returns None when even the ends of the searched range can't match the price.
    """
    if cash <= 0 or market_value <= 0:
        raise ValueError("This needs a positive free cash flow and market value.")

    def gap(growth):
        return present_value(cash, growth, years, discount, final_growth) - market_value

    low, high = LOWEST_GROWTH, HIGHEST_GROWTH
    if gap(low) > 0 or gap(high) < 0:
        return None
    for _ in range(80):  # value rises with growth, so halving the range always closes in
        middle = (low + high) / 2
        low, high = (middle, high) if gap(middle) < 0 else (low, middle)
    return (low + high) / 2


def yearly_return(start, end, years):
    return (end / start) ** (1 / years) - 1 if start > 0 and end > 0 else np.nan


def earnings_outlook(price, eps, growth, years, final_pe, dividend_yield=0.0):
    """Future share price from earnings growth and the P/E it might sell for."""
    future = eps * (1 + growth) ** years * final_pe
    return {"price": future, "yearlyReturn": yearly_return(price, future, years) + dividend_yield}


def margin_outlook(market_value, sales, growth, years, net_margin, final_pe, share_change=0.0):
    """Like earnings_outlook, for companies whose margin is expected to change.

    share_change is the yearly growth of the share count, which waters down each owner's part.
    """
    profit = sales * (1 + growth) ** years * net_margin
    value = profit * final_pe / (1 + share_change) ** years
    return {"profit": profit, "value": value, "yearlyReturn": yearly_return(market_value, value, years)}


def money_weighted_return(flows):
    """XIRR: the yearly return on dated deposits and withdrawals, or None when there isn't one.

    flows is a Series of amounts indexed by date. Money put in is negative, money taken out and the
    value today are positive.
    """
    flows = flows[flows != 0].sort_index()
    if len(flows) < 2 or not (flows.gt(0).any() and flows.lt(0).any()):
        raise ValueError("Enter at least one deposit and a value today or a withdrawal.")
    years = (flows.index - flows.index[0]).days.to_numpy() / 365.25
    if years[-1] < 30 / 365.25:
        raise ValueError("The dates need to cover at least a month.")

    def value(rate):
        return float((flows.to_numpy() / (1 + rate) ** years).sum())

    low, high = -0.9999, 100.0
    if value(low) * value(high) > 0:
        return None
    for _ in range(200):
        middle = (low + high) / 2
        low, high = (middle, high) if value(low) * value(middle) > 0 else (low, middle)
    return (low + high) / 2


def grown_like(flows, market):
    """What the same deposits and withdrawals would be worth today in the market fund, and until when.

    The last flow, the value today, is left out. market is a Series of prices that must start before
    the first flow, or None is returned.
    """
    money = flows.sort_index().iloc[:-1]
    if money.empty or money.index[0] < market.index[0] - pd.Timedelta(days=31):
        return None
    paid = market.reindex(market.index.union(money.index)).ffill().bfill()[money.index]
    return float((-money / paid).sum() * market.iloc[-1])

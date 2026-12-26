"""The numbers in the key data blocks of a stock's page. No Streamlit and no network.

LTM means the last twelve months. NTM means the next twelve: analysts give one figure for the current fiscal year
and one for the year after, and the two are mixed by how much of the current year is left, which is how
data firms do it. With four months left, a third comes from this year and two thirds from the next.

Limits: analysts are often too hopeful. EV / EBITDA for the next twelve months is left out, because no free source
has EBITDA forecasts. Free sources also stop at two years ahead, so the table starts with the last full year.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

RETURNS = {"1M": "1m", "3M": "3m", "6M": "6m", "YTD": "Ytd", "1Y": "1y", "3Y": "3y", "5Y": "5y", "10Y": "10y"}  # from three years on, per year
NEAR = pd.Timedelta(days=20)  # a month-end further than this from the wanted day doesn't stand in for it
FAR_OFF = 0.25  # of the market value
OTHER_SALES = 1.3
ONE_KIND = 0.98  # with this much of the value in one kind of share, the others don't matter


class Year(NamedTuple):
    """A fiscal year, or a quarter that is still to be reported."""
    name: str  # such as FY 2027
    forecast: bool
    sales: float
    sales_growth: float
    eps: float
    eps_growth: float
    sales_range: tuple = (np.nan, np.nan)  # the lowest and the highest forecast
    eps_range: tuple = (np.nan, np.nan)
    analysts: float = np.nan


def number(row, name):
    """A number from a row, or NaN if it is missing."""
    value = pd.to_numeric(row.get(name, np.nan), errors="coerce") if row is not None else np.nan
    return float(value)


def all_shares(row):
    """Every share of the company, of all kinds. Yahoo's sharesOutstanding counts only the kind that trades under the
    ticker (Nike's class B, Alphabet's class A), while its market value counts them all."""
    listed, value, price = (number(row, name) for name in ("sharesOutstanding", "marketCap", "price"))
    return value / price if value > 0 and price > 0 else listed


def listed_part(row):
    """How much of the company's value is in the kind of share that trades under the ticker, from 0 to 1. Owners are
    counted as a part of these."""
    part = number(row, "sharesOutstanding") / all_shares(row)
    return min(part, 1.0) if part > 0 else 1.0


def over(top, bottom):
    """top / bottom, or NaN when a multiple would mean nothing."""
    return top / bottom if bottom > 0 else np.nan


def growth(new, old):
    """The change in percent, or NaN after a loss, where a percentage would mislead."""
    return new / old - 1 if old > 0 else np.nan


def next_twelve_months(this, following, end, today):
    """A mix of two fiscal years' forecasts. end is the last day of the first one."""
    if pd.isna(this) or pd.isna(end):
        return np.nan
    left = float(np.clip((pd.Timestamp(end) - today).days / 365.25, 0, 1))
    if left == 1:
        return this
    return this * left + following * (1 - left)


def forecasts(expected, today):
    """(sales, earnings per share) expected over the next twelve months."""
    end = expected.get("thisEnd") if expected is not None else None
    return tuple(next_twelve_months(number(expected, f"this{name}"), number(expected, f"next{name}"), end, today) for name in ("Sales", "Eps"))


def enterprise_value(row):
    """Market value with debt added and cash taken off. NaN for banks and insurers, whose debt and cash are their trade."""
    own, debt, cash, value = (number(row, name) for name in ("marketCap", "totalDebt", "totalCash", "enterpriseValue"))
    if row.get("sector") == "Financials" and np.isnan(number(row, "ebitda")):
        return np.nan
    simple = own + debt - cash
    # Yahoo also counts minority owners, so its figure can be higher. One far lower has missed a kind of shares.
    if np.isnan(value) or (own > 0 and simple - value > FAR_OFF * own):
        value = simple
    return value if value > 0 else np.nan


def valuation(row, expected, today):
    """{name: (last twelve months, next twelve months)}"""
    sales, earnings = forecasts(expected, today)
    value = enterprise_value(row)
    # Analysts count the costs that hotel owners pay back to Marriott as sales, and Yahoo doesn't. Then the two can't be compared.
    if number(expected, "lastSales") > OTHER_SALES * number(row, "totalRevenue"):
        sales = np.nan
    return {
        "P/E": (number(row, "trailingPE") if number(row, "trailingPE") > 0 else np.nan, over(number(row, "price"), earnings)),
        "EV / Sales": (over(value, number(row, "totalRevenue")), over(value, sales)),
        "EV / EBITDA": (over(value, number(row, "ebitda")), np.nan),
        "Price / Book": (number(row, "priceToBook") if number(row, "priceToBook") > 0 else np.nan, np.nan),
    }


def multiples(row):
    """Today's price against the last twelve months, by the names in fundamentals.py, with the market value they start from."""
    value = {name: number(row, column) for name, column in (("pe", "trailingPE"), ("pb", "priceToBook"), ("dividendYield", "dividendYield"), ("marketCap", "marketCap"))}
    value = {name: figure if figure > 0 else np.nan for name, figure in value.items()}
    return {**value, "ps": over(value["marketCap"], number(row, "totalRevenue")), "evEbitda": over(enterprise_value(row), number(row, "ebitda"))}


def capital(row):
    """What the whole company would cost: {name: dollars}"""
    return {
        "Market cap": number(row, "marketCap"), "Total debt": number(row, "totalDebt"),
        "Cash and investments": number(row, "totalCash"), "Enterprise value": enterprise_value(row),
    }


def yearly_price_change(closes, price, years, today):
    """The change in price per year, from month-end closes without dividends."""
    closes, target = closes.dropna(), today - pd.DateOffset(years=years)
    if not len(closes) or not price > 0:
        return np.nan
    at = int(np.abs(closes.index - target).argmin())
    start = closes.index[at]
    return (price / closes.iloc[at]) ** (365.25 / (today - start).days) - 1 if abs(start - target) <= NEAR else np.nan


def returns(row, price_only, closes, market, today):
    """{period: (price alone, with dividends, the S&P 500 with dividends)}. market maps a period's key to its return."""
    out = {}
    for name, key in RETURNS.items():
        own = yearly_price_change(closes, number(row, "price"), int(key[:-1]), today) if name in ("3Y", "5Y", "10Y") else number(price_only, f"price{key}")
        out[name] = own, number(row, f"return{key}"), market.get(key.lower(), np.nan)
    return out


def calendar_years(monthly, ticker, market):
    """Returns with dividends for each full calendar year, for a stock and the market, from month-end closes."""
    if ticker not in monthly or market not in monthly:
        return pd.DataFrame(columns=["stock", "market"])
    ends = monthly.loc[monthly.index.month == 12, [ticker, market]]
    ends = ends.where(ends > 0)  # Yahoo has a zero where it knows no price, and a gain from there would be endless
    changes = ends.pct_change(fill_method=None).iloc[1:]
    changes.index = changes.index.year
    changes.columns = ["stock", "market"]
    return changes[changes["stock"].notna()]


def grown(rate, years, start):
    """What an amount became at a yearly rate."""
    return start * (1 + rate) ** years


def longest(found):
    """(years, stock's yearly return, market's) over the longest period that both cover, or None. found comes from returns()."""
    for name in ("10Y", "5Y", "3Y", "1Y"):
        _, own, market = found[name]
        if pd.notna(own) and pd.notna(market):
            return int(name[:-1]), own, market
    return None


def deepest_fall(monthly):
    """(fall, month of the high, month of the low) between month-ends, or None if it never fell."""
    monthly = monthly.dropna()
    if len(monthly) < 2:
        return None
    falls = monthly / monthly.cummax() - 1
    low = falls.idxmin()
    return (falls[low], monthly[:low].idxmax(), low) if falls[low] < 0 else None


def fiscal_year(end):
    """FY 2026 for a year that ended in it. One that ends in the first days of January belongs to the year before."""
    return f"FY {(pd.Timestamp(end) - pd.Timedelta(days=10)).year}"


def _spread(expected, period):
    """How far apart the analysts are, and how many there are."""
    low_high = {f"{name.lower()}_range": (number(expected, f"{period}{name}Low"), number(expected, f"{period}{name}High")) for name in ("Sales", "Eps")}
    return {**low_high, "analysts": number(expected, f"{period}Analysts")}


def coming_quarters(expected, today):
    """Forecasts for the next two quarters to be reported, with the growth on the same quarter a year before."""
    out = []
    for period in ("soon", "later"):
        end = expected.get(f"{period}End") if expected is not None else None
        sales, eps = number(expected, f"{period}Sales"), number(expected, f"{period}Eps")
        # An end long past means that Yahoo has stopped following the company.
        if pd.isna(end) or pd.Timestamp(end) < today - pd.Timedelta(days=100) or (pd.isna(sales) and pd.isna(eps)):
            continue
        month = pd.Timestamp(end) - pd.Timedelta(days=5)  # a quarter that ends in the first days of a month belongs to the month before
        ago = [number(expected, f"{period}{name}Ago") for name in ("Sales", "Eps")]
        out.append(Year(f"{month:%b %Y}", True, sales, growth(sales, ago[0]), eps, growth(eps, ago[1]), **_spread(expected, period)))
    return out


def estimates(expected):
    """The last full year and the two years analysts forecast. Empty if there is no forecast."""
    if expected is None or pd.isna(expected.get("thisEnd")):
        return []
    end = pd.Timestamp(expected["thisEnd"])
    following = expected.get("nextEnd")
    ends = [end - pd.DateOffset(years=1), end, pd.Timestamp(following) if pd.notna(following) else end + pd.DateOffset(years=1)]
    sales, eps = ([number(expected, f"{year}{name}") for year in ("last", "this", "next")] for name in ("Sales", "Eps"))
    more = [{}, _spread(expected, "this"), _spread(expected, "next")]
    out = []
    for i, when in enumerate(ends):
        if pd.isna(sales[i]) and pd.isna(eps[i]):
            continue
        out.append(Year(fiscal_year(when), i > 0, sales[i], growth(sales[i], sales[i - 1]) if i else np.nan, eps[i], growth(eps[i], eps[i - 1]) if i else np.nan, **more[i]))
    return out if any(year.forecast for year in out) else []

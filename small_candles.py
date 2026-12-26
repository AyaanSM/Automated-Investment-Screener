"""Small candle charts for tables, in the colors of the site's chart. No Streamlit.

    small_candles.pictures(prices, tickers, up, down)    {ticker: picture}, each one an address that a table can show

The files behind the tables only hold closing prices, so a candle here goes from one week's last close to the next, and
its thin line reaches the highest and lowest close in between. The full charts also know the prices within a day. All
pictures share one time line, so a stock that listed in June starts halfway.
"""

from urllib.parse import quote

import numpy as np

DAYS = 5  # in a candle
WEEKS = 52
STEP, NARROW_STEP = 7, 5  # the room of a candle, and the same on a phone
HEIGHT, EDGE = 44, 2  # the picture's height and what stays free above and below, in pixels


def candles(prices, weeks=WEEKS):
    """(open, high, low, close), each with a row per week and a column per stock. The last week ends on the last day."""
    values = prices.ffill(limit=DAYS).iloc[-(weeks * DAYS + 1):].to_numpy(dtype=float)
    count = (len(values) - 1) // DAYS
    values = values[len(values) - 1 - count * DAYS:]
    days = np.stack([values[day: day + count * DAYS: DAYS] if day < DAYS else values[DAYS::DAYS] for day in range(DAYS + 1)])
    known = ~np.isnan(days)
    first = np.take_along_axis(days, known.argmax(axis=0)[None], axis=0)[0]  # a stock's first week starts with its first close
    high, low = np.where(known, days, -np.inf).max(axis=0), np.where(known, days, np.inf).min(axis=0)
    last = days[-1]
    empty = np.isnan(last)
    return first, np.where(empty, np.nan, high), np.where(empty, np.nan, low), last


def _picture(first, high, low, last, up, down, step):
    known = ~np.isnan(last)
    if not known.any():
        return None
    top, bottom = high[known].max(), low[known].min()
    scale = (HEIGHT - 2 * EDGE) / ((top - bottom) or 1)
    place = lambda values: np.where(known, EDGE + (top - np.nan_to_num(values)) * scale, 0).round(1).tolist()
    parts = {True: ([], []), False: ([], [])}
    for week, (a, b, c, d) in enumerate(zip(place(first), place(high), place(low), place(last))):
        if known[week]:
            wicks, bodies = parts[bool(last[week] >= first[week])]
            x = week * step + step / 2
            wicks.append(f"M{x:g} {b:g}V{c:g}")
            bodies.append(f"M{x:g} {a:g}V{d if abs(d - a) >= 1 else a + 1:g}")  # an unchanged week is still a thin line
    drawn = "".join(
        f"<g stroke='{color}'><path d='{''.join(wicks)}'/><path stroke-width='{step - 2}' d='{''.join(bodies)}'/></g>"
        for color, (wicks, bodies) in ((up, parts[True]), (down, parts[False])) if wicks
    )
    width = len(last) * step
    # Twice the size it is shown at, so that it stays sharp on a phone
    svg = f"<svg xmlns='http://www.w3.org/2000/svg' width='{2 * width}' height='{2 * HEIGHT}' viewBox='0 0 {width} {HEIGHT}'>{drawn}</svg>"
    return "data:image/svg+xml;utf8," + quote(svg, safe=" ='/:.,;()-")


def pictures(prices, tickers, up, down, step=STEP, weeks=WEEKS):
    """prices has a row per day and a column per stock. A stock without prices has no picture."""
    found = [ticker for ticker in dict.fromkeys(tickers) if ticker in prices]
    if not found or len(prices) <= DAYS:
        return {}
    first, high, low, last = candles(prices[found], weeks)
    made = {ticker: _picture(first[:, i], high[:, i], low[:, i], last[:, i], up, down, step) for i, ticker in enumerate(found)}
    return {ticker: picture for ticker, picture in made.items() if picture}

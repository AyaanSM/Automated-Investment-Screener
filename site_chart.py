"""The one chart that every page uses, so that charts look and work the same everywhere.

    site_chart.stock("AAPL", colors, key="stock_chart")                     one stock, index, fund, currency or commodity
    site_chart.compare(["^GSPC", "^DJI", "^NDX"], colors, key="home")       several, as lines in percent
    site_chart.lines(table, colors, key="growth", unit="$")                 any values over time, one line per column

Which symbols have prices: every stock, everything in chart_symbols.py and the funds in data/funds.csv. A visitor's
drawings are shared between pages. Their settings are too, except where a page passes store, which gives it its own.
"""

import pandas as pd
import streamlit as st

import chart_symbols
import chart_tool
import countries
import country_choice
import fundamentals
import indian_markets
import market_groups
import tool_data as data
from today_view import REDRAW_EVERY, bar_today, price_now

MOST_CHOSEN = 4
CANDLES_NOTE = "Each candle is a day, a week or a month of closing values: green if it ended higher and red if it ended lower. Moves within a day aren't in it."
MENU_TITLES = {  # short ones, as they stand side by side
    "us": "Indexes", "sectors": "Sectors", "bonds": "Bonds", "world": "World", "currencies": "Currencies", "commodities": "Gold and oil", "yields": "Interest rates",
}
NOT_DOLLARS = {*chart_symbols.INDEXES, *indian_markets.INDEXES, *indian_markets.SECTORS, "DX-Y.NYB", "JPY=X"}
SHORT_NAMES = {
    "^GSPC": "S&P 500", "^DJI": "Dow Jones", "^IXIC": "Nasdaq", "^NDX": "Nasdaq 100", "^RUT": "Russell 2000", "^VIX": "VIX", "^TNX": "10-year yield",
    "^FVX": "5-year yield", "DX-Y.NYB": "US dollar", "EURUSD=X": "Euro", "GBPUSD=X": "British pound", "JPY=X": "Japanese yen", "BTC-USD": "Bitcoin",
    "GC=F": "Gold", "SI=F": "Silver", "HG=F": "Copper", "CL=F": "Crude oil", "BZ=F": "Brent oil", "NG=F": "Natural gas",
    "^NSEI": "Nifty 50", "^BSESN": "Sensex", "^CRSLDX": "Nifty 500", "NIFTYMIDCAP150.NS": "Midcap 150", "^INDIAVIX": "India VIX", "INR=X": "Rupees per dollar",
}


def names():
    """Everything a chart can show, as {symbol: name}, stocks first."""
    if country_choice.current() is countries.INDIA:
        return {**data.scan_table()["company"].to_dict(), **indian_markets.NAMES}
    funds = data.load("fund_list")
    known = dict(zip(funds["ticker"], funds["name"])) if len(funds) else {}
    return {**data.scan_table()["company"].to_dict(), **known, **chart_symbols.NAMES}


def _asked(key, name):
    """What the visitor asked the chart for just now, or None."""
    return getattr(st.session_state.get(key), name, None)


def _keep_compared(key):
    wanted = _asked(key, "compare")
    if isinstance(wanted, list):
        st.session_state[f"{key}_compared"] = [symbol for symbol in wanted if isinstance(symbol, str)][:MOST_CHOSEN]


def _bars(symbol):
    return data.load_bars(symbol), data.load_bars(symbol, within_day=True)


@st.cache_data(show_spinner=False, max_entries=300)
def _trends(symbol, sector, closes, periods):
    return fundamentals.trends(periods, closes, sector)


def _figures(symbol, daily):
    """A company's results over time, or None for a fund, an index and the few companies whose filings can't be read."""
    table, closes = data.scan_table(), data.load("monthly_closes")
    periods = data.load_periods(symbol) if symbol in table.index else pd.DataFrame()
    if periods.empty:
        return None
    closes = closes[symbol].dropna() if symbol in closes else pd.Series(dtype=float)
    if len(closes) and daily.index[-1] > closes.index[-1]:  # this month so far
        closes.loc[daily.index[-1]] = daily["close"].iloc[-1]
    return _trends(symbol, table.at[symbol, "sector"], closes, periods)


def _dark():
    return st.context.theme.type == "dark"


def _today(symbol, last_day):
    """Today's bar if it is newer than the last one on file, or None."""
    today = bar_today(symbol)
    return {"time": chart_tool.seconds(pd.DatetimeIndex([today[0]]), country_choice.current())[0], **today[1]} if today and today[0] > last_day else None


@st.fragment(run_every=REDRAW_EVERY)
def _follow_prices(symbol, last_days, key):
    """Adds today's prices to the chart while the market is open, without sending the rest again."""
    bars, price = {other: _today(other, day) for other, day in last_days.items()}, price_now(symbol)
    others = {other: {"time": bar["time"], "close": bar["close"]} for other, bar in bars.items() if bar and other != symbol}
    chart_tool.send_quote(symbol, bars[symbol], others, price[2] if price else "", key)


def _labels(known):
    """Short names for lines and lists. An Indian ticker is written without its ending."""
    return {**SHORT_NAMES, **{symbol: countries.short(symbol) for symbol in known if countries.short(symbol) != symbol and symbol not in SHORT_NAMES}}


def _draw(symbol, colors, key, compared, options, change=None, pick=None, company=False):
    """False if there are no prices for the symbol."""
    daily, within = _bars(symbol)
    if daily.empty:
        return False
    known = names()
    offered = {*known, *(choice for group in (options.get("choices") or {}).values() for choice in group)}

    def changed():
        wanted = _asked(key, "symbol")
        if isinstance(wanted, str) and wanted in offered:
            change(wanted)

    def picked():
        wanted = _asked(key, "compare")
        if isinstance(wanted, list):
            pick([other for other in wanted if other in known])

    others = {other: _bars(other) for other in compared if other in known and other != symbol}
    others = {other: bars for other, bars in others.items() if len(bars[0])}
    options = {
        "search": change is not None, "digits": chart_symbols.decimals(symbol), "title": SHORT_NAMES.get(symbol, countries.short(symbol) if symbol in known else None), "labels": _labels(known), **options,
    }
    chart_tool.draw(
        symbol, daily, within, others, known, [*indian_markets.INDEXES, *indian_markets.FUNDS] if country_choice.current() is countries.INDIA else [*chart_symbols.FUNDS, *chart_symbols.INDEXES],
        colors, _dark(), options, changed, picked if pick else lambda: _keep_compared(key), key,
        {name: _figures(name, bars) for name, bars in {symbol: daily, **{other: bars[0] for other, bars in others.items()}}.items()} if company else None, country_choice.current(),
    )
    _follow_prices(symbol, {symbol: daily.index[-1], **{other: bars[0].index[-1] for other, bars in others.items()}}, f"{key}_quote")
    return True


def line_colors(count, colors):
    """The color of each line in compare() and lines(), in order, for a page that shows them beside the chart."""
    return [colors["accent"], *chart_tool.MANY[_dark()]][:count]


def market_choices(*groups):
    """The markets in market_groups.GROUPS as choices for a chart's list, for all groups or the ones named. India has its own."""
    if country_choice.current() is countries.INDIA:
        return {"Indexes": indian_markets.INDEXES, "Sectors": indian_markets.SECTORS, "Gold and the dollar": {**indian_markets.FUNDS, **indian_markets.CURRENCIES}}
    return {
        MENU_TITLES.get(key, market_groups.GROUPS[key].title): {market.symbol: market.name for market in market_groups.GROUPS[key].markets}
        for key in groups or MENU_TITLES
    }


def stock(symbol, colors, key, change=None, height=None, store=None, start=None, choices=None, search=None):
    """The full chart for one symbol, with a Technical and, for a company, a Fundamental side. Returns False, and draws nothing, if there are no prices for it.

    change(symbol) is called when the visitor picks another stock in the chart. Without it, they can't.
    height is in pixels, without the toolbars. start may set type, scale, range, period, indicators and mode ("fundamental") for a first visit.

    choices turns the title into a list to pick from, as {"Sectors": {"XLK": "Technology"}}. market_choices() makes one.
    change is then called with the key that was picked. A key that isn't a symbol, such as "sectors", is fine if the page
    knows what to draw for it. With choices, search=True also lets visitors look up every stock.
    """
    options = {"height": height, "store": store, "start": start or {}, "choices": choices, "chosen": symbol, "search": change is not None and (not choices if search is None else search)}
    return _draw(symbol, colors, key, st.session_state.get(f"{key}_compared", []), options, change, company=True)


def compare(symbols, colors, key, change=None, labels=None, height=None, span="1Y", choices=None, chosen=None, pick=None, search=False):
    """Several symbols as lines that start together, in percent. The page decides which, and the first is the main one.

    labels maps symbols to the names to show. At most 13 symbols, but five is about as many as people can tell apart.
    change(symbols) is called when the visitor adds or removes a line in the chart. Without it, they can't.

    choices and search are those of stock(), and pick(key) is called when the visitor picks from that list. chosen is the
    key whose name stands as the title, such as "sectors" for all sectors together.
    """
    first, *rest = dict.fromkeys(symbols)
    labels = {**_labels(names()), **(labels or {})}
    start = {"type": "line", "scale": "percentage", "range": span, "indicators": []}
    options = {"height": height, "store": key, "start": start, "given": True, "choose": change is not None, "labels": labels, "title": labels.get(first),
               "choices": choices, "chosen": chosen, "search": bool(choices and search)}
    return _draw(first, colors, key, rest, options, change=pick, pick=(lambda others: change([first, *others])) if change else None)


def lines(table, colors, key, unit="$", together=True, height=None, digits=2, candles=False, span="All"):
    """Any values over time: a table with dates as its index and one line per column. The first column is the main line.

    together starts every line at the same point, which suits growth. Turn it off for values that mean something by
    themselves, such as a P/E or the share of rising stocks. Those are drawn as they are. unit is "$", "%" or "".
    Percentages are given as 25 for 25%. span is how far back the chart starts out, such as "5Y".

    candles draws the first column as candles, as on every price chart, and the others as lines over them. Use it for a
    value that people can own or trade, such as a portfolio. The table only has a value a day, so a candle goes from one
    closing value to the next and nothing is made up about the hours in between. CANDLES_NOTE tells visitors so.
    """
    table = table.dropna(how="all")
    first, *rest = table
    options = {
        "only": "lines", "store": key, "candles": candles, "start": {"type": "candles" if candles else "line", "scale": "percentage" if together and rest else "normal", "range": span, "indicators": []},
        "given": True, "choose": False, "search": False, "rebase": together, "unit": unit, "digits": digits, "height": height, "title": str(first),
    }
    column = lambda name: table[name].dropna().to_frame("close")
    chart_tool.draw(
        f"{key}: {first}", column(first), pd.DataFrame(), {str(name): (column(name), pd.DataFrame()) for name in rest}, {}, [], colors, _dark(), options,
        lambda: None, lambda: None, key, country=country_choice.current(),
    )

"""The site's one chart, as a Streamlit component. Pages don't call this file: they use site_chart.py.

    chart_tool.draw(symbol, daily, intraday, others, names, funds, colors, dark, options, on_symbol, on_compare, key, figures)
    chart_tool.send_quote(symbol, bar, others, text, key)

The files in chart_tool/ hold the chart itself. klinecharts.min.js is KLineChart 10.1.1 (klinecharts.com), unchanged,
under the Apache License 2.0, which allows use in a paid product as long as its license travels with it. See
chart_tool/LICENSE-klinecharts. TradingView's Advanced Charts isn't an option: it is only licensed to companies and
may not sit behind a payment. ChartIQ is sold under a paid license.

What a visitor draws and sets stays in their browser. The server only learns which stock's prices to send.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import countries
import fundamentals
from settings import BRAND

FOLDER = Path(__file__).resolve().with_suffix("")
UP, DOWN = {False: "#0a8f68", True: "#35b88c"}, {False: "#cf3f3a", True: "#ec6a63"}
LINES = {  # indicators, told apart by lightness as well as by color
    False: ["#d9822b", "#3b6fd4", "#8a4fbf", "#0f8f9c", "#b0486f"], True: ["#f0a955", "#7fa8f5", "#bd93e8", "#4fc4cf", "#e58bab"],
}
# Beside candles, which already use blue and orange for averages
COMPARED = {False: ["#1c211f", "#e0559a", "#6f8f1f", "#1a9bd0"], True: ["#eceeee", "#ff8fc4", "#b4cf5e", "#63c8f0"]}
# On charts that hold only lines
MANY = {
    False: ["#2f6fe0", "#e0702a", "#8a45c9", "#d13d7c", "#5f7d14", "#0c8ba3", "#a3661c", "#1c211f", "#c2453d", "#5a5fc7", "#7a8480", "#b08a00"],
    True: ["#7fa8f5", "#f5a066", "#c99bf0", "#ff8fc4", "#b4cf5e", "#4fc4cf", "#d8a868", "#eceeee", "#f08a83", "#a5a9f2", "#a9b3af", "#e3c04f"],
}
UNITS = 10_000  # prices are sent in hundredths of a cent, as an old share price can be worth cents
DRAWING = {False: ["#0b6b4f", "#3b6fd4", "#cf3f3a", "#d9822b", "#1c211f"], True: ["#4cc79b", "#7fa8f5", "#ec6a63", "#f0a955", "#eceeee"]}


def _script():
    library = (FOLDER / "klinecharts.min.js").read_text()
    # The library fills "exports" when it finds one, and this keeps it off the page's global names.
    wrapped = f"const KLine = (() => {{ const exports = {{}}, module = {{ exports }};\n{library}\nreturn exports; }})();"
    return "\n".join([wrapped, (FOLDER / "indicators.js").read_text(), (FOLDER / "figures.js").read_text(), (FOLDER / "chart.js").read_text()])


_chart = st.components.v2.component("offherd_chart", css=(FOLDER / "chart.css").read_text(), js=_script())
# Kept apart from the chart, so that a new price doesn't send every bar again.
_quote = st.components.v2.component("offherd_quote", js="""
export default function ({ data }) {
    window.offherdQuotes = { ...window.offherdQuotes, [data.symbol]: data };
    window.dispatchEvent(new CustomEvent("offherd-quote", { detail: data }));
}
""")


def seconds(index, country=countries.US):
    """When each bar starts, in seconds since 1970. A day starts at the opening bell, so that drawings line up
    between daily bars and bars within the day."""
    if index.tz is None:
        opening = pd.Timedelta(hours=country.opens.hour, minutes=country.opens.minute)
        index = (index.normalize() + opening).tz_localize(country.zone)
    return index.tz_convert("UTC").tz_localize(None).as_unit("s").astype("int64").tolist()


def pack(bars, columns=("open", "high", "low", "close", "volume"), country=countries.US):
    """Bars as short lists for the browser, with prices as whole numbers.

    Each list holds its first value and then the step from each value to the next, as steps are short to write and
    alike. Compressed on its way to the browser, a long history of prices takes a third to a half of the room it would take written out."""
    if bars.empty:
        return None
    packed = {name[0]: (bars[name] * (1 if name == "volume" else UNITS)).round().astype("int64").to_numpy() for name in columns}
    return {key: np.diff(np.asarray(values, dtype="int64"), prepend=0).tolist() for key, values in {"t": seconds(bars.index, country), **packed}.items()}


def palette(colors, dark, many=False):
    up, down = UP[dark], DOWN[dark]
    return {
        **{name: colors[name] for name in ("ink", "muted", "surface", "line", "edge", "tint", "accent", "panel")},
        "grid": colors["panel"], "up": up, "down": down, "onMark": colors["surface"], "upSoft": f"{up}88", "downSoft": f"{down}88", "upFaint": f"{up}22", "downFaint": f"{down}22",
        "lines": LINES[dark], "compared": (MANY if many else COMPARED)[dark], "figures": MANY[dark], "drawing": DRAWING[dark],
    }


OPTIONS = {
    "store": None, "start": {}, "search": True, "choose": True, "given": False, "only": None, "candles": False, "rebase": True, "unit": "$", "digits": 2,
    "height": None, "title": None, "labels": {}, "choices": None, "chosen": None,
}


def draw(symbol, daily, intraday, others, names, funds, colors, dark, options, on_symbol, on_compare, key, figures=None, country=countries.US):
    """others maps the tickers to compare with to their daily and intraday bars. options are explained at the top of
    chart_tool/chart.js. What the visitor asks for is in session_state[key]."""
    columns = ["close"] if options.get("only") else ["open", "high", "low", "close", "volume"]
    data = {
        "symbol": symbol, "daily": pack(daily, columns, country), "intraday": pack(intraday, country=country), "names": names, "funds": funds, "brand": BRAND, "colors": palette(colors, dark, options.get("given", False)),
        "compare": {ticker: {"daily": pack(bars, ["close"], country), "intraday": pack(small, ["close"], country)} for ticker, (bars, small) in others.items()},
        "options": {**OPTIONS, "currency": country.sign, "zone": country.zone, "pastHalf": country.opens.minute % 30, **options},
    }
    if figures and figures.get(symbol):  # {symbol: fundamentals.trends()}, which adds the Fundamental side
        data["figures"] = {**figures, "groups": fundamentals.GROUPS, "measures": {key: measure._asdict() for key, measure in fundamentals.MEASURES.items()}}
    # The browser compares this to know whether anything changed
    data["stamp"] = hashlib.md5(json.dumps(data, separators=(",", ":")).encode()).hexdigest()
    _chart(key=key, data=data, on_symbol_change=on_symbol, on_compare_change=on_compare)


def send_quote(symbol, bar, others, text, key):
    """Today's unfinished bar for the chart on the page, or None, and the {time, close} of each compared symbol that has one."""
    _quote(key=key, data={"symbol": symbol, "bar": bar, "others": others, "text": text})

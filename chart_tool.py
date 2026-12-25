"""The professional chart on the Charts page, as a Streamlit component.

    chart_tool.draw(symbol, daily, intraday, others, names, funds, colors, dark, on_symbol, on_compare)
    chart_tool.send_quote(symbol, bar, text)

The files in chart_tool/ hold the chart itself. klinecharts.min.js is KLineChart 10.1.1 (klinecharts.com), unchanged,
under the Apache License 2.0, which allows use in a paid product as long as its license travels with it. See
chart_tool/LICENSE-klinecharts. TradingView's Advanced Charts isn't an option: it is only licensed to companies and
may not sit behind a payment. ChartIQ is sold under a paid license.

What a visitor draws and sets stays in their browser. The server only learns which stock's prices to send.
"""

import hashlib
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from settings import BRAND

FOLDER = Path(__file__).resolve().with_suffix("")
NEW_YORK = "America/New_York"
OPENING = pd.Timedelta(hours=9, minutes=30)
UP, DOWN = {False: "#0a8f68", True: "#35b88c"}, {False: "#cf3f3a", True: "#ec6a63"}
LINES = {  # indicators, told apart by lightness as well as by color
    False: ["#d9822b", "#3b6fd4", "#8a4fbf", "#0f8f9c", "#b0486f"], True: ["#f0a955", "#7fa8f5", "#bd93e8", "#4fc4cf", "#e58bab"],
}
COMPARED = {False: ["#1c211f", "#e0559a", "#6f8f1f", "#1a9bd0"], True: ["#eceeee", "#ff8fc4", "#b4cf5e", "#63c8f0"]}
DRAWING = {False: ["#0b6b4f", "#3b6fd4", "#cf3f3a", "#d9822b", "#1c211f"], True: ["#4cc79b", "#7fa8f5", "#ec6a63", "#f0a955", "#eceeee"]}


def _script():
    library = (FOLDER / "klinecharts.min.js").read_text()
    # The library fills "exports" when it finds one, and this keeps it off the page's global names.
    wrapped = f"const KLine = (() => {{ const exports = {{}}, module = {{ exports }};\n{library}\nreturn exports; }})();"
    return "\n".join([wrapped, (FOLDER / "indicators.js").read_text(), (FOLDER / "chart.js").read_text()])


_chart = st.components.v2.component("offherd_chart", css=(FOLDER / "chart.css").read_text(), js=_script())
# Kept apart from the chart, so that a new price doesn't send ten years of bars again.
_quote = st.components.v2.component("offherd_quote", js="""
export default function ({ data }) {
    window.offherdQuote = data;
    window.dispatchEvent(new CustomEvent("offherd-quote", { detail: data }));
}
""")


def seconds(index):
    """When each bar starts, in seconds since 1970. A day starts at the opening bell, so that drawings line up
    between daily bars and bars within the day."""
    if index.tz is None:
        index = (index.normalize() + OPENING).tz_localize(NEW_YORK)
    return index.tz_convert("UTC").tz_localize(None).as_unit("s").astype("int64").tolist()


def pack(bars, columns=("open", "high", "low", "close", "volume")):
    """Bars as short lists for the browser, with prices in whole cents."""
    if bars.empty:
        return None
    packed = {name[0]: (bars[name] * (1 if name == "volume" else 100)).round().astype("int64").tolist() for name in columns}
    return {"t": seconds(bars.index), **packed}


def palette(colors, dark):
    up, down = UP[dark], DOWN[dark]
    return {
        **{name: colors[name] for name in ("ink", "muted", "surface", "line", "edge", "tint", "accent", "panel")},
        "grid": colors["panel"], "up": up, "down": down, "onMark": colors["surface"], "upSoft": f"{up}88", "downSoft": f"{down}88", "upFaint": f"{up}22", "downFaint": f"{down}22",
        "lines": LINES[dark], "compared": COMPARED[dark], "drawing": DRAWING[dark],
    }


def draw(symbol, daily, intraday, others, names, funds, colors, dark, on_symbol, on_compare, key="chart_tool"):
    """others maps the tickers to compare with to their daily and intraday bars. The answers are in session_state[key]."""
    data = {
        "symbol": symbol, "daily": pack(daily), "intraday": pack(intraday), "names": names, "funds": funds, "brand": BRAND, "colors": palette(colors, dark),
        "compare": {ticker: {"daily": pack(bars, ["close"]), "intraday": pack(small, ["close"])} for ticker, (bars, small) in others.items()},
    }
    # The browser compares this to know whether anything changed
    data["stamp"] = hashlib.md5(json.dumps(data).encode()).hexdigest()
    _chart(key=key, data=data, on_symbol_change=on_symbol, on_compare_change=on_compare)


def send_quote(symbol, bar, text):
    """Today's unfinished bar for the chart on the page. bar may be None."""
    _quote(key="chart_quote", data={"symbol": symbol, "bar": bar, "text": text})

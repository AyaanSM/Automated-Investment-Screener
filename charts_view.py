"""The Charts page: a full charting tool for one stock at a time. The chart itself is in chart_tool.py."""

import pandas as pd
import streamlit as st

import blocks
import chart_engine as charts
import chart_tool
import tool_data as data
from today_view import REDRAW_EVERY, bar_today, price_now

START = "AAPL"
TOOL = "chart_tool"
MOST_COMPARED = 4
FUNDS = {
    "SPY": "S&P 500 (SPDR fund)", "QQQ": "Nasdaq 100 (Invesco fund)", "DIA": "Dow 30 (SPDR fund)", "IWM": "Russell 2000, small companies (iShares fund)",
}


def facts_line(facts, name):
    """One sentence on where the price stands."""
    parts = []
    if facts["fullYear"]:
        parts.append("at its highest close in a year" if facts["belowHigh"] < 0.0005 else f"{facts['belowHigh']:.0%} below its highest close in a year")
    for count in (50, 200):
        over = facts[f"over{count}"]
        if over is not None:
            parts.append(f"level with its {count}-day average" if abs(over) < 0.005 else f"{abs(over):.0%} {'above' if over > 0 else 'below'} its {count}-day average")
    text = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else "too newly listed for averages"
    return f"**{name}** closed at **\\${facts['last']:,.2f}**, {text}."


def _asked(name):
    """What the chart asked for just now, or None."""
    return getattr(st.session_state.get(TOOL), name, None)


def _change_stock():
    if _asked("symbol"):
        st.session_state["chart_stock"] = str(_asked("symbol"))


def _change_compared():
    wanted = _asked("compare")
    if isinstance(wanted, list):
        st.session_state["chart_compared"] = [ticker for ticker in wanted if isinstance(ticker, str)][:MOST_COMPARED]


@st.fragment(run_every=REDRAW_EVERY)
def follow_price(ticker, last_day):
    """Adds today's bar to the chart while the market is open, without sending the rest again."""
    today, price = bar_today(ticker), price_now(ticker)
    bar = None
    if today and today[0] > last_day:
        bar = {"time": chart_tool.seconds(pd.DatetimeIndex([today[0]]))[0], **today[1]}
    chart_tool.send_quote(ticker, bar, price[2] if price else "")


def draw_links(ticker):
    first, second, _ = st.columns([1, 1, 2])
    with first:
        data.link_to("Stock", f"Open {ticker}'s page", ":material/description:", stock=ticker)
    with second:
        data.link_to("Returns", "Compare its returns", ":material/show_chart:", hold=ticker)


def draw_charts(colors):
    names = {**data.scan_table()["company"].to_dict(), **FUNDS}
    asked = st.query_params.get("symbol", "").upper()
    ticker = st.session_state.get("chart_stock", asked)
    if ticker not in names:
        ticker = asked if asked in names else START
    # A link to another stock's chart changes the address, and the chart itself changes chart_stock
    if asked in names and asked != st.session_state.get("chart_address"):
        ticker = asked
    st.session_state["chart_stock"] = st.session_state["chart_address"] = st.query_params["symbol"] = ticker

    daily = data.load_bars(ticker)
    if daily.empty:
        with blocks.block("chart"):
            data.page_title("Charts", f"There are no price bars for {ticker} yet.")
            data.missing("fetch_bars.py")
        return
    others = {
        other: (data.load_bars(other), data.load_bars(other, within_day=True))
        for other in st.session_state.get("chart_compared", []) if other in names and other != ticker
    }
    with blocks.block("chart"):
        # One line of text above the chart, so that the chart itself fills the screen
        st.html('<h1 class="page-title">Charts</h1>')
        st.markdown(facts_line(charts.describe(daily["close"]), names[ticker]))
        chart_tool.draw(
            ticker, daily, data.load_bars(ticker, within_day=True), others, names, list(FUNDS), colors, st.context.theme.type == "dark",
            _change_stock, _change_compared, key=TOOL,
        )
        follow_price(ticker, daily.index[-1])
    with blocks.block("about", "Good to know"):
        st.markdown(
            "- **Move around:** drag the chart sideways and scroll to zoom. Drag the price scale to stretch it, and double-click it to reset.\n"
            "- **Draw:** pick a drawing tool beside the chart, then click on the chart. Click a drawing to change its color or remove it.\n"
            "- **What is kept:** your drawings, indicators and settings stay in this browser. There's no account.\n"
            "- **How fresh:** day, week and month bars go back ten years and add today's price while the market is open, with a delay. "
            "Bars of an hour or less go back 60 days and are updated after each close.\n"
            "- A pattern in a chart isn't evidence of what comes next."
        )
        if ticker not in FUNDS:
            draw_links(ticker)

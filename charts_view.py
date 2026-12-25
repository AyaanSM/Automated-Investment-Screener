"""The Charts page: one stock's price bars, averages, volume and RSI."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import blocks
import chart_engine as charts
import tool_data as data

START = "AAPL"
DAILY = {"3 months": 63, "6 months": 126, "1 year": 252}
LONG = "10 years"
WEEKS = {"6 months": 26, "1 year": 52, "2 years": 104}
SPANS = ["3 months", "6 months", "1 year", "2 years", LONG]
RSI = "RSI (14)"
AVERAGE_NAMES = {"Day": "{}-day average", "Week": "{}-week average"}


def facts_line(facts, name):
    """One sentence on where the price stands."""
    parts = []
    if facts["fullYear"]:
        parts.append("at its highest close in a year" if facts["belowHigh"] < 0.0005 else f"{facts['belowHigh']:.0%} below its highest close in a year")
    for count in (50, 200):
        over = facts[f"over{count}"]
        if over is not None:
            parts.append(f"{abs(over):.0%} {'above' if over >= 0 else 'below'} its {count}-day average")
    text = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else "too newly listed for averages"
    return f"**{name}** closed at **\\${facts['last']:,.2f}**, {text}."


def draw_bars(bars, shown, lines, with_rsi, colors):
    """bars holds the full history, so averages are already settled where the picture starts."""
    rows = 3 if with_rsi else 2
    figure = make_subplots(
        rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.68, 0.14, 0.18] if with_rsi else [0.82, 0.18],
    )
    view = bars.iloc[-shown:]
    rose = view["close"] >= view["open"]
    figure.add_candlestick(
        x=view.index, open=view["open"], high=view["high"], low=view["low"], close=view["close"], name="Price", row=1, col=1,
        increasing={"line": {"color": colors["accent"], "width": 1}, "fillcolor": colors["accent"]},
        decreasing={"line": {"color": colors["muted"], "width": 1}, "fillcolor": colors["surface"]}, showlegend=False,
    )
    styles = [("solid", colors["ink"]), ("dash", colors["ink"]), ("dot", colors["muted"])]
    for (label, values), (dash, color) in zip(lines.items(), styles):
        figure.add_scatter(
            x=view.index, y=values.iloc[-shown:], name=label, mode="lines", line={"width": 1.6, "dash": dash, "color": color},
            hovertemplate="%{y:,.2f}", row=1, col=1,
        )
    figure.add_bar(
        x=view.index, y=view["volume"], name="Volume", marker_color=[colors["accent"] if up else colors["faded"] for up in rose],
        marker_line_width=0, showlegend=False, hovertemplate="%{y:.3s}", row=2, col=1,
    )
    if with_rsi:
        figure.add_scatter(
            x=view.index, y=charts.rsi(bars["close"]).iloc[-shown:], name=RSI, mode="lines", showlegend=False,
            line={"width": 1.6, "color": colors["ink"]}, hovertemplate="%{y:.0f}", row=3, col=1,
        )
        for level in (30, 70):
            figure.add_hline(y=level, line={"width": 1, "dash": "dot", "color": colors["muted"]}, row=3, col=1)
        figure.update_yaxes(range=[0, 100], tickvals=[30, 70], title="RSI", row=3, col=1)
    data.plain_layout(figure, colors, 600 if with_rsi else 520, top=36)
    figure.update_xaxes(rangeslider_visible=False)
    figure.update_yaxes(tickprefix="$", row=1, col=1)
    figure.update_yaxes(nticks=3, title="Volume", row=2, col=1)
    if len(view) > 1 and (view.index[1:] - view.index[:-1]).days.to_numpy().max() < 6:
        figure.update_xaxes(rangebreaks=[{"bounds": ["sat", "mon"]}, {"values": charts.missing_days(view.index)}])
    st.plotly_chart(figure, key="price_chart")


def draw_long(ticker, colors):
    monthly = data.load("monthly")
    closes = monthly[ticker].dropna().iloc[-121:] if ticker in monthly else pd.Series(dtype=float)
    if len(closes) < 24:
        st.info("This company hasn't traded long enough for a ten-year chart. Pick a shorter time.")
        return
    figure = go.Figure(go.Scatter(x=closes.index, y=closes, mode="lines", line={"width": 2.5, "color": colors["accent"]}, hovertemplate="$%{y:,.2f}", name=ticker))
    log = closes.max() / closes.min() > 5
    data.plain_layout(figure, colors, 520)
    figure.update_yaxes(tickprefix="$")
    if log:
        steps = [step * 10.0 ** power for power in range(-3, 6) for step in (1, 2, 5)]
        inside = [step for step in steps if closes.min() * 0.9 <= step <= closes.max() * 1.1]
        figure.update_yaxes(type="log", tickvals=inside, ticktext=[f"{step:,g}" for step in inside])
    st.plotly_chart(figure, key="long_chart")
    note = "Month-end prices with dividends included."
    if log:
        note += " Equal steps up the side are equal percentage gains, so early years stay readable."
    st.caption(note)


def draw_links(ticker):
    first, second, _ = st.columns([1, 1, 2])
    with first:
        data.link_to("Stock", f"Open {ticker}'s page", ":material/description:", stock=ticker)
    with second:
        data.link_to("Returns", "Compare its returns", ":material/show_chart:", hold=ticker)


def draw_charts(colors):
    table = data.scan_table()
    if "chart_stock" not in st.session_state:
        asked = st.query_params.get("symbol", "").upper()
        st.session_state["chart_stock"] = asked if asked in table.index else st.session_state.get("kept_chart", START)
    with blocks.block("intro"):
        data.page_title("Charts", "See how a stock's price got to where it is. Pick a stock and how far back to look.")
        stock_box, span_box, line_box = st.columns([2.2, 3.4, 1.3], vertical_alignment="bottom")
        ticker = stock_box.selectbox("Stock", sorted(table.index), key="chart_stock", format_func=data.name_of(table), label_visibility="collapsed")
        span = span_box.segmented_control("Time", SPANS, default="6 months", required=True, key="chart_span", label_visibility="collapsed")
    st.session_state["kept_chart"] = st.query_params["symbol"] = ticker

    if span == LONG:
        with blocks.block("chart", table.at[ticker, "company"]):
            draw_long(ticker, colors)
            draw_links(ticker)
        return
    with line_box.popover("Lines", width="stretch"):
        # Two years of daily bars would be too thin to read, and three months of weekly ones too few.
        weekly = span == "2 years" or (span in WEEKS and st.toggle("Weekly bars", key="chart_weekly"))
        unit = "Week" if weekly else "Day"
        names = {AVERAGE_NAMES[unit].format(count): count for count in charts.AVERAGES[unit]}
        chosen = st.pills("Averages", list(names), selection_mode="multi", default=list(names)[-2:], key=f"chart_averages_{unit}")
        with_rsi = st.toggle(RSI, key="chart_rsi", help="0 to 100. Above 70 follows steady gains, below 30 steady losses")

    bars = data.load_bars(ticker)
    if bars.empty:
        data.missing("fetch_bars.py")
        return
    with blocks.block("chart"):
        st.markdown(facts_line(charts.describe(bars["close"]), table.at[ticker, "company"]))
        latest = bars.index[-1]
        if weekly:
            bars = charts.weekly(bars)
        lines = {name: charts.average(bars["close"], names[name]) for name in chosen}
        draw_bars(bars, min(WEEKS[span] if weekly else DAILY[span], len(bars)), lines, with_rsi, colors)
        st.caption(
            f"Green bars closed higher than they opened. Prices are adjusted for splits and dividends, through {latest:%B %d, %Y}. "
            "A pattern in a chart isn't evidence of what comes next."
        )
        blocks.words([
            ("Average", "The average price of the past days or weeks. It smooths out the daily ups and downs"),
            ("Volume", "How many shares changed hands"), ("RSI", blocks.explain("RSI")),
        ])
        draw_links(ticker)

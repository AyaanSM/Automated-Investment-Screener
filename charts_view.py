"""The Charts page: a full charting tool for one stock at a time. The chart itself is in site_chart.py."""

import streamlit as st

import blocks
import chart_engine as charts
import countries
import country_choice
import site_chart
import tool_data as data

STARTS = {"us": "AAPL", "in": "RELIANCE.NS"}
TOOL = "chart_tool"
BIGGEST = 15  # companies offered before the visitor searches


def facts_line(facts, name, sign="\\$"):
    """One sentence on where the price stands."""
    parts = []
    if facts["fullYear"]:
        parts.append("at its highest close in a year" if facts["belowHigh"] < 0.0005 else f"{facts['belowHigh']:.0%} below its highest close in a year")
    for count in (50, 200):
        over = facts[f"over{count}"]
        if over is not None:
            parts.append(f"level with its {count}-day average" if abs(over) < 0.005 else f"{abs(over):.0%} {'above' if over > 0 else 'below'} its {count}-day average")
    text = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else "too newly listed for averages"
    return f"**{name}** closed at **{sign}{countries.grouped(facts['last'], 2, country_choice.current())}**, {text}."


def _change_stock(ticker):
    st.session_state["chart_stock"] = ticker


def draw_links(ticker):
    first, second, _ = st.columns([1, 1, 2])
    with first:
        data.link_to("Stock", f"Open {countries.short(ticker)}'s page", ":material/description:", stock=ticker)
    with second:
        data.link_to("Returns", "Compare its returns", ":material/show_chart:", hold=ticker)


def draw_charts(colors):
    names, country = site_chart.names(), country_choice.current()
    asked = st.query_params.get("symbol", "").upper()
    ticker = st.session_state.get("chart_stock", asked)
    if ticker not in names:
        ticker = asked if asked in names else STARTS[country.code]
    # A link to another stock's chart changes the address, and the chart itself changes chart_stock
    if asked in names and asked != st.session_state.get("chart_address"):
        ticker = asked
    st.session_state["chart_stock"] = st.session_state["chart_address"] = st.query_params["symbol"] = ticker

    daily = data.load_bars(ticker)
    if daily.empty:
        with blocks.block("chart"):
            data.page_title("Charts", f"There are no price bars for {countries.short(ticker)} yet.")
            data.missing("fetch_bars.py")
        return
    with blocks.block("chart"):
        st.html('<h1 class="page-title">Charts</h1>')
        largest = data.scan_table()["marketCap"].nlargest(BIGGEST).index
        choices = {"Big companies": {symbol: names[symbol] for symbol in largest}, **site_chart.market_choices()}
        site_chart.stock(ticker, colors, TOOL, change=_change_stock, choices=choices, search=True)
        # Below the chart, so that the chart is the first thing on a phone
        st.markdown(facts_line(charts.describe(daily["close"]), names[ticker], "" if ticker in site_chart.NOT_DOLLARS else country.sign.replace("$", "\\$")))
    with blocks.block("about", "Good to know"):
        st.markdown(
            "- **Move around:** drag the chart sideways and scroll to zoom. Drag the price scale to stretch it, and double-click it to reset.\n"
            "- **Technical or Fundamental:** the first shows the price with indicators and drawing tools. The second shows sales, profit, P/E and the rest of the business below the price. Pick a ready-made set, or choose your own with Add figures.\n"
            "- **Draw:** pick a drawing tool beside the chart, then click on the chart. Click a drawing to change its color or remove it.\n"
            "- **What is kept:** your drawings, indicators and settings stay in this browser.\n"
            "- **How fresh:** day, week and month bars go back as far as the free data does, 20 years or more for most companies, " + ("and add today's price while the market is open, with a delay. " if country is countries.US else "up to the last saved close. ") +
            "Bars of an hour or less go back 60 days and are updated after each close.\n"
            "- A pattern in a chart isn't evidence of what comes next."
        )
        if ticker in data.scan_table().index:
            draw_links(ticker)

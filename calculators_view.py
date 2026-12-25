"""The Calculators page. Only drawing happens here; the math is in valuation.py."""

import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import countries
import country_choice
import scan_engine
import tables
import tool_data as data
import valuation

REVERSE, EARNINGS, MARGINS, RETURNS = "What growth is priced in?", "Value from earnings", "Value from margins", "My yearly return"
DEFAULT_STOCKS = {"us": "AAPL", "in": "TCS.NS"}


def _number(value, fallback):
    return float(value) if pd.notna(value) and np.isfinite(value) else fallback


def pick_stock(table, key):
    """A stock to start from. Its numbers fill the boxes, which can then be changed."""
    first = DEFAULT_STOCKS[country_choice.current().code]
    ticker = st.selectbox(
        "Start from a stock", sorted(table.index), index=sorted(table.index).index(first) if first in table.index else 0,
        key=country_choice.stored(key), format_func=data.name_of(table),
    )
    return ticker, table.loc[ticker]


def _unit():
    """(what company-sized amounts are counted in, its name in a label): billions of dollars or crores of rupees."""
    country = country_choice.current()
    return scan_engine.company_unit(country), "$B" if country is countries.US else "₹ crore"


def _large(amount, digits=1):
    """An amount that was typed in _unit(), in words: $1.2B or ₹4,500 crore."""
    if country_choice.current() is countries.US:
        return f"${amount:,.{digits}f}B"
    return countries.money(amount * countries.CRORE, countries.INDIA)


def _exact(amount, digits=0):
    return countries.exact(amount, country_choice.current(), digits)


def result(title, body):
    st.html(f'<div class="notice"><div class="result-title">{title}</div>{body}</div>')


def percent_input(place, label, value, key, low=-50.0, high=100.0, step=0.5, help=None):
    return place.number_input(label, float(low), float(high), float(np.clip(round(value, 1), low, high)), step, "%.1f", key=key, help=help) / 100


def draw_reverse(table, colors):
    st.markdown("Works backwards from today's price to the growth that buyers must be expecting. Then you judge whether that's believable.")
    inputs, output = st.columns([1, 1.5], gap="large")
    with inputs:
        ticker, row = pick_stock(table, "reverse_stock")
        size, name = _unit()
        cash = st.number_input(f"Free cash flow, past year ({name})", 0.0, 1e8, max(round(_number(row["freeCashflow"], 0) / size, 2), 0.0), key=f"reverse_cash_{ticker}")
        value = st.number_input(f"Market value ({name})", 0.0, 1e8, round(_number(row["marketCap"], 0) / size, 1), key=f"reverse_value_{ticker}")
        wanted = percent_input(st, "Yearly return you want (%)", 9.0, "reverse_wanted", 1, 30)
        years = st.slider("Years of fast growth", 5, 20, 10, key="reverse_years")
        final = percent_input(st, "Growth after that (%)", 2.5, "reverse_final", 0, 5, help="Forever. Above the growth of the whole economy, around 4%, a company would end up larger than the economy.")
    with output:
        if cash <= 0:
            result("No free cash flow to work with", f"{countries.short(ticker)} didn't produce free cash flow over the past year, so this method can't price it. Try Value from margins.")
            return
        try:
            growth = valuation.implied_growth(value, cash, years, wanted, final)
        except ValueError as error:
            result("Check the inputs", str(error))
            return
        if growth is None:
            result("Off the scale", "No growth between -50% and 100% a year explains this price.")
            return
        past = row.get("revenueGrowth5y")
        compare = f" Its sales grew {past:.0%} a year over the past five." if pd.notna(past) else ""
        result(
            f"{growth:+.1%} a year",
            f"To earn you {wanted:.1%} a year, {countries.short(ticker)}'s free cash flow must grow {growth:.1%} a year for {years} years, "
            f"then {final:.1%} a year forever.{compare}",
        )
        rates = np.linspace(max(wanted - 0.03, final + 0.01), wanted + 0.03, 25)
        curve = [valuation.implied_growth(value, cash, years, rate, final) for rate in rates]
        figure = go.Figure(go.Scatter(x=rates, y=curve, mode="lines", line={"width": 2, "color": colors["accent"]}, hovertemplate="Want %{x:.1%}: needs %{y:.1%}<extra></extra>"))
        figure.add_scatter(x=[wanted], y=[growth], mode="markers", marker={"size": 11, "color": colors["accent"], "line": {"width": 2, "color": colors["surface"]}}, hoverinfo="skip")
        data.plain_layout(figure, colors, 260)
        figure.update_xaxes(tickformat=".0%", title="Yearly return you want")
        figure.update_yaxes(tickformat=".0%")
        figure.update_layout(showlegend=False, hovermode="closest")
        st.markdown("**Growth needed, for each return you might want**")
        st.plotly_chart(figure, key="reverse_chart")
    st.caption("Debt and cash are ignored, and one unusual year of cash flow distorts the answer. Banks and insurers don't fit this method.")


def draw_earnings(table):
    st.markdown("What the share price could be if earnings grow at your rate and the market pays your P/E at the end.")
    inputs, output = st.columns([1, 1.5], gap="large")
    with inputs:
        ticker, row = pick_stock(table, "earnings_stock")
        sign = country_choice.current().sign
        price = st.number_input(f"Share price ({sign})", 0.01, 1e6, max(_number(row["price"], 100.0), 0.01), key=f"earnings_price_{ticker}")
        eps = st.number_input(f"Earnings per share, past year ({sign})", -1e4, 1e5, round(_number(row.get("trailingEps"), 0.0), 2), key=f"earnings_eps_{ticker}")
        past = _number(row.get("revenueGrowth5y"), 0.08) * 100
        growth = percent_input(st, "Earnings growth a year (%)", min(max(past, 0), 20), f"earnings_growth_{ticker}")
        years = st.slider("Years", 1, 15, 5, key="earnings_years")
        multiple = st.number_input("P/E at the end", 1.0, 100.0, float(np.clip(round(_number(row["forwardPE"], 18.0), 1), 1, 30)), 0.5, key=f"earnings_pe_{ticker}")
        dividend = _number(row["dividendYield"], 0)
    with output:
        if eps <= 0:
            result("No earnings to grow", f"{countries.short(ticker)} lost money over the past year. Try Value from margins, which starts from sales.")
            return
        found = valuation.earnings_outlook(price, eps, growth, years, multiple, dividend)
        result(
            f"{_exact(found['price'], 2)} in {years} years",
            f"That's {found['yearlyReturn']:+.1%} a year from {_exact(price, 2)}" + (f", counting a {dividend:.1%} dividend." if dividend > 0.0005 else "."),
        )
        draw_grid(
            "Yearly return, by growth and final P/E", [growth + step for step in (-0.05, -0.025, 0, 0.025, 0.05)], [multiple * scale for scale in (0.6, 0.8, 1, 1.2, 1.4)],
            lambda g, m: valuation.earnings_outlook(price, eps, g, years, m, dividend)["yearlyReturn"], "Growth", lambda m: f"P/E {m:.0f}",
        )
    st.caption(f"The starting growth is {'the company\'s own sales growth over five years' if 'revenueGrowth5y' in row and pd.notna(row['revenueGrowth5y']) else 'a round 8%'}, capped at 20%. Few companies keep that up for long.")


def draw_margins(table):
    st.markdown("For companies whose profits don't show their potential yet. You set the margin they could reach.")
    inputs, output = st.columns([1, 1.5], gap="large")
    with inputs:
        ticker, row = pick_stock(table, "margin_stock")
        size, name = _unit()
        value = st.number_input(f"Market value ({name})", 0.01, 1e8, max(round(_number(row["marketCap"], size) / size, 2), 0.01), key=f"margin_value_{ticker}")
        sales = st.number_input(f"Sales, past year ({name})", 0.0, 1e8, round(_number(row.get("totalRevenue"), 0) / size, 2), key=f"margin_sales_{ticker}")
        growth = percent_input(st, "Sales growth a year (%)", min(max(_number(row["revenueGrowth"], 0.08) * 100, 0), 25), f"margin_growth_{ticker}")
        margin = percent_input(st, "Net margin at the end (%)", max(_number(row.get("profitMargins"), 0.1) * 100, 1), f"margin_margin_{ticker}", 0, 80)
        years = st.slider("Years", 1, 15, 5, key="margin_years")
        multiple = st.number_input("P/E at the end", 1.0, 100.0, 20.0, 0.5, key="margin_pe")
        dilution = percent_input(st, "New shares a year (%)", _number(row.get("shareChange1y"), 0) * 100, f"margin_shares_{ticker}", -15, 30, help="Negative if the company buys back shares")
    with output:
        if sales <= 0:
            result("No sales to work with", "Enter the company's yearly sales to continue.")
            return
        found = valuation.margin_outlook(value, sales, growth, years, margin, multiple, dilution)
        if not np.isfinite(found["yearlyReturn"]):
            result("Worth nothing on these numbers", "Raise the margin above zero.")
            return
        result(
            f"{found['yearlyReturn']:+.1%} a year",
            f"Profit would reach {_large(found['profit'], 2)}, and today's shares would be worth {_large(found['value'])} against {_large(value)} now.",
        )
        draw_grid(
            "Yearly return, by growth and final margin", [growth + step for step in (-0.1, -0.05, 0, 0.05, 0.1)], [margin * scale for scale in (0.5, 0.75, 1, 1.25, 1.5)],
            lambda g, m: valuation.margin_outlook(value, sales, g, years, m, multiple, dilution)["yearlyReturn"], "Growth", lambda m: f"{m:.1%} margin",
        )
    st.caption("Dividends aren't counted here.")


def draw_grid(title, rows, columns, measure, corner, name):
    st.markdown(f"**{title}**")
    tables.draw(
        pd.DataFrame({corner: [f"{row:.1%}" for row in rows], **{name(column): [f"{measure(row, column):+.1%}" for row in rows] for column in columns}}),
        hide_index=True, row_height=36,
    )


def draw_returns():
    st.markdown(data.words("Your real yearly return when money went in and out at different times, and what SPY would have made with the same deposits."))
    this_year = datetime.date.today().year
    start = pd.DataFrame({
        "Date": [datetime.date(this_year - 3, 1, 15), datetime.date(this_year - 2, 6, 1), datetime.date(this_year - 1, 9, 1)],
        "Amount": [5000.0, 2500.0, -1000.0],
    })
    inputs, output = st.columns([1, 1.5], gap="large")
    with inputs:
        rows = st.data_editor(
            start, num_rows="dynamic", hide_index=True, key="return_flows",
            column_config={
                "Date": st.column_config.DateColumn(format="MMM D, YYYY", required=True, max_value=datetime.date.today()),
                "Amount": st.column_config.NumberColumn(format=f"{country_choice.current().sign}%,.2f", required=True, help="Positive for money you put in, negative for money you took out"),
            },
        )
        today = st.number_input(f"Worth today ({country_choice.current().sign})", 0.0, 1e10, 8200.0, 100.0, key="return_today")
        st.caption("Put money in as a positive number and take it out as a negative one. Nothing you type is saved.")
    with output:
        rows = rows.dropna()
        flows = pd.Series(-rows["Amount"].to_numpy(dtype=float), index=pd.to_datetime(rows["Date"])).groupby(level=0).sum()
        now = pd.Timestamp.now().normalize()
        final = pd.concat([flows, pd.Series([today], index=[now])])
        try:
            rate = valuation.money_weighted_return(final)
        except ValueError as error:
            result("Not enough to go on", str(error))
            return
        if rate is None:
            result("No single answer", "These amounts don't have one yearly return. Check the signs and dates.")
            return
        put_in = float(rows["Amount"].sum())
        gain = today - put_in
        monthly = data.load("monthly")
        market = None
        if data.benchmark() in monthly:
            latest = data.load("funds")[data.benchmark()].dropna().iloc[-1:]
            prices = pd.concat([monthly[data.benchmark()].dropna(), latest]).sort_index()
            market = valuation.grown_like(final, prices)
        body = f"You put in {_exact(put_in)} after withdrawals and {'gained' if gain >= 0 else 'lost'} {_exact(abs(gain))}."
        if market is not None:
            gap = today - market
            body += f" The same deposits in SPY would be worth about {_exact(market)}, so you're {_exact(abs(gap))} {'ahead' if gap >= 0 else 'behind'}."
        else:
            body += " Your first deposit is too old to compare with SPY here."
        result(f"{rate:+.1%} a year", data.words(body))
    st.caption(data.words("This is the money-weighted return, called XIRR in spreadsheets. SPY uses month-end prices with dividends, before taxes and fees."))


PER_SHARE = ("Earnings per share", "The profit that belongs to one share")
WORDS = {
    REVERSE: [
        ("Free cash flow", "The cash left over after running the business and paying for equipment"),
        ("Market value", "What all the company's shares cost together"),
    ],
    EARNINGS: [PER_SHARE, ("P/E", blocks.explain("P/E"))],
    MARGINS: [("Net margin", blocks.explain("Net margin")), ("P/E", blocks.explain("P/E"))],
}


def draw_calculators(colors):
    table = data.scan_table()
    with blocks.block("intro"):
        data.page_title("Calculators", "Test what a price assumes, using a company's own numbers as the starting point.")
        choice = st.segmented_control("Calculator", [REVERSE, EARNINGS, MARGINS, RETURNS], default=REVERSE, required=True, key="calculator", label_visibility="collapsed")
    with blocks.block("sum", choice):
        if choice == REVERSE:
            draw_reverse(table, colors)
        elif choice == EARNINGS:
            draw_earnings(table)
        elif choice == MARGINS:
            draw_margins(table)
        else:
            draw_returns()
            return
        blocks.words(WORDS[choice])
        st.caption("These are what-if sums, not forecasts. Small changes to the inputs move the answer a lot, which is why each result shows a range.")

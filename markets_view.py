"""The Market page: today's market first, then its health, its groups and other markets."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import price_signals as signals
import tool_data as data
from today_view import draw_today

INDEX_FUNDS = {
    "SPY": "Large companies (S&P 500)", "RSP": "S&P 500, every company equal", "QQQ": "Nasdaq-100",
    "DIA": "Dow 30", "IJH": "Mid-sized companies (S&P 400)", "IWM": "Small companies (Russell 2000)",
    "VEA": "Developed markets abroad", "VWO": "Emerging markets", "TLT": "Long-term US government bonds",
    "AGG": "US bonds", "GLD": "Gold", "VNQ": "US real estate", "IBIT": "Bitcoin",
}
AVERAGES = {"200-day average": "above200", "50-day average": "above50", "20-day average": "above20"}


def describe(last, before):
    share = last["above200"]
    if share >= 0.6:
        mood = "Most of the market is rising."
    elif share >= 0.4:
        mood = "The market is split."
    else:
        mood = "Most of the market is falling."
    change = (share - before["above200"]) * 100
    moved = "about the same as" if abs(change) < 2 else f"{abs(change):.0f} points {'more' if change > 0 else 'fewer'} than"
    return mood, (
        f"{share:.0%} of stocks trade above their 200-day average, {moved} a month ago. "
        "When only a few large companies carry an index, this number falls first."
    )


def line_chart(series, colors, percent):
    figure = go.Figure(go.Scatter(
        x=series.index, y=series, mode="lines", line={"width": 2, "color": colors["accent"]},
        hovertemplate="%{y:.0%}<extra></extra>" if percent else "%{y}<extra></extra>",
    ))
    data.plain_layout(figure, colors, 300)
    if percent:
        figure.update_yaxes(tickformat=".0%", range=[0, 1])
        figure.add_hline(y=0.5, line={"width": 1, "color": colors["muted"], "dash": "dot"})
    return figure


def two_way_bars(up, down, names, colors):
    """Counts above and below the line, so both sides share one scale."""
    figure = go.Figure()
    for values, sign, name, color in ((up, 1, names[0], colors["accent"]), (down, -1, names[1], colors["faded"])):
        figure.add_bar(
            x=values.index, y=values * sign, customdata=values, name=name, marker={"color": color},
            hovertemplate="%{customdata:.0f}",
        )
    data.plain_layout(figure, colors, 300, top=36)
    largest = max(up.max(), down.max(), 1)
    step = next(s for s in (5, 10, 25, 50, 100, 200, 500) if largest / s <= 3.5 or s == 500)
    ticks = [n * step for n in range(-int(down.max() // step) - 1, int(up.max() // step) + 2)]
    figure.update_yaxes(tickvals=ticks, ticktext=[f"{abs(tick)}" for tick in ticks])
    figure.update_layout(barmode="relative", bargap=0.15)
    return figure


def draw_breadth(breadth, colors):
    last, before = breadth.iloc[-1], breadth.iloc[-min(22, len(breadth))]
    mood, detail = describe(last, before)
    data.page_title(mood, detail)
    tiles = st.container(border=True, key="kpis").columns(4)
    tiles[0].metric("Above 200-day average", f"{last['above200']:.0%}", f"{(last['above200'] - before['above200']) * 100:+.0f} pts in a month", delta_color="off")
    tiles[1].metric("Above 50-day average", f"{last['above50']:.0%}", f"{(last['above50'] - before['above50']) * 100:+.0f} pts in a month", delta_color="off")
    tiles[2].metric("New yearly highs", f"{last['highs']:.0f}", help="Stocks that closed at a 52-week high on the last trading day")
    tiles[3].metric("New yearly lows", f"{last['lows']:.0f}", help="Stocks that closed at a 52-week low on the last trading day")

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Share of stocks above their average**")
        name = st.segmented_control("Average", list(AVERAGES), default="200-day average", required=True, label_visibility="collapsed", key="breadth_average")
        st.plotly_chart(line_chart(breadth[AVERAGES[name]], colors, True), key="breadth_line")
    with right:
        st.markdown("**Stocks making extreme moves**")
        kind = st.segmented_control(
            "Moves", ["Yearly highs and lows", "Days of 4% or more"], default="Yearly highs and lows", required=True,
            label_visibility="collapsed", key="breadth_moves",
        )
        pair = (("highs", "lows"), ("New highs", "New lows")) if kind.startswith("Yearly") else (("up4", "down4"), ("Up 4% or more", "Down 4% or more"))
        st.plotly_chart(two_way_bars(breadth[pair[0][0]], breadth[pair[0][1]], pair[1], colors), key="breadth_bars")


def percent_columns(names):
    return {name: st.column_config.NumberColumn(format="%.1f%%") for name in names}


def draw_groups(table):
    by = st.segmented_control("Group by", ["Sectors", "Industries"], default="Sectors", required=True, label_visibility="collapsed", key="group_by")
    column = "sector" if by == "Sectors" else "industry"
    if not table[column].notna().any():
        data.missing("fetch_data.py")
        return
    groups = signals.group_strength(table, column)
    st.dataframe(
        pd.DataFrame({
            by[:-1] if by == "Sectors" else "Industry": groups.index, "Stocks": groups["stocks"], "Strength": groups["strength"],
            "1 month": groups["return1m"] * 100, "3 months": groups["return3m"] * 100, "1 year": groups["return1y"] * 100,
            "In an uptrend": groups["above200"] * 100, "Sales growth": groups["revenueGrowth"] * 100,
            "Profit growth": groups["incomeGrowth"] * 100, "Forward P/E": groups["forwardPE"],
        }),
        hide_index=True, row_height=36, placeholder="n/a", height=36 * (min(len(groups), 14) + 1) + 3,
        column_config={
            "Strength": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f", color="primary", help="Median return rank of its stocks, from 0 to 100"),
            **percent_columns(["1 month", "3 months", "1 year", "Sales growth", "Profit growth"]),
            "In an uptrend": st.column_config.NumberColumn(format="%.0f%%", help="Share of its stocks above their 200-day average"),
            "Forward P/E": st.column_config.NumberColumn(format="%.1f"),
        },
    )
    note = "Every figure is the median stock, so one giant can't decide a whole group."
    if by == "Industries":
        note += " Industries with fewer than five stocks here are left out."
    st.caption(note)


def price_list(prices, names, label):
    prices = prices.dropna(axis=1, how="all").ffill()
    last = prices.iloc[-1]

    def change(days):
        return (last / prices.iloc[max(-1 - days, -len(prices))] - 1) * 100

    rows = pd.DataFrame({
        label: [names.get(column, column) for column in prices], "1 week": change(signals.WEEK).to_numpy(),
        "1 month": change(signals.MONTH).to_numpy(), "3 months": change(signals.QUARTER).to_numpy(),
        "1 year": change(signals.YEAR).to_numpy(),
        "Past year": [(prices[column].iloc[::5] / prices[column].dropna().iloc[0] * 100).dropna().round(1).tolist() for column in prices],
    }).sort_values("3 months", ascending=False)
    st.dataframe(
        rows, hide_index=True, row_height=36, height=36 * (len(rows) + 1) + 3,
        column_config={**percent_columns(["1 week", "1 month", "3 months", "1 year"]), "Past year": st.column_config.LineChartColumn(width=130, color="primary")},
    )


def draw_health(breadth, colors):
    if breadth.empty:
        data.page_title("Market health", "How many stocks are taking part in the market's moves.")
        data.missing("fetch_data.py")
        return
    draw_breadth(breadth, colors)
    st.caption(
        f"Counts cover the {int(breadth['stocks'].iloc[-1]):,} stocks in Offherd, not the whole exchange, "
        f"through {breadth.index.max():%B %d, %Y}. Today's list is used for past dates, so companies that failed "
        "or were bought are missing."
    )


def draw_other_markets(funds, commodities):
    data.page_title("Other markets", "Indexes, bonds, gold and raw materials, best quarter first.")
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Indexes and funds", anchor=False)
        chosen = funds[[ticker for ticker in INDEX_FUNDS if ticker in funds]]
        if len(chosen):
            price_list(chosen, INDEX_FUNDS, "Market")
            st.caption(f"Measured with funds that track each market, dividends included, through {chosen.index.max():%B %d, %Y}.")
    with right:
        st.subheader("Raw materials", anchor=False)
        if commodities.empty:
            data.missing("fetch_data.py")
        else:
            price_list(commodities, {}, "Material")
            st.caption("Nearest futures contract. Moving to the next contract can cause a jump that nobody earned or lost.")


VIEWS = ("Today", "Market health", "Sectors and industries", "Other markets")


def draw_markets(colors):
    # The choice is kept in the address, so a link or the Back button returns to the same view.
    view = st.segmented_control(
        "View", VIEWS, default=VIEWS[0], required=True, label_visibility="collapsed", key="view", bind="query-params",
    )
    if view == "Market health":
        draw_health(data.load("breadth"), colors)
    elif view == "Sectors and industries":
        data.page_title("Sectors and industries", "Which parts of the market lead, measured by their typical stock.")
        draw_groups(data.scan_table())
    elif view == "Other markets":
        draw_other_markets(data.load("funds"), data.load("commodities"))
    else:
        draw_today(colors)

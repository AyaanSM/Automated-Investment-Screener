"""The Market Dashboard and its views. The first ones are in dashboard_view.py; market health, sectors and past returns are here."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import price_signals as signals
import tool_data as data
from dashboard_view import draw_dashboard, draw_movers_view, draw_news_view

INDEX_FUNDS = {
    "SPY": "Large companies (S&P 500)", "RSP": "S&P 500, every company equal", "QQQ": "Nasdaq-100",
    "DIA": "Dow 30", "IJH": "Mid-sized companies (S&P 400)", "IWM": "Small companies (Russell 2000)",
    "VEA": "Developed markets abroad", "VWO": "Emerging markets", "TLT": "Long-term US bonds",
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


def draw_breadth(breadth, colors, intro):
    last, before = breadth.iloc[-1], breadth.iloc[-min(22, len(breadth))]
    mood, detail = describe(last, before)
    with intro:
        data.page_title(mood, detail)
        tiles = st.container(key="kpis").columns(4)
        tiles[0].metric("Above 200-day average", f"{last['above200']:.0%}", f"{(last['above200'] - before['above200']) * 100:+.0f} pts in a month", delta_color="off")
        tiles[1].metric("Above 50-day average", f"{last['above50']:.0%}", f"{(last['above50'] - before['above50']) * 100:+.0f} pts in a month", delta_color="off")
        tiles[2].metric("New yearly highs", f"{last['highs']:.0f}", help="Stocks that closed at a 52-week high on the last trading day")
        tiles[3].metric("New yearly lows", f"{last['lows']:.0f}", help="Stocks that closed at a 52-week low on the last trading day")

        blocks.words([
            ("200-day average", "The average price of the past 200 trading days. Trading above it is a simple sign that a stock is rising"),
            ("50-day average", "The same over 50 trading days, so it turns sooner"),
            ("New yearly highs", "Stocks at their highest closing price in a year"),
            ("New yearly lows", "Stocks at their lowest closing price in a year"),
        ])

    left, right = st.columns(2)
    with left, blocks.block("breadth", "Share of stocks above their average", "A higher line means that more of the market is rising.", fill=True):
        name = st.segmented_control("Average", list(AVERAGES), default="200-day average", required=True, label_visibility="collapsed", key="breadth_average")
        st.plotly_chart(line_chart(breadth[AVERAGES[name]], colors, True), key="breadth_line")
    with right, blocks.block("extremes", "Stocks making extreme moves", "How many moved up and how many moved down each day.", fill=True):
        kind = st.segmented_control(
            "Moves", ["Yearly highs and lows", "Days of 4% or more"], default="Yearly highs and lows", required=True,
            label_visibility="collapsed", key="breadth_moves",
        )
        pair = (("highs", "lows"), ("New highs", "New lows")) if kind.startswith("Yearly") else (("up4", "down4"), ("Up 4% or more", "Down 4% or more"))
        st.plotly_chart(two_way_bars(breadth[pair[0][0]], breadth[pair[0][1]], pair[1], colors), key="breadth_bars")


def percent_columns(names):
    return {name: st.column_config.NumberColumn(format="%.1f%%") for name in names}


def draw_groups(table):
    with blocks.block("groups", "How each group is doing", "The groups with the strongest prices come first."):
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
        blocks.words([
            ("Strength", blocks.explain("Strength")), ("In an uptrend", "Share of its stocks above their 200-day average price"),
            ("Sales growth", blocks.explain("Revenue growth")), ("Forward P/E", blocks.explain("Forward P/E")),
        ])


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
        column_config={**percent_columns(["1 week", "1 month", "3 months", "1 year"]), "Past year": st.column_config.LineChartColumn(width=80, color="primary")},
    )


def draw_health(breadth, colors, intro):
    if breadth.empty:
        with intro:
            data.page_title("Market health", "How many stocks are taking part in the market's moves.")
            data.missing("fetch_data.py")
        return
    draw_breadth(breadth, colors, intro)
    st.caption(
        f"Counts cover the {int(breadth['stocks'].iloc[-1]):,} stocks in Offherd, not the whole exchange, "
        f"through {breadth.index.max():%B %d, %Y}. Today's list is used for past dates, so companies that failed "
        "or were bought are missing."
    )


def draw_other_markets(funds, commodities):
    left, right = st.columns([1.2, 1])
    with left, blocks.block("indexes", "Indexes and funds", "What each part of the market returned.", fill=True):
        chosen = funds[[ticker for ticker in INDEX_FUNDS if ticker in funds]]
        if len(chosen):
            price_list(chosen, INDEX_FUNDS, "Market")
            st.caption(f"Measured with funds that track each market, dividends included, through {chosen.index.max():%B %d, %Y}.")
    with right, blocks.block("materials", "Raw materials", "How the price of each one changed.", fill=True):
        if commodities.empty:
            data.missing("fetch_data.py")
        else:
            price_list(commodities, {}, "Material")
            st.caption("Nearest futures contract. Moving to the next contract can cause a jump that nobody earned or lost.")


VIEWS = {
    "Dashboard": "dashboard", "Big movers": "swap_vert", "News and dates": "newspaper", "Market health": "favorite",
    "Sectors and industries": "category", "Past returns": "calendar_month",
}
OLD_VIEWS = {"Today": "Dashboard", "Other markets": "Past returns"}


def follow_old_link():
    """Addresses from before the page became the Market Dashboard still open the right view."""
    asked = st.query_params.get("view")
    if asked in OLD_VIEWS:
        st.session_state["view"] = OLD_VIEWS[asked]
    elif not asked and "movers" in st.query_params and "view" not in st.session_state:
        st.session_state["view"] = "Big movers"


def draw_markets(colors):
    # The choice is kept in the address, so a link or the Back button returns to the same view.
    follow_old_link()
    with st.container(key="mk_views"):
        # The icons are added here, because an icon in a label would end up in the address too.
        icons = "".join(
            f'.st-key-mk_views button:nth-of-type({n}) p::before {{content: "{icon}";}}' for n, icon in enumerate(VIEWS.values(), 1)
        )
        st.html(f"""<style>{icons}
        .st-key-mk_views button p {{display: flex; align-items: center; gap: .45rem; font-size: 1.05rem; font-weight: 600;}}
        .st-key-mk_views button p::before {{font-family: "Material Symbols Rounded"; font-size: 1.3rem; font-weight: 400; line-height: 1; font-feature-settings: "liga";}}
        </style>""")
        view = st.segmented_control(
            "View", list(VIEWS), default="Dashboard", required=True, label_visibility="collapsed", key="view", bind="query-params",
        )
    if view == "Dashboard":
        draw_dashboard(colors)
        return
    if view == "Big movers":
        draw_movers_view(colors)
        return
    if view == "News and dates":
        draw_news_view(colors)
        return
    intro = blocks.block("intro")
    if view == "Market health":
        draw_health(data.load("breadth"), colors, intro)
    elif view == "Sectors and industries":
        with intro:
            data.page_title("Sectors and industries", "Which parts of the market lead, measured by their typical stock.")
        draw_groups(data.scan_table())
    else:
        with intro:
            data.page_title("Past returns", "What indexes, bonds, gold and raw materials did over a week, a month and a year.")
        draw_other_markets(data.load("funds"), data.load("commodities"))

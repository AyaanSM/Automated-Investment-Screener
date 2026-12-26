"""The Market Dashboard: its two rows of buttons, and the views of market health, industries and past returns.

VIEWS holds every view and its parts, so a page without one of them only has to leave it out there.
"""

from functools import partial
from typing import NamedTuple

import pandas as pd
import streamlit as st

import blocks
import calendar_view as calendar
import macro_view as macro
import market_sections as sections
import price_signals as signals
import pulse_view as pulse
import site_chart
import tables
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
        share = (breadth[[AVERAGES[name]]] * 100).set_axis([f"Above {name}"], axis=1)
        site_chart.lines(share, colors, "breadth_line", unit="%", together=False, height=320, digits=0)
    with right, blocks.block("extremes", "Stocks making extreme moves", "How many moved up and how many moved down each day.", fill=True):
        kind = st.segmented_control(
            "Moves", ["Yearly highs and lows", "Days of 4% or more"], default="Yearly highs and lows", required=True,
            label_visibility="collapsed", key="breadth_moves",
        )
        pair = (("highs", "lows"), ("New highs", "New lows")) if kind.startswith("Yearly") else (("up4", "down4"), ("Up 4% or more", "Down 4% or more"))
        counts = breadth[list(pair[0])].set_axis(pair[1], axis=1)
        site_chart.lines(counts, colors, "breadth_moves_chart", unit="", together=False, height=320, digits=0)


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
        tables.draw(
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
    prices = prices.dropna(axis=1, thresh=min(signals.MONTH, len(prices))).ffill()  # a market with a few days has no past to show
    last = prices.iloc[-1]

    def change(days):
        return (last / prices.iloc[max(-1 - days, -len(prices))] - 1) * 100

    charts = data.small_charts(prices, prices.columns)
    rows = pd.DataFrame({
        label: [names.get(column, column) for column in prices], "1 week": change(signals.WEEK).to_numpy(),
        "1 month": change(signals.MONTH).to_numpy(), "3 months": change(signals.QUARTER).to_numpy(),
        "1 year": change(signals.YEAR).to_numpy(),
        "Past year": [charts.get(column) for column in prices],
    }).sort_values("3 months", ascending=False)
    tables.draw(
        rows, hide_index=True, row_height=36, height=36 * (len(rows) + 1) + 3,
        column_config={**percent_columns(["1 week", "1 month", "3 months", "1 year"]), "Past year": st.column_config.ImageColumn(width=240, help="A candle a week, made of closing prices")},
    )


def draw_health(breadth, colors, intro):
    if breadth.empty:
        with intro:
            data.page_title("Market health", "How many stocks are taking part in the market's moves.")
            data.missing("fetch_data.py")
        return
    draw_breadth(breadth, colors, intro)
    st.caption(
        f"Counts cover the {int(breadth['stocks'].iloc[-1]):,} largest and most-traded stocks, not the whole exchange, "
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


def draw_health_view(colors):
    draw_health(data.load("breadth"), colors, blocks.block("intro"))


def draw_industries_view(colors):
    with blocks.block("intro"):
        data.page_title("Industries", "Which parts of the market lead, measured by their typical stock.")
    draw_groups(data.core_table())


def draw_returns_view(colors):
    with blocks.block("intro"):
        data.page_title("Past returns", "What indexes, bonds, gold and raw materials did over a week, a month and a year.")
    draw_other_markets(data.load("funds"), data.load("commodities"))


class View(NamedTuple):
    icon: str
    parts: dict  # {name: function that draws it}. A view with one part has no second row of buttons


def _section(key):
    return partial(sections.draw_section, key)


FIRST = "Dashboard"
VIEWS = {
    FIRST: View("dashboard", {FIRST: None}),
    pulse.VIEW: View(pulse.ICON, {pulse.VIEW: lambda colors: pulse.draw_pulse(colors, draw_industries_view)}),
    "Big movers": View("swap_vert", {"Big movers": draw_movers_view}),
    "News": View("newspaper", {"News": draw_news_view}),
    "US stocks": View("monitoring", {
        "Sectors": _section("sectors"),
        "Industries": draw_industries_view,
        "Kinds of stocks": _section("factors"),
        "Market health": draw_health_view,
        "Past returns": draw_returns_view,
    }),
    "World": View("public", {
        "World indexes": _section("indexes"),
        "Countries": _section("countries"),
        "Economies": macro.draw_economies,
    }),
    "Rates and bonds": View("percent", {
        "Yield curve": macro.draw_curve,
        "World rates": macro.draw_world_rates,
        "Rate gaps": macro.draw_gaps,
        "Bonds": _section("bonds"),
        "What drives bonds": sections.draw_drivers,
    }),
    "Currencies and commodities": View("currency_exchange", {
        "Currencies": _section("currencies"),
        "Commodities": _section("commodities"),
    }),
    "Calendar": View("calendar_month", {
        "Economic reports": calendar.draw_reports,
        "Company results": calendar.draw_results,
        "Dividends and splits": calendar.draw_payouts,
        "New companies": calendar.draw_new_companies,
    }),
}
OLD_VIEWS = {  # names in addresses from before, and where they are now
    "Today": (FIRST, None), "Other markets": ("US stocks", "Past returns"), "Past returns": ("US stocks", "Past returns"), "News and dates": ("News", None),
    "Market health": ("US stocks", "Market health"), "Sectors and industries": ("US stocks", "Industries"),
}


def go_to(view, part=None):
    """Runs when a button to another view is clicked."""
    st.session_state["view"] = view
    if part:
        st.session_state["part"] = part


def follow_old_link():
    """Addresses from before a view was renamed or moved still open the right one."""
    asked = st.query_params.get("view")
    if asked in OLD_VIEWS:
        go_to(*OLD_VIEWS[asked])
    elif not asked and "movers" in st.query_params and "view" not in st.session_state:
        go_to("Big movers")


# On a phone the rows are wider than the screen, so bring the open view to where it can be seen
_show_open = st.components.v2.component("offherd_open_view", js="""
export default function ({ data }) {
    if (window.offherdView === data.now) return;
    window.offherdView = data.now;
    setTimeout(() => {
        for (const button of document.querySelectorAll(":is(.st-key-mk_views, .st-key-mk_parts) button[aria-checked=true]")) {
            const row = button.parentElement;
            row.scrollLeft = button.offsetLeft - (row.clientWidth - button.offsetWidth) / 2;
        }
    }, 300);
}
""")


def switch(label, options, key, icons=()):
    """A row of buttons that scrolls sideways where it doesn't fit. The choice is kept in the address, so a link or the Back button returns to it."""
    with st.container(key=f"mk_{key}s"):
        # The icons are added here, because an icon in a label would end up in the address too.
        pictures = "".join(f'.st-key-mk_{key}s button:nth-of-type({n}) p::before {{content: "{icon}";}}' for n, icon in enumerate(icons, 1))
        st.html(f"<style>{pictures}</style>")
        return st.segmented_control(label, options, default=options[0], required=True, label_visibility="collapsed", key=key, bind="query-params")


def draw_styles(colors):
    st.html(f"""<style>
    .block-container:has(.st-key-mk_views) {{max-width: 1560px; padding-top: calc(var(--bar-full) + .9rem);}}
    :is(.st-key-mk_views, .st-key-mk_parts) [data-testid="stButtonGroup"] > div {{flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none;}}
    :is(.st-key-mk_views, .st-key-mk_parts) button {{flex: 0 0 auto;}}
    :is(.st-key-mk_views, .st-key-mk_parts) button p {{font-size: var(--text); font-weight: 500; white-space: nowrap;}}
    .st-key-mk_views button p {{display: flex; align-items: center; gap: .4rem;}}
    .st-key-mk_views button p::before {{font-family: "Material Symbols Rounded"; font-size: 1.2rem; font-weight: 400; line-height: 1; font-feature-settings: "liga";}}
    [data-testid="stVerticalBlock"]:has(> div > .st-key-mk_views) {{gap: .75rem;}}
    [data-testid="stLayoutWrapper"]:has(> .st-key-mk_open) {{position: absolute;}}
    .ms-head p {{color: {colors['muted']}; font-size: var(--text); line-height: 1.45; margin: 0;}}
    .ms-head .page-title {{font-size: var(--number); margin: 0 0 .15rem; line-height: 1.15;}}
    [class*="st-key-block_ms_"], :is(.st-key-block_curve, .st-key-block_gaps, .st-key-block_economies, .st-key-block_world_rates, [class*="st-key-block_cal_"]) {{padding: 1.1rem 1.2rem; gap: .7rem;}}
    @media (max-width: 900px) {{
      :is([class*="st-key-block_ms_"], .st-key-block_curve, .st-key-block_gaps, .st-key-block_economies, .st-key-block_world_rates) [data-testid="stHorizontalBlock"]:has([class*="st-key-chart_"]) {{flex-direction: column; gap: .6rem;}}
      [data-testid="stHorizontalBlock"]:has([class*="st-key-chart_"]) > [data-testid="stColumn"] {{width: 100%; flex: 1 1 auto;}}
      [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has([class*="st-key-chart_"]) {{order: -1;}}
    }}
    @media (max-width: 640px) {{[class*="st-key-block_ms_"], [class*="st-key-block_cal_"], :is(.st-key-block_curve, .st-key-block_gaps, .st-key-block_economies, .st-key-block_world_rates) {{padding: .85rem;}}}}
    </style>""")


def draw_index(colors):
    """Every part of the dashboard in one place, so that nobody has to look behind each button."""
    st.html(f"""<style>
    .st-key-md_index [data-testid="stHorizontalBlock"] {{gap: 1rem;}}
    .st-key-md_index [data-testid="stColumn"] [data-testid="stVerticalBlock"] {{gap: 0;}}
    .st-key-md_index button {{padding: .15rem 0; min-height: 0; justify-content: flex-start; text-align: left;}}
    .st-key-md_index [data-testid="stBaseButton-tertiary"] p {{color: {colors['ink']}; font-size: var(--text); font-weight: 500;}}
    .md-group {{color: {colors['muted']}; font-size: var(--small); margin: 0 0 .2rem;}}
    @media (max-width: 640px) {{
      .st-key-md_index [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap;}}
      .st-key-md_index [data-testid="stColumn"] {{flex: 1 1 42%; min-width: 42%; width: auto;}}
      .st-key-md_index button {{padding: .4rem 0;}}
    }}
    </style>""")
    groups = {name: view for name, view in VIEWS.items() if len(view.parts) > 1}
    # On a phone the list is as long as a screen, so there it opens with a tap
    with st.expander("Everything on this dashboard") if tables.on_phone() else blocks.block("md_index", "Look closer"), st.container(key="md_index"):
        for column, (name, view) in zip(st.columns(len(groups)), groups.items()):
            with column:
                st.html(f'<p class="md-group">{name}</p>')
                for part in view.parts:
                    st.button(part, type="tertiary", key=f"go_{part}", on_click=go_to, args=(name, part))


def draw_markets(colors):
    follow_old_link()
    draw_styles(colors)
    view = switch("View", list(VIEWS), "view", [view.icon for view in VIEWS.values()])
    parts = VIEWS[view].parts
    if view != pulse.VIEW:
        pulse.close()
    if view == FIRST:
        draw_dashboard(colors, lambda: draw_index(colors))
        return
    part = next(iter(parts))
    if len(parts) > 1:
        wanted = st.session_state.get("part", st.query_params.get("part"))
        st.session_state["part"] = wanted if wanted in parts else part  # the last view's part means nothing here
        part = switch("Part", list(parts), "part")
    with st.container(key="mk_open"):
        _show_open(key="open_view", data={"now": f"{view}/{part}"})
    parts[part](colors)

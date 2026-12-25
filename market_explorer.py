"""Every market on one screen: tabs, a list to pick from, and one chart that follows the pick.

    market_explorer.draw("home", colors, height=340)

Opening a tab compares its main markets on the chart. A click on a market, or a choice in the chart itself, shows
only that one, and a second click goes back to the comparison. key keeps the choices of two pages apart. Which markets
there are is listed in market_groups.py, and market_board.py draws the list.
"""

import html
from typing import NamedTuple

import streamlit as st

import market_board
import market_groups
import site_chart
import today_view as today


class Tab(NamedTuple):
    title: str
    groups: tuple  # keys of market_groups.GROUPS, drawn below each other
    compared: tuple  # what the chart shows until a market is picked, at most four so that the lines can be told apart


# Small groups share a tab, so that the list is about as tall as the chart. The fear gauge and Bitcoin would flatten the
# other lines, the yen is quoted the other way around, and the change of a rate in percent of itself misleads, so
# those only show when picked.
TABS = {
    "us": Tab("US stocks", ("us", "styles"), ("^GSPC", "^DJI", "^NDX", "^RUT")),
    "sectors": Tab("Sectors", ("sectors",), ("XLK", "XLF", "XLV", "XLE")),
    "world": Tab("World", ("world",), ("EFA", "EEM", "EWJ", "MCHI")),
    "bonds": Tab("Bonds and rates", ("bonds", "yields"), ("GOVT", "TIP", "LQD", "HYG")),
    "money": Tab("Currencies, gold and oil", ("currencies", "commodities"), ("EURUSD=X", "GBPUSD=X", "GC=F", "CL=F")),
}


def tab_of(symbol):
    """The key of the tab a market is in, or None for anything else, such as a stock picked in the chart."""
    return next((
        key for key, tab in TABS.items() for group in tab.groups
        if any(symbol == market.symbol for market in market_groups.GROUPS[group].markets)
    ), None)


def _styles(colors):
    st.html(f"""<style>
    [class*="st-key-explorer_"] {{gap: .6rem;}}
    [class*="st-key-tabs_"] [data-testid="stButtonGroup"] > div {{flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none;}}
    [class*="st-key-tabs_"] button {{flex: 0 0 auto;}}
    .me-title {{font-size: 1rem; font-weight: 600; margin: .3rem 0 0; padding: 0; color: {colors['muted']};}}
    [class*="st-key-chart_"] {{scroll-margin-top: 6rem;}}
    [class*="st-key-tabs_"] button p {{font-size: 1rem; font-weight: 600; white-space: nowrap;}}
    @media (max-width: 900px) {{
      [class*="st-key-explorer_"] [data-testid="stHorizontalBlock"]:has([class*="st-key-chart_"]) {{flex-direction: column; gap: .6rem;}}
      [class*="st-key-explorer_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{width: 100%; flex: 1 1 auto;}}
      [class*="st-key-explorer_"] [data-testid="stColumn"]:has([class*="st-key-chart_"]) {{order: -1;}}
    }}
    {market_board.styles(colors)}</style>""")


@st.fragment
def draw(key, colors, height=340):
    """key names the place, and is part of the keys in session_state. height is the chart's, in pixels."""
    tab_key, pick_key = f"{key}_tab", f"{key}_pick"
    state = st.session_state

    def open_choice(choice):
        """A tab's key opens its comparison, and a symbol shows that one alone."""
        state[pick_key] = None if choice in TABS else choice
        tab = choice if choice in TABS else tab_of(choice)
        if tab:
            state[tab_key] = tab

    def click(symbol):
        open_choice(state[tab_key] if symbol == state.get(pick_key) else symbol)

    _styles(colors)
    with st.container(key=f"explorer_{key}"):
        with st.container(key=f"tabs_{key}"):
            chosen = st.segmented_control(
                "Markets", list(TABS), default="us", required=True, format_func=lambda name: TABS[name].title, label_visibility="collapsed", key=tab_key,
                on_change=lambda: state.update({pick_key: None}),
            )
        tab, pick = TABS[chosen], state.get(pick_key)
        shown = [pick] if pick else list(tab.compared)
        left, right = st.columns([1, 1.3], gap="medium")
        with left:
            lines = dict(zip(shown, site_chart.line_colors(len(shown), colors)))
            for number, group in enumerate(tab.groups):
                if number:
                    st.html(f'<h3 class="me-title">{html.escape(market_board.GROUPS[group])}</h3>')
                market_board.draw_picker(f"{key}_{group}", group, colors, lines, click, f".st-key-chart_{key}")
        with right, st.container(key=f"chart_{key}"):
            _draw_chart(key, chosen, shown, colors, height, open_choice)
    snapshot = today.latest()
    if snapshot:
        today.watch_for_news(snapshot["taken"])


def _choices():
    """What the list under the chart's title offers: every market, and each tab's comparison."""
    return {
        tab.title: {key: f"{tab.title}, compared"} | {
            market.symbol: market.name if group != "yields" else f"US rate, {market.name}"
            for group in tab.groups for market in market_groups.GROUPS[group].markets
        }
        for key, tab in TABS.items()
    }


def _draw_chart(key, tab, shown, colors, height, open_choice):
    name, choices = f"{key}_chart", _choices()
    if len(shown) == 1:
        start = {"type": "line", "range": "1Y", "indicators": []}
        drawn = site_chart.stock(
            shown[0], colors, name, change=open_choice, height=height, store=f"{key}_one", start=start, choices=choices, search=True,
        )
    else:
        labels = {symbol: market.name for symbol, market in market_groups.MARKETS.items()}
        drawn = site_chart.compare(
            shown, colors, name, labels=labels, height=height, choices=choices, chosen=tab, pick=open_choice, search=True,
        )
    if not drawn:
        st.caption("There are no past prices for this one yet. Pick another.")

"""The bar on every page: the logo, one search for everything, the main pages, and a menu with the rest.

To add a page, register it in PAGES in app.py and add a line to MENU here, or to ELSEWHERE if another page leads to it. The search picks it up by itself.

Wide windows show the main pages in the bar and the others under More. Where those don't fit, look.py hides both
and shows one Menu button with every page. The server can't know the width, so both are always sent.
"""

from typing import NamedTuple

import streamlit as st

import account
import countries
import country_choice
import investor_list
import option_strategies
import search_box
import stock_view
import tool_data
from settings import BRAND


class Item(NamedTuple):
    name: str
    icon: str
    page: str  # a name in app.py's PAGES
    params: dict = {}


MAIN = [  # in the bar itself
    Item("Market Dashboard", "monitoring", "Market"),
    Item("Screener", "explore", "Screener"),
    Item("Strategies", "tune", "Strategies"),
    Item("Portfolio", "pie_chart", "Portfolio"),
    Item("Watchlist", "bookmark", "Watchlist"),
    Item("Charts", "candlestick_chart", "Charts"),
]
MAIN_PAGES = {item.page: item.name for item in MAIN}  # and their labels

MENU = {  # everything else
    "Find stocks": [
        Item("Build your own", "edit_note", "Screener", {"view": "build"}),
        Item("Scan match", "join_inner", "Screener", {"view": "match"}),
        Item("Smart Investors", "account_balance", "Screener", {"kind": "smart-investors"}),
        Item("Unusual options", "bolt", "Screener", {"kind": "unusual-options"}),
        Item("Option strategies", "call_split", "Strategies", {"kind": "options"}),
        Item("Funds", "savings", "Funds"),
    ],
    "Tools": [
        Item("Compare", "compare_arrows", "Compare"),
        Item("Calculators", "calculate", "Calculators"),
        Item("How it works", "menu_book", "How it works"),
    ],
}
# Pages that belong to another one, which links to them. They would repeat it in the menu, but the search finds them.
ELSEWHERE = [
    Item("Returns", "show_chart", "Returns"),  # Compare
    Item("Backtest", "history", "Backtest"),  # Strategies
    Item("New listings", "rocket_launch", "New listings"),  # Market Dashboard, Calendar
    Item("Results and filings", "description", "Results and filings"),  # Market Dashboard, Calendar and Market pulse
    Item("Owners", "groups", "Owners"),  # Market pulse and Smart Investors
]
PART_OF = {"Backtest": "Strategies"}  # which main page is marked in the bar on a page without a link there
ITEMS = [*MAIN, *(item for items in MENU.values() for item in items), *ELSEWHERE]


def other_names():
    """More words that find an investor or an option strategy, by (kind, key)."""
    return {**{("investor", key): words for key, words in investor_list.other_names().items()},
            **{("option", key): item.also for key, item in option_strategies.STRATEGIES.items()}}


def search_options(companies):
    """What the search finds: tools first, then investors, option strategies, ready-made screens and stocks. Maps each choice to its label."""
    tools = {("tool", item.name): item.name for item in ITEMS if country_choice.has(item.page) and country_choice.has(item.name)}
    screens = {("screen", key): scan.name for key, scan in tool_data.screens().items()}
    stocks = {("stock", ticker): f"{countries.short(ticker)}, {companies[ticker]}" for ticker in sorted(companies)}
    investors = {("investor", key): label for key, label in investor_list.labels(country_choice.current().code).items()}
    options = {("option", key): item.name for key, item in option_strategies.STRATEGIES.items()}
    return {**tools, **investors, **options, **screens, **stocks}


# One copy for everyone: Streamlit keeps what the search was drawn with for as long as a visit lasts.
@st.cache_resource(show_spinner=False, max_entries=len(countries.COUNTRIES))
def _shared_options(modified, code, _stocks):
    return search_options(_stocks.set_index("ticker")["company"].to_dict())


def _open_found(labels):
    found = search_box.picked(labels)
    if not found:
        return
    kind, name = found
    if kind == "stock":
        stock_view.open_stock(name)
    else:
        st.session_state["open_found"] = found


def _go_to_found(pages):
    kind, name = st.session_state.pop("open_found", (None, None))
    if kind == "screen":
        st.switch_page(pages["Screener"], query_params={"scan": name})
    if kind == "investor":
        st.switch_page(pages["Screener"], query_params={"investor": name})
    if kind == "option":
        st.switch_page(pages["Strategies"], query_params={"kind": "options", "strategy": name})
    if kind == "tool":
        item = next(item for item in ITEMS if item.name == name)
        st.switch_page(pages[item.page], query_params=item.params)


def _draw_links(groups, pages):
    for title, items in groups.items():
        with st.container():
            st.html(f'<div class="menu-group">{title}</div>')
            for item in items:
                if country_choice.has(item.page) and country_choice.has(item.name):
                    st.page_link(
                        pages[item.page], label=item.name, icon=f":material/{item.icon}:", query_params=item.params or None,
                    )


def draw_top_bar(stocks, pages, current):
    marked = next((pages[main] for name, main in PART_OF.items() if pages[name] is current), current)
    _go_to_found(pages)
    labels = _shared_options(tool_data.modified("stocks"), country_choice.current().code, stocks)
    with st.container(key="top_bar", horizontal=True, vertical_alignment="center"):
        with st.container(key="logo"):
            st.page_link(pages["Home"], label=BRAND)
        with st.container(key="search"):
            search_box.draw(labels, on_found=lambda: _open_found(labels), also=other_names())
        with st.container(key="main_pages", horizontal=True):
            for item in MAIN:
                with st.container(key="open_page" if pages[item.page] is marked else f"page_{item.page}", width="content"):
                    st.page_link(pages[item.page], label=item.name)
        with st.container(key="country"):
            country_choice.draw()
        # The keys change with the page, so a menu closes once a page has been picked.
        with st.container(key="more"), st.popover("More", type="tertiary", key=f"more_on_{current.url_path}"):
            with st.container(key="menu", horizontal=True):
                _draw_links(MENU, pages)
        with st.container(key="all_pages"):
            with st.popover("Menu", type="tertiary", icon=":material/menu:", key=f"menu_on_{current.url_path}"):
                with st.container(key="full_menu"):
                    account.draw_in_menu(pages)
                    _draw_links({"Main pages": [Item("Home", "home", "Home"), *MAIN], **MENU}, pages)
        account.draw_in_bar(pages)

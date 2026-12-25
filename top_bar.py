"""The bar on every page: the logo, one search for everything, the main pages, and a menu with every tool.

To add a page, register it in PAGES in app.py and add a line to MENU here. The search picks it up by itself.
"""

from typing import NamedTuple

import streamlit as st

import scan_engine as scans
import stock_view
from settings import BRAND

MAIN_PAGES = {"Market": "Market Dashboard", "Screener": "Screener", "Strategies": "Strategies", "Portfolio": "Portfolio"}  # and their labels


class Item(NamedTuple):
    name: str
    icon: str
    page: str  # a name in app.py's PAGES
    params: dict = {}


MENU = {
    "Scans": [
        Item("Screener", "explore", "Screener"),
        Item("Strategies", "tune", "Strategies"),
        Item("Build your own", "edit_note", "Screener", {"view": "build"}),
        Item("New listings", "rocket_launch", "New listings"),
        Item("Funds", "savings", "Funds"),
        Item("Results and filings", "description", "Results and filings"),
        Item("Owners", "groups", "Owners"),
    ],
    "Tools": [
        Item("Market Dashboard", "monitoring", "Market"),
        Item("Portfolio", "pie_chart", "Portfolio"),
        Item("Watchlist", "bookmark", "Watchlist"),
        Item("Charts", "candlestick_chart", "Charts"),
        Item("Returns", "show_chart", "Returns"),
        Item("Scan match", "join_inner", "Screener", {"view": "match"}),
        Item("Compare", "compare_arrows", "Compare"),
        Item("Calculators", "calculate", "Calculators"),
        Item("Backtest", "history", "Backtest"),
        Item("How it works", "menu_book", "How it works"),
    ],
}


def search_options(companies):
    """What the search finds: tools first, then ready-made screens, then stocks. Maps each choice to its label."""
    tools = {("tool", item.name): item.name for group in MENU.values() for item in group}
    screens = {("screen", key): f"{scan.name} (screen)" for key, scan in scans.SCANS.items()}
    stocks = {("stock", ticker): f"{ticker}, {companies[ticker]}" for ticker in sorted(companies)}
    return {**tools, **screens, **stocks}


def _open_found():
    found = st.session_state["search_box"]
    st.session_state["search_box"] = None  # empty the box for the next search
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
    if kind == "tool":
        item = next(item for group in MENU.values() for item in group if item.name == name)
        st.switch_page(pages[item.page], query_params=item.params)


def draw_top_bar(stocks, pages, current):
    _go_to_found(pages)
    labels = search_options(stocks.set_index("ticker")["company"].to_dict())
    with st.container(key="top_bar", horizontal=True, vertical_alignment="center"):
        with st.container(key="logo"):
            st.page_link(pages["Home"], label=BRAND)
        with st.container(key="search"):
            st.selectbox(
                "Search", list(labels), index=None, key="search_box", format_func=labels.get, on_change=_open_found,
                placeholder="Search stocks, screens and tools", label_visibility="collapsed",
            )
        with st.container(key="main_pages", horizontal=True):
            for name, label in MAIN_PAGES.items():
                with st.container(key="open_page" if pages[name] is current else f"page_{name}", width="content"):
                    st.page_link(pages[name], label=label)
        # The key changes with the page, so the menu closes once a page has been picked.
        with st.container(key="all_pages"), st.popover("All tools", type="tertiary", key=f"menu_on_{current.url_path}"):
            with st.container(key="menu", horizontal=True):
                for title, items in MENU.items():
                    with st.container(key=f"menu_{title}"):
                        st.html(f'<div class="menu-group">{title}</div>')
                        for item in items:
                            st.page_link(
                                pages[item.page], label=item.name, icon=f":material/{item.icon}:",
                                query_params=item.params or None,
                            )

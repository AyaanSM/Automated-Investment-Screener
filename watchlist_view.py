"""The Watchlist page: a visitor's own stocks, kept in their browser, and what is new about them."""

import re

import pandas as pd
import streamlit as st

import blocks
import browser_store
import countries
import country_choice
import ownership_engine as ownership
import scans_view
import tool_data as data
from today_view import with_live_prices

NAME = "watchlist"
MOST = 50
NEWS_DAYS, INSIDER_DAYS, RESULT_DAYS = 14, 30, 14
MOST_NEWS = 8


def clean(value, known):
    """A list of known tickers from whatever the browser or the address held."""
    if not isinstance(value, list):
        return []
    return [t for t in dict.fromkeys(v for v in value if isinstance(v, str)) if t in known][:MOST]


def saved_list(known):
    return clean(browser_store.read(country_choice.stored(NAME), []), known)


def _save_choice():
    browser_store.write(country_choice.stored(NAME), st.session_state["watch_picks"])


def _save_shared(tickers, current):
    browser_store.write(country_choice.stored(NAME), list(dict.fromkeys([*current, *tickers]))[:MOST])
    st.query_params.clear()


def _toggle(ticker, current):
    browser_store.write(country_choice.stored(NAME), [t for t in current if t != ticker] if ticker in current else [*current, ticker][-MOST:])


def watch_button(ticker, key="watch"):
    """Adds a stock to the visitor's list or takes it off. For the stock page."""
    current = saved_list(set(data.load("stocks")["ticker"]))
    watching = ticker in current
    st.button(
        "On your watchlist" if watching else "Add to watchlist", key=f"{key}_{ticker}", on_click=_toggle, args=(ticker, current),
        icon=":material/bookmark_added:" if watching else ":material/bookmark_add:", type="secondary" if watching else "primary", help="Kept in this browser.",
    )


def news(table, tickers, today):
    """What happened lately, newest first, as (date, ticker, text, link)."""
    items = []
    filed = data.load("filings")
    if len(filed):
        since = f"{today - pd.Timedelta(days=NEWS_DAYS):%Y-%m-%d}"
        for row in filed[filed["ticker"].isin(tickers) & (filed["filed"] >= since)].itertuples():
            items.append((pd.Timestamp(row.filed), row.ticker, row.topic, row.url))
    trades = data.load("trades")
    if len(trades):
        bought = trades[trades["ticker"].isin(tickers) & trades["kind"].eq(ownership.BUY) & (pd.to_datetime(trades["date"]) >= today - pd.Timedelta(days=INSIDER_DAYS))]
        for row in bought.itertuples():
            items.append((pd.Timestamp(row.date), row.ticker, f"{row.insider} bought ${row.value:,.0f} of shares", None))
    return sorted(items, key=lambda item: item[0], reverse=True)


def safe(text):
    return re.sub(r"([\\`*_\[\]$~:<>#])", r"\\\1", str(text))


def _draw_new(items):
    with blocks.block("new", "What's new", fill=True):
        if not items:
            st.caption("No SEC filings in two weeks and no insider purchases in a month.")
        for date, ticker, text, link in items[:MOST_NEWS]:
            what = f"[{safe(text)}]({link})" if link else safe(text)
            st.markdown(f"**{safe(countries.short(ticker))}** {what} :gray[{date:%b} {date.day}]")
        if len(items) > MOST_NEWS:
            st.caption(f"{len(items) - MOST_NEWS} more are on the Results and filings and Owners pages.")


def draw_news(table, tickers):
    today = pd.Timestamp.now(tz=country_choice.current().zone).tz_localize(None).normalize()
    soon = table.loc[tickers]
    soon = soon[soon["daysToResults"].between(0, RESULT_DAYS)].sort_values("daysToResults")
    if country_choice.current().filings:
        left, right = st.columns([2, 1])
        with left:
            _draw_new(news(table, tickers, today))
    else:
        right = st.container()
    with right, blocks.block("soon", "Reporting soon", fill=True):
        if soon.empty:
            st.caption("None of these reports in the next two weeks.")
        for ticker, row in soon.iterrows():
            date = pd.Timestamp(row["nextEarnings"])
            guess = " (estimate)" if str(row["nextEarningsIsEstimate"]) == "True" else ""
            st.markdown(f"**{safe(countries.short(ticker))}** {date:%a, %b} {date.day}{guess}")


def draw_list(table, tickers):
    table, age = with_live_prices(table.loc[tickers])
    names = ["Price", "1-day return", "1-month return", "1-year return", "Below 52-week high", "Forward P/E", "Red flags"]
    with blocks.block("list", "Your stocks", "Click a ticker or a name to open that stock's page."):
        def draw_overview(left):
            data.stock_table(table.loc[left], names, "watch_rows")
            st.caption(f"{age} The longer returns run through the last saved close.")
            blocks.metric_words(names)

        scans_view.draw_own(table, "watchlist", draw_overview, data.load("prices"))


def draw_watchlist(colors):
    scans_view.draw_style(colors)
    intro = blocks.block("intro")
    with intro:
        data.page_title("Watchlist", "Your stocks, and what's new about them.")
        table = data.scan_table()
        current = saved_list(set(table.index))
    shared = clean(st.query_params.get("stocks", "").upper().split(","), set(table.index))
    if shared and shared != current:
        intro.markdown("**This is a shared list.** Your own list hasn't changed.")
        intro.button("Add these to my watchlist", type="primary", on_click=_save_shared, args=(shared, current))
        draw_list(table, shared)
        draw_news(table, shared)
        return
    if not browser_store.is_ready(country_choice.stored(NAME)):
        return  # the browser answers within a moment, and the page runs again
    # The box follows the saved list, which the stock page can change too.
    if st.session_state.get("watch_picks") != current:
        st.session_state["watch_picks"] = current
    tickers = intro.multiselect(
        "Your stocks", sorted(table.index), select_all=False, key="watch_picks", max_selections=MOST, format_func=data.name_of(),
        placeholder="Add a ticker or company", on_change=_save_choice, label_visibility="collapsed",
    )
    if not tickers:
        intro.markdown("Add a few stocks above, or use the button on any stock's page. The list stays in this browser.")
        return
    draw_list(table, tickers)
    draw_news(table, tickers)
    with blocks.block("next", "Look closer", "See how these stocks did against the market, or put them side by side."):
        first, second, _ = st.columns([1, 1, 2])
        with first:
            data.link_to("Returns", "Compare returns", ":material/show_chart:", hold=",".join(tickers[:10]))
        with second:
            data.link_to("Compare", "Compare side by side", ":material/table_chart:", stocks=",".join(tickers[:10]))
    with st.expander("Share or move this list"):
        st.markdown("Send this ending, added to the app's address, to open the same list on another device.")
        st.code(f"/watchlist?stocks={','.join(tickers)}", language=None)
    st.caption("Kept only in this browser. Clearing your browsing data removes it.")

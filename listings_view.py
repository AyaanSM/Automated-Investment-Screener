"""The New listings page: companies that began trading in the past year, and ones expected soon."""

import pandas as pd
import streamlit as st

import blocks
import listings_engine as listings
import tables
import tool_data as data

NEW, COMING = "Past year", "Expected soon"


def verdict(facts):
    share = facts["ahead"] / facts["count"]
    return (
        f"**{share:.0%} of new companies have beaten SPY since their first day.** The typical one returned "
        f"{facts['median']:+.0%}, while SPY returned {facts['marketMedian']:+.0%} over the same time."
    )


def open_known(shown, key, known):
    cells = st.session_state[key].selection.cells
    if cells:
        ticker = shown["Ticker"].iloc[cells[0][0]]
        if ticker in known:
            data.stock_view.open_stock(ticker)
        else:
            st.toast(f"{ticker} is too small or too new for a full page here.")


def draw_new(known):
    raw, funds = data.load("new_listings"), data.load("funds")
    if raw.empty or data.benchmark() not in funds:
        data.missing("fetch_listings.py")
        return
    table = listings.measure(raw, funds[data.benchmark()])
    facts = listings.summary(table)
    if facts:
        st.markdown(verdict(facts))
    name = st.pills("Show", listings.FILTERS, default="All", required=True, key="listing_filter", label_visibility="collapsed")
    found = listings.pick(table, name)
    if found.empty:
        st.info("No new company fits that right now.")
        return
    st.markdown(f"**{len(found)} companies**")
    shown = pd.DataFrame({
        "Ticker": found["ticker"], "Company": found["company"], "Industry": found["industry"], "First day": found["listed"],
        "Since first day": found["sinceFirst"] * 100, "Against SPY": found["vsMarket"] * 100,
        "Below high": found["belowHigh"] * 100, "Size": found["marketCap"] / 1e6,
    })
    number = st.column_config.NumberColumn
    tables.draw(
        shown, hide_index=True, row_height=36, height=36 * (min(len(shown), 12) + 1) + 3, placeholder="n/a", key="listing_rows",
        on_select=lambda: open_known(shown, "listing_rows", known), selection_mode="single-cell",
        column_config={
            "Ticker": st.column_config.TextColumn(width=70), "Company": st.column_config.TextColumn(width=210),
            "First day": st.column_config.DateColumn(format="MMM D, YYYY"),
            "Since first day": number(format="%+.0f%%", help="From the first day's close to the latest one"),
            "Against SPY": number(format="%+.0f%%", help="Percentage points ahead of or behind SPY since that day"),
            "Below high": number(format="%.0f%%", help="Below the highest close so far"), "Size": number(format="$%,.0fM", help="Company value in millions"),
        },
    )
    st.caption(
        "Returns start at the first day's close, not the offer price, which most people can't get. Funds, blank-check companies and "
        "moves between exchanges are left out by name and price history, so a few companies can be missing. Refreshed weekly."
    )


def draw_coming():
    coming = data.load("coming_listings")
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    coming = coming[pd.to_datetime(coming["date"]) >= today] if len(coming) else coming
    if coming.empty:
        st.info("The calendar has no new companies for the coming weeks.")
        return
    tables.draw(
        pd.DataFrame({"Expected": pd.to_datetime(coming["date"]), "Ticker": coming["ticker"], "Company": coming["company"], "Exchange": coming["exchange"]}),
        hide_index=True, row_height=36, column_config={"Expected": st.column_config.DateColumn(format="ddd, MMM D")},
    )
    st.caption("From Yahoo Finance's calendar. Dates slip, offers get cancelled, and some of these only move from another exchange.")


def draw_listings():
    with blocks.block("intro"):
        data.page_title("New listings", "Companies that just joined the stock market, and how they've done since.")
        view = st.segmented_control("Show", [NEW, COMING], default=NEW, required=True, key="listing_view", label_visibility="collapsed")
    with blocks.block("list"):
        if view == NEW:
            draw_new(set(data.load("stocks")["ticker"]))
        else:
            draw_coming()

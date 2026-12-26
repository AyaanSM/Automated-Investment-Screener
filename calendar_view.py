"""The Market Dashboard's calendars: economic reports, company results, dividends and splits, and new companies."""

import pandas as pd
import streamlit as st

import blocks
import listings_view
import market_today as market
import stock_view
import tables
import today_view as today
import tool_data as data
from market_sections import draw_heading

DAYS = 14
ROW, MOST = 36, 13
EVERYWHERE, US = "All", "United States"


def height(rows):
    return ROW * (min(rows, MOST) + 1) + 3


def coming_reports(snapshot, world, now):
    """Every report ahead as a table, soonest first. The US ones come with the market snapshot."""
    home = [{**event, "country": US} for event in market.coming_events(snapshot, now)] if snapshot else []
    rows = home + [row for row in world.fillna("").to_dict("records") if pd.Timestamp(row["time"]) >= now - pd.Timedelta(hours=1)]
    table = pd.DataFrame(rows, columns=["time", "country", "name", "period"])
    # A report without a fixed day is listed on several, so only the first one counts
    return table.sort_values("time").drop_duplicates(["country", "name", "period"], ignore_index=True)


def draw_reports(colors):
    table = coming_reports(today.latest(), data.load("world_events"), today.now())
    with blocks.block("cal_reports"):
        draw_heading("Economic reports", "News about prices, jobs and interest rates often moves the whole market.")
        if table.empty:
            st.caption("No major report is on the calendar right now.")
            return
        country = st.pills("Country", [EVERYWHERE, *dict.fromkeys(table["country"])], default=EVERYWHERE, required=True, label_visibility="collapsed", key="cal_country")
        shown = table if country == EVERYWHERE else table[table["country"].eq(country)]
        when = [market.as_new_york(time) for time in shown["time"]]
        tables.draw(
            pd.DataFrame({"Day": [today.day_text(day) for day in when], "Country": shown["country"].to_numpy(), "Report": shown["name"].to_numpy(), "Time": [market.clock(day) for day in when], "For": shown["period"].to_numpy()}),
            hide_index=True, row_height=ROW, height=height(len(shown)),
        )
        st.caption("New York time. US reports reach two weeks ahead and the others a month. A day can still change. Source: Yahoo Finance.")


def draw_results(colors):
    snapshot = today.latest()
    coming = market.coming_results(market.stock_table(snapshot), today.now(), DAYS) if snapshot else pd.DataFrame()
    with blocks.block("cal_results"):
        draw_heading("Company results", f"{len(coming)} companies say how much they sold and earned in the next two weeks. The largest of each day come first." if len(coming) else "Companies that are about to say how much they sold and earned.")
        if coming.empty:
            st.caption("No company in BullArrow is due to report in the next two weeks.")
            return
        stock_view.draw_clickable(
            pd.DataFrame({
                "Ticker": coming["ticker"], "Company": coming["company"], "Day": [today.day_text(day) for day in coming["day"]], "Time": coming["session"],
                "Size": coming["marketCap"] / 1e9, "Sure?": ["Expected" if guess else "Confirmed" for guess in coming["nextEarningsIsEstimate"]],
            }), "cal_results_rows", row_height=ROW, height=height(len(coming)), placeholder="",
            column_config={"Ticker": st.column_config.TextColumn(width=70), "Company": st.column_config.TextColumn(width=210), "Size": st.column_config.NumberColumn(format="$%,.0fB", help="What the whole company is worth")},
        )
        st.caption("Click a ticker or a name to open its page. An expected day is a guess from past years. Source: Yahoo Finance.")
        data.link_to("Results and filings", "See the latest results, and how the shares did since", ":material/arrow_forward:")


def draw_payouts(colors):
    dividends, splits = data.load("dividends"), data.load("splits")
    now = f"{today.now().tz_convert(market.NEW_YORK):%Y-%m-%d}"
    dividends, splits = (table[table["date"] >= now] if len(table) else table for table in (dividends, splits))
    left, right = st.columns([1.6, 1])
    with left, blocks.block("cal_dividends", fill=True):
        draw_heading("Dividends", "Cash that companies are about to pay their owners. The largest companies of each day come first.")
        if dividends.empty:
            st.caption("No payment is on the calendar right now.")
        else:
            stock_view.draw_clickable(
                pd.DataFrame({
                    "Ticker": dividends["ticker"], "Company": dividends["company"], "Paid on": [today.day_text(day) for day in pd.to_datetime(dividends["date"])],
                    "A year": dividends["yearly"], "Of the price": dividends["yield"],
                }), "cal_dividend_rows", row_height=ROW, height=height(len(dividends)), placeholder="n/a",
                column_config={
                    "Ticker": st.column_config.TextColumn(width=70), "Company": st.column_config.TextColumn(width=190),
                    "A year": st.column_config.NumberColumn(format="$%.2f", help="Dollars per share, for the whole year"), "Of the price": st.column_config.NumberColumn(format="%.1f%%", help="The yearly dividend divided by the price of a share"),
                },
            )
            st.caption("This is the day the money is paid. To get it, you must have owned the stock on an earlier day, which Yahoo's free list leaves out.")
    with right, blocks.block("cal_splits", "Share splits", "A split cuts each share into smaller ones. What you own is worth the same.", fill=True):
        if splits.empty:
            st.caption("No stock in BullArrow is about to split in the next 30 days.")
        else:
            stock_view.draw_clickable(
                pd.DataFrame({"Ticker": splits["ticker"], "Company": splits["company"], "Day": [today.day_text(day) for day in pd.to_datetime(splits["date"])], "Split": [f"{after:g} for {before:g}" for before, after in zip(splits["before"], splits["after"])]}),
                "cal_split_rows", row_height=ROW, height=height(len(splits)),
            )


def draw_new_companies(colors):
    listings_view.draw_listings()

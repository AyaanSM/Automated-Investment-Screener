"""The Results and filings page: who reports next, who just did, and what companies told the SEC."""

import pandas as pd
import streamlit as st

import filings_engine as filings
import tool_data as data

MOST_ROWS = 1000
UPCOMING_DAYS, RECENT_DAYS = 45, 60
SPANS = {"Past week": 7, "Past month": 30, "Past 4 months": filings.KEEP_DAYS}
SERIOUS = "Serious events only"
LINK = {
    "Filed": st.column_config.DateColumn(format="MMM D, YYYY", width=110),
    "Read it": st.column_config.LinkColumn(display_text="Open filing", width=100),
}


def draw_upcoming(table):
    soon = table[table["daysToResults"].between(0, UPCOMING_DAYS)].sort_values(["daysToResults", "marketCap"], ascending=[True, False])
    if soon.empty:
        st.info(f"No results expected in the next {UPCOMING_DAYS} days.")
        return
    data.stock_view.draw_clickable(
        pd.DataFrame({
            "Ticker": soon["ticker"], "Company": soon["company"], "Expected": pd.to_datetime(soon["nextEarnings"]),
            "Date is": soon["nextEarningsIsEstimate"].map(lambda guess: "Estimated" if str(guess) == "True" else "Confirmed"),
            "Market cap": soon["marketCap"] / 1e9, "Last sales growth": soon["revenueGrowth"] * 100, "Forward P/E": soon["forwardPE"],
        }), "results_soon", row_height=36, height=36 * (min(len(soon), 15) + 1) + 3, placeholder="n/a",
        column_config={
            "Expected": st.column_config.DateColumn(format="ddd, MMM D"), "Market cap": st.column_config.NumberColumn(format="$%,.1fB"),
            "Last sales growth": st.column_config.NumberColumn(format="%.1f%%"), "Forward P/E": st.column_config.NumberColumn(format="%.1f"),
        },
    )
    st.caption("Dates come from Yahoo Finance and move often. Check the company's investor page before relying on one.")


def draw_recent(table):
    done = table[table["daysSinceResults"].between(0, RECENT_DAYS)].sort_values(["daysSinceResults", "marketCap"], ascending=[True, False])
    if done.empty:
        st.info(f"No results in the past {RECENT_DAYS} days.")
        return
    order = st.segmented_control("Sort by", ["Newest", "Fastest sales growth", "Biggest rise since"], default="Newest", required=True, key="results_sort", label_visibility="collapsed")
    if order != "Newest":
        done = done.sort_values("revenueGrowth" if "growth" in order else "returnSinceResults", ascending=False)
    data.stock_view.draw_clickable(
        pd.DataFrame({
            "Ticker": done["ticker"], "Company": done["company"], "Reported": pd.to_datetime(done["lastEarnings"]),
            "Sales growth": done["revenueGrowth"] * 100, "Profit growth": done["quarterIncomeGrowth"] * 100,
            "Margin change": done["quarterMarginChange"] * 100, "Since then": done["returnSinceResults"] * 100,
        }), "results_done", row_height=36, height=36 * (min(len(done), 15) + 1) + 3, placeholder="n/a",
        column_config={
            "Reported": st.column_config.DateColumn(format="MMM D, YYYY"),
            "Sales growth": st.column_config.NumberColumn(format="%+.1f%%", help="Latest quarter against a year earlier"),
            "Profit growth": st.column_config.NumberColumn(format="%+.1f%%", help="Net income. Blank if either quarter was a loss"),
            "Margin change": st.column_config.NumberColumn(format="%+.1f pts", help="Operating margin against a year earlier"),
            "Since then": st.column_config.NumberColumn(format="%+.1f%%", help="Share price since the close before the report"),
        },
    )
    st.caption(
        "Sales growth comes from Yahoo Finance. Profit growth and margins come from the full SEC report, which can follow the "
        "announcement by a few weeks, so they may still describe the quarter before."
    )


def draw_filings(table, listed):
    st.markdown("US companies must tell the SEC about major events within four business days. Pick the kind you care about.")
    topic_box, span_box, stock_box = st.columns([2, 1.2, 2])
    topic = topic_box.selectbox("Topic", [SERIOUS, "Everything", *filings.TOPICS], key="filing_topic", label_visibility="collapsed")
    span = span_box.selectbox("When", list(SPANS), index=1, key="filing_span", label_visibility="collapsed")
    ticker = stock_box.selectbox(
        "Stock", sorted(table.index), index=None, key="filing_ticker", placeholder="Any stock", label_visibility="collapsed",
        format_func=data.name_of(table),
    )
    since = pd.Timestamp.now().normalize() - pd.Timedelta(days=SPANS[span])
    chosen = listed[(listed["filed"] >= f"{since:%Y-%m-%d}") & listed["ticker"].isin(table.index)]
    if ticker:
        chosen = chosen[chosen["ticker"].eq(ticker)]
    if topic == SERIOUS:
        chosen = chosen[chosen["serious"]]
    elif topic != "Everything":
        chosen = chosen[chosen["topic"].eq(topic) | chosen["alsoAbout"].fillna("").str.split("; ").map(lambda also: topic in also)]
    if chosen.empty:
        st.info("Nothing filed on that. Try a longer period or another topic.")
        return
    shown = chosen.head(MOST_ROWS)
    st.markdown(f"**{len(chosen):,} filings**" + (f", newest {MOST_ROWS:,} shown" if len(chosen) > MOST_ROWS else ""))
    st.dataframe(
        pd.DataFrame({
            "Filed": pd.to_datetime(shown["filed"]), "Ticker": shown["ticker"], "Company": shown["ticker"].map(table["company"]),
            "About": shown["topic"], "Also": shown["alsoAbout"].fillna(""), "Form": shown["form"], "Read it": shown["url"],
        }), hide_index=True, row_height=36, height=36 * (min(len(shown), 15) + 1) + 3,
        column_config={**LINK, "Ticker": st.column_config.TextColumn(width=70), "About": st.column_config.TextColumn(width=240)},
    )
    st.caption(
        "Sorted by the event codes companies give the SEC, not by reading the text, so open the filing before drawing a conclusion. "
        "A change of auditor, for one, is often routine. Refreshed weekly, so the last few days can be missing."
    )


def draw_filings_page():
    data.page_title("Results and filings", "Who reports next, who just did, and what companies had to disclose.")
    table, listed = data.scan_table(), data.load("filings")
    first, second, third = st.tabs(["Filings", "Reporting soon", "Latest results"])
    with first:
        if listed.empty:
            data.missing("fetch_sec_scans.py")
        else:
            draw_filings(table, listed)
    with second:
        draw_upcoming(table)
    with third:
        draw_recent(table)


def draw_stock_filings(ticker):
    """One company's latest filings, for the stock page."""
    listed = data.load("filings")
    mine = listed[listed["ticker"].eq(ticker)] if len(listed) else listed
    if mine.empty:
        st.caption("No recent filings on record.")
        return
    st.dataframe(
        pd.DataFrame({"Filed": pd.to_datetime(mine["filed"]), "About": mine["topic"], "Also": mine["alsoAbout"].fillna(""), "Form": mine["form"], "Read it": mine["url"]}),
        hide_index=True, row_height=36, height=36 * (min(len(mine), 8) + 1) + 3, column_config=LINK,
    )

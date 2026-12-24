"""The Owners page: what insiders are trading and which companies a big investor owns."""

import pandas as pd
import streamlit as st

import ownership_engine as ownership
import tool_data as data

EXAMPLES = ["Berkshire Hathaway", "Vanguard", "Capital Research", "Baillie Gifford", "Fisher Asset"]
SPANS = {"Past month": 30, "Past 3 months": 90, "Past 6 months": 180}
MOST_ROWS = 1000


def _dollars_column(help=None):
    return st.column_config.NumberColumn(format="$%,.0f", help=help)


def draw_trades(table, trades):
    st.markdown(
        "Executives and directors must report their own trades within two business days. Buying is the more telling side, "
        "because people sell for many reasons and buy for one."
    )
    kind_box, span_box, size_box = st.columns([1.2, 1.6, 1.4], vertical_alignment="bottom")
    kind = kind_box.segmented_control("Kind", ["Buys", "Sales"], default="Buys", required=True, key="trade_kind", label_visibility="collapsed")
    span = span_box.selectbox("When", list(SPANS), index=1, key="trade_span", label_visibility="collapsed")
    least = size_box.selectbox(
        "Smallest trade", [0, 50_000, 250_000, 1_000_000], index=1, key="trade_size", label_visibility="collapsed",
        format_func=lambda size: f"${size:,} or more" if size else "Any size",
    )
    since = pd.Timestamp.now().normalize() - pd.Timedelta(days=SPANS[span])
    recent = trades[(trades["date"] >= f"{since:%Y-%m-%d}") & trades["ticker"].isin(table.index)]
    chosen = recent[recent["kind"].eq(ownership.BUY if kind == "Buys" else ownership.SELL) & recent["value"].ge(least)]
    if chosen.empty:
        st.info("No trades match. Try a longer period or a smaller size.")
        return
    by_stock = chosen.groupby("ticker").agg(people=("insider", "nunique"), value=("value", "sum"), latest=("date", "max"))
    by_stock = by_stock.sort_values(["people", "value"], ascending=False)
    st.subheader(f"Companies where the most insiders {'bought' if kind == 'Buys' else 'sold'}", anchor=False)
    top = table.loc[by_stock.index]
    data.stock_view.draw_clickable(
        pd.DataFrame({
            "Ticker": top["ticker"], "Company": top["company"], "Sector": top["sector"], "Insiders": by_stock["people"],
            "Total value": by_stock["value"], "3-month return": top["return3m"] * 100, "Latest": pd.to_datetime(by_stock["latest"]),
        }), "owners_by_stock", row_height=36, height=36 * (min(len(top), 10) + 1) + 3, placeholder="n/a",
        column_config={"Total value": _dollars_column(), "3-month return": st.column_config.NumberColumn(format="%.1f%%"),
                       "Latest": st.column_config.DateColumn(format="MMM D, YYYY")},
    )
    st.subheader("Every trade", anchor=False)
    shown = chosen.sort_values(["date", "value"], ascending=False).head(MOST_ROWS)
    data.stock_view.draw_clickable(
        pd.DataFrame({
            "Ticker": shown["ticker"], "Company": shown["ticker"].map(table["company"]), "Insider": shown["insider"],
            "Role": shown["position"], "Value": shown["value"], "Price": shown["price"], "Date": pd.to_datetime(shown["date"]),
        }), "owners_trades", row_height=36, height=36 * (min(len(shown), 12) + 1) + 3,
        column_config={"Value": _dollars_column(), "Price": st.column_config.NumberColumn(format="$%,.2f"),
                       "Date": st.column_config.DateColumn(format="MMM D, YYYY")},
    )
    st.caption(
        "Open-market trades only. Shares received as pay, gifts and option exercises are left out. Many sales follow a plan "
        "set months earlier, which this data doesn't show."
    )


def _use(name):
    st.session_state["owner_text"] = name


def draw_search(table, owners):
    st.markdown("Type the name of a fund or bank to see where it is one of the ten largest institutional owners.")
    text = st.text_input("Investor", key="owner_text", placeholder="Berkshire Hathaway", label_visibility="collapsed", max_chars=80)
    with st.container(horizontal=True):
        for name in EXAMPLES:
            st.button(name, key=f"owner_{name}", on_click=_use, args=(name,), type="tertiary")
    if not (text or "").strip():
        return
    found = ownership.find_owner(owners[owners["ticker"].isin(table.index)], text)
    if found.empty:
        st.info("No large owner has that name here. Only the ten largest institutions of each company are listed, and private people aren't.")
        return
    names = found["holder"].unique()
    st.markdown(f"**{found['ticker'].nunique():,} companies**, under {len(names)} {'name' if len(names) == 1 else 'names'}: {', '.join(names[:5])}{' and others' if len(names) > 5 else ''}")
    data.stock_view.draw_clickable(
        pd.DataFrame({
            "Ticker": found["ticker"], "Company": found["ticker"].map(table["company"]), "Sector": found["ticker"].map(table["sector"]),
            "Owner": found["holder"], "Owns": found["share"] * 100, "Value": found["value"], "Changed": found["change"] * 100,
            "As of": pd.to_datetime(found["reported"]),
        }), "owner_results", row_height=36, height=36 * (min(len(found), 15) + 1) + 3, placeholder="n/a",
        column_config={
            "Owns": st.column_config.NumberColumn(format="%.1f%%", help="Share of the company"), "Value": _dollars_column(),
            "Changed": st.column_config.NumberColumn(format="%+.1f%%", help="Change in the number of shares since the quarter before"),
            "As of": st.column_config.DateColumn(format="MMM D, YYYY"),
        },
    )
    st.caption(
        "From quarterly 13F reports, which arrive up to 45 days after the quarter ends. A missing company doesn't mean the investor "
        "owns none of it, only that it isn't among the ten largest."
    )


def draw_owners():
    data.page_title("Owners", "What insiders are buying, and what the big investors hold.")
    table, trades, owners = data.scan_table(), data.load("trades"), data.load("owners")
    if trades.empty and owners.empty:
        data.missing("fetch_ownership.py")
        return
    first, second = st.tabs(["Insider trades", "Find an investor"])
    with first:
        draw_trades(table, trades)
    with second:
        draw_search(table, owners)


SHORT = 5  # rows in view on the stock page; the rest scroll


def draw_stock_trades(ticker):
    """One company's insider trades, for the stock page."""
    trades = data.load("trades")
    mine = trades[trades["ticker"].eq(ticker)]
    if mine.empty:
        st.caption("No open-market trades on record.")
        return
    st.dataframe(
        pd.DataFrame({"Date": pd.to_datetime(mine["date"]), "Insider": mine["insider"], "Trade": mine["kind"], "Value": mine["value"]}),
        hide_index=True, row_height=36, height=36 * (min(len(mine), SHORT + 1) + 1) + 3,
        column_config={
            "Date": st.column_config.DateColumn(format="MMM D", width=62), "Insider": st.column_config.TextColumn(width=128),
            "Trade": st.column_config.TextColumn(width=52), "Value": _dollars_column(),
        },
    )


def draw_stock_institutions(ticker):
    """One company's largest owners, for the stock page."""
    owners = data.load("owners")
    mine = owners[owners["ticker"].eq(ticker)]
    if mine.empty:
        st.caption("No owners on record.")
        return
    st.dataframe(
        pd.DataFrame({"Owner": mine["holder"], "Owns": mine["share"] * 100, "Changed": mine["change"] * 100}),
        hide_index=True, row_height=36, height=36 * (min(len(mine), SHORT) + 1) + 3,
        column_config={
            "Owner": st.column_config.TextColumn(width=165), "Owns": st.column_config.NumberColumn(format="%.1f%%", width=62),
            "Changed": st.column_config.NumberColumn(format="%+.1f%%", width=78, help="Since the quarter before"),
        },
    )

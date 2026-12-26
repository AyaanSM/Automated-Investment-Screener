"""The Unusual options tab of the Screener (?kind=unusual-options): contracts that traded far more than usual, for the last ten finished trading days.

A day appears once the next trading day opens, because showing it earlier costs a license (see fetch_options.py). The rules
are in option_activity.py.
"""

import html

import pandas as pd
import streamlit as st

import blocks
import countries
import market_feed as feed
import market_live
import option_activity as activity
import stock_view
import tables
import tool_data as data

TITLE, SLUG = "Unusual options", "unusual-options"
ABOUT = "Option contracts that traded more in one day than were open before it, and which stocks they are about."
REBUILT = ("We put this day together later from each contract's daily trades, with a stricter test. It lists at most about 6 in 10 of the unusual contracts, "
           "so its totals are lower than those of days we recorded ourselves.")
TOP, FIRST = 10, 50  # stocks in the summary, and contracts before all of them are asked for
SHARES, FUNDS = "Stocks", "Funds"
ANY, SOON, LATER = "Any end date", "Ends within a week", "Ends later"
WEEK = 7

METHOD = f"""
- **What counts as unusual:** on one day, more of a contract traded than were open before that day. At least {activity.MIN_VOLUME} contracts have to
  trade, worth ${activity.MIN_MONEY:,} or more.
- **Left out:** contracts that end the same day, contracts more than {activity.DEEP:.0%} in the money, and options on indexes. Those trades are
  rarely a view on where a share goes.
- **Money** is the number of contracts times {activity.SHARES} shares times the last price. The real amount differs, because prices change during the day.
- **How late:** each day appears once the next trading day opens. Showing it sooner needs a license from the exchanges. The number of open
  contracts is counted once a day, overnight.
- **The next morning** compares the open contracts with those of the morning before. If they grew by at least half of the day's trades, most of the
  bets were kept. If they grew by a tenth or less, most were closed again or closed older bets.
- **Rebuilt days:** for days we didn't record, only the daily trades of each contract are known, not how many were open. Those days list contracts
  that traded more on that day than on all earlier days together. In a check against a recorded day this found 59% of the unusual contracts, with
  66% of the money. Contracts that have ended since may be missing too.
- **Not tested:** we haven't measured whether shares rise or fall after unusual activity.
"""


@st.cache_resource(show_spinner=False)
def _live():
    """One copy for everyone. It looks for a new file in the background."""
    return market_live.LiveMarket(lambda: feed.read_local(feed.LOCAL_OPTIONS, activity.unpack), lambda: feed.read_remote(feed.REMOTE_OPTIONS, activity.unpack))


@st.cache_data(show_spinner=False, max_entries=20)
def _measure(taken, day, _session):
    return activity.measure(_session)


def _long_day(day):
    day = pd.Timestamp(day)
    return f"{day:%A, %B} {day.day}"


def _pick(table, kind, side, ends):
    table = table[table["type"].eq(activity.STOCK if kind == SHARES else activity.FUND)]
    if side != "Both":
        table = table[table["kind"].eq(side[:-1])]
    if ends != ANY:
        table = table[table["days"].le(WEEK) == (ends == SOON)]
    return table


def _draw_table(shown, key, config, rows):
    """A table where a click on a ticker or a name opens the stock's page, for the ones that have one."""
    known = set(data.scan_table()["ticker"]) | set(data.load("fund_list")["ticker"])

    def follow():
        row = tables.opened(st.session_state[key])
        if row is not None and (ticker := shown["Ticker"].iloc[row]) in known:
            stock_view.open_stock(ticker)

    tables.draw(shown, hide_index=True, key=key, on_select=follow, selection_mode="single-cell", row_height=36, placeholder="",
                height=36 * (min(len(shown), rows) + 1) + 3, column_config=config)


MONEY = st.column_config.NumberColumn(format="compact", help="About how much was paid for the contracts, in dollars")
COMPANY = st.column_config.TextColumn(width=190)
CHANGE = st.column_config.NumberColumn(format="%+.1f%%", help="How far the share itself moved that day")


def _draw_stocks(table, kind):
    found = activity.by_ticker(table)
    calls = table.loc[table["kind"].eq(activity.CALL), "money"].sum() / table["money"].sum()
    with blocks.block("option_stocks", f"{kind} with the most unusual activity", "By money paid. Click a ticker or a name to open its page."):
        st.markdown(f"**{calls:.0%} of the money went into calls and {1 - calls:.0%} into puts,** across {len(found):,} {kind.lower() if len(found) != 1 else kind.lower()[:-1]}.")
        top = found.head(TOP)
        _draw_table(pd.DataFrame({
            "Ticker": top.index, "Company" if kind == SHARES else "Fund": top["company"].to_numpy(), "Money ($)": top["money"].to_numpy(),
            "In calls": (top[activity.CALL] / top["money"]).to_numpy() * 100, "Contracts": top["volume"].to_numpy(), "Share price": top["share"].to_numpy(), "Day's move": top["change"].to_numpy() * 100,
        }), "oa_stocks", {
            "Company": COMPANY, "Money ($)": MONEY, "In calls": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100, help="Part of the money that went into calls. The rest went into puts"),
            "Contracts": st.column_config.NumberColumn(format="localized", help="Traded that day. Each covers 100 shares"),
            "Share price": st.column_config.NumberColumn(format="$%,.2f"), "Day's move": CHANGE}, TOP)


def _draw_contracts(table, kind, rebuilt):
    with blocks.block("option_contracts", "Every unusual contract", "More of these traded in one day than were open before it. Click a ticker to open the stock's page."):
        names = table.drop_duplicates("ticker").set_index("ticker")["company"]
        ticker = st.selectbox(
            "Stock", names.index, index=None, format_func=lambda ticker: f"{ticker}, {names.get(ticker, '')}", key=f"oa_ticker_{kind}",
            placeholder="Show one stock" if kind == SHARES else "Show one fund", label_visibility="collapsed")
        if ticker:
            table = table[table["ticker"].eq(ticker)]
        everything = st.session_state.get("oa_all", False)
        listed = table if everything else table.head(FIRST)
        shown = pd.DataFrame({
            "Ticker": listed["ticker"].to_numpy(), "Type": listed["kind"].to_numpy(), "Strike": listed["strike"].to_numpy(), "Ends": pd.to_datetime(listed["ends"]).to_numpy(),
            "Money ($)": listed["money"].to_numpy(), "Traded": listed["volume"].to_numpy(), "Open before": listed["open"].to_numpy(), "Times": listed["times"].to_numpy(),
            "Strike vs. share": listed["away"].to_numpy() * 100, "Option price": listed["price"].to_numpy(),
        })
        if rebuilt:
            shown = shown.rename(columns={"Open before": "Open before, at most", "Times": "Times, at least"})
        if listed["after"].any():
            shown.insert(5, "Next morning", listed["after"].to_numpy())
        _draw_table(shown, f"oa_contracts_{len(listed)}", {
            "Type": st.column_config.TextColumn(help="A call gains if the share rises, a put if it falls"), "Strike": st.column_config.NumberColumn(format="$%,.2f", help="The price at which the option lets its owner buy or sell the share"),
            "Ends": st.column_config.DateColumn(format="MMM D, YYYY"), "Money ($)": MONEY, "Traded": st.column_config.NumberColumn(format="localized", help="Contracts traded that day"),
            "Open before": st.column_config.NumberColumn(format="localized", help="Contracts open before the day began"), "Times": st.column_config.NumberColumn(format="%.1f×", help="Traded divided by open before. Empty if none were open"),
            "Strike vs. share": st.column_config.NumberColumn(format="%+.1f%%", help="How far the strike is above or below the share's price"), "Option price": st.column_config.NumberColumn(format="$%,.2f", help="Last price, for one share"),
            "Open before, at most": st.column_config.NumberColumn(format="localized", help="All contracts that traded on earlier days. No more than these can have been open"),
            "Times, at least": st.column_config.NumberColumn(format="%.1f×", help="Traded divided by the most that can have been open. Empty if it never traded before"),
            "Next morning": st.column_config.TextColumn(help="Whether the contracts were still open the morning after"),
        }, 20)
        if len(table) > FIRST:
            if everything:
                st.button(f"Show the largest {FIRST}", on_click=_show_all, args=(False,), key="oa_less")
            else:
                st.button(f"Show all {len(table):,}", type="primary", on_click=_show_all, args=(True,), key="oa_more")


def _show_all(everything):
    st.session_state["oa_all"] = everything


def _draw_limits():
    blocks.words([
        ("Call", "An option that gains if the share rises"),
        ("Put", "An option that gains if the share falls"),
        ("Who bet on what", "Every trade has a buyer and a seller, and the data doesn't say who started it. Many calls can mean that people expect a rise, or that owners sell calls to earn money"),
        ("Half of a trade", "A large trade is often one part of a bigger plan, such as insurance for shares someone owns. The other part doesn't show"),
        ("Contracts that end soon", "They are new every week, so more of them trade than were open almost every time. The ones that end later are the rarer sight"),
        ("It is not advice", "Unusual activity is a reason to look closer, not to buy. Whoever buys an option can lose everything they paid"),
    ], "What this can and can't tell you")


def _days():
    """The saved days by name, newest first, and when they were collected."""
    book = _live().current()
    return ({session["day"]: session for session in book["sessions"]}, book["taken"]) if book else ({}, "")


def draw_part(count, open_tab):
    """The stocks with the most money on the newest day, as a block of the Screener's opening page. open_tab leads to the rest."""
    sessions, taken = _days()
    if not sessions:
        return
    day = next(iter(sessions))
    table = _pick(_measure(taken, day, sessions[day]), SHARES, "Both", ANY)
    if table.empty:
        return
    known = set(data.scan_table()["ticker"])
    largest = table.drop_duplicates("ticker").set_index("ticker")  # the rows come largest first
    with st.container(border=True, key=f"block_{SLUG}"):
        with st.container(horizontal=True, vertical_alignment="center", key=f"sc-head-{SLUG}"):
            with st.container(width="stretch"):
                blocks.heading(SLUG, TITLE, f"Stocks with the most money in unusual option trades on {_long_day(day)}.")
            st.button("See all unusual options", type="primary", on_click=open_tab, key="oa_all_days")
        with st.container(key="sc-grid-options"):
            for ticker, stock in activity.by_ticker(table).head(count).iterrows():
                one, has_page = largest.loc[ticker], ticker in known
                ends, calls = pd.Timestamp(one["ends"]), stock[activity.CALL] / stock["money"]
                with st.container(key=f"sc-card-oa-{ticker}"):
                    st.html(f'<div class="sc-card"><b>{html.escape(ticker)}</b><span class="sm-firm">{html.escape(stock["company"])}</span>'
                            f'<span class="sm-worth">{countries.money(stock["money"])}, {max(calls, 1 - calls):.0%} in {"calls" if calls >= 0.5 else "puts"}</span>'
                            f'<div class="sm-did"><span><i>Largest</i> {f"${one['strike']:,.2f}".removesuffix(".00")} {one["kind"].lower()}</span>'
                            f'<span><i>Ends</i> {ends:%b} {ends.day}, {ends.year}</span><span><i>Share that day</i> {stock["change"]:+.1%}</span></div>'
                            f'<span class="sc-count">{"See the stock" if has_page else "See its contracts"}</span></div>')
                    st.button(f"Open {ticker}", on_click=stock_view.open_stock if has_page else open_tab, args=(ticker,) if has_page else (), key=f"oa_open_{ticker}")
        st.caption("Calls gain if the share rises, puts if it falls. The data doesn't say who bought and who sold, so this is no forecast."
                   + (" We put this day together later, so it has at most about 6 in 10 of the unusual contracts." if sessions[day].get("rebuilt") else ""))


def draw_tab_day():
    """The choice of a date, where the other tabs have their search."""
    sessions, _ = _days()
    if st.session_state.get("oa_day") not in sessions:
        st.session_state.pop("oa_day", None)
    if len(sessions) > 1:
        st.selectbox("Choose a date", list(sessions), format_func=_long_day, key="oa_day", filter_mode=None)


def draw_tab():
    """The tab of the Screener, below the row of tabs."""
    sessions, taken = _days()
    if not sessions:
        with blocks.block("option_none"):
            st.info("The first day appears here once the next trading day opens, at 9:30 AM New York time.")
        return
    day = st.session_state.get("oa_day") or next(iter(sessions))
    with blocks.block("option_choices", _long_day(day), REBUILT if sessions[day].get("rebuilt") else "Each day appears here once the next trading day opens."):
        with st.container(horizontal=True, vertical_alignment="center"):
            kind = st.segmented_control("Kind", [SHARES, FUNDS], default=SHARES, required=True, key="oa_kind", label_visibility="collapsed")
            side = st.segmented_control("Calls or puts", ["Both", "Calls", "Puts"], default="Both", required=True, key="oa_side", label_visibility="collapsed")
            ends = st.selectbox("End date", [ANY, SOON, LATER], key="oa_ends", label_visibility="collapsed", width=200, filter_mode=None)
        _draw_limits()
    table = _pick(_measure(taken, day, sessions[day]), kind, side, ends)
    if table.empty:
        with blocks.block("option_none"):
            st.info("Nothing unusual with these choices.")
        return
    _draw_stocks(table, kind)
    _draw_contracts(table, kind, sessions[day].get("rebuilt", False))

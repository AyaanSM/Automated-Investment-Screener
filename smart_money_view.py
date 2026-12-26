"""Smart Investors on the Screener page: what well-known investors own, what they bought and sold, and when.

    ?kind=smart-investors            the most popular ones, as a tab of the Screener (draw_tab)
    ?kind=smart-investors&list=top   the first 50 in one list, and list=all for everyone
    ?investor=buffett                one of them

The USA's figures come from the SEC (fetch_smart_money.py) and India's
from dated news reports, because India has no list of what one investor owns. The math is in smart_money.py.
"""

import html
from pathlib import Path

import pandas as pd
import streamlit as st

import blocks
import browser_store
import countries
import country_choice
import investor_list
import search_box
import smart_money as smart
import stock_view
import tables
import tool_data as data

DATA_DIR = Path(__file__).resolve().parent / "data"
HOLDINGS_FILE, MOVES_FILE, QUARTERS_FILE = (DATA_DIR / name for name in ("smart_money.parquet", "smart_money_moves.parquet", "smart_money_quarters.csv"))
INDIAN_FILE = DATA_DIR / "in" / "smart_money.csv"
TITLE = "Smart Investors"
ABOUT = "See what well-known investors own, what they bought for the first time, what they added to, what they sold, and when."
SLUG = "smart-investors"  # ?kind= in the address
PARAM, LIST = "investor", "list"
TOP, EVERYONE = "top", "all"
SHORT_LIST = 50
SEARCH = "investor_search"
MISSING = "No investor here has a name like that. Try the last name, or the name of the firm."
US_HINT, INDIAN_HINT = "Type a name or a firm, such as Buffett or Pershing Square", "Type a name or a firm, such as Kedia or Abakkus"
OPTION_NAMES = {smart.CALL: "Calls (gain if it rises)", smart.PUT: "Puts (gain if it falls)"}
OFF_LIST = "Off the list"
GONE = (smart.SOLD, OFF_LIST)

METHOD = f"""
- **Smart Investors** reads the Form 13F reports that investors with $100 million or more in US stocks send to the SEC each quarter, up to 45 days
  after it ends. They show shares and options, but no bets against stocks, no cash, no bonds and few foreign stocks.
- **Who is in it** was chosen by hand: people and firms that investors often ask about. Their past results weren't a condition.
- **The first {SHORT_LIST}** are in our own order, the names people ask about most first. It isn't a ranking of results.
- **Changes** compare the number of shares with the quarter before, corrected for splits. Under {smart.SAME:.1%} counts as unchanged. The reports
  name no days, so a change happened at some point in its quarter. Its size is the number of shares times the price at the quarter's end.
  Up to {smart.KEPT_MOVES} changes per investor and quarter are listed, the largest first.
- **Where they agree** counts only investors with up to {smart.PICKY} stocks and a report for the newest quarter. Firms with thousands of stocks
  own a little of everything, which says nothing about one company.
- **Option strategies** use a made-up share with a price that swings 30% a year. The option prices come from the Black-Scholes formula at an
  interest rate of 4%, so they fit together, but they aren't quotes. Fees, taxes, dividends and being made to buy or sell early are left out.
"""
INDIAN_METHOD = """
- **Smart Investors** lists stakes that dated news articles reported, copied by hand. Companies in India name whoever holds 1% or more of them, but the
  exchanges don't allow their lists to be shown without a license. So stakes are missing, and none is newer than its date.
- **Sizes** are the reported share of the company, or the reported number of shares divided by all shares. The worth uses today's market value.
  Where two articles disagreed on a stake, it was left out.
- **Option strategies** use a made-up share with a price that swings 30% a year. The option prices come from the Black-Scholes formula at an
  interest rate of 4%, so they fit together, but they aren't quotes. Fees, taxes, dividends and being made to buy or sell early are left out.
"""


@st.cache_resource(show_spinner=False, max_entries=2)
def _read(modified):
    holdings, moves = (table.assign(action=smart.action(table), change=smart.change(table)) for table in map(pd.read_parquet, (HOLDINGS_FILE, MOVES_FILE)))
    return holdings, moves, pd.read_csv(QUARTERS_FILE)


def load():
    """(holdings, moves, quarters) of the US investors."""
    return tuple(table.copy(deep=False) for table in _read(tuple(path.stat().st_mtime_ns for path in (HOLDINGS_FILE, MOVES_FILE, QUARTERS_FILE))))


@st.cache_data(show_spinner=False, max_entries=2)
def _read_indian(modified):
    return pd.read_csv(INDIAN_FILE, keep_default_na=False, na_values={name: [""] for name in ("stake", "stakeBefore", "shares")})


def load_indian():
    """What news reports said the Indian investors own, with their share of each company and what it is worth today."""
    table, stocks = _read_indian(INDIAN_FILE.stat().st_mtime_ns), data.scan_table()
    counted = table["shares"] / table["ticker"].map(stocks["sharesOutstanding"]) * 100
    stake = table["stake"].fillna(counted)
    return table.assign(stake=stake, value=stake / 100 * table["ticker"].map(stocks["marketCap"]))


def open_list(which=TOP):
    st.query_params.from_dict({"kind": SLUG, LIST: which})


def open_investor(key):
    st.query_params.from_dict({PARAM: key})


def _go_back():
    """To the tab or the list that the investor was picked from."""
    st.query_params.from_dict({"kind": SLUG, **st.session_state.get("sm_from", {LIST: TOP})})


def is_open():
    """Whether the address asks for a list or an investor, which take the whole page."""
    return st.query_params.get(PARAM) in investor_list.of_country(country_choice.current().code) or (st.query_params.get("kind") == SLUG and LIST in st.query_params)


def _open_found(labels):
    if found := search_box.picked(labels, SEARCH):
        open_investor(found[1])


def draw_search(first, hint):
    labels = {("investor", key): label for key, label in investor_list.labels(country_choice.current().code).items()}
    with st.container(key="sm_search"):
        search_box.draw(
            labels, lambda: _open_found(labels), also={("investor", key): words for key, words in investor_list.other_names().items()}, key=SEARCH,
            place=browser_store.PREFIX + country_choice.stored("investors"), hint=hint, first=[("investor", key) for key in first], missing=MISSING,
        )


def draw_style(c):
    st.html(f"""
<style>
/* What the search finds lies over whatever comes after it */
.st-key-sm_search {{max-width: 34rem;}}
[data-testid="stLayoutWrapper"]:has(> .st-key-sm_search) {{position: relative; z-index: 20;}}
.sc-card .sm-firm {{color: {c["muted"]}; font-size: var(--table); margin: -.45rem 0 .7rem;}}
.sc-card .sm-worth {{color: {c["ink"]}; font-size: var(--table); font-weight: 500; margin: 0 0 .6rem;}}
.sc-card .sm-did {{color: {c["muted"]}; font-size: var(--table); line-height: 1.45; margin: 0 0 1rem;}}
.sc-card .sm-did span {{display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
.sc-card .sm-did i {{color: {c["ink"]}; font-style: normal; font-weight: 500;}}
.sm-facts {{display: grid; grid-template-columns: repeat(auto-fit, minmax(9.5rem, 1fr)); gap: .8rem; margin: .2rem 0;}}
.sm-facts div {{background: {c["stripe"]}; border-radius: 12px; padding: .8rem 1rem;}}
.sm-facts b {{display: block; font-size: var(--block-title); font-weight: 600; line-height: 1.35;}}
.sm-facts span {{color: {c["muted"]}; font-size: var(--table);}}
@media (max-width: 640px) {{.sm-facts {{grid-template-columns: 1fr 1fr; gap: .5rem;}}}}
</style>
""")


def _cards(investors, keys, worth, did):
    """One card per investor. worth says in a few words what they own, did lists what they did as (what, stock)."""
    with st.container(key="sc-grid-investors"):
        for key in keys:
            item = investors[key]
            with st.container(key=f"sc-card-{key}"):
                firm = f'<span class="sm-firm">{html.escape(item.firm)}</span>' if item.person else ""
                lines = "".join(f"<span><i>{what}</i> {html.escape(stock)}</span>" for what, stock in did(key))
                st.html(f'<div class="sc-card"><b>{html.escape(item.name)}</b>{firm}<span class="sm-worth">{html.escape(worth(key))}</span>'
                        f'<div class="sm-did">{lines}</div><span class="sc-count">See what they did</span></div>')
                st.button(f"Open {item.name}", on_click=open_investor, args=(key,), key=f"sm_open_{key}")


def _facts(pairs):
    st.html('<div class="sm-facts">' + "".join(f"<div><b>{html.escape(value)}</b><span>{html.escape(name)}</span></div>" for name, value in pairs) + "</div>")


def _table_height(count, most=15):
    return 36 * (min(count, most) + 1) + 3


def _back_to_tab():
    st.button("Popular investors", icon=":material/arrow_back:", type="tertiary", on_click=st.query_params.from_dict, args=({"kind": SLUG},), key="sm_back")


def _investor_table(investors, table, config):
    """A compact list of investors where a click on a name opens one. table is indexed by investor."""
    def follow():
        row = tables.opened(st.session_state["sm_investors"])
        if row is not None:
            open_investor(table.index[row])

    shown = pd.DataFrame({"Name": [investors[key].name for key in table.index], "Firm": [investors[key].firm if investors[key].person else "" for key in table.index]}, index=table.index).join(table)
    if tables.on_phone():  # what they did is worth more of a small screen than the firm's name
        shown = shown[[name for name in shown if name != "Firm"] + ["Firm"]]
    tables.draw(shown, hide_index=True, key="sm_investors", on_select=follow, selection_mode="single-cell", row_height=32, placeholder="",
                height=32 * min(len(shown), 25) + 39, column_config={"Name": st.column_config.TextColumn(width=150), "Firm": st.column_config.TextColumn(width=165), **config})


def _back(label=TITLE):
    st.button(label, icon=":material/arrow_back:", type="tertiary", on_click=_go_back, key="sm_back")


def _day(text, short=False):
    day = pd.Timestamp(text)
    return f"{day:%b}" * short + f"{day:%B}" * (not short) + f" {day.day}, {day.year}"


def _months(quarter):
    """The months of the quarter that ends on a day: Jul to Sep 2026."""
    end = pd.Timestamp(quarter)
    return f"{end - pd.offsets.MonthBegin(3):%b} to {end:%b %Y}"


# ---------------------------------------------------------------- the USA


def _since(tickers, quarter, stocks):
    """How far each price moved since the report's date."""
    closes = data.load("monthly_closes")
    then = closes[:quarter].iloc[-1]
    return (stocks["price"].reindex(tickers).to_numpy() / then.reindex(tickers).to_numpy() - 1) * 100


def _company(table, stocks):
    funds = data.load("fund_list")
    return table["ticker"].map(stocks["company"]).fillna(table["ticker"].map(dict(zip(funds["ticker"], funds["name"])))).fillna(table["name"])


def _money_column(help=None):
    return st.column_config.NumberColumn(format="$%,.0f", help=help)


MOVED = st.column_config.NumberColumn(format="%+.0f%%", help="Change in the number of shares since the quarter before")


def _draw_owned(table, quarter, stocks):
    shown = pd.DataFrame({
        "Ticker": table["ticker"].to_numpy(), "Company": _company(table, stocks).to_numpy(), "Part of portfolio": table["weight"].to_numpy() * 100,
        "Value": table["value"].to_numpy(), "Last quarter": table["action"].to_numpy(), "Shares changed": table["change"].to_numpy() * 100,
        "Price since": _since(table["ticker"], quarter, stocks), "Sector": table["ticker"].map(stocks["sector"]).to_numpy(),
    })
    stock_view.draw_clickable(shown, "sm_owned", row_height=36, height=_table_height(len(shown)), placeholder="", column_config={
        "Company": st.column_config.TextColumn(width=210), "Value": _money_column("On the date of the report"), "Shares changed": MOVED,
        "Part of portfolio": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=max(float(shown["Part of portfolio"].max()), 1.0), help="Share of all the stocks in the report"),
        "Price since": st.column_config.NumberColumn(format="%+.0f%%", help=f"How far the price moved since {_day(quarter)}"),
    })


def draw_moves(moves, past, stocks):
    """What one investor bought and sold, by quarter and by kind of change. past has one row per quarter."""
    past = past[past["new"].notna()].sort_values("quarter", ascending=False)
    if past.empty:
        st.info("There is only one report so far, so nothing to compare it with.")
        return
    left, right = st.columns([3, 1.2], vertical_alignment="bottom")
    year = "Past year"
    chosen = right.selectbox("When", [*past["quarter"], year] if len(past) > 1 else list(past["quarter"]), key="sm_when", label_visibility="collapsed",
                             format_func=lambda quarter: quarter if quarter == year else _months(quarter))
    counts = past.set_index("quarter")[list(smart.COUNTS)]
    counts = (counts.sum() if chosen == year else counts.loc[chosen]).rename(smart.COUNTS).astype(int)
    what = left.segmented_control("What they did", ["All", *counts.index], default="All", required=True, key="sm_what", label_visibility="collapsed",
                                  format_func=lambda name: name if name == "All" else f"{name} ({counts[name]:,})")
    found = moves if chosen == year else moves[moves["quarter"].eq(chosen)]
    found = found if what == "All" else found[found["action"].eq(what)]
    found = found.sort_values(["quarter", "amount"], ascending=False)
    if found.empty:
        st.info("None in this period.")
        return
    shown = pd.DataFrame({
        "Ticker": found["ticker"].to_numpy(), "Company": _company(found, stocks).to_numpy(), "What they did": found["action"].to_numpy(), "Shares changed": found["change"].to_numpy() * 100,
        "About how much": [countries.money(value) for value in found["amount"]], "When": found["quarter"].map(_months).to_numpy(), "Part of portfolio": found["weight"].where(found["shares"] > 0).to_numpy() * 100,
    })
    stock_view.draw_clickable(shown, f"sm_moves_{chosen}_{what}", row_height=36, height=_table_height(len(shown)), placeholder="", column_config={
        "Company": st.column_config.TextColumn(width=210), "Shares changed": MOVED, "About how much": st.column_config.TextColumn(help="The shares they bought or sold, at the price on the last day of the quarter"),
        "When": st.column_config.TextColumn(help="The reports name the quarter, not the day"), "Part of portfolio": st.column_config.NumberColumn(format="%.1f%%", help="After the change")})
    total = int(counts.sum() if what == "All" else counts[what])
    st.caption((f"The largest {len(found):,} of {total:,} are listed. " if total > len(found) else "") + "Investors report which quarter they traded in, not the day.")


def _draw_options(table, stocks):
    shown = pd.DataFrame({
        "Ticker": table["ticker"].to_numpy(), "Company": _company(table, stocks).to_numpy(), "Kind": table["kind"].map(OPTION_NAMES).to_numpy(),
        "Shares behind them": table["shares"].to_numpy(), "Value of those shares": table["value"].to_numpy(),
    })
    stock_view.draw_clickable(shown, "sm_options", row_height=36, height=_table_height(len(shown)), placeholder="", column_config={
        "Company": st.column_config.TextColumn(width=210), "Kind": st.column_config.TextColumn(width=190),
        "Shares behind them": st.column_config.NumberColumn(format="%,.0f"), "Value of those shares": _money_column()})
    st.caption("The value is that of the shares behind the options, not what the investor paid. The options themselves cost much less. "
               "A put can also protect shares the investor owns elsewhere.")


def draw_investor(key, investors, holdings, moves, quarters):
    item, stocks = investors[key], data.scan_table()
    last = smart.latest(quarters).loc[key]
    own = holdings[holdings["investor"].eq(key)]
    shares, options = own[own["kind"].eq(smart.STOCK)], own[own["kind"].ne(smart.STOCK) & (own["shares"] > 0)]
    held = shares[shares["shares"] > 0]
    newest = quarters["quarter"].max()
    with blocks.block("intro"):
        _back()
        data.page_title(item.name, f"{item.firm}. {item.style}." if item.person else f"{item.style}.")
        if last["quarter"] < newest:
            st.warning(f"This is an old report. {item.name}'s last one shows {_day(last['quarter'])}, and there was none for {_day(newest)}.", icon=":material/schedule:")
        past = quarters[quarters["investor"].eq(key)].sort_values("quarter")
        before = past["value"].iloc[-2] if len(past) > 1 else None
        _facts([
            ("US stocks they reported", countries.money(last["value"])), ("Different stocks", f"{last['positions']:,}"),
            ("In the ten largest", f"{held['weight'].nlargest(10).sum():.0%}"),
            ("Value against the quarter before", f"{last['value'] / before - 1:+.0%}" if before else "n/a"),
        ])
        st.caption(f"As of {_day(last['quarter'])}, reported to the SEC on {_day(last['filed'])}. They may have traded since.")
    with blocks.block("moves", "What they bought and sold", "Click a ticker or a name to open that stock's page."):
        draw_moves(moves[moves["investor"].eq(key)], past, stocks)
    with blocks.block("holdings", "What they own", "Click a ticker or a name to open that stock's page."):
        parts = {f"Stocks ({last['positions']:,})": lambda: _draw_owned(held, last["quarter"], stocks)}
        if len(options):
            parts[f"Options ({len(options):,})"] = lambda: _draw_options(options, stocks)
        for tab, draw in zip(st.tabs(list(parts)), parts.values()):
            with tab:
                draw()
        if last["positions"] > len(held):
            st.caption(f"The {len(held):,} largest of {last['positions']:,} are listed.")
        draw_limits()


def draw_limits():
    blocks.words([
        ("Where this comes from", "Investors with $100 million or more in US stocks send a list to the SEC every quarter, called a 13F report"),
        ("It is late", "The list shows the last day of a quarter and arrives up to 45 days later"),
        ("It is not everything", "Bets against stocks, cash, bonds and most foreign stocks are not in it. A buy can be one half of a bet we can't see"),
        ("Who decided", "The report covers the whole firm. A famous founder may not have picked a stock, or may have left"),
        ("It is not advice", "They can be wrong, and they won't tell you when they sell"),
    ], "What this can't tell you")


def draw_shared(holdings, quarters, stocks):
    picked = smart.comparable(quarters)
    together = smart.shared(holdings, picked)
    together = together[together.index.isin(stocks.index)]
    with blocks.block("together", "Where they agree", f"The {len(picked)} investors here who own up to {smart.PICKY} stocks each and reported for {_day(quarters['quarter'].max())}. Click a ticker or a name to open that stock's page."):
        key = st.segmented_control("List", list(smart.SCREENS), format_func=lambda key: smart.SCREENS[key][0], default="owned", required=True, key="sm_list", label_visibility="collapsed")
        st.markdown(smart.SCREENS[key][1])
        found = smart.screen(together, key)
        if found.empty:
            st.info("No stock fits right now.")
            return
        table = stocks.loc[found.index]
        shown = pd.DataFrame({
            "Ticker": table["ticker"].to_numpy(), "Company": table["company"].to_numpy(), "Own it": found["owners"].to_numpy(), "Bought": found["bought"].to_numpy(),
            "New": found["new"].to_numpy(), "Sold": found["sold"].to_numpy(), "Largest bet": found["weight"].to_numpy() * 100,
            "3-month return": table["return3m"].to_numpy() * 100, "Sector": table["sector"].to_numpy(),
        })
        if key == "bets":
            shown.insert(2, "Big bets", found["bets"].to_numpy())
        stock_view.draw_clickable(shown, f"sm_shared_{key}", row_height=36, height=_table_height(len(shown)), placeholder="n/a", column_config={
            "Company": st.column_config.TextColumn(width=190), "Own it": st.column_config.NumberColumn(help="How many of these investors own it"),
            "Big bets": st.column_config.NumberColumn(help="How many of them have 5% or more of their portfolio in it"),
            "Bought": st.column_config.NumberColumn(help="How many bought it last quarter, for the first time or more of it"), "New": st.column_config.NumberColumn(help="How many of the buyers didn't own it before"), "Sold": st.column_config.NumberColumn(help="How many sold some or all of it"),
            "Largest bet": st.column_config.NumberColumn(format="%.1f%%", help="The largest part of a portfolio that one of them has in it"),
            "3-month return": st.column_config.NumberColumn(format="%.1f%%")})


def draw_who_owns(holdings, quarters, investors, stocks):
    with blocks.block("who", "Who owns a stock?", "Pick a stock to see which of these investors own it."):
        ticker = st.selectbox("Stock", stocks["ticker"].tolist(), index=None, placeholder="Search a ticker or company", format_func=data.name_of(), key="sm_stock", label_visibility="collapsed")
        if not ticker:
            return
        found, last = smart.owners_of(holdings, ticker), smart.latest(quarters)
        if found.empty:
            st.info("None of them reported owning it.")
            return
        _table = pd.DataFrame({
            "Name": [investors[key].name for key in found["investor"]], "Firm": [investors[key].firm for key in found["investor"]], "Value": found["value"].to_numpy(),
            "Part of portfolio": found["weight"].to_numpy() * 100, "Last quarter": found["action"].to_numpy(), "Shares changed": found["change"].to_numpy() * 100,
            "As of": pd.to_datetime(found["investor"].map(last["quarter"])).to_numpy(),
        })
        st.markdown(f"**{len(found)} of these investors own {html.escape(stocks.at[ticker, 'company'])}.**")
        tables.draw(_table, hide_index=True, row_height=36, height=_table_height(len(_table), 12), placeholder="", column_config={
            "Value": _money_column(), "Part of portfolio": st.column_config.NumberColumn(format="%.1f%%"), "Shares changed": MOVED, "As of": st.column_config.DateColumn(format="MMM D, YYYY")})


def _reported(investors):
    """(investors with a report, holdings, moves, quarters, each one's newest quarter), or None before the first collection."""
    if not MOVES_FILE.exists():
        data.missing("fetch_smart_money.py")
        return None
    holdings, moves, quarters = load()
    last = smart.latest(quarters)
    return {key: item for key, item in investors.items() if key in last.index}, holdings, moves, quarters, last


def _largest_moves(moves, last, stocks):
    """The largest change of each kind in each investor's newest quarter: a table of names, one row per investor."""
    newest = moves[moves["quarter"].eq(moves["investor"].map(last["quarter"]))].sort_values("amount", ascending=False)
    newest = newest.assign(name=_company(newest, stocks))
    first = newest.drop_duplicates(["investor", "action"]).pivot(index="investor", columns="action", values="name").reindex(columns=list(smart.COUNTS.values()))
    for name, kinds in (("bought", (smart.NEW, smart.ADDED)), ("sold", (smart.TRIMMED, smart.SOLD))):
        first[name] = newest[newest["action"].isin(kinds)].drop_duplicates("investor").set_index("investor")["name"]
    return first


def draw_american_tab(investors, most=None):
    """Cards for the most popular investors, or only the first of them."""
    found = _reported(investors)
    if found is None:
        return
    investors, _, moves, quarters, last = found
    largest = _largest_moves(moves, last, data.scan_table())

    def did(key):
        row = largest.loc[key] if key in largest.index else pd.Series(dtype=object)
        return [(what, row[what]) for what in (smart.NEW, smart.ADDED, smart.TRIMMED, smart.SOLD) if isinstance(row.get(what), str)]

    def worth(key):
        old = "" if last.at[key, "quarter"] == quarters["quarter"].max() else f", {pd.Timestamp(last.at[key, 'quarter']):%b %Y}"
        return f"{countries.money(last.at[key, 'value'])} in {last.at[key, 'positions']:,} stocks{old}"

    _cards(investors, [key for key in investor_list.FAMOUS if key in investors][:most], worth, did)
    st.caption(f"Each card names the largest change of each kind in the newest report, which for most is {_months(quarters['quarter'].max())}.")


def draw_american(investors):
    found = _reported(investors)
    if found is None:
        return
    investors, holdings, moves, quarters, last = found
    if (key := st.query_params.get(PARAM)) in investors:
        draw_investor(key, investors, holdings, moves, quarters)
        return
    stocks = data.scan_table()
    everyone = st.query_params.get(LIST) == EVERYONE
    keys = [key for key in dict.fromkeys((*investor_list.FAMOUS, *investors)) if key in investors][:None if everyone else SHORT_LIST]
    with blocks.block("intro"):
        _back_to_tab()
        data.page_title(TITLE, f"What {len(investors)} well-known investors own, and what they bought and sold.")
        draw_search(investor_list.FAMOUS[:8], US_HINT)
        data.link_to("Owners", "Look up any other fund or bank, such as Vanguard", ":material/arrow_forward:")
    title = f"All {len(keys)} investors" if everyone else f"Top {len(keys)} investors"
    with blocks.block("everyone", title, f"What changed in the newest report, which for most is {_months(quarters['quarter'].max())}. Click a name to see everything they did."):
        largest, rows = _largest_moves(moves, last, stocks).reindex(keys), last.loc[keys]
        _investor_table(investors, pd.DataFrame({
            "US stocks": rows["value"] / 1e9, "Largest purchase": largest["bought"], "Largest sale": largest["sold"],
            **{what: rows[name] for name, what in smart.COUNTS.items()}, "As of": pd.to_datetime(rows["quarter"]),
        }), {
            "US stocks": st.column_config.NumberColumn(format="$%,.1fB", help="What they reported to the SEC, in billions"), "Largest purchase": st.column_config.TextColumn(width=175), "Largest sale": st.column_config.TextColumn(width=175),
            smart.NEW: st.column_config.NumberColumn(format="%,.0f", help="Stocks they didn't own before"), smart.ADDED: st.column_config.NumberColumn(format="%,.0f", help="Stocks they bought more of"),
            smart.TRIMMED: st.column_config.NumberColumn(format="%,.0f", help="Stocks they sold some of"), smart.SOLD: st.column_config.NumberColumn(format="%,.0f", help="Stocks they sold all of"),
            "As of": st.column_config.DateColumn(format="MMM YYYY")})
        if everyone:
            st.button(f"Show only the top {SHORT_LIST}", on_click=open_list, key="sm_fewer")
        else:
            st.button(f"Show all {len(investors)} investors", type="primary", on_click=open_list, args=(EVERYONE,), key="sm_all")
        draw_limits()
    draw_shared(holdings, quarters, stocks)
    draw_who_owns(holdings, quarters, investors, stocks)


# ---------------------------------------------------------------- India

INDIAN_CHANGES = (smart.NEW, smart.ADDED, smart.TRIMMED, OFF_LIST)
PARTIAL = ("India has no public list of everything an investor owns. These stakes come from dated news reports, so some are missing. "
           "Each row says how old it is and who reported it.")


def _when(day):
    """The months of the quarter a report is about, or its day if it isn't the end of a quarter."""
    return _months(day) if pd.Timestamp(day).is_quarter_end else _day(day, short=True)


def _indian_table(table, key, names=None):
    """Stakes as a clickable table. names adds who holds each."""
    shown = pd.DataFrame({
        "Ticker": table["ticker"].to_numpy(), "Company": table["company"].to_numpy(), "Owns": table["stake"].to_numpy(),
        "Worth today": [countries.money(value, countries.INDIA, blank="") for value in table["value"]],
        "Last change": table["action"].to_numpy(), "When": table["quarter"].map(_when).to_numpy(), "Reported by": table["source"].to_numpy(),
    })
    if names is not None:
        shown.insert(2, "Investor", names)
    stock_view.draw_clickable(shown, key, row_height=36, height=_table_height(len(shown)), placeholder="", column_config={
        "Company": st.column_config.TextColumn(width=210), "Owns": st.column_config.NumberColumn(format="%.2f%%", help="Share of the company"),
        "Worth today": st.column_config.TextColumn(help="The stake at today's market value, if they still hold it"), "When": st.column_config.TextColumn(help="The quarter or the day that the news report is about"),
        "Reported by": st.column_config.TextColumn(width=240)})


def draw_indian_investor(key, investors, table):
    item, own = investors[key], table[table["investor"].eq(key)]
    held = own[~own["action"].isin(GONE)]
    with blocks.block("intro"):
        _back()
        data.page_title(item.name, f"{item.firm}. {item.style}.")
        known = held["value"].sum()
        _facts([("Stakes we found in the news", f"{len(held)}"), ("Worth today, where the size is known", countries.money(known, countries.INDIA) if known else "n/a"),
                ("New stakes", f"{held['action'].eq(smart.NEW).sum()}"), ("Newest report", _day(own["quarter"].max(), short=True))])
        st.caption(PARTIAL)
    with blocks.block("holdings", "What they own", "Click a ticker or a name to open that stock's page. Rows without a ticker are small companies we don't cover."):
        _indian_moves(own, investors, "sm_own", names=False)


def _indian_moves(table, investors, key, names=True):
    """Stakes, with buttons for one kind of change."""
    counts = table["action"].value_counts()
    chosen = st.segmented_control("What they did", ["All", *(name for name in INDIAN_CHANGES if name in counts)], default="All", required=True, key=f"{key}_what", label_visibility="collapsed",
                                  format_func=lambda name: name if name == "All" else f"{name} ({counts[name]})")
    found = table[~table["action"].isin(GONE)] if chosen == "All" else table[table["action"].eq(chosen)]
    found = found.sort_values(["value", "stake"] if not names else ["quarter", "value"], ascending=False, na_position="last")
    _indian_table(found, f"{key}_{chosen}", [investors[key].name for key in found["investor"]] if names else None)
    if chosen == OFF_LIST:
        st.caption("The stake was sold, or fell below 1%, where companies stop naming the owner.")


def draw_indian_tab(investors, most=None):
    table = load_indian().sort_values(["value", "stake"], ascending=False, na_position="last")
    held = table[~table["action"].isin(GONE)]

    def did(key):
        own = table[table["investor"].eq(key)].drop_duplicates("action").set_index("action")["company"]
        return [(what, own[what]) for what in INDIAN_CHANGES if what in own] or [("Owns", held[held["investor"].eq(key)]["company"].iloc[0])]

    count = held.groupby("investor").size()
    _cards(investors, list(investors)[:most], lambda key: f"{count[key]} {'stake' if count[key] == 1 else 'stakes'} found", did)
    st.caption(PARTIAL)


def draw_indian(investors):
    table = load_indian()
    if (key := st.query_params.get(PARAM)) in investors:
        draw_indian_investor(key, investors, table)
        return
    with blocks.block("intro"):
        _back_to_tab()
        data.page_title(TITLE, f"What {len(investors)} of India's best-known investors own, as far as the news reported it.")
        draw_search(list(investors)[:8], INDIAN_HINT)
        st.caption(PARTIAL)
    with blocks.block("everyone", f"All {len(investors)} investors", "Click a name to see the stakes that were reported."):
        held, groups = table[~table["action"].isin(GONE)], table.groupby("investor")
        largest = held.sort_values("value", ascending=False).drop_duplicates("investor").set_index("investor")
        rows = pd.DataFrame({"Stakes found": held.groupby("investor").size(), "Largest known": largest["company"],
                             **{what: groups["action"].agg(lambda did, what=what: did.eq(what).sum()) for what in INDIAN_CHANGES}, "Newest report": groups["quarter"].max().map(_when)})
        _investor_table(investors, rows.loc[list(investors)], {"Largest known": st.column_config.TextColumn(width=190, help="By what it is worth today")})
    with blocks.block("together", "Every reported stake", "Click a ticker or a name to open that stock's page."):
        _indian_moves(table, investors, "sm_stakes")


# ---------------------------------------------------------------- both


def draw_part(count, open_tab):
    """The first few popular investors, as a block of the Screener's opening page. open_tab leads to the rest."""
    country = country_choice.current()
    investors = investor_list.of_country(country.code)
    st.session_state["sm_from"] = {}
    with st.container(border=True, key="block_smart-investors"):
        with st.container(horizontal=True, vertical_alignment="center", key="sc-head-smart-investors"):
            with st.container(width="stretch"):
                blocks.heading("smart-investors", TITLE, "What well-known investors own, bought and sold.")
            st.button("See more investors", type="primary", on_click=open_tab, key="sm_all")
        (draw_american_tab if country is countries.US else draw_indian_tab)(investors, count)


def draw_tab():
    """The most popular investors, as a tab of the Screener page."""
    country = country_choice.current()
    investors = investor_list.of_country(country.code)
    st.session_state["sm_from"] = {}
    with blocks.block("famous", "Popular investors", "What they own, and the largest things they bought and sold. Pick one to see it all."):
        (draw_american_tab if country is countries.US else draw_indian_tab)(investors)
        st.button(f"See the top {SHORT_LIST}" if len(investors) > SHORT_LIST else "See every stake in one list", type="primary", on_click=open_list, key="sm_more")


def draw_tab_search():
    american = country_choice.current() is countries.US
    draw_search(investor_list.FAMOUS[:8] if american else list(investor_list.INDIAN_INVESTORS)[:8], US_HINT if american else INDIAN_HINT)


def draw_inside():
    """A list of the investors, or one of them."""
    if LIST in st.query_params:
        st.session_state["sm_from"] = {LIST: st.query_params[LIST]}
    country = country_choice.current()
    (draw_american if country is countries.US else draw_indian)(investor_list.of_country(country.code))

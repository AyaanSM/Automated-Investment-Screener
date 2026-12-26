"""India's Market Dashboard, and the market block on Home for India.

The prices are those of the newest snapshot that fetch_india.py has saved, about 15 minutes late. Without one that is newer
than the saved closes, everything comes from the closes and says which day they are from.
"""

import html

import pandas as pd
import streamlit as st

import blocks
import countries
import dashboard_view
import market_board
import market_explorer
import market_today as market
import markets_view
import pulse_view as pulse
import site_chart
import stock_view
import today_view as today
import tool_data as data
from market_groups import Group, Market

GROUPS = {
    "indexes": Group("Indian stock market", "", (
        Market("^NSEI", "Nifty 50", "50 of the biggest companies", "groups", "number"),
        Market("^BSESN", "Sensex", "30 famous companies", "star", "number"),
        Market("NIFTYMIDCAP150.NS", "Midcap 150", "Medium-sized companies", "storefront", "number"),
        Market("^CRSLDX", "Nifty 500", "Nearly the whole market", "public", "number"),
        Market("^INDIAVIX", "Fear gauge (VIX)", "India's, up when people worry", "speed", "number"),
    )),
    "sectors": Group("Sectors", "", (
        Market("^NSEBANK", "Banks", "Lending and saving", "account_balance", "number"),
        Market("NIFTY_FIN_SERVICE.NS", "Financial services", "Banks, loans and insurance", "payments", "number"),
        Market("^CNXIT", "Technology", "Software and IT services", "memory", "number"),
        Market("^CNXPHARMA", "Medicines", "Drug makers", "medication", "number"),
        Market("^CNXAUTO", "Cars and motorbikes", "Vehicles and their parts", "directions_car", "number"),
        Market("^CNXFMCG", "Everyday goods", "Food, soap and tobacco", "shopping_basket", "number"),
        Market("^CNXMETAL", "Metals", "Steel, aluminum and mining", "construction", "number"),
        Market("^CNXENERGY", "Energy", "Oil, gas and electricity", "bolt", "number"),
        Market("^CNXREALTY", "Property", "Builders of homes and offices", "home_work", "number"),
        Market("^CNXINFRA", "Infrastructure", "Roads, ports and power", "engineering", "number"),
        Market("^CNXPSUBANK", "Government-owned banks", "Banks the state controls", "assured_workload", "number"),
    )),
    "others": Group("Gold and the dollar", "", (
        Market("GOLDBEES.NS", "Gold", "In rupees, through a fund", "savings", "number"),
        Market("INR=X", "US dollar", "Rupees for one dollar", "currency_exchange", "rate"),
    )),
}
# Each tab's title, the groups below each other in it, and what its chart compares until a market is picked. The fear gauge
# would flatten the other lines.
TABS = {
    "market": market_explorer.Tab("Indian stock market", ("indexes", "others"), ("^NSEI", "^BSESN", "NIFTYMIDCAP150.NS", "^CRSLDX")),
    "sectors": market_explorer.Tab("Sectors", ("sectors",), ("^NSEBANK", "^CNXIT", "^CNXPHARMA", "^CNXAUTO")),
}
NAMES = {market.symbol: market.name for group in GROUPS.values() for market in group.markets}
MOVERS, LONG = 5, 100
LEAST_VALUE = 1000 * countries.CRORE  # a company has to be worth this much for the lists, or tiny ones would fill them
VIEWS = ("Dashboard", pulse.VIEW, "Big movers", "Sectors and industries", "Market health")
LISTS = {"Gainers": ("return1d", False), "Losers": ("return1d", True), "Most traded": ("traded", False)}
PERIODS = {"1 day": "return1d", "1 week": "return1w", "1 month": "return1m", "3 months": "return3m", "1 year": "return1y"}


# ---------------------------------------------------------------- numbers

def last_move(closes):
    """The last close and its change from the one before, as market_board wants them, or None."""
    closes = closes.dropna()
    if len(closes) < 2:
        return None
    last, before = float(closes.iloc[-1]), float(closes.iloc[-2])
    return {"price": last, "points": last - before, "change": last / before - 1}


def tab_of(symbol):
    """The key of the tab a market is in, or None for anything else, such as a stock picked in the chart."""
    return next((key for key, tab in TABS.items() for group in tab.groups if any(symbol == item.symbol for item in GROUPS[group].markets)), None)


def board():
    """{symbol: its last move} for every market in GROUPS that has prices."""
    found = dict((today.latest() or {}).get("board") or {})
    for symbol in [name for name in NAMES if name not in found]:
        bars = data.load_bars(symbol)
        if len(bars) and (move := last_move(bars["close"])):
            found[symbol] = move
    return found


def ranked(table, name, column="return1d", rows=None):
    """One of the lists in LISTS. column is the return that gainers and losers are ranked by."""
    key, ascending = LISTS[name]
    if key == "traded":
        # The average of three months, because one day's volume isn't in the data
        table = table.assign(traded=table["price"] * table["averageVolume"])
    else:
        key = column
        table = table[table[key] < 0 if ascending else table[key] > 0]
    chosen = table[table["marketCap"] >= LEAST_VALUE].dropna(subset=[key]).sort_values(key, ascending=ascending, kind="stable")
    return chosen.head(rows) if rows else chosen


def headline(table, moves, day):
    index = moves.get("^NSEI")
    move = index["change"] if index else table["return1d"].median()
    when = f"on {day:%A}"
    if abs(move) < market.LITTLE_CHANGED:
        return f"The market barely moved {when}"
    return f"The market went {'up' if move > 0 else 'down'} {when}"


# ---------------------------------------------------------------- the markets, with a chart

@st.fragment
def draw_explorer(key, colors, height=340):
    """market_explorer.draw for India. key names the place, so that two pages keep their own choices."""
    tab_key, pick_key, chart = f"{key}_in_tab", f"{key}_in_pick", f"{key}_in_chart"
    state = st.session_state

    def open_choice(choice):
        """A tab's key opens its comparison, and a symbol shows that one alone."""
        state[pick_key] = None if choice in TABS else choice
        tab = choice if choice in TABS else tab_of(choice)
        if tab:
            state[tab_key] = tab

    market_explorer._styles(colors)
    with st.container(key=f"explorer_{key}_in"):
        with st.container(key=f"tabs_{key}_in"):
            chosen = st.segmented_control(
                "Markets", list(TABS), default="market", required=True, format_func=lambda name: TABS[name].title, label_visibility="collapsed",
                key=tab_key, on_change=lambda: state.update({pick_key: None}),
            )
        pick = state.get(pick_key)
        shown = [pick] if pick else list(TABS[chosen].compared)
        left, right = st.columns([1, 1.3], gap="medium")
        with left:
            lines = dict(zip(shown, site_chart.line_colors(len(shown), colors)))
            moves = board()
            for number, group in enumerate(TABS[chosen].groups):
                if number:
                    st.html(f'<h3 class="me-title">{html.escape(GROUPS[group].title)}</h3>')
                rows = f"mb_rows_{key}_in_{group}"

                def picked(rows=rows):
                    symbol = getattr(state.get(rows), "pick", None)
                    if symbol in NAMES:  # it comes from the browser
                        open_choice(state[tab_key] if symbol == state.get(pick_key) else symbol)

                market_board._picker(
                    key=rows, data={"html": market_board.table_html(GROUPS[group], moves, True, lines), "chart": f".st-key-chart_{chart}"}, on_pick_change=picked,
                )
        with right, st.container(key=f"chart_{chart}"):
            choices = {
                tab.title: {name: f"{tab.title}, compared", **{item.symbol: item.name for group in tab.groups for item in GROUPS[group].markets}}
                for name, tab in TABS.items()
            }
            if pick:
                drawn = site_chart.stock(
                    pick, colors, chart, change=open_choice, height=height, store=f"{key}_one", start={"range": "1Y", "indicators": []}, choices=choices, search=True,
                )
            else:
                drawn = site_chart.compare(shown, colors, chart, labels=NAMES, height=height, choices=choices, chosen=chosen, pick=open_choice, search=True)
            if not drawn:
                st.caption("There are no past prices for this one yet. Pick another.")


# ---------------------------------------------------------------- the views

def movers_html(table, name):
    rows = "".join(
        f'<li><a href="stock?stock={html.escape(ticker, quote=True)}" target="_self"><b>{html.escape(countries.short(ticker))}</b>'
        f'<span>{html.escape(row.company)}</span></a><span>{countries.exact(row.price, countries.INDIA)}</span>'
        f'{market_board.move_html("number", {"change": row.return1d})}</li>'
        for ticker, row in ranked(table, name, rows=MOVERS).iterrows()
    )
    return f'<ul class="md-list">{rows}</ul>' if rows else ""


def hero_html(table, moves, day, snapshot=None):
    up, flat, down = market.out_of_ten(table.assign(change=table["return1d"]))
    marks = [("md-u", "▲")] * up + [("md-f", "")] * flat + [("md-d", "▼")] * down
    dots = "".join(f'<i class="{kind}" style="--n: {n}">{arrow}</i>' for n, (kind, arrow) in enumerate(marks))
    title, note = headline(table, moves, day), f"Closing prices of {day:%B} {day.day}, {day.year}."
    if snapshot:
        title, note = market.plain_title(snapshot, market.stock_table(snapshot), today.now()), market.freshness(snapshot, today.now())["detail"]
    return (
        f'<div class="hero md-hero"><div><h1 class="finding">{title}</h1>'
        f"<p>{note}</p></div>"
        f'<figure><div class="md-dots" aria-hidden="true">{dots}</div>'
        f"<figcaption>{up or 'None'} of every 10 stocks went up</figcaption></figure></div>"
    )


def _open(view, movers=None):
    st.session_state["in_view"] = view
    if movers:
        st.session_state["in_movers"] = movers


def draw_dashboard(colors, table, day, snapshot):
    dashboard_view.draw_styles(colors)
    with st.container(key="dashboard"):
        st.html(hero_html(table, board(), day, snapshot))
        with blocks.block("explorer"):
            draw_explorer("dashboard", colors, dashboard_view.CHART_HEIGHT)
        with st.container(key="md_below"):
            for column, (key, title, name) in zip(st.columns(2, gap="small"), (("md_up", "Went up most", "Gainers"), ("md_down", "Went down most", "Losers"))):
                with column, blocks.block(key, title, fill=True):
                    st.html(movers_html(table, name) or "<p>Nothing to show.</p>")
                    st.button("See more", type="tertiary", key=f"{key}_all", on_click=_open, args=("Big movers", name))
        with st.expander("How this page works"):
            st.markdown(METHOD)


def draw_movers(table, day, fresh):
    with blocks.block("movers"):
        data.page_title("Big movers", fresh or f"Closing prices of {day:%B} {day.day}, {day.year}.")
        pick, over = st.columns([4, 1], vertical_alignment="center")
        name = pick.segmented_control("List", list(LISTS), default="Gainers", required=True, label_visibility="collapsed", key="in_movers")
        period = over.selectbox("Period", list(PERIODS), label_visibility="collapsed", key="in_period") if name != "Most traded" else "1 day"
        found = ranked(table, name, PERIODS[period], LONG)
        cells = {"Ticker": found["ticker"], "Company": found["company"], "Sector": found["sector"], "Price": found["price"], period: found[PERIODS[period]] * 100}
        if name == "Most traded":
            cells["Traded a day"] = found["traded"] / countries.CRORE
        stock_view.draw_clickable(
            pd.DataFrame(cells), f"in_table_{name}_{period}", row_height=40, placeholder="n/a", height=40 * min(len(found), 15) + 37,
            column_config={
                "Price": st.column_config.NumberColumn(format="₹%,.2f"), period: st.column_config.NumberColumn(format="%+.1f%%"),
                "Traded a day": st.column_config.NumberColumn(format="₹%,.0f cr", help="The average value of the shares traded in a day, over three months"),
            },
        )
        note = f"The {len(found)} at the top of the list, among companies worth {countries.money(LEAST_VALUE, countries.INDIA, 0)} or more. Click a ticker or a name to open its page."
        st.caption(f"{note} Returns over a week or more run through {day:%B} {day.day}." if fresh and period != "1 day" else note)


def draw_industries(table):
    with blocks.block("intro"):
        data.page_title("Sectors and industries", "Which parts of the market lead, measured by their typical stock.")
    markets_view.draw_groups(table)


def draw_markets(colors):
    # As wide as the Dashboard in every view, so that the buttons stay in place
    st.html("<style>.block-container:has(.st-key-mk_views) {max-width: 1560px; padding-top: calc(var(--bar-full) + .9rem);}</style>")
    table = data.scan_table()
    day, snapshot = data.load("prices").index.max(), today.latest()
    if snapshot:
        table, fresh = today.with_live_prices(table)
    # A link can lead to one row of Market pulse. The other views have no address here
    first = pulse.VIEW if pulse.PARAM in st.query_params else VIEWS[0]
    with st.container(key="mk_views"):
        view = st.segmented_control("View", VIEWS, default=first, required=True, label_visibility="collapsed", key="in_view")
    if view != pulse.VIEW:
        pulse.close()
    if view == "Dashboard":
        draw_dashboard(colors, table, day, snapshot)
    elif view == pulse.VIEW:
        pulse.draw_pulse(colors, lambda colors: draw_industries(table))
    elif view == "Big movers":
        draw_movers(table, day, fresh if snapshot else None)
    elif view == "Market health":
        markets_view.draw_health(data.load("breadth"), colors, blocks.block("intro"))
    else:
        draw_industries(table)
    if snapshot:
        today.watch_for_news(snapshot["taken"])


METHOD = """
- **Prices are about 15 minutes late** while the exchange is open, from 9:15 AM to 3:30 PM Indian time. The time above them says when they are from. After that they are closing prices.
- **Indexes and sectors** are the exchanges' own numbers, without dividends. A company can be in more than one sector index.
- **Gold** is one share of a fund that holds gold in India, so its price is in rupees.
- **Out of every 10 stocks** is a rounded share of the Indian companies covered here.
- **The lists of movers** leave out companies worth less than ₹1,000 crore, whose prices jump on very little trading.
- **Everything comes from Yahoo Finance** and can be late or wrong.
"""

"""The Today view of the Market page, and a one-row market summary for other pages."""

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import market_live
import market_today as market
import stock_view
import tool_data as data

LOOK_EVERY = 5  # seconds between looks at the app's own shared copy, which costs no request
REDRAW_EVERY = 30
SHORT, LONG = 5, 25
LIST_NOTES = {
    "Gainers": "", "Losers": "",
    "Most traded": "Ranked by the dollar value of the shares that changed hands.",
    "Unusual volume": "Ranked by today's volume against a normal full day over the past three months.",
    "Yearly highs": "Reached their highest price in a year during the day. Largest companies first.",
    "Yearly lows": "Reached their lowest price in a year during the day. Largest companies first.",
}


# ---------------------------------------------------------------- data

@st.cache_resource
def _live():
    """One copy for the whole app, however many people have it open."""
    return market_live.LiveMarket()


def latest():
    return _live().current()


def now():
    return pd.Timestamp.now(tz="UTC")


# ---------------------------------------------------------------- small pieces

def draw_styles(colors):
    st.html(f"""<style>
    .mk-fresh {{display: flex; flex-wrap: wrap; align-items: center; gap: .3rem .55rem; color: {colors['muted']}; font-size: 1rem;}}
    .mk-fresh b {{color: {colors['ink']}; font-weight: 600;}}
    .mk-dot {{width: .55rem; height: .55rem; border-radius: 50%; background: {colors['faded']};}}
    .mk-dot.mk-on {{background: {colors['accent']};}}
    .mk-others {{display: flex; flex-wrap: wrap; gap: .5rem 2.2rem; font-size: 1rem; font-variant-numeric: tabular-nums;}}
    .mk-others span {{color: {colors['muted']};}}
    .mk-others b {{font-weight: 600; margin: 0 .3rem;}}
    ul.mk-list {{list-style: none; margin: 0 !important; padding: 0 !important;}}
    .mk-list li {{padding: .6rem 0 !important; margin: 0 !important; border-bottom: 1px solid {colors['line']}; line-height: 1.4; font-size: 1rem;}}
    .mk-list li:last-child {{border-bottom: 0;}}
    .mk-list a {{color: {colors['ink']}; text-decoration: none; font-weight: 500;}}
    .mk-list a:is(:hover, :focus-visible) {{color: {colors['accent']}; text-decoration: underline;}}
    .mk-list small {{display: block; color: {colors['muted']}; font-size: .9rem;}}
    .mk-list small b {{color: {colors['accent']}; font-weight: 600;}}
    @media (max-width: 640px) {{
      [class*="st-key-mk-tiles"] [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap;}}
      [class*="st-key-mk-tiles"] [data-testid="stColumn"] {{flex: 1 1 40%; min-width: 40%;}}
    }}
    </style>""")


def draw_freshness(state):
    dot = "mk-dot mk-on" if state["open"] and not state["late"] else "mk-dot"
    st.html(f'<div class="mk-fresh" role="status"><i class="{dot}"></i><b>{state["label"]}</b>{html.escape(state["detail"])}</div>')


def draw_tiles(snapshot, extra=False):
    items = list(snapshot["indexes"])
    if extra:
        items += [item for item in snapshot["others"] if item["symbol"] == "^VIX"]
    for column, item in zip(st.container(border=extra, key="mk-tiles-strip" if extra else "mk-tiles").columns(len(items)), items):
        column.metric(
            item["name"], f"{item['price']:,.2f}" if item["price"] < 100 else f"{item['price']:,.0f}", f"{item['change']:+.2%}",
            delta_color="primary" if item["change"] > 0 else "off", chart_data=item.get("line") or None,
        )


def other_value(item):
    if item["kind"] == "yield":  # a yield moves in points, and a percentage of a percentage misleads
        return f"{item['price']:.2f}%", f"{item['points'] or 0:+.2f} points"
    sign = "$" if item["kind"] == "dollars" else ""
    digits = 0 if item["price"] >= 1000 else 2
    return f"{sign}{item['price']:,.{digits}f}", f"{item['change']:+.1%}"


def draw_others(snapshot):
    cells = "".join(
        f"<div><span>{html.escape(item['name'])}</span><b>{value}</b><span>{change}</span></div>"
        for item in snapshot["others"] for value, change in [other_value(item)]
    )
    st.html(f'<div class="mk-others">{cells}</div>')


def headline_items(items):
    """items are (ticker or None, headline) pairs."""
    rows = []
    for ticker, item in items:
        label = f"<b>{html.escape(ticker)}</b> · " if ticker else ""
        age = market.age_text(now() - pd.Timestamp(item["time"], unit="s", tz="UTC"))
        rows.append(
            f'<li><a href="{html.escape(item["link"], quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'{html.escape(item["title"])}</a><small>{label}{html.escape(item["publisher"])} · {age}</small></li>'
        )
    st.html(f'<ul class="mk-list">{"".join(rows)}</ul>')


# ---------------------------------------------------------------- sections

def draw_movers(snapshot, table):
    pick, over = st.columns([4, 1], vertical_alignment="center")
    name = pick.segmented_control(
        "List", list(market.LISTS), default="Gainers", required=True, label_visibility="collapsed", key="movers", bind="query-params",
    )
    session = through = market.session_date(snapshot)
    period = "1 day"
    if name in ("Gainers", "Losers"):
        period = over.selectbox("Period", list(market.PERIODS), label_visibility="collapsed", key="mk_period")
        returns, through = market.past_returns(table, data.load("prices"), period, session)
        table = table.assign(change=returns)
    ranked = market.movers(table, name, LONG)
    if ranked.empty:
        st.caption("No stock in Offherd is on this list right now.")
        return

    news = [(ticker, item) for ticker in ranked.index[:SHORT] for item in snapshot["stockHeadlines"].get(ticker, [])[:1]]
    left, right = st.columns([5, 3], gap="large") if news else (st.container(), None)
    with left:
        everything = st.session_state.get("mk_more", False)
        shown = ranked if everything else ranked.head(SHORT)
        cells = pd.DataFrame({
            "Ticker": shown["ticker"], "Company": shown["company"], "Price": shown["price"], period: shown["change"] * 100,
            "Traded": shown["dollars"] / 1e9, "Volume": shown["timesNormal"],
        })
        stock_view.draw_clickable(
            cells, f"mk_table_{name}_{period}_{everything}", row_height=40, placeholder="n/a", height=40 * min(len(cells), 15) + 37,
            column_config={
                "Ticker": st.column_config.TextColumn(width=70), "Company": st.column_config.TextColumn(width=190),
                "Price": st.column_config.NumberColumn(format="$%,.2f"),
                period: st.column_config.NumberColumn(format="%+.1f%%"),
                "Traded": st.column_config.NumberColumn(format="$%,.2fB", help="Dollar value of the shares traded that day"),
                "Volume": st.column_config.NumberColumn(format="%.1fx normal", help="The day's volume against a normal full day over the past three months"),
            },
        )
        if len(ranked) > SHORT:
            st.toggle(f"Show {len(ranked)} stocks", key="mk_more")
        note = LIST_NOTES[name]
        if period != "1 day":
            note = f"Return over {period.lower()}, dividends included, through {pd.Timestamp(through):%B} {through.day}."
            if through != session:
                note += " Newer closes haven't been added yet."
        late = market.delayed_note(shown, snapshot["taken"]) if market.is_open(snapshot, now()) else ""
        st.caption(" ".join(part for part in (note, late, "Click a stock to open its page.") if part))
    if right:
        with right:
            st.markdown("**Latest headlines on these stocks**")
            headline_items(news[:SHORT])
            st.caption("Matched by company name. A headline may not be the reason for the move.")


def draw_sectors(snapshot, colors):
    moves = market.sector_moves(snapshot)[::-1] * 100
    figure = go.Figure(go.Bar(
        x=moves, y=moves.index, orientation="h", text=[f"{move:+.2f}%" for move in moves], textposition="outside", cliponaxis=False,
        marker={"color": [colors["accent"] if move > 0 else colors["faded"] for move in moves], "cornerradius": 4},
        textfont={"color": colors["ink"]}, hovertemplate="%{y}: %{x:+.2f}%<extra></extra>",
    ))
    data.plain_layout(figure, colors, 380)
    room = max(moves.abs().max() * 0.25, 0.1)
    figure.update_xaxes(visible=False, range=[min(moves.min() - room, 0), max(moves.max() + room, 0)])
    # The names stay at the left edge, and the space after them keeps them off the bars.
    figure.update_yaxes(showgrid=False, nticks=len(moves), ticksuffix="  ", tickfont={"color": colors["ink"]})
    figure.update_layout(hovermode="closest", bargap=0.4)
    st.plotly_chart(figure, key="mk_sectors", config={"displayModeBar": False})
    st.caption("Measured with the fund that tracks each S&P 500 sector, so the largest companies count most.")


def day_text(moment):
    return f"{moment:%a, %b} {moment.day}"


def draw_results(table):
    days = 7
    coming = market.coming_results(table, now(), days)
    if coming.empty:
        days = 14
        coming = market.coming_results(table, now(), days)
    if coming.empty:
        st.caption("No company in Offherd is due to report in the next two weeks.")
        return
    # The best-known names matter most, so take the largest and then put them in order of date.
    shown = coming.nlargest(SHORT, "marketCap").sort_values(["day", "marketCap"], ascending=[True, False])
    stock_view.draw_clickable(
        pd.DataFrame({
            "Ticker": shown["ticker"], "Company": shown["company"],
            "Day": [day_text(day) + (" (expected)" if guess else "") for day, guess in zip(shown["day"], shown["nextEarningsIsEstimate"])],
            "Time": shown["session"],
        }),
        "mk_results", row_height=40, placeholder="", height=40 * len(shown) + 37,
        column_config={"Ticker": st.column_config.TextColumn(width=70), "Company": st.column_config.TextColumn(width=170)},
    )
    more = f"The {len(shown)} largest of {len(coming)} companies" if len(coming) > len(shown) else "Companies"
    st.caption(f"{more} due in the next {days} days. Dates marked as expected aren't confirmed yet.")


def draw_events(snapshot):
    events = market.coming_events(snapshot, now())[:7]
    if not events:
        st.caption("No major US release is on the calendar for the next two weeks.")
        return
    rows = []
    for event in events:
        when = market.as_new_york(event["time"])
        period = f" for {html.escape(event['period'])}" if event["period"] else ""
        rows.append(f"<li>{html.escape(event['name'])}{period}<small>{day_text(when)}, {market.clock(when)} New York time</small></li>")
    st.html(f'<ul class="mk-list">{"".join(rows)}</ul>')


def draw_last_check():
    snapshot = latest()
    if snapshot:
        taken = market.as_new_york(snapshot["taken"])
        st.caption(f"Prices last checked on {day_text(taken)} at {market.clock(taken)} New York time.")


def draw_market_method():
    st.markdown(
        "**How current it is.** While the market is open, a scheduled job takes the price of every stock about once a "
        "minute, and this page updates by itself. Expect prices one to two minutes old. Yahoo Finance itself gives "
        "most of these stocks within seconds, but at least a quarter of them, nearly all listed on the New York Stock "
        "Exchange, about 15 minutes late. Oil and gold are about 10 minutes late. The job runs for free on GitHub, "
        "which can start it late, and the time above the prices always says how old they are. Headlines are renewed "
        "every 15 minutes. Prices before the open and in the evening aren't shown. This page isn't fast enough for "
        "day trading.\n\n"
        "**What is ranked.** Only the stocks in Offherd, about 1,200 of the most traded in the US. Very small companies "
        "that jumped today aren't here.\n\n"
        "**Volume.** Today's shares traded are compared with a normal full day, so the number starts near zero in the "
        "morning and grows until the close.\n\n"
        "**Longer periods.** Returns over a week or more use closing prices adjusted for dividends and splits. "
        "Companies that failed or were bought are missing, which makes past winners look more common than they were.\n\n"
        "**Headlines and dates** come from Yahoo Finance. Result dates can change, and a headline next to a stock "
        "doesn't prove why it moved."
    )


@st.fragment(run_every=LOOK_EVERY)
def watch_for_news(shown):
    """Redraw the page by itself once newer prices are in."""
    if (latest() or {}).get("taken") != shown:
        st.rerun()


# ---------------------------------------------------------------- the page

def draw_today(colors, intro):
    """intro is the first block, which already holds the choice of view."""
    snapshot = latest()
    if snapshot is None:
        with intro:
            data.page_title("Today's market", "Prices haven't been collected yet.")
            data.missing("fetch_market.py")
        return
    draw_styles(colors)
    table, state = market.stock_table(snapshot), market.freshness(snapshot, now())
    title, detail = market.summarize(snapshot, table, now())
    with intro:
        data.page_title(title, detail)
        draw_freshness(state)
        draw_tiles(snapshot)
        draw_others(snapshot)
        blocks.words([
            ("S&P 500", "About 500 of the largest US companies, the usual measure of the market"),
            ("Nasdaq", "Every stock on the Nasdaq exchange, with many technology companies"),
            ("Dow 30", "Thirty large, well-known US companies"),
            ("Fear gauge (VIX)", "How big the price swings are that traders expect over the next month. Higher means more nervous"),
            ("10-year Treasury yield", "What the US government pays each year to borrow for ten years"),
        ])
    with blocks.block("movers", "Stocks on the move", "Which stocks changed most, and the news about them."):
        draw_movers(snapshot, table)
    left, right = st.columns(2)
    with left, blocks.block("sectors", "Sectors", "Which kinds of companies rose or fell today.", fill=True):
        draw_sectors(snapshot, colors)
    with right, blocks.block("news", "In the news", fill=True):
        if snapshot["headlines"]:
            headline_items([(None, item) for item in snapshot["headlines"][:5]])
        else:
            st.caption("No recent headlines.")
    left, right = st.columns(2)
    with left, blocks.block("results", "Reporting results next", "Companies about to say how much they sold and earned.", fill=True):
        draw_results(table)
    with right, blocks.block("events", "Economic news ahead", "Reports that often move the whole market.", fill=True):
        draw_events(snapshot)
    with st.expander("How this page works"):
        draw_market_method()
        draw_last_check()
    watch_for_news(snapshot["taken"])


@st.fragment(run_every=REDRAW_EVERY)
def draw_market_strip(colors):
    """One row for another page: the main indexes, the fear gauge and how old the prices are."""
    snapshot = latest()
    if snapshot is None:
        return
    draw_styles(colors)
    draw_freshness(market.freshness(snapshot, now()))
    draw_tiles(snapshot, extra=True)


# ---------------------------------------------------------------- live prices for other pages

@st.fragment(run_every=REDRAW_EVERY)
def quote(ticker):
    """The stock's line in the newest snapshot, or None."""
    snapshot = latest()
    row = next((row for row in snapshot["stocks"] if row["ticker"] == ticker), None) if snapshot else None
    return None if not row or row["price"] is None or row["change"] is None else row


def price_now(ticker):
    """A stock's price, its change today and how fresh they are in words, or None. For its own page."""
    snapshot, row = latest(), quote(ticker)
    if row is None:
        return None
    state = market.freshness(snapshot, now())
    detail = state["detail"]
    if state["open"]:  # each stock has its own time, because Yahoo gives some about 15 minutes late
        traded = market.as_new_york(pd.Timestamp(row["time"], unit="s", tz="UTC"))
        detail = f"Price from {market.clock(traded)} New York time, {market.age_text(now() - traded)}."
    return row["price"], row["change"], detail


def bar_today(ticker):
    """The latest session's bar so far, as (date, bar), or None while a price it needs is missing."""
    snapshot, row = latest(), quote(ticker)
    parts = ("open", "dayHigh", "dayLow", "price", "volume")
    if row is None or any(row.get(name) is None for name in parts):
        return None
    opened, high, low, close, volume = (row[name] for name in parts)
    return pd.Timestamp(market.session_date(snapshot)), {
        "open": opened, "high": max(high, opened, close), "low": min(low, opened, close), "close": close, "volume": volume,
    }


def with_live_prices(table):
    """The scan table with the newest price and one-day return, and a sentence on how new they are."""
    snapshot = latest()
    if snapshot is None:
        return table, "Prices are from the last close."
    quotes = market.stock_table(snapshot)
    fresh = quotes.reindex(table.index)
    table = table.assign(price=fresh["price"].fillna(table["price"]), return1d=fresh["change"].fillna(table["return1d"]))
    return table, market.freshness(snapshot, now())["detail"]

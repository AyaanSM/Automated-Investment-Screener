"""Today's prices: the shared snapshot, the parts the Market Dashboard is built from, and live prices for other pages."""

import html

import pandas as pd
import streamlit as st

import countries
import country_choice
import market_feed as feed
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
def _live(code):
    """One copy for each country for the whole app, however many people have it open."""
    country = countries.named(code)
    if country is countries.US:
        return market_live.LiveMarket()
    file = data.DATA_DIR / country.folder / feed.LOCAL_FILE.name
    return market_live.LiveMarket(lambda: feed.read_local(file), lambda: feed.read_remote(feed.REMOTE_INDIA), country=country)


def latest():
    """The newest market snapshot of the visitor's country, or None."""
    country = country_choice.current()
    snapshot = _live(country.code).current()
    if snapshot is None or country is countries.US:
        return snapshot
    closes = data.load("prices").index
    # The snapshots stop when Yahoo or GitHub has a problem, and then the saved closes can be the newer ones
    return snapshot if not len(closes) or market.session_date(snapshot) >= closes[-1].date() else None


def now():
    return pd.Timestamp.now(tz="UTC")


# ---------------------------------------------------------------- small pieces

def draw_styles(colors):
    st.html(f"""<style>
    .mk-fresh {{display: flex; flex-wrap: wrap; align-items: center; gap: .3rem .55rem; color: {colors['muted']}; font-size: var(--text);}}
    .mk-fresh b {{color: {colors['ink']}; font-weight: 600;}}
    .mk-dot {{width: .55rem; height: .55rem; border-radius: 50%; background: {colors['faded']};}}
    .mk-dot.mk-on {{background: {colors['accent']};}}
    .mk-others {{display: flex; flex-wrap: wrap; gap: .5rem 2.2rem; font-size: var(--text); font-variant-numeric: tabular-nums;}}
    .mk-others span {{color: {colors['muted']};}}
    .mk-others b {{font-weight: 600; margin: 0 .3rem;}}
    ul.mk-list {{list-style: none; margin: 0 !important; padding: 0 !important;}}
    .mk-list li {{padding: .6rem 0 !important; margin: 0 !important; border-bottom: 1px solid {colors['line']}; line-height: 1.4; font-size: var(--text);}}
    .mk-list li:last-child {{border-bottom: 0;}}
    .mk-list a {{color: {colors['ink']}; text-decoration: none; font-weight: 500;}}
    .mk-list a:is(:hover, :focus-visible) {{color: {colors['accent']}; text-decoration: underline;}}
    .mk-list small {{display: block; color: {colors['muted']}; font-size: var(--small);}}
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
    """items are (ticker, headline) pairs."""
    rows = []
    for ticker, item in items:
        age = market.age_text(now() - pd.Timestamp(item["time"], unit="s", tz="UTC"))
        rows.append(
            f'<li><a href="{html.escape(item["link"], quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'{html.escape(item["title"])}</a><small><b>{html.escape(ticker)}</b> · {html.escape(item["publisher"])} · {age}</small></li>'
        )
    st.html(f'<ul class="mk-list">{"".join(rows)}</ul>')


def credit_news():
    st.caption("Headlines open on the publisher's site. Found through [the GDELT Project](https://www.gdeltproject.org/).")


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
        st.caption("No stock in BullArrow is on this list right now.")
        return

    news = data.news_about(ranked.index[:SHORT], now(), SHORT)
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
        st.caption(" ".join(part for part in (note, late, "Click a ticker or a name to open its page.") if part))
    if right:
        with right:
            st.markdown("**Latest headlines on these stocks**")
            headline_items(news)
            credit_news()
            st.caption("Matched by company name. A headline may not be the reason for the move.")


def day_text(moment):
    return f"{moment:%a, %b} {moment.day}"


def draw_last_check():
    snapshot = latest()
    if snapshot:
        taken = market.as_new_york(snapshot["taken"])
        st.caption(f"Prices last checked on {day_text(taken)} at {market.clock(taken)} New York time.")


def draw_market_method():
    st.markdown(
        "**How current it is.** While the market is open, a scheduled job takes the prices about once a "
        "minute, and this page updates by itself. Expect prices one to two minutes old. Yahoo Finance itself gives "
        "most of these stocks within seconds, but at least a quarter of them, nearly all listed on the New York Stock "
        "Exchange, about 15 minutes late. Oil and gold are about 10 minutes late. The job runs for free on GitHub, "
        "which can start it late, and the time above the prices always says how old they are. Headlines are renewed "
        "every hour. Prices before the open and in the evening aren't shown. This page isn't fast enough for "
        "day trading.\n\n"
        "**What is ranked.** Only the 1,200 or so most-traded stocks and index members. The other companies in BullArrow get new prices "
        "about every 5 minutes on their own pages, and a very small one that jumped today isn't ranked here.\n\n"
        "**Volume.** Today's shares traded are compared with a normal full day, so the number starts near zero in the "
        "morning and grows until the close.\n\n"
        "**Longer periods.** Returns over a week or more use closing prices adjusted for dividends and splits. "
        "Companies that failed or were bought are missing, which makes past winners look more common than they were.\n\n"
        "**Headlines** come from news sites, found through [the GDELT Project](https://www.gdeltproject.org/). A headline next to a stock "
        "doesn't prove why it moved. **Dates** come from Yahoo Finance and can change."
    )


@st.fragment(run_every=LOOK_EVERY)
def watch_for_news(shown):
    """Redraw the page by itself once newer prices are in."""
    if (latest() or {}).get("taken") != shown:
        st.rerun()


# ---------------------------------------------------------------- a summary for another page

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
    """The newest quote of a stock, a market on the dashboard or a fund, or None."""
    snapshot = latest() or {}
    row = snapshot.get("board", {}).get(ticker) or next(
        (row for name in ("stocks", "funds", "more") for row in snapshot.get(name, []) if row["ticker"] == ticker), None,
    )
    return None if not row or row["price"] is None or row["change"] is None else row


def _last_close(ticker):
    """price_now for a market without a snapshot: the last saved close and its change that day."""
    prices = data.load("prices", countries.of(ticker))
    closes = prices[ticker].dropna() if ticker in prices else []
    if len(closes) < 2:
        return None
    day = closes.index[-1]
    return float(closes.iloc[-1]), float(closes.iloc[-1] / closes.iloc[-2] - 1), f"Closing price on {day:%B} {day.day}, {day.year}."


def price_now(ticker):
    """A stock's price, its change today and how fresh they are in words, or None. For its own page."""
    snapshot, row = latest(), quote(ticker)
    if row is None:
        return _last_close(ticker) if countries.of(ticker) is countries.INDIA else None
    state = market.freshness(snapshot, now())
    detail = state["detail"]
    if state["open"]:  # each stock has its own time, because Yahoo gives some about 15 minutes late
        country = market.country_of(snapshot)
        traded = countries.local(pd.Timestamp(row["time"], unit="s", tz="UTC"), country)
        detail = f"Price from {market.clock(traded)} {country.city} time, {market.age_text(now() - traded)}."
    return row["price"], row["change"], detail


def bar_today(ticker):
    """The latest session's bar so far, as (date, bar), or None while a price it needs is missing."""
    snapshot, row = latest(), quote(ticker)
    parts = ("open", "dayHigh", "dayLow", "price", "volume")
    if row is None or any(row.get(name) is None for name in parts):
        return None
    if countries.local(pd.Timestamp(row["time"], unit="s", tz="UTC"), market.country_of(snapshot)).date() != market.session_date(snapshot):
        return None  # a small company that hasn't traded today
    opened, high, low, close, volume = (row[name] for name in parts)
    return pd.Timestamp(market.session_date(snapshot)), {
        "open": opened, "high": max(high, opened, close), "low": min(low, opened, close), "close": close, "volume": volume,
    }


def with_live_prices(table):
    """The scan table with the newest price and one-day return, and a sentence on how new they are."""
    snapshot = latest()
    if snapshot is None:
        return table, "Prices are from the last close."
    fresh = market.all_prices(snapshot).reindex(table.index)
    table = table.assign(price=fresh["price"].fillna(table["price"]), return1d=fresh["change"].fillna(table["return1d"]))
    return table, market.freshness(snapshot, now())["detail"]

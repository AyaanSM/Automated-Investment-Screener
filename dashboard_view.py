"""The Market Dashboard: the whole market on one page, in words and pictures a child can follow."""

import html

import pandas as pd
import streamlit as st

import blocks
import market_board
import market_explorer
import market_today as market
import today_view as today
import tool_data as data

MOVERS = 5  # rows in each of the short lists
LARGEST = 150  # companies whose headlines count as market news
CHART_HEIGHT = 350
NEWS_ROWS = 9


def draw_styles(colors):
    down = market_board.FALLING["dark"]
    st.html(f"""<style>
    .block-container:has(.st-key-dashboard) {{max-width: 1560px;}}
    .st-key-dashboard {{gap: .75rem;}}
    .st-key-dashboard [class*="st-key-block_"] {{padding: 1rem 1.1rem; gap: .5rem;}}
        .md-hero {{padding: .8rem 1.3rem; border-radius: 16px; gap: .5rem 1.8rem; justify-content: space-between;}}
    .md-hero .finding {{font-size: var(--number); margin: 0;}}
    .hero.md-hero p {{font-size: var(--text); max-width: none; margin: .1rem 0 0;}}
    .hero.md-hero figure {{flex: 0 0 auto; display: flex; align-items: center; gap: .9rem;}}
    .md-dots {{display: flex; gap: .3rem;}}
    .md-dots i {{width: 1.35rem; height: 1.35rem; border-radius: 50%; display: grid; place-items: center; font-style: normal; font-size: .7rem; line-height: 1; color: {colors['hero']};
      animation: md-in .5s ease-out backwards; animation-delay: calc(var(--n) * 40ms);}}
    .md-dots .md-u {{background: {colors['glow']};}} .md-dots .md-f {{background: {colors['herd']};}} .md-dots .md-d {{background: {down};}}
    @keyframes md-in {{from {{transform: scale(.4); opacity: 0;}}}}
    @media (prefers-reduced-motion: reduce) {{.md-dots i {{animation: none;}}}}
    .hero.md-hero figcaption {{color: {colors['hero_text']}; font-size: var(--text); margin: 0;}}
    .md-list {{list-style: none; margin: 0 !important; padding: 0 !important; font-variant-numeric: tabular-nums; font-size: var(--table);}}
    .md-list li {{margin: 0 !important; padding: 0 !important; border-top: 1px solid {colors['line']};}}
    .md-list li:first-child {{border-top: 0;}}
    .md-list a {{display: flex; align-items: baseline; gap: .7rem; padding: .4rem 0; color: {colors['ink']}; text-decoration: none; line-height: 1.35;}}
    .md-list li:has(> a + span) {{display: flex; align-items: baseline; gap: .7rem;}}  /* a stock, where only its name is the link */
    .md-list a:has(+ span) {{min-width: 0; margin-right: auto;}}
    .md-list a:is(:hover, :focus-visible) b {{text-decoration: underline;}}
    .md-list b {{font-weight: 500;}}
    .md-list a > span:nth-child(2) {{flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: {colors['muted']};}}
    .md-list .md-title {{flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
    .md-list time {{color: {colors['muted']}; font-size: var(--small); white-space: nowrap;}}
    @media (max-width: 1080px) {{
      .st-key-md_below [data-testid="stHorizontalBlock"] {{flex-direction: column; gap: .75rem;}}
      .st-key-md_below [data-testid="stColumn"] {{width: 100%; flex: 1 1 auto;}}
    }}
    @media (max-width: 640px) {{
      .st-key-dashboard {{gap: .6rem;}}
      .st-key-dashboard [class*="st-key-block_"] {{padding: .8rem .85rem;}}
      .md-hero {{padding: .8rem .95rem; border-radius: 14px;}}
      .hero.md-hero figure {{gap: .4rem .6rem; flex: 1 1 100%; min-width: 0; flex-wrap: wrap;}}
      .md-dots i {{width: 1.2rem; height: 1.2rem;}}
      .md-list li:nth-child(n+4) {{display: none;}}
      .md-list .md-title {{white-space: normal; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2;}}
    }}
    </style>""")


# ---------------------------------------------------------------- parts

def hero_html(snapshot, table, now):
    up, flat, down = market.out_of_ten(table)
    state = market.freshness(snapshot, now)
    marks = [("md-u", "▲")] * up + [("md-f", "")] * flat + [("md-d", "▼")] * down
    dots = "".join(f'<i class="{kind}" style="--n: {n}">{arrow}</i>' for n, (kind, arrow) in enumerate(marks))
    if state["open"]:
        verb = "is up" if up == 1 else "are up"
    else:
        verb = "went up"
    return (
        f'<div class="hero md-hero"><div><h1 class="finding">{market.plain_title(snapshot, table, now)}</h1>'
        f'<p role="status"><b>{state["label"]}.</b> {html.escape(state["detail"])}</p></div>'
        f'<figure><div class="md-dots" aria-hidden="true">{dots}</div>'
        f"<figcaption>{up or 'None'} of every 10 stocks {verb}</figcaption></figure></div>"
    )


def no_prices():
    with blocks.block("intro"):
        data.page_title("Market Dashboard", "Prices haven't been collected yet.")
        data.missing("fetch_market.py")


def movers_html(table, name):
    rows = "".join(
        f'<li><a href="stock?stock={html.escape(ticker, quote=True)}" target="_self"><b>{html.escape(ticker)}</b>'
        f"<span>{html.escape(row.company)}</span></a><span>${row.price:,.2f}</span>{market_board.move_html('dollars', {'change': row.change})}</li>"
        for ticker, row in market.movers(table, name, MOVERS).iterrows()
    )
    return f'<ul class="md-list">{rows}</ul>' if rows else ""


def news_html(items, now):
    rows = "".join(
        f'<li><a href="{html.escape(item["link"], quote=True)}" target="_blank" rel="noopener noreferrer">'
        f'<b class="md-title">{html.escape(item["title"])}</b>'
        f'<time>{market.age_text(now - pd.Timestamp(item["time"], unit="s", tz="UTC"))}</time></a></li>'
        for item in items
    )
    return f'<ul class="md-list">{rows}</ul>' if rows else ""


def open_list(view, movers=None):
    """Runs when a button under a short list is clicked."""
    st.session_state["view"] = view
    if movers:
        st.session_state["movers"] = movers


def draw_short_list(key, title, content, label, view, movers=None):
    with blocks.block(key, title, fill=True):
        if content:
            st.html(content)
        else:
            st.caption("Nothing to show right now.")
        st.button(label, type="tertiary", key=f"{key}_all", on_click=open_list, args=(view, movers))


def market_news(table, now, count):
    """The newest headlines about the largest companies."""
    return data.news_about(table.nlargest(LARGEST, "marketCap").index, now, count)


# ---------------------------------------------------------------- the views

def draw_dashboard(colors, more=lambda: None):
    """more draws what stands between the short lists and the explanation."""
    snapshot = today.latest()
    if snapshot is None:
        no_prices()
        return
    draw_styles(colors)
    now, table = today.now(), market.stock_table(snapshot)
    with st.container(key="dashboard"):
        st.html(hero_html(snapshot, table, now))
        with blocks.block("explorer"):
            market_explorer.draw("dashboard", colors, CHART_HEIGHT)
        with st.container(key="md_below"):
            up, down, news = st.columns([1, 1, 1.35], gap="small")
            with up:
                draw_short_list("md_up", "Went up most", movers_html(table, "Gainers"), "See more", "Big movers", "Gainers")
            with down:
                draw_short_list("md_down", "Went down most", movers_html(table, "Losers"), "See more", "Big movers", "Losers")
            with news:
                draw_short_list("md_news", "In the news", news_html([item for _, item in market_news(table, now, MOVERS)], now), "More news", "News")
        more()
        with st.expander("How this page works"):
            st.markdown(
                "**What stands behind each name.** Sectors, bonds, countries and company sizes are measured with a fund that "
                "holds many of them, so the price is the price of one share of that fund. Funds of other countries trade in US dollars, so a "
                "change in the country's money moves them too. Interest rates of other countries, under Rates and bonds, are monthly averages, because there is no free "
                "daily source for them. Value means cheaper stocks, and growth means faster-growing ones.\n\n"
                "**Out of every 10 stocks** is a rounded share of the 1,200 largest and most-traded stocks in BullArrow."
            )
            today.draw_market_method()
            today.draw_last_check()


def draw_movers_view(colors):
    snapshot = today.latest()
    if snapshot is None:
        no_prices()
        return
    today.draw_styles(colors)
    table = market.stock_table(snapshot)
    with blocks.block("movers"):
        data.page_title("Big movers", " ".join(market.summarize(snapshot, table, today.now())))
        today.draw_freshness(market.freshness(snapshot, today.now()))
        today.draw_movers(snapshot, table)
    today.watch_for_news(snapshot["taken"])


def draw_news_view(colors):
    snapshot = today.latest()
    if snapshot is None:
        no_prices()
        return
    today.draw_styles(colors)
    now, table = today.now(), market.stock_table(snapshot)
    general = market_news(table, now, NEWS_ROWS)
    movers = dict.fromkeys(ticker for name in market.LISTS for ticker in market.movers(table, name, today.LONG).index)
    named = data.news_about(movers, now, NEWS_ROWS, [item for _, item in general])
    left, right = st.columns(2)
    with left, blocks.block("news", fill=True):
        data.page_title("In the news", "The newest headlines about the largest companies.")
        if general:
            today.headline_items(general)
            today.credit_news()
        else:
            st.caption("No recent headlines.")
    with right, blocks.block("stock_news", "Stocks on the move", "Headlines about the stocks at the top of the lists of big movers. They may not be the reason for the move.", fill=True):
        if named:
            today.headline_items(named)
        else:
            st.caption("No recent headlines.")
    today.watch_for_news(snapshot["taken"])

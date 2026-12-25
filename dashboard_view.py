"""The Market Dashboard: the whole market on one page, in words and pictures a child can follow."""

import html

import streamlit as st

import blocks
import market_board
import market_groups
import market_today as market
import site_chart
import today_view as today
import tool_data as data

START = ("^GSPC", "^DJI", "^NDX")  # on the chart at first, as in most market overviews
MOST_PICKED = 5
PICKED = "mb_picked"
LEFT, RIGHT, BELOW = ("us", "sectors", "bonds"), ("world", "currencies", "commodities"), ("styles", "yields")


def draw_styles(colors):
    down = market_board.FALLING["dark"]
    st.html(f"""<style>
    .block-container:has(.st-key-dashboard) {{max-width: 1560px;}}
    .st-key-dashboard [class*="st-key-block_"] {{padding: 1.25rem 1.3rem;}}
    .st-key-dashboard .block-title {{font-size: 1.3rem;}}
    .st-key-dashboard .block-note {{margin-top: .15rem;}}
    .md-hero {{padding: 2rem 2.4rem;}}
    .md-hero .finding {{margin-bottom: .7rem;}}
    .md-hero p {{font-size: 1.15rem;}}
    .md-facts {{display: flex; flex-wrap: wrap; gap: .5rem .6rem; margin-top: 1.2rem;}}
    .md-facts span {{background: rgba(255, 255, 255, .09); border-radius: 999px; padding: .4rem .95rem; font-size: 1rem; color: {colors['hero_text']};}}
    .md-facts span b {{color: {colors['glow']}; font-weight: 600;}} .md-facts span b.md-down {{color: {down};}}
    .md-ten {{flex: 0 1 560px; margin: 0;}}
    .md-dots {{display: flex; justify-content: space-between; gap: .4rem; padding: 1.1rem 0;}}
    .md-dots i {{flex: 1 1 0; max-width: 3rem; aspect-ratio: 1; border-radius: 50%; display: grid; place-items: center; font-style: normal; font-size: 1.35rem; line-height: 1; color: {colors['hero']};
      animation: md-in .7s cubic-bezier(.2, .9, .3, 1.25) backwards; animation-delay: calc(var(--n) * 55ms);}}
    .md-dots .md-u {{background: {colors['glow']}; transform: translateY(-.75rem);}}
    .md-dots .md-f {{background: {colors['herd']};}}
    .md-dots .md-d {{background: {down}; transform: translateY(.75rem);}}
    @keyframes md-in {{from {{transform: none; opacity: 0;}}}}
    @media (prefers-reduced-motion: reduce) {{.md-dots i {{animation: none;}}}}
    .hero.md-hero figcaption {{color: {colors['hero_muted']}; font-size: 1rem; margin: 0; text-align: center;}}
    .md-how {{display: flex; flex-wrap: wrap; gap: .4rem 1.8rem; font-size: 1.05rem; color: {colors['muted']}; padding: 0 .3rem;}}
    .md-how b {{font-weight: 600; color: {colors['ink']};}}
    /* The chart follows along, so that a click far down the lists still shows what it did */
    @media (min-width: 1241px) {{
      .st-key-md_columns [data-testid="stLayoutWrapper"]:has(> .st-key-block_md_chart) {{position: sticky; top: 5.6rem;}}
    }}
    @media (max-width: 1240px) {{
      :is(.st-key-md_columns, .st-key-md_below) > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {{flex-direction: column;}}
      :is(.st-key-md_columns, .st-key-md_below) > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{width: 100%; flex: 1 1 auto;}}
      /* The chart comes first, before the long lists */
      .st-key-md_columns [data-testid="stColumn"]:has(.st-key-block_md_chart) {{order: -1;}}
    }}
    @media (max-width: 640px) {{.md-hero {{padding: 1.5rem 1.3rem;}} .md-dots {{gap: .25rem;}} .md-dots i {{font-size: .8rem;}}}}
    </style>""")


# ---------------------------------------------------------------- what is on the chart

def picked():
    return st.session_state.setdefault(PICKED, list(START))


def pick(symbol):
    """Put a market on the chart, or take it off. When the chart is full, the oldest one makes room."""
    chosen = [other for other in picked() if other != symbol]
    if len(chosen) == len(picked()):
        chosen = [*chosen, symbol][-MOST_PICKED:]
    st.session_state[PICKED] = chosen or [symbol]


def changed_in_chart(symbols):
    """A visitor added or removed a line inside the chart itself."""
    st.session_state[PICKED] = [symbol for symbol in symbols if isinstance(symbol, str)][:MOST_PICKED] or list(START)


# ---------------------------------------------------------------- parts

def hero_html(snapshot, table, now):
    up, flat, down = market.out_of_ten(table)
    state, board = market.freshness(snapshot, now), snapshot.get("board") or {}
    live = state["open"]
    sectors = sorted((board[item.symbol]["change"], item.name) for item in market_groups.GROUPS["sectors"].markets if item.symbol in board)
    facts = "".join(
        f'<span>{label}: {html.escape(name)} <b class="{"md-down" if move < 0 else ""}">{move:+.1%}</b></span>'
        for label, (move, name) in (("Best sector", sectors[-1]), ("Weakest sector", sectors[0]))
    ) if len(sectors) > 1 else ""
    marks = [("md-u", "▲")] * up + [("md-f", "")] * flat + [("md-d", "▼")] * down
    dots = "".join(f'<i class="{kind}" style="--n: {n}">{arrow}</i>' for n, (kind, arrow) in enumerate(marks))
    verbs = ("are up", "are down", "is up", "is down") if live else ("went up", "went down") * 2
    counted = f"{up or 'none'} {verbs[2] if up == 1 else verbs[0]} and {down or 'none'} {verbs[3] if down == 1 else verbs[1]}"
    return (
        f'<div class="hero md-hero"><div class="hero-text"><h1 class="finding">{market.plain_title(snapshot, table, now)}</h1>'
        f'<p role="status"><b>{state["label"]}.</b> {html.escape(state["detail"])}</p><div class="md-facts">{facts}</div></div>'
        f'<figure class="md-ten"><div class="md-dots" aria-hidden="true">{dots}</div>'
        f"<figcaption>Out of every 10 stocks, {counted}.</figcaption></figure></div>"
    )


def no_prices():
    with blocks.block("intro"):
        data.page_title("Market Dashboard", "Prices haven't been collected yet.")
        data.missing("fetch_market.py")


def draw_group_block(key, colors, lines, fill=False):
    group = market_groups.GROUPS[key]
    with blocks.block(f"mb_{key}", group.title, group.about, fill=fill):
        if key in ("styles", "yields"):
            market_board.draw_group(key, colors, explain=True)
        else:
            market_board.draw_picker(key, colors, lines, pick, ".st-key-block_md_chart")


def draw_chart(colors):
    names = {symbol: item.name for symbol, item in market_groups.MARKETS.items()}
    drawn = site_chart.compare(picked(), colors, "market_chart", change=changed_in_chart, labels=names, height=380)
    if not drawn:
        st.caption(f"There are no past prices for {names.get(picked()[0], picked()[0])} yet. Click another name.")


# ---------------------------------------------------------------- the views

def draw_dashboard(colors):
    snapshot = today.latest()
    if snapshot is None:
        no_prices()
        return
    today.draw_styles(colors)
    draw_styles(colors)
    now = today.now()
    table = market.stock_table(snapshot)
    with st.container(key="dashboard"):
        st.html(hero_html(snapshot, table, now))
        st.html(f"<style>{market_board.styles(colors)}</style>" '<div class="md-how"><span><span class="mb-up">▲</span> <b>Green</b> means it went up</span>'
                '<span><span class="mb-down">▼</span> <b>Red</b> means it went down</span><span><b>Click any name</b> to see it on the chart</span></div>')
        lines = dict(zip(picked(), site_chart.line_colors(len(picked()), colors)))
        with st.container(key="md_columns"):
            left, middle, right = st.columns([1, 1.25, 1])
            with left:
                for key in LEFT:
                    draw_group_block(key, colors, lines)
            with middle:
                with blocks.block("md_chart", "Who is winning?", "How much each one gained or lost since the start of the chart."):
                    draw_chart(colors)
            with right:
                for key in RIGHT:
                    draw_group_block(key, colors, lines)
        with st.container(key="md_below"):
            news, *places = st.columns([1.25, 1, 1])
            with news, blocks.block("md_news", "In the news", fill=True):
                if snapshot["headlines"]:
                    today.headline_items([(None, item) for item in snapshot["headlines"][:4]])
                else:
                    st.caption("No recent headlines.")
            for place, key in zip(places, BELOW):
                with place:
                    draw_group_block(key, colors, lines, fill=True)
        with st.expander("How this page works"):
            st.markdown(
                "**What stands behind each name.** Kinds of companies, bonds, countries and company sizes are measured with a fund that "
                "holds many of them, so the price is the price of one share of that fund. Funds of other countries trade in US dollars, so a "
                "change in the country's money moves them too. Interest rates cover the US only, because there is no free "
                "source for other governments.\n\n"
                "**Out of every 10 stocks** is a rounded share of the stocks in Offherd."
            )
            today.draw_market_method()
            today.draw_last_check()
    today.watch_for_news(snapshot["taken"])


def draw_movers_view(colors):
    snapshot = today.latest()
    if snapshot is None:
        no_prices()
        return
    today.draw_styles(colors)
    table = market.stock_table(snapshot)
    title, detail = market.summarize(snapshot, table, today.now())
    with blocks.block("intro"):
        data.page_title("Big movers", f"{title} {detail}")
        today.draw_freshness(market.freshness(snapshot, today.now()))
    with blocks.block("movers", "Stocks on the move", "Which stocks changed most, and the news about them."):
        today.draw_movers(snapshot, table)
    with blocks.block("sectors", "Sectors", "Which kinds of companies rose or fell."):
        today.draw_sectors(snapshot, colors)
    today.watch_for_news(snapshot["taken"])


def draw_news_view(colors):
    snapshot = today.latest()
    if snapshot is None:
        no_prices()
        return
    today.draw_styles(colors)
    with blocks.block("intro"):
        data.page_title("News and dates", "What people are writing about the market, and what is coming up.")
    left, right = st.columns(2)
    with left, blocks.block("news", "In the news", fill=True):
        if snapshot["headlines"]:
            today.headline_items([(None, item) for item in snapshot["headlines"]])
        else:
            st.caption("No recent headlines.")
    with right, blocks.block("events", "Economic news ahead", "Reports that often move the whole market.", fill=True):
        today.draw_events(snapshot)
    with blocks.block("results", "Reporting results next", "Companies about to say how much they sold and earned."):
        today.draw_results(market.stock_table(snapshot))
    today.watch_for_news(snapshot["taken"])

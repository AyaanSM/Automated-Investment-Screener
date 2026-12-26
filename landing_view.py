"""The landing page: the market, a portfolio, screens and strategies to start from, then everything else.

Only drawing happens here; every number on it comes from the engines and saved data. Each topic is a white
block, a container whose key starts with "block_", styled in look.py.
"""

import html
from contextlib import contextmanager

import pandas as pd
import streamlit as st

import backtest_engine as backtest
import backtest_view
import countries
import country_choice
import forensic_checks as forensic
import market_board
import indian_market_view
import market_explorer
import portfolio_book as book
import portfolio_editor
import portfolio_engine as xray
import portfolio_store
import scan_library as library
import scans_view
import screener_engine as engine
import today_view
import tool_data
import top_bar
from forensic_view import load_flags
from portfolio_view import dollars
from settings import HOME_PRESETS, PRESETS, TAGLINE, preset_rules

CHART_HEIGHT = 340
MOVERS = 5

# Chosen by hand: ideas that investors often start from. No visits are counted, so this isn't a ranking, and the page
# says so. Maps keys of scan_library.SCANS to a description without investing terms. If a screen's rules change
# there, change its words here.
POPULAR_SCREENS = {
    "fast-growers": "Sales and profit rising fast",
    "reasonable-growth": "Growing, profitable, fair price",
    "covered-dividends": "Pay 3% or more, and can afford it",
    "strongest-stocks": "Rose more than 90% of stocks",
    "insider-buying": "Two or more insiders bought lately",
    "smaller-falls": "Fell far less on bad days",
}
# For a country without the figures that some of the above need
SPARE_SCREENS = {
    "pullback": "In an uptrend, after a short dip",
    "volume-surge": "Rising while many shares trade",
    "high-returns": "Earn a lot on the money put in",
}
# The strategies in a few words. One without an entry shows its longer description from settings.py.
STRATEGY_WORDS = {
    "Quality Leaders": "The most profitable big firms",
    "Six-Month Trend": "Rose most over six months",
    "Cash on the Rise": "Lots of spare cash, and a rising price",
    "Balanced GARP": "Solid growth without overpaying",
    "Deep Value": "Cheap for what they earn and own",
    "Quality Compounder": "Very profitable and still growing",
    "Defensive / Low Beta": "Tend to move less than the market",
}

# Every page and view, grouped for the bottom of the page. Names must match PAGES in app.py or VIEWS in screener_view.py.
TOOLS = {
    "Follow the market": {
        "Market": "What moved, and which groups lead",
        "Results and filings": "Who reports next, and what was disclosed",
        "Owners": "Insider trades and big investors",
        "New listings": "Companies that just joined the market",
    },
    "Find stocks": {
        "Screener": "Ready-made lists, and what famous investors buy",
        "Strategies": "Rank every company by what matters to you",
        "Valuation": "Price against growth, stock by stock",
        "Funds": "What ETFs and mutual funds cost and return",
    },
    "Check for trouble": {
        "Portfolio": "What yours is worth, and where it overlaps",
        "Diversification": "See which top picks move together",
        "Red flags": "Six warning signs from SEC filings",
        "Watchlist": "Your stocks, and what's new about them",
    },
    "Look closer": {
        "Charts": "Indicators, drawing tools and 20 years of prices and more",
        "Returns": "Your picks, or your own index, against the market",
        "Compare": "Up to ten stocks side by side",
        "Calculators": "The growth a price assumes, and your own return",
        "Backtest": "The strategies against SPY",
        "How it works": "Every formula, and its limits",
    },
}


def draw_style(c):
    c = {**c, "loss": market_board.FALLING["light" if c["surface"] == "#ffffff" else "dark"]}
    st.html(f"""
<style>
.block-container:has(.st-key-landing) {{padding-top: calc(var(--bar-full) + .9rem); padding-bottom: 2rem;}}
.st-key-landing {{gap: .75rem;}}
.st-key-landing [class*="st-key-block_"] {{padding: 1rem 1.15rem; border-radius: 14px; gap: .5rem;}}
.st-key-landing :is(.st-key-landing_start, .st-key-landing_checks) [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]) {{gap: .75rem;}}
.source {{color: {c["muted"]}; font-size: var(--small); line-height: 1.4; margin: 0;}}
.tag {{display: inline-block; background: {c["panel"]}; color: {c["muted"]}; border-radius: 999px; font-family: inherit;
  font-size: var(--small); font-weight: 500; letter-spacing: 0; padding: .12rem .65rem; margin-left: .5rem; vertical-align: middle;}}

/* A dark band behind the title, which the first block overlaps. The shadow carries it to both edges of the window. */
.st-key-landing {{position: relative; isolation: isolate;}}
.st-key-landing::before {{content: ""; position: absolute; z-index: -1; inset: -2rem 0 auto; height: 12rem; background: {c["hero"]};
  box-shadow: 0 0 0 100vmax {c["hero"]}; clip-path: inset(0 -100vmax);}}
.st-key-landing .page-title {{color: {c["hero_text"]}; font-size: var(--page-title); margin: 0; line-height: 1.2;}}

/* On this page the market names stand without an explanation */
.st-key-block_market .mb small {{display: none;}}

/* The part that asks the browser for the portfolio takes no room */
.st-key-landing > :has(> .st-key-browser-store-portfolio) {{position: absolute;}}

/* A block's title, with the way to more of it at the other end of the line */
[class*="st-key-head_"] {{flex-wrap: nowrap; align-items: center; justify-content: space-between; gap: 1rem;}}
[class*="st-key-head_"] > :first-child {{min-width: 0; width: auto; flex: 1 1 auto;}}
[class*="st-key-head_"] > :last-child {{flex: 0 0 auto;}}
[class*="st-key-head_"] :is(p, a) {{white-space: nowrap;}}
[class*="st-key-head_"] a {{padding: 0;}}
[class*="st-key-head_"] button {{padding: 0; min-height: 0;}}

/* What the portfolio is worth, then its largest moves */
.up {{color: {c["accent"]};}}
.down {{color: {c["loss"]};}}
.worth {{font-variant-numeric: tabular-nums; line-height: 1.35;}}
.worth span {{color: {c["muted"]}; font-size: var(--table);}}
.worth p {{font-size: var(--number); font-weight: 700; letter-spacing: -.03em; line-height: 1.2; margin: 0 0 .35rem;}}
.worth div {{display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 .8rem;}}
.worth b {{font-weight: 500;}}
.moves {{display: grid; grid-template-columns: 1fr 1fr; gap: .5rem 2rem; font-variant-numeric: tabular-nums;}}
.moves h3 {{font-size: var(--text); font-weight: 600; padding: 0; margin: 0 0 .2rem;}}
.moves ul {{list-style: none; margin: 0 !important; padding: 0 !important;}}
.moves li {{display: grid; grid-template-columns: 1fr auto 4.4rem; align-items: center; gap: .7rem; margin: 0 !important;
  padding: .28rem 0 !important; border-top: 1px solid {c["line"]}; line-height: 1.4;}}
.moves .none {{display: block; color: {c["muted"]};}}
.moves a {{min-width: 0; max-width: 100%; justify-self: start; color: {c["ink"]}; text-decoration: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
.moves a:is(:hover, :focus-visible) b {{text-decoration: underline;}}
.moves a b {{color: {c["link"]}; font-weight: 500; margin-right: .5rem;}}
.moves a span, .moves em {{color: {c["muted"]}; font-size: var(--table); font-style: normal;}}
.moves strong {{font-weight: 500; text-align: right;}}

/* Screeners and strategies: one line each, and the whole line opens it */
.st-key-landing_screens, .st-key-landing_presets {{gap: 0;}}
[class*="st-key-pick_"] {{position: relative; display: grid; grid-template-columns: 11.4rem 1fr auto; align-items: center; gap: 0 .8rem;
  border-top: 1px solid {c["line"]}; padding: .32rem 0;}}
[class*="st-key-pick_"] > * {{width: auto !important; min-width: 0;}}
[class*="st-key-pick_"] * {{position: static;}}
[class*="st-key-pick_"] :is(a, button) {{position: static; padding: 0; min-height: 0; background: none !important; justify-content: flex-start; text-align: left;}}
[class*="st-key-pick_"] button > div {{justify-content: flex-start;}}
[class*="st-key-pick_"] :is(a, button)::after {{content: ""; position: absolute; inset: 0 -.5rem; border-radius: 8px;}}
[class*="st-key-pick_"] :is(a, button):hover::after {{background: {c["accent"]}; opacity: .07;}}
[class*="st-key-pick_"] :is(a, button):focus-visible::after {{outline: 2px solid {c["accent"]};}}
[class*="st-key-pick_"] :is(.about, .fits) {{color: {c["muted"]}; font-size: var(--table); line-height: 1.35;}}
.about {{overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
.fits b {{color: {c["ink"]}; font-weight: 500; font-variant-numeric: tabular-nums;}}

/* Bars, used for red flags and yearly returns: the name, the bar and the number on one line */
.st-key-landing dl.bars {{display: grid; gap: .2rem; margin: 0; padding: 0; font-size: var(--table);}}
.bars div {{display: grid; grid-template-columns: minmax(0, 2.4fr) minmax(0, 1fr) 3rem; align-items: center; gap: .8rem; line-height: 1.5;}}
.bars dt {{font-weight: 400;}}
.st-key-landing .bars dd {{margin: 0; font-weight: 500; text-align: right; font-variant-numeric: tabular-nums;}}
.bars i {{height: 8px; border-radius: 4px; background: {c["accent"]};}}
.bars .plain i {{background: {c["faded"]};}}
.bars .plain dt {{font-weight: 500;}}

/* Every page, by name */
.st-key-tools_list {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 0 1.5rem;}}
[class*="st-key-tools_"]:not(.st-key-tools_list) {{gap: 0;}}
.st-key-tools_list > * {{width: auto;}}
.st-key-tools_list h3 {{font-size: var(--text); font-weight: 600; padding: 0; margin: 0 0 .15rem;}}
.st-key-tools_list a {{padding: .12rem 0; min-height: 0;}}
/* In a list where every line is a link, underlines would only be noise until the mouse is there */
:is(.st-key-tools_list, [class*="st-key-pick_"]) :is(a, button):not(:hover, :focus-visible) p {{text-decoration-color: transparent !important;}}

@media (max-width: 1000px) {{
  .moves a span {{display: none;}}
  :is(.st-key-landing_start, .st-key-landing_checks) > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {{flex-direction: column;}}
  :is(.st-key-landing_start, .st-key-landing_checks) > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{width: 100%; flex: 1 1 auto;}}
}}
@media (max-width: 640px) {{
  .block-container:has(.st-key-landing) {{padding: calc(var(--bar-full) + .6rem) .7rem 1.5rem;}}
  .st-key-landing .page-title {{font-size: clamp(1.2rem, 6vw, var(--page-title));}} /* one line */
  .st-key-landing {{gap: .6rem;}}
  .st-key-landing [class*="st-key-block_"] {{padding: .85rem .9rem;}}
  .st-key-landing::before {{height: 9rem;}}
  .st-key-block_portfolio [data-testid="stHorizontalBlock"] {{gap: .6rem;}}
  /* Side by side, with only the ticker and the change */
  .moves {{gap: 0 1.2rem;}}
  .moves li {{grid-template-columns: 1fr auto; gap: .4rem;}}
  .moves :is(em, a span) {{display: none;}}
  /* A name with its few words underneath */
  [class*="st-key-pick_"] {{grid-template-columns: 1fr auto; padding: .45rem 0;}}
  [class*="st-key-pick_"] > :nth-child(2) {{grid-area: 2 / 1;}}
  [class*="st-key-pick_"] > :nth-child(3) {{grid-area: 1 / 2 / span 2;}}
  /* Only what a small screen has room for. The rest is one tap away, and the menu lists every page. */
  :is(.st-key-landing_screens, .st-key-landing_presets) > :nth-child(n+5), .st-key-tools_list,
  .st-key-landing_checks [data-testid="stElementContainer"]:has(.bars),
  .st-key-block_tools > :has(> .st-key-tools_list), .st-key-block_market .me-title,
  .st-key-block_market [data-testid="stElementContainer"]:has(.mb-grid) {{display: none;}}
}}
</style>
""")


@contextmanager
def topic(key, title, note=""):
    """A white block. What is drawn in the container it gives stands at the end of the title's line."""
    with st.container(key=f"block_{key}", height="stretch"):
        with st.container(key=f"head_{key}", horizontal=True):
            st.html(f'<h2 class="block-title">{title}</h2>')
            end = st.container(width="content")
        yield end
        if note:
            st.html(f'<p class="source">{note}</p>')


# ---------------------------------------------------------------- the market

def draw_market(colors):
    """The day's prices in tabs, with a chart that shows what the visitor picks, and nothing else."""
    with st.container(key="block_market"):
        if country_choice.current() is countries.US:
            market_explorer.draw("home", colors, height=CHART_HEIGHT)
        else:
            indian_market_view.draw_explorer("home", colors, height=CHART_HEIGHT)


# ---------------------------------------------------------------- the portfolio



def percent(change):
    return f"{'+' if change >= 0 else chr(0x2212)}{abs(change):.2%}"


def direction(value):
    return "up" if value > 0 else "down" if value < 0 else ""


def movers_list(title, holdings, names):
    rows = "".join(
        f'<li><a href="stock?stock={html.escape(ticker, quote=True)}" target="_self">'
        f'<b>{html.escape(countries.short(ticker))}</b><span>{html.escape(str(names.get(ticker, "")))}</span></a>'
        + (f'<em>{dollars(row.gain, sign=True)}</em>' if pd.notna(row.gain) else "<em></em>")
        + f'<strong class="{direction(row.change)}">{percent(row.change)}</strong></li>'
        for ticker, row in holdings.iterrows()
    )
    return f'<section><h3>{title}</h3><ul>{rows or "<li class=none>None today</li>"}</ul></section>'


@st.fragment(run_every=today_view.REDRAW_EVERY)
def draw_value(stocks):
    """The visitor's own portfolio if this browser has one, and otherwise an example that says so."""
    lots = portfolio_store.lots()
    own = bool(lots)
    lots = lots or portfolio_store.example()
    try:
        names, quotes = portfolio_store.market_data(stocks)
    except FileNotFoundError:
        return
    quotes, names = book.with_custom(lots, quotes, names)
    holdings, totals = xray.measure_value(book.as_rows(lots), quotes)
    if holdings is None:
        return

    moves = []
    if totals["change"] is not None:
        amount = f"{dollars(totals['gain'], sign=True)} " if totals["gain"] is not None else ""
        moves.append(f'<div><span>Today</span><b class="{direction(totals["change"])}">{amount}({percent(totals["change"])})</b></div>')
    if totals["paid_gain"] is not None:
        part = "" if totals["paid_count"] == len(holdings) else f' on {totals["paid_count"]} of {len(holdings)} holdings'
        moves.append(
            f'<div><span>Total gain or loss{part}</span><b class="{direction(totals["paid_gain"])}">'
            f'{dollars(totals["paid_gain"], sign=True)} ({percent(totals["paid_change"])})</b></div>'
        )
    total = f'<span>Total value</span><p>{dollars(totals["value"])}</p>'
    gainers, losers = xray.rank_moves(holdings, MOVERS)
    left, right = st.columns([1, 2.6], gap="medium")
    with left:
        tag = "" if own else '<span class="tag">Example</span>'
        st.html(f'<h2 class="block-title">My Portfolio{tag}</h2><div class="worth">{total}{"".join(moves)}</div>')
        if st.button("Open my portfolio" if own else "Add my portfolio", type="primary", key="portfolio_open"):
            if not own:
                portfolio_editor.start()
            st.session_state["go_to"] = "Portfolio"
            st.rerun()
    right.html(f'<div class="moves">{movers_list("Top gainers", gainers, names)}{movers_list("Top losers", losers, names)}</div>')


def draw_portfolio(stocks, open_view):
    if go_to := st.session_state.pop("go_to", None):  # a fragment can't change the page by itself
        open_view(go_to)
    portfolio_store.restore(stocks)
    with st.container(key="block_portfolio"):
        draw_value(stocks)


# ---------------------------------------------------------------- where to start

def line(about, count):
    """The words and the number of matches at the end of a line that opens a screener or a strategy."""
    st.html(f'<div class="about">{html.escape(about)}</div>')
    st.html(f'<div class="fits"><b>{count:,}</b> {"stock" if count == 1 else "stocks"}</div>')


def draw_screens(pages):
    matches, screens = scans_view.in_scope(tool_data.scan_matches()), tool_data.screens()
    popular = {key: about for key, about in {**POPULAR_SCREENS, **SPARE_SCREENS}.items() if key in screens}
    # Said on the page, because "popular" could be read as a count of visitors.
    with topic("screens", "Popular screeners", "Picked by us as good places to start, not ranked by visitors.") as end:
        end.page_link(pages["Screener"], label=f"See all {len(screens)}")
        with st.container(key="landing_screens"):
            for key, about in list(popular.items())[:len(POPULAR_SCREENS)]:
                with st.container(key=f"pick_screen_{key}"):
                    st.page_link(pages["Screener"], query_params={"scan": key}, label=screens[key].name.split(",")[0])
                    line(about, int(matches[key].sum()))


def home_rules():
    """The strategies on Home. Those kept to the S&P 500 look at every stock in a country that has no S&P 500."""
    usa = country_choice.current() is countries.US
    return preset_rules({name: {**PRESETS[name], "sp500": usa and PRESETS[name]["sp500"]} for name in HOME_PRESETS})


@st.cache_data(show_spinner=False, max_entries=len(countries.COUNTRIES))
def _strategy_counts(modified, code, _stocks):
    """How many stocks each strategy on Home finds. The same for every visitor, so it is counted once."""
    return {name: len(engine.run_strategy(_stocks, **rules)) for name, rules in home_rules().items()}


def draw_presets(stocks, open_view):
    counts = _strategy_counts(tuple(tool_data.modified(name) for name in ("stocks", "universe", "prices")), country_choice.current().code, stocks)
    with topic("strategies", "Popular strategies", "A strategy ranks companies. A high rank is a reason to look closer, not advice to buy.") as end:
        if end.button("Build my own", type="tertiary", key="strategies_open"):
            open_view("Strategies")
        with st.container(key="landing_presets"):
            for number, (name, count) in enumerate(counts.items()):
                with st.container(key=f"pick_strategy_{number}"):
                    if st.button(name, type="tertiary", key=f"preset_open_{number}"):
                        open_view(preset=name)
                    line(STRATEGY_WORDS.get(name, PRESETS[name]["about"]), count)


# ---------------------------------------------------------------- the rest

def bars(rows):
    """rows holds (label, value, text, highlighted). Bars are drawn to scale from zero."""
    largest = max((value for _, value, _, _ in rows), default=0)
    return '<dl class="bars">' + "".join(
        f'<div class="{"" if strong else "plain"}"><dt>{html.escape(label)}</dt>'
        f'<i style="width:{max(value / largest, 0.01) if largest > 0 else 0:.1%}"></i><dd>{text}</dd></div>'
        for label, value, text, strong in rows
    ) + "</dl>"


def draw_red_flags(open_view):
    summary, flags = load_flags()
    if summary is None or flags.empty:
        return
    checked = int(summary["status"].ne("unavailable").sum())
    counts = flags.groupby("flag")["ticker"].nunique().sort_values(ascending=False)
    note = f"From the {tool_data.words('SEC filings') if country_choice.current().filings else 'yearly reports'} of {checked:,} companies. A flag is a question to look into, not proof that anything is wrong."
    with topic("flags", f"{flags['ticker'].nunique():,} companies with warnings", note) as end:
        if end.button("See them", type="tertiary", key="flags_open"):
            open_view("Red flags")
        st.html(bars([(forensic.CHECKS[flag].title, n, f"{n}", True) for flag, n in counts.items()]))


def draw_backtest(open_view):
    try:
        results = backtest_view.load_results()
    except FileNotFoundError:
        return
    metrics, dates = results["metrics"], results["values"].index
    yearly = metrics.loc[[*HOME_PRESETS, backtest.BENCHMARK], "cagr"].sort_values(ascending=False)
    # The first sentences are the Backtest page's own.
    note = (
        f"{html.escape(backtest_view.describe(metrics, list(results['holdings'])))} Yearly return in a hypothetical test, "
        f"{dates[0]:%B %Y} to {dates[-1]:%B %Y}. Some failed companies are missing. Past results don't predict future returns."
    )
    with topic("backtest", "How our strategies did", note) as end:
        if end.button("See the tests", type="tertiary", key="backtest_open"):
            open_view("Backtest")
        st.html(bars([
            ("S&P 500" if name == backtest.BENCHMARK else name, value, f"{value:.1%}", name != backtest.BENCHMARK)
            for name, value in yearly.items()
        ]))


def draw_tools(pages):
    with st.container(key="block_tools"):
        with st.container(key="tools_list"):
            for number, (group, tools) in enumerate(TOOLS.items()):
                with st.container(key=f"tools_{number}"):
                    st.html(f"<h3>{group}</h3>")
                    for tab, hint in tools.items():
                        if not country_choice.has(tab):
                            continue
                        page, view = (pages[tab], None) if tab in pages else (pages["Strategies"], {"tab": tab})
                        st.page_link(page, label=top_bar.MAIN_PAGES.get(tab, tab), query_params=view, help=tool_data.words(hint))
        st.html(
            '<p class="source">Prices come from Yahoo Finance and company figures from '
            f"{'the SEC' if country_choice.current().filings else 'the companies’ reports, through Yahoo'}. They "
            "can be late or wrong. Nothing here is investment advice.</p>"
        )


def draw_landing(stocks, prices, colors, pages, open_view):
    """Draw the page. open_view(name=None, preset=None) takes the visitor to a page or a view of Strategies."""
    draw_style(colors)
    with st.container(key="landing"):
        st.html(f'<h1 class="page-title">{html.escape(TAGLINE)}</h1>')
        draw_market(colors)
        draw_portfolio(stocks, open_view)
        with st.container(key="landing_start"):
            screens, strategies = st.columns(2)
        with st.container(key="landing_checks"):
            flags, tests = st.columns(2) if country_choice.current().tested_strategies else (st.container(), None)
        draw_tools(pages)
        with strategies:
            draw_presets(stocks, open_view)
        with flags:
            draw_red_flags(open_view)
        # Last, because their first run takes a few seconds and nothing else should wait for it.
        with screens:
            draw_screens(pages)
        if tests:
            with tests:
                draw_backtest(open_view)

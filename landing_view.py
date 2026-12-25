"""The landing page: the market, a portfolio, screens and strategies to start from, then everything else.

Only drawing happens here; every number on it comes from the engines and saved data. Each topic is a white
block, a container whose key starts with "block_", styled in look.py.
"""

import html

import pandas as pd
import streamlit as st

import backtest_engine as backtest
import backtest_view
import forensic_checks as forensic
import market_board
import market_groups
import portfolio_engine as xray
import portfolio_view
import scan_library as library
import screener_engine as engine
import site_chart
import today_view
import tool_data
import top_bar
from forensic_view import load_flags
from settings import BRAND, PRESETS, TAGLINE, preset_rules

# Short names, so that every group of market_board.py fits in one row of tabs.
MARKET_TABS = {
    "us": "US markets", "sectors": "Sectors", "bonds": "Bonds", "world": "World", "currencies": "Currencies",
    "commodities": "Commodities", "yields": "Interest rates", "styles": "Styles",
}
# The lines each tab's chart starts with, at most four so that they can be told apart. The fear gauge and Bitcoin would
# flatten the rest, and the yen is quoted the other way around, so they are only in the tables.
CHART_LINES = {
    "us": ["^GSPC", "^DJI", "^NDX", "^RUT"], "sectors": ["XLK", "XLF", "XLV", "XLE"], "bonds": ["GOVT", "TIP", "LQD", "HYG"],
    "world": ["EFA", "EEM", "EWJ", "MCHI"], "currencies": ["EURUSD=X", "GBPUSD=X"], "commodities": ["GC=F", "CL=F", "NG=F"],
    "styles": ["IVW", "IVE", "IJH", "IJR"],
}
STYLE_LABELS = {"IVW": "Large growth", "IVE": "Large value", "IJH": "Medium", "IJR": "Small"}
CHART_HEIGHT = 340
TOP_PICKS = 3
MOVERS = 5
# Shown until the visitor adds their own, with the word Example beside it.
EXAMPLE_PORTFOLIO = "VOO 40\nNVDA 60\nAAPL 40\nMSFT 20\nAVGO 15\nTSLA 15\nJPM 20\nCOST 4\nXOM 40\nKO 50\nLLY 5\nNKE 60\nGLD 10\nBND 60"

# Chosen by hand: ideas that investors often start from. No visits are counted, so this isn't a ranking, and the page
# says so. Maps keys of scan_library.SCANS to a description without investing terms. If a screen's rules change
# there, change its words here.
POPULAR_SCREENS = {
    "fast-growers": "Sales and profit both grew at least 20% in a year.",
    "reasonable-growth": "Profitable, growing companies whose price still looks fair for that growth.",
    "covered-dividends": "Pay at least 3% a year in cash to their owners, and earn enough to cover it.",
    "strongest-stocks": "Rose more than 90% of the other stocks, and are still close to their highest price in a year.",
    "insider-buying": "At least two people inside the company bought its shares in the past 90 days, and bought more than was sold.",
    "smaller-falls": "Lost under 40% as much as the market on bad days, yet still gained over the year.",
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
        "Screener": "Fundamental, technical and more, ready to open",
        "Strategies": "Rank every company by what matters to you",
        "Valuation": "Price against growth, stock by stock",
        "Funds": "What ETFs and mutual funds cost and return",
    },
    "Check for trouble": {
        "Portfolio": "Find the overlap in what you own",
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
.st-key-landing {{gap: 1.6rem;}}
.st-key-landing .block-note b {{color: {c["ink"]}; font-weight: 600;}}
.source {{color: {c["muted"]}; font-size: .95rem; line-height: 1.5; margin: 0; max-width: 60em;}}
.tag {{display: inline-block; background: {c["tint"]}; color: {c["accent"]}; border-radius: 999px; font-family: inherit;
  font-size: .95rem; font-weight: 600; letter-spacing: 0; padding: .2rem .8rem; margin-left: .6rem; vertical-align: middle;}}

/* A dark band behind the title, which the first block overlaps. The shadow carries it to both edges of the window. */
.st-key-landing {{position: relative; isolation: isolate;}}
.st-key-landing::before {{content: ""; position: absolute; z-index: -1; inset: -3rem 0 auto; height: 18rem; background: {c["hero"]};
  box-shadow: 0 0 0 100vmax {c["hero"]}; clip-path: inset(0 -100vmax);}}
.st-key-landing .page-title {{color: {c["hero_text"]}; font-size: clamp(2.1rem, 4vw, 3.1rem); margin: .6rem 0 .5rem; text-wrap: balance;}}
.st-key-block_market, .st-key-block_portfolio {{box-shadow: 0 12px 32px -18px {c["shadow"]};}}

/* The part that asks the browser for the portfolio takes no room */
.st-key-landing > :has(> .st-key-browser-store-portfolio) {{position: absolute;}}

/* What the portfolio is worth, then its largest moves */
.up {{color: {c["accent"]};}}
.down {{color: {c["loss"]};}}
.worth {{margin-top: 1.4rem; font-variant-numeric: tabular-nums;}}
.worth span {{color: {c["muted"]}; display: block;}}
.worth p {{font-size: clamp(2.2rem, 4vw, 2.9rem); font-weight: 650; letter-spacing: -.035em; line-height: 1.15; margin: 0 0 1.1rem;}}
.worth div {{margin: 0 0 .8rem;}}
.worth b {{font-size: 1.2rem; font-weight: 600;}}
.moves {{display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem 2.6rem; font-variant-numeric: tabular-nums;}}
.moves h3 {{font-size: 1.1rem; font-weight: 600; padding: 0; margin: 0 0 .5rem;}}
.moves ul {{list-style: none; margin: 0 !important; padding: 0 !important;}}
.moves li {{display: grid; grid-template-columns: 1fr auto 4.8rem; align-items: center; gap: .9rem; margin: 0 !important;
  padding: .6rem 0 !important; border-top: 1px solid {c["line"]};}}
.moves .none {{display: block; color: {c["muted"]};}}
.moves a {{min-width: 0; color: {c["ink"]}; text-decoration: none;}}
.moves a:is(:hover, :focus-visible) b {{color: {c["accent"]}; text-decoration: underline;}}
.moves a b {{display: block; font-weight: 600; line-height: 1.3;}}
.moves a span {{display: block; color: {c["muted"]}; font-size: .92rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
.moves em {{font-style: normal; color: {c["muted"]};}}
.moves strong {{font-weight: 600; text-align: right;}}

/* Ready-made screens: a grid of choices inside the block */
.st-key-landing_screens {{display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem;}}
.st-key-landing_screens > div {{width: 100%; height: 100%; max-width: none;}}
[class*="st-key-screen_card"] {{border: 1px solid {c["line"]}; border-radius: 12px; padding: 1.2rem; gap: .9rem; height: 100%;}}
[class*="st-key-screen_card"] > div:last-child {{margin-top: auto;}}
.screen b, .preset b {{display: block; font-size: 1.15rem; font-weight: 600; line-height: 1.35; margin-bottom: .25rem;}}
.screen span, .preset span, .count span, .picks span {{color: {c["muted"]}; display: block; line-height: 1.5;}}

/* Links that act as buttons look like buttons */
:is([class*="st-key-screen_card"], .st-key-screens_all) [data-testid="stPageLink"] a {{border: 1px solid {c["accent"]};
  border-radius: 10px; padding: .5rem 1rem; background: {c["surface"]};}}
[class*="st-key-screen_card"] [data-testid="stPageLink"] a:hover {{background: {c["tint"]};}}
:is([class*="st-key-screen_card"], .st-key-screens_all) [data-testid="stPageLink"] p {{color: {c["accent"]}; font-weight: 600;}}
.st-key-screens_all [data-testid="stPageLink"] a {{background: {c["accent"]};}}
.st-key-screens_all [data-testid="stPageLink"] a:hover {{filter: brightness(1.12);}}
.st-key-screens_all [data-testid="stPageLink"] p {{color: {c["on_accent"]};}}

/* Strategies as a ledger: one line each, ruled apart */
.st-key-landing_presets {{gap: 0;}}
[class*="st-key-preset_row"] {{border-top: 1px solid {c["line"]}; padding: 1.1rem 0;}}
.count b {{font-size: 1.6rem; font-weight: 600; line-height: 1.2; font-variant-numeric: tabular-nums;}}
.picks b {{white-space: nowrap; font-weight: 600; line-height: 1.7;}}

/* Bars, used for red flags and yearly returns */
.st-key-landing dl.bars {{display: grid; gap: 1rem; margin: 0; padding: 0;}}
.bars div {{display: grid; grid-template-columns: 1fr auto; gap: .35rem 1rem; line-height: 1.35;}}
.bars dt {{font-weight: 500;}}
.st-key-landing .bars dd {{margin: 0; font-weight: 600; font-variant-numeric: tabular-nums;}}
.bars i {{grid-column: 1 / -1; height: 9px; border-radius: 5px; background: {c["accent"]};}}
.bars .plain i {{background: {c["faded"]};}}
.st-key-landing .bars + .source {{margin-top: 1.2rem;}}

.st-key-block_tools h3 {{font-size: 1.15rem; font-weight: 600; padding: 0; margin: 0 0 .3rem;}}
.st-key-block_tools [data-testid="stPageLink"] p {{color: {c["accent"]}; font-weight: 600;}}
.st-key-block_tools [data-testid="stPageLink"] a {{padding-left: 0;}}
.st-key-block_tools .hint {{color: {c["muted"]}; font-size: .98rem; line-height: 1.4; margin-top: -.9rem;}}

@media (max-width: 1000px) {{
  .st-key-landing_screens {{grid-template-columns: repeat(2, 1fr);}}
}}
@media (max-width: 640px) {{
  .st-key-landing_screens {{grid-template-columns: 1fr;}}
  .moves {{grid-template-columns: 1fr;}}
  [class*="st-key-preset_row"] [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap; gap: .9rem;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"] {{flex: 0 0 24%; min-width: 0; width: auto;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"]:first-child {{flex-basis: 100%;}}
  .count span {{white-space: nowrap;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"]:nth-child(2) {{flex: 0 0 auto;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"]:nth-child(3) {{flex: 0 0 auto; margin-right: auto;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"]:last-child {{flex: 0 0 4.9rem;}}
}}
</style>
""")


def heading(title, lead, tag=""):
    """A block's title and what it is about. title and lead are HTML."""
    tag = f'<span class="tag">{html.escape(tag)}</span>' if tag else ""
    st.html(f'<h2 class="block-title">{title}{tag}</h2><p class="block-note">{lead}</p>')


# ---------------------------------------------------------------- the market

@st.fragment
def draw_market(colors):
    """The day's prices in tabs, with a chart, and nothing else. Only the open tab is drawn."""
    with st.container(key="block_market"):
        tabs = st.tabs(
            [MARKET_TABS.get(key, title) for key, title in market_board.GROUPS.items()], key="market_group", on_change="rerun",
        )
        for tab, group in zip(tabs, market_board.GROUPS):
            if not tab.open:
                continue
            table, chart = tab.columns([1, 1.45], gap="large")
            with table:
                market_board.draw_group(group, colors)
            with chart:
                draw_market_chart(group, colors)


def draw_market_chart(group, colors):
    key = f"home_{group}"
    if group == "yields":  # the change of a rate in percent of itself misleads, so one rate is drawn as it is
        site_chart.stock("^TNX", colors, key, height=CHART_HEIGHT, store=key, start={"type": "line", "range": "1Y", "indicators": []})
        return
    lines = st.session_state.get(f"{key}_lines") or CHART_LINES.get(group)
    if lines:
        labels = {symbol: market.name for symbol, market in market_groups.MARKETS.items() if group != "styles"}
        site_chart.compare(
            lines, colors, key, height=CHART_HEIGHT, labels=labels or STYLE_LABELS,
            change=lambda symbols: st.session_state.update({f"{key}_lines": symbols}),
        )


# ---------------------------------------------------------------- the portfolio

def dollars(value, sign=False):
    lead = ("+" if value >= 0 else "\u2212") if sign else ""
    return f"{lead}${abs(value):,.{0 if abs(value) >= 100_000 else 2}f}"


def percent(change):
    return f"{'+' if change >= 0 else chr(0x2212)}{abs(change):.2%}"


def direction(value):
    return "up" if value > 0 else "down" if value < 0 else ""


def value_portfolio(text, unit, stocks, quotes, names):
    """(holdings, totals) for pasted holdings, or (None, None) if nothing in them can be priced."""
    rows, _ = xray.parse_holdings(text, names, unit)
    try:
        return xray.measure_value(rows, quotes)
    except ValueError:  # shares and percentages mixed, which the Portfolio page explains
        return None, None


def movers_list(title, holdings, names):
    rows = "".join(
        f'<li><a href="stock?stock={html.escape(ticker, quote=True)}" target="_self">'
        f'<b>{html.escape(ticker)}</b><span>{html.escape(str(names.get(ticker, "")))}</span></a>'
        + (f'<em>{dollars(row.gain, sign=True)}</em>' if pd.notna(row.gain) else "<em></em>")
        + f'<strong class="{direction(row.change)}">{percent(row.change)}</strong></li>'
        for ticker, row in holdings.iterrows()
    )
    return f'<section><h3>{title}</h3><ul>{rows or "<li class=none>None today</li>"}</ul></section>'


@st.fragment(run_every=today_view.REDRAW_EVERY)
def draw_value(stocks):
    """The visitor's own portfolio if this browser has one, and otherwise an example that says so."""
    try:
        funds, _, fund_prices = portfolio_view.fund_table()
    except FileNotFoundError:
        return
    names = {**stocks.set_index("ticker")["company"].to_dict(), **funds["name"].to_dict()}
    quotes = portfolio_view.quotes(fund_prices)
    kept = {**st.session_state.get("kept", {}), **st.session_state}
    text = (kept.get("xray_text") or "").strip()
    own = text not in ("", portfolio_view.EXAMPLE)
    holdings, totals = None, None
    if own:
        holdings, totals = value_portfolio(text, portfolio_view.UNITS.get(kept.get("xray_unit"), "shares"), stocks, quotes, names)
    own = holdings is not None
    if not own:
        holdings, totals = value_portfolio(EXAMPLE_PORTFOLIO, "shares", stocks, quotes, names)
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
    # A portfolio given in percentages has no dollar value.
    total = f'<span>Total value</span><p>{dollars(totals["value"])}</p>' if totals["value"] is not None else ""
    gainers, losers = xray.rank_moves(holdings, MOVERS)
    left, right = st.columns([1, 2.1], gap="large")
    with left:
        tag = "" if own else '<span class="tag">Example</span>'
        st.html(f'<h2 class="block-title">My Portfolio{tag}</h2><div class="worth">{total}{"".join(moves)}</div>')
        if st.button("Open my portfolio" if own else "Add my portfolio", type="primary", key="portfolio_open"):
            if not own:
                portfolio_view.clear_example()
            st.session_state["go_to"] = "Portfolio"
            st.rerun()
    right.html(f'<div class="moves">{movers_list("Top gainers", gainers, names)}{movers_list("Top losers", losers, names)}</div>')


def draw_portfolio(stocks, open_view):
    if go_to := st.session_state.pop("go_to", None):  # a fragment can't change the page by itself
        open_view(go_to)
    portfolio_view.restore()
    with st.container(key="block_portfolio"):
        draw_value(stocks)


# ---------------------------------------------------------------- where to start

def draw_screens(pages):
    matches = tool_data.scan_matches()
    with st.container(key="block_screens"):
        heading(
            "Popular screeners",
            f"A screener is a ready-made search. Open one to see which of {len(matches):,} US stocks fit it today.",
        )
        with st.container(key="landing_screens"):
            for key, about in POPULAR_SCREENS.items():
                screen, count = library.SCANS[key], int(matches[key].sum())
                with st.container(key=f"screen_card_{key}"):
                    st.html(f'<div class="screen"><b>{html.escape(screen.name)}</b><span>{html.escape(about)}</span></div>')
                    st.page_link(
                        pages["Screener"], query_params={"scan": key},
                        label=f"See {count:,} {'stock' if count == 1 else 'stocks'}" if count else "Open, none fit today",
                    )
        st.html('<p class="source">Picked by us as common places to start. This isn\'t a ranking of what visitors open.</p>')
        with st.container(key="screens_all"):
            st.page_link(pages["Screener"], label=f"See all {len(library.SCANS)} screeners")


def draw_presets(stocks, prices, open_view):
    with st.container(key="block_strategies"):
        heading(
            "Popular strategies",
            f"A strategy gives every company a score from 0 to 100, then ranks them. All four were run on {len(stocks):,} US "
            f"stocks, with prices through {prices.index.max():%B} {prices.index.max().day}.",
        )
        with st.container(key="landing_presets"):
            for number, (name, rules) in enumerate(preset_rules().items()):
                ranked = engine.compute_composite_score(stocks, *rules["weights"])
                passing = engine.apply_hard_filters(ranked, **rules["filters"])
                picks = ", ".join(passing["ticker"].head(TOP_PICKS)) or "None"
                title = name.removesuffix(" (Default)")
                with st.container(key=f"preset_row_{number}"):
                    about, count, top, action = st.columns([4.6, 1.6, 2.4, 1], vertical_alignment="center")
                    about.html(
                        f'<div class="preset"><b>{html.escape(title)}</b>'
                        f'<span>{html.escape(PRESETS[name]["about"])}</span></div>'
                    )
                    count.html(f'<div class="count"><b>{len(passing):,}</b><span>stocks pass</span></div>')
                    top.html(f'<div class="picks"><b>{html.escape(picks)}</b><span>highest scores</span></div>')
                    if action.button("Open", key=f"preset_open_{number}", help=f"Open {title}", width="stretch"):
                        open_view(preset=name)
        st.html('<p class="source">Well-known styles of investing, in no order. A high score is a reason to look closer, not advice to buy.</p>')
        if st.button("Build my own strategy", type="primary", key="strategies_open"):
            open_view("Strategies")


# ---------------------------------------------------------------- the rest

def bars(rows):
    """rows holds (label, value, text, highlighted). Bars are drawn to scale from zero."""
    largest = max((value for _, value, _, _ in rows), default=0)
    return '<dl class="bars">' + "".join(
        f'<div class="{"" if strong else "plain"}"><dt>{html.escape(label)}</dt><dd>{text}</dd>'
        f'<i style="width:{max(value / largest, 0.01) if largest > 0 else 0:.1%}"></i></div>'
        for label, value, text, strong in rows
    ) + "</dl>"


def draw_red_flags(open_view):
    summary, flags = load_flags()
    if summary is None or flags.empty:
        return
    checked = int(summary["status"].ne("unavailable").sum())
    counts = flags.groupby("flag")["ticker"].nunique().sort_values(ascending=False)
    left, right = st.container(key="block_flags").columns([1, 1.15], gap="large", vertical_alignment="center")
    with left:
        st.html(
            f"<h2 class='block-title'>{flags['ticker'].nunique():,} companies have something to explain</h2>"
            f"<p class='block-note'>A cheap stock can be cheap for a reason. {BRAND} reads the numbers {checked:,} "
            "companies filed with the SEC and looks for six warning signs. A flag is a question to look into, "
            "not proof that anything is wrong.</p>"
        )
        if st.button("See the red flags", type="primary", key="flags_open"):
            open_view("Red flags")
    with right:
        st.html(bars([(forensic.CHECKS[flag].title, n, f"{n}", True) for flag, n in counts.items()])
                + '<p class="source">Companies raising each flag. Some raise more than one.</p>')


def draw_backtest(open_view):
    strategies = preset_rules()
    left, right = st.container(key="block_backtest").columns([1, 1.15], gap="large", vertical_alignment="center")
    with left:
        text = st.empty()
        text.html("<h2 class='block-title'>We test our own strategies, and show the result</h2>")
        if st.button("Read the backtest", type="primary", key="backtest_open"):
            open_view("Backtest")
    with right:
        try:
            modified = (backtest_view.SNAPSHOTS_FILE.stat().st_mtime_ns, backtest_view.PRICES_FILE.stat().st_mtime_ns)
            results = backtest_view.load_results(modified, strategies)
        except FileNotFoundError:
            return
        metrics, dates = results["metrics"], results["values"].index
        yearly = metrics.loc[[*strategies, backtest.BENCHMARK], "cagr"].sort_values(ascending=False)
        st.html(
            bars([
                (
                    "S&P 500 (the SPY fund)" if name == backtest.BENCHMARK else name.removesuffix(" (Default)"),
                    value, f"{value:.1%}", name != backtest.BENCHMARK,
                )
                for name, value in yearly.items()
            ])
            + f'<p class="source">Yearly return, {dates[0]:%B %Y} to {dates[-1]:%B %Y}. A hypothetical test, not '
            "real trades. Some failed companies are missing from the data. Past results don't predict future "
            "returns.</p>"
        )
    # The Backtest page's own sentence, in this page's words.
    verdict = backtest_view.describe(metrics, list(strategies)).replace("SPY", "the S&P 500")
    text.html(
        "<h2 class='block-title'>We test our own strategies, and show the result</h2>"
        f"<p class='block-note'>{html.escape(verdict)} Use {BRAND} to "
        "narrow the field and spot risk, not as a promise to beat the market.</p>"
    )


def draw_tools(pages):
    with st.container(key="block_tools"):
        heading("Everything else you can do", "Every tool is free and needs no account.")
        for column, (group, tools) in zip(st.columns(len(TOOLS), gap="large"), TOOLS.items()):
            with column:
                st.html(f"<h3>{group}</h3>")
                for tab, hint in tools.items():
                    if tab in pages:
                        st.page_link(pages[tab], label=top_bar.MAIN_PAGES.get(tab, tab))
                    else:
                        st.page_link(pages["Strategies"], label=tab, query_params={"tab": tab})
                    st.html(f'<div class="hint">{hint}</div>')
        st.html(
            '<p class="source">Market data comes from Yahoo Finance and company filings from the SEC. It can be late or '
            "wrong. Nothing here is investment advice.</p>"
        )


def draw_landing(stocks, prices, colors, pages, open_view):
    """Draw the page. open_view(name=None, preset=None) takes the visitor to a page or a view of Strategies."""
    draw_style(colors)
    with st.container(key="landing"):
        st.html(f'<h1 class="page-title">{html.escape(TAGLINE)}</h1>')
        draw_market(colors)
        draw_portfolio(stocks, open_view)
        screens = st.container()
        draw_presets(stocks, prices, open_view)
        draw_red_flags(open_view)
        tests = st.container()
        draw_tools(pages)
    # Last, because their first run takes a few seconds and nothing else should wait for it.
    with screens:
        draw_screens(pages)
    with tests:
        draw_backtest(open_view)

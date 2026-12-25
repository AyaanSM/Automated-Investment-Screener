"""The landing page: the market, a portfolio, screens and strategies to start from, then everything else.

Only drawing happens here; every number on it comes from the engines and saved data. Each topic is a white
block, a container whose key starts with "block_".
"""

import html

import pandas as pd
import streamlit as st

import backtest_engine as backtest
import backtest_view
import forensic_checks as forensic
import market_today as market
import portfolio_engine as xray
import portfolio_view
import scan_library as library
import screener_engine as engine
import today_view
import tool_data
from forensic_view import load_flags
from settings import BRAND, CORRELATION_LIMIT, PRESETS, TAGLINE, preset_rules

TOP_PICKS = 3
SNAPSHOT_ROWS = 5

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
        "Charts": "Price bars, averages and volume",
        "Returns": "Your picks, or your own index, against the market",
        "Compare": "Up to ten stocks side by side",
        "Calculators": "The growth a price assumes, and your own return",
        "Backtest": "The strategies against SPY",
        "How it works": "Every formula, and its limits",
    },
}


def draw_style(c):
    st.html(f"""
<style>
[data-testid="stMain"] {{background: {c["page"]};}}
.st-key-landing {{gap: 1.6rem;}}
.st-key-landing [class*="st-key-block_"] {{background: {c["surface"]}; border-radius: 16px; padding: 1.8rem; gap: 1.1rem;
  box-shadow: 0 23px 20px -24px {c["shadow"]};}}
.st-key-landing h2 {{font-size: 1.65rem; font-weight: 600; line-height: 1.2; letter-spacing: -.02em; padding: 0;
  margin: 0 0 .4rem;}}
.st-key-landing .lead {{color: {c["muted"]}; font-size: 1.08rem; line-height: 1.55; margin: 0; max-width: 46em;}}
.st-key-landing .lead b {{color: {c["ink"]}; font-weight: 600;}}
.source {{color: {c["muted"]}; font-size: .95rem; line-height: 1.5; margin: 0; max-width: 60em;}}
.tag {{display: inline-block; background: {c["tint"]}; color: {c["accent"]}; border-radius: 999px; font-family: inherit;
  font-size: .95rem; font-weight: 600; letter-spacing: 0; padding: .2rem .8rem; margin-left: .6rem; vertical-align: middle;}}

/* Key numbers, each with its meaning underneath */
.facts {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 1.2rem 1.8rem;}}
.facts b {{display: block; font-size: 1.9rem; font-weight: 600; line-height: 1.2; font-variant-numeric: tabular-nums;}}
.facts strong {{display: block; font-weight: 600;}}
.facts span {{color: {c["muted"]}; font-size: .98rem; line-height: 1.4;}}

.owned {{width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums;}}
.owned :is(th, td) {{border: 0; border-bottom: 1px solid {c["line"]}; padding: .7rem .8rem .7rem 0; text-align: left;}}
.owned th {{color: {c["muted"]}; font-weight: 500;}}
.owned td b {{font-weight: 600;}}
.owned td span {{color: {c["muted"]};}}
.owned .share {{width: 27%; white-space: nowrap;}}
.owned i {{display: inline-block; height: 9px; border-radius: 5px; background: {c["accent"]}; margin-right: .6rem;}}
.owned .money i {{background: {c["faded"]};}}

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
[class*="st-key-preset_open"] button {{border-color: {c["accent"]}; color: {c["accent"]};}}
[class*="st-key-preset_open"] button p {{font-weight: 600;}}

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
  .facts {{grid-template-columns: repeat(2, 1fr);}}
}}
@media (max-width: 640px) {{
  .st-key-landing [class*="st-key-block_"] {{padding: 1.3rem 1.1rem;}}
  .st-key-landing_screens {{grid-template-columns: 1fr;}}
  .owned td span {{display: none;}}
  .owned i {{display: block; margin: .3rem 0 0;}}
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
    st.html(f'<h2>{title}{tag}</h2><p class="lead">{lead}</p>')


# ---------------------------------------------------------------- the market

def draw_market(colors, open_view):
    snapshot = today_view.latest()
    if snapshot is None:
        return
    with st.container(key="block_market"):
        title, detail = market.summarize(snapshot, market.stock_table(snapshot), today_view.now())
        heading("The market today", f"<b>{html.escape(title)}</b> {html.escape(detail)}")
        today_view.draw_market_strip(colors)
        st.html(
            '<p class="source">Each index follows a group of companies. The S&P 500 is 500 of the largest in the US, the '
            "Nasdaq leans toward technology and the Dow is 30 well-known names. The fear gauge rises when investors "
            "expect bigger swings.</p>"
        )
        if st.button("See what moved today", type="primary", key="market_open"):
            open_view("Market")


# ---------------------------------------------------------------- the portfolio

def measure(text, unit, stocks, prices):
    """What the snapshot shows for a pasted portfolio, or None if fewer than two holdings can be measured."""
    files = (portfolio_view.FUNDS_FILE, portfolio_view.FUND_HOLDINGS_FILE, portfolio_view.FUND_PRICES_FILE)
    try:
        funds, _, fund_prices = portfolio_view.load_funds(tuple(file.stat().st_mtime_ns for file in files))
    except FileNotFoundError:
        return None
    names = {**stocks.set_index("ticker")["company"].to_dict(), **funds["name"].to_dict()}
    prices = prices.join(fund_prices, how="inner")
    rows, left_out = xray.parse_holdings(text, names, unit)
    try:
        weights, more, _ = xray.compute_weights(rows, prices.ffill().iloc[-1])
    except ValueError:  # shares and percentages mixed, which the Portfolio page explains
        return None
    returns = xray.aligned_returns(prices, weights.index)
    if len(returns.columns) < 2 or returns.empty:
        return None
    risk = xray.measure_risk(weights, returns)
    sectors = xray.sector_exposure(weights, stocks.set_index("ticker")["sector"], funds)
    spy = prices[xray.BENCHMARK].pct_change(fill_method=None).reindex(returns.index)
    return {
        "names": names, "weights": weights, "bets": risk["bets"], "risk": risk["share"].sort_values(ascending=False),
        "swings": risk["volatility"] / (spy.std() * xray.TRADING_DAYS ** 0.5) - 1,
        "sector": sectors.idxmax(), "sector_share": sectors.max(),
        "sector_spy": xray.sector_exposure(pd.Series({xray.BENCHMARK: 1.0}), {}, funds).get(sectors.idxmax(), 0.0),
        "pairs": engine.flag_concentration_risk(returns.corr(), CORRELATION_LIMIT),
        "left_out": len(left_out) + len(more), "unmeasured": len(weights) - len(returns.columns),
    }


def draw_portfolio(stocks, prices, open_view):
    """The visitor's own portfolio if they entered one on this visit, and otherwise an example that says so."""
    kept = st.session_state.get("kept", {})
    text = (kept.get("xray_text") or "").strip()
    own = text != "" and text != portfolio_view.EXAMPLE
    found = measure(text, portfolio_view.UNITS.get(kept.get("xray_unit"), "shares"), stocks, prices) if own else None
    own = found is not None
    found = found or measure(portfolio_view.EXAMPLE, "percent", stocks, prices)
    if found is None:
        return
    weights, risk, pairs = found["weights"], found["risk"], found["pairs"]
    count, whose = len(weights), "Your" if own else "These"
    lead = f"<b>{whose} {count} holdings act like {found['bets']:.1f} separate ones.</b>"
    if len(pairs):
        pair = pairs.iloc[0]
        lead += (
            f" {html.escape(pair.ticker_a)} and {html.escape(pair.ticker_b)} rise and fall together, so owning both "
            "spreads the risk less than it seems."
        )
    else:
        lead += " No two of them move in near lockstep."

    swings = abs(found["swings"])
    facts = [
        (f"{count}", "Holdings", "Stocks and funds"),
        (f"{found['bets']:.1f}", "Separate bets", "How many truly independent investments that comes to"),
        ("Same" if swings < 0.05 else f"{swings:.0%} {'more' if found['swings'] > 0 else 'less'}", "Price swings",
         "Compared with the S&P 500 over the past year"),
        (f"{found['sector_share']:.0%}", html.escape(found["sector"]),
         f"Largest sector. It is {found['sector_spy']:.0%} of the S&P 500"),
    ]
    widest = max(risk.max(), weights.max())

    def share(value, kind):
        return f'<td class="share {kind}"><i style="width:{max(value, 0) / widest * 60:.0f}%"></i>{value:.0%}</td>'

    rows = "".join(
        f"<tr><td><b>{html.escape(ticker)}</b> <span>{html.escape(str(found['names'].get(ticker, '')))}</span></td>"
        f'{share(weights[ticker], "money")}{share(risk[ticker], "")}</tr>'
        for ticker in risk.index[:SNAPSHOT_ROWS]
    )
    shown = f"The {SNAPSHOT_ROWS} holdings that add the most risk." if len(risk) > SNAPSHOT_ROWS else "Riskiest first."
    notes = [f"{shown} Share of risk is how much of the portfolio's ups and downs each one causes."]
    if found["left_out"] or found["unmeasured"]:
        notes.append("Some of your entries couldn't be measured. The Portfolio page lists them.")
    if own:
        notes.append("Kept for this visit only.")
    with st.container(key="block_portfolio"):
        heading("Portfolio snapshot", lead, "Yours" if own else "Example")
        st.html('<div class="facts">' + "".join(
            f"<div><b>{value}</b><strong>{name}</strong><span>{meaning}</span></div>" for value, name, meaning in facts
        ) + "</div>")
        st.html(
            '<table class="owned"><tr><th>Holding</th><th>Share of money</th><th>Share of risk</th></tr>'
            f'{rows}</table>'
        )
        st.html(f'<p class="source">{" ".join(notes)}</p>')
        with st.container(horizontal=True):
            if st.button("Open my portfolio" if own else "Check my own portfolio", type="primary", key="portfolio_open"):
                if not own:
                    portfolio_view.clear_example()
                open_view("Portfolio")
            if not own and st.button("See this example in full", key="portfolio_example"):
                portfolio_view.use_example()
                open_view("Portfolio")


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
            f"<h2>{flags['ticker'].nunique():,} companies have something to explain</h2>"
            f"<p class='lead'>A cheap stock can be cheap for a reason. {BRAND} reads the numbers {checked:,} "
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
        text.html("<h2>We test our own strategies, and show the result</h2>")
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
    text.html(
        "<h2>We test our own strategies, and show the result</h2>"
        f"<p class='lead'>{html.escape(backtest_view.describe(metrics, list(strategies)))} Use {BRAND} to "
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
                        st.page_link(pages[tab], label=tab)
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
        tool_data.page_title(
            TAGLINE, f"{BRAND} helps you find strong US stocks, and shows you when two of them are really the same bet.",
        )
        draw_market(colors, open_view)
        draw_portfolio(stocks, prices, open_view)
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

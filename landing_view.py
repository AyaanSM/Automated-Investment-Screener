"""The landing page. Only drawing happens here; every number on it comes from the engines and saved data."""

import html

import numpy as np
import pandas as pd
import streamlit as st

import backtest_engine as backtest
import backtest_view
import forensic_checks as forensic
import portfolio_engine as xray
import portfolio_view
import screener_engine as engine
from forensic_view import load_flags
from settings import BRAND, CORRELATION_LIMIT, PRESETS, preset_rules

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
TOP_PICKS = 3

# Every page and screener tab, grouped for the bottom of the page. Names must match app.py.
TOOLS = {
    "Find stocks": {
        "Shortlist": "Filter and rank by your own rules",
        "Scans": "Ready-made searches, or write your own",
        "Valuation": "Price against growth, stock by stock",
        "Markets": "Which groups lead, and how many take part",
    },
    "Check for trouble": {
        "Diversification": "See which top picks move together",
        "Portfolio X-ray": "Find the overlap in what you own",
        "Red flags": "Six warning signs from SEC filings",
        "Results and filings": "Who reports next, and what was disclosed",
        "Owners": "Insider trades and big investors",
    },
    "Decide what it's worth": {
        "Compare": "Up to ten stocks side by side and against SPY",
        "Calculators": "The growth a price assumes, and your own return",
    },
    "Check our work": {
        "Backtest": "The presets against SPY",
        "Methodology": "Every formula, and its limits",
    },
}


def draw_style(c):
    st.html(f"""
<style>
.st-key-landing {{gap: 5.5rem;}}
.st-key-landing h2 {{font-size: clamp(1.8rem, 3.2vw, 2.6rem); font-weight: 700; line-height: 1.08;
  letter-spacing: -.03em; padding: 0; margin: 0 0 .9rem; text-wrap: balance;}}
.st-key-landing .lead {{color: {c["muted"]}; font-size: 1.08rem; line-height: 1.6; margin: 0; max-width: 36em;}}

.st-key-landing_hero {{background: {c["hero"]}; border-radius: 26px; padding: 3.4rem 3.2rem;}}
.st-key-landing_hero h1 {{color: {c["hero_text"]}; font-size: clamp(2.5rem, 5vw, 4.3rem); font-weight: 700;
  line-height: 1; letter-spacing: -.045em; margin: 0 0 1.4rem; padding: 0;}}
.st-key-landing_hero h1 span {{display: block; text-wrap: balance;}}
.st-key-landing_hero p.pitch {{color: {c["hero_muted"]}; font-size: 1.12rem; line-height: 1.6; margin: 0 0 .6rem;
  max-width: 31em;}}
.st-key-landing_hero figure {{margin: 0;}}
.st-key-landing_hero figure img {{display: block; width: 100%; height: auto;}}
.st-key-landing_hero figcaption {{color: {c["hero_muted"]}; font-size: .88rem; line-height: 1.5; margin-top: .6rem;}}
.st-key-landing_hero .stButton button {{padding: .7rem 1.25rem; border: 1px solid {c["herd"]};
  background: transparent; color: {c["hero_text"]};}}
.st-key-landing_hero .stButton button:hover {{border-color: {c["glow"]};}}
.st-key-landing_hero .stButton button[kind="primary"] {{background: {c["glow"]}; border-color: {c["glow"]};
  color: #0a2b21;}}
.st-key-landing_hero .stButton button p {{font-weight: 600;}}
.st-key-landing_hero .stButton button:focus-visible {{outline: 3px solid {c["hero_text"]}; outline-offset: 2px;}}

/* Strategies as a ledger: one line each, ruled apart */
.st-key-landing_presets {{gap: 0;}}
[class*="st-key-preset_row"] {{border-top: 1px solid {c["line"]}; padding: 1.35rem 0;}}
.preset b {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.3rem; letter-spacing: -.02em;}}
.preset span, .count span, .picks span {{color: {c["muted"]}; display: block; line-height: 1.45;}}
.count b {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.9rem; line-height: 1.1;
  color: {c["accent"]}; font-variant-numeric: tabular-nums;}}
.picks b {{white-space: nowrap; font-weight: 600; font-size: 1.05rem; line-height: 1.9;}}

/* Bars, used for red flags and yearly returns */
.st-key-landing dl.bars {{display: grid; gap: 1.05rem; margin: 0; padding: 0;}}
.bars div {{display: grid; grid-template-columns: 1fr auto; gap: .35rem 1rem; line-height: 1.35;}}
.bars dt {{font-weight: 500;}}
.st-key-landing .bars dd {{margin: 0; font-weight: 600; font-variant-numeric: tabular-nums;}}
.bars i {{grid-column: 1 / -1; height: 9px; border-radius: 5px; background: {c["accent"]};}}
.bars .plain i {{background: {c["faded"]};}}
.source {{color: {c["muted"]}; font-size: .88rem; line-height: 1.5; margin: 1.3rem 0 0;}}

.st-key-landing_tools {{border-top: 1px solid {c["line"]}; padding-top: 2.4rem;}}
.st-key-landing_tools h3 {{font-size: 1.15rem; padding: 0; margin: 0 0 .3rem;}}
.st-key-landing_tools [data-testid="stPageLink"] p {{color: {c["accent"]}; font-weight: 600;}}
.st-key-landing_tools [data-testid="stPageLink"] a {{padding-left: 0;}}
.st-key-landing_tools .hint {{color: {c["muted"]}; font-size: .92rem; margin-top: -.9rem;}}

@media (max-width: 640px) {{
  .st-key-landing {{gap: 3.6rem;}}
  .st-key-landing_hero {{padding: 2rem 1.3rem; border-radius: 20px;}}
  [class*="st-key-preset_row"] [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap; gap: .9rem;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"] {{flex: 0 0 24%; min-width: 0; width: auto;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"]:first-child {{flex-basis: 100%;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"]:nth-child(3) {{flex: 0 0 auto; margin-right: auto;}}
  [class*="st-key-preset_row"] [data-testid="stColumn"]:last-child {{flex: 0 0 4.6rem;}}
}}
</style>
""")


# ---------------------------------------------------------------- opening

def example_portfolio(stocks, prices):
    """X-ray the example from the Portfolio tab. Returns (weights, risk, correlations), or None without fund data."""
    files = (portfolio_view.FUNDS_FILE, portfolio_view.FUND_HOLDINGS_FILE, portfolio_view.FUND_PRICES_FILE)
    try:
        funds, _, fund_prices = portfolio_view.load_funds(tuple(file.stat().st_mtime_ns for file in files))
    except FileNotFoundError:
        return None
    names = {**stocks.set_index("ticker")["company"].to_dict(), **funds["name"].to_dict()}
    prices = prices.join(fund_prices, how="inner")
    rows, _ = xray.parse_holdings(portfolio_view.EXAMPLE, names, "percent")
    weights, _, _ = xray.compute_weights(rows, prices.ffill().iloc[-1])
    returns = xray.aligned_returns(prices, weights.index)
    if len(returns.columns) < 3 or returns.empty:
        return None
    weights = weights[returns.columns]
    return weights, xray.measure_risk(weights, returns), returns.corr()


def keep_apart(spots, radius):
    """Nudge overlapping dots until they only touch, so that every name stays readable."""
    points, sizes = spots.to_numpy(copy=True), radius.reindex(spots.index).to_numpy()
    for _ in range(60):
        for a in range(len(points)):
            for b in range(a):
                gap = points[a] - points[b]
                distance = max(np.hypot(*gap), 1e-6)
                overlap = sizes[a] + sizes[b] - distance
                if overlap > 0:
                    points[a] += gap / distance * overlap / 2
                    points[b] -= gap / distance * overlap / 2
    return pd.DataFrame(points, index=spots.index, columns=spots.columns)


def holdings_picture(weights, corr, c, svg_image):
    """The holdings start evenly spread, then move to where their correlations put them."""
    width, height, edge = 560, 430, 62
    spots = xray.correlation_map(corr)
    spots = (spots - spots.min()) / (spots.max() - spots.min())
    spots = pd.DataFrame({
        "x": edge + spots["x"] * (width - 2 * edge), "y": edge + spots["y"] * (height - 2 * edge),
    })
    radius = 82 * np.sqrt(weights / weights.sum())
    spots = keep_apart(spots, radius)
    turn = np.linspace(-np.pi / 2, 1.5 * np.pi, len(spots), endpoint=False)
    start_x, start_y = width / 2 + 205 * np.cos(turn), height / 2 + 150 * np.sin(turn)

    lines = "".join(
        '<line x1="{:.0f}" y1="{:.0f}" x2="{:.0f}" y2="{:.0f}"/>'.format(
            *spots.loc[pair.ticker_a], *spots.loc[pair.ticker_b]
        )
        for pair in engine.flag_concentration_risk(corr, CORRELATION_LIMIT).itertuples()
    )
    dots = ""
    for ticker, x0, y0 in sorted(zip(spots.index, start_x, start_y), key=lambda item: -radius[item[0]]):
        x, y, r = *spots.loc[ticker], radius[ticker]
        inside = r > 22  # small dots carry their name underneath
        dots += (
            f'<g class="dot" style="--from: translate({x0 - x:.0f}px, {y0 - y:.0f}px)">'
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.0f}" fill="{c["glow"]}" '
            f'stroke="{c["hero"]}" stroke-width="2"/>'
            f'<text x="{x:.0f}" y="{y + (5 if inside else r + 16):.0f}" '
            f'fill="{"#0a2b21" if inside else c["hero_text"]}">{html.escape(ticker)}</text></g>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}"><style>'
        "@keyframes gather{from{transform:var(--from)}}@keyframes show{from{opacity:0}}"
        ".dot{animation:gather 1.8s .7s cubic-bezier(.6,0,.2,1) backwards}"
        ".links{animation:show .5s 2.4s backwards}"
        "@media (prefers-reduced-motion:reduce){.dot,.links{animation:none}}"
        "text{font:600 14px system-ui,sans-serif;text-anchor:middle}</style>"
        f'<g class="links" stroke="{c["glow"]}" stroke-width="3">{lines}</g>{dots}</svg>'
    )
    closest = engine.flag_concentration_risk(corr, -1.1).iloc[0]
    alt = (
        f"Map of {len(weights)} holdings: {', '.join(weights.index)}. "
        f"{closest.ticker_a} and {closest.ticker_b} sit closest together."
    )
    return (
        f"<figure>{svg_image(svg, alt)}<figcaption>Each dot is a holding, sized by its share of the money. "
        "The closer two sit, the more they rise and fall together.</figcaption></figure>"
    )


def draw_hero(stocks, prices, c, svg_image, open_screener):
    example = example_portfolio(stocks, prices)
    with st.container(key="landing_hero"):
        text, picture = st.columns([1.05, 1], gap="large", vertical_alignment="center")
        with text:
            if example:
                weights, risk, corr = example
                count = len(weights)
                word = NUMBER_WORDS[count] if count < len(NUMBER_WORDS) else str(count)
                headline = [f"You own {word} holdings.", f"They act like {risk['bets']:.1f}."]
                proof = "The mix shown is an example, measured over the past year."
            else:
                headline, proof = ["Find the stocks", "that stand apart."], ""
            st.html(
                f'<h1>{"".join(f"<span>{line}</span>" for line in headline)}</h1>'
                f'<p class="pitch">{BRAND} finds stocks that are strong on their own numbers, then shows you '
                f"which ones are secretly the same bet. {proof}</p>"
            )
            with st.container(horizontal=True):
                if st.button("Open the screener", type="primary", key="hero_open"):
                    open_screener()
                if st.button("X-ray my portfolio", key="hero_xray"):
                    open_screener("Portfolio X-ray")
        if example:
            with picture:
                st.html(holdings_picture(weights, corr, c, svg_image))
                if st.button("See this example in full", key="hero_example"):
                    portfolio_view.use_example()
                    open_screener("Portfolio X-ray")


# ---------------------------------------------------------------- what the tools find today

def draw_presets(stocks, prices, open_screener):
    with st.container():
        st.html(
            f"<h2>Start from a strategy</h2><p class='lead'>Each one has already been run on {len(stocks):,} US "
            f"stocks, with prices through {prices.index.max():%B %d, %Y}. Open one and change any rule.</p>"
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
                        open_screener(preset=name)


def bars(rows):
    """rows holds (label, value, text, highlighted). Bars are drawn to scale from zero."""
    largest = max((value for _, value, _, _ in rows), default=0)
    return '<dl class="bars">' + "".join(
        f'<div class="{"" if strong else "plain"}"><dt>{html.escape(label)}</dt><dd>{text}</dd>'
        f'<i style="width:{max(value / largest, 0.01) if largest > 0 else 0:.1%}"></i></div>'
        for label, value, text, strong in rows
    ) + "</dl>"


def draw_red_flags(open_screener):
    summary, flags = load_flags()
    if summary is None or flags.empty:
        return
    checked = int(summary["status"].ne("unavailable").sum())
    counts = flags.groupby("flag")["ticker"].nunique().sort_values(ascending=False)
    left, right = st.columns([1, 1.15], gap="large", vertical_alignment="center")
    with left:
        st.html(
            f"<h2>{flags['ticker'].nunique():,} companies have something to explain</h2>"
            f"<p class='lead'>A cheap stock can be cheap for a reason. {BRAND} reads the numbers {checked:,} "
            "companies filed with the SEC and looks for six warning signs. A flag is a question to look into, "
            "not proof that anything is wrong.</p>"
        )
        if st.button("See the red flags", key="flags_open"):
            open_screener("Red flags")
    with right:
        st.html(bars([(forensic.CHECKS[flag].title, n, f"{n}", True) for flag, n in counts.items()])
                + '<p class="source">Companies raising each flag. Some raise more than one.</p>')


def draw_backtest(open_screener):
    strategies = preset_rules()
    left, right = st.columns([1, 1.15], gap="large", vertical_alignment="center")
    with left:
        text = st.empty()
        text.html("<h2>We test our own strategies, and show the result</h2>")
        if st.button("Read the backtest", key="backtest_open"):
            open_screener("Backtest")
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
                (name.removesuffix(" (Default)"), value, f"{value:.1%}", name != backtest.BENCHMARK)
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


def draw_tools(screener_page, pages):
    with st.container(key="landing_tools"):
        for column, (group, tools) in zip(st.columns(len(TOOLS), gap="large"), TOOLS.items()):
            with column:
                st.html(f"<h3>{group}</h3>")
                for tab, hint in tools.items():
                    if tab in pages:
                        st.page_link(pages[tab], label=tab)
                    else:
                        st.page_link(screener_page, label=tab, query_params={"tab": tab})
                    st.html(f'<div class="hint">{hint}</div>')
        st.html(
            f'<p class="source">{BRAND} is free and needs no account. Market data comes from Yahoo Finance and '
            "company filings from the SEC, refreshed weekly. It can be late or wrong. Nothing here is investment "
            "advice.</p>"
        )


def draw_landing(stocks, prices, colors, brand_line, svg_image, screener_page, open_screener, pages):
    """Draw the page. open_screener(tab=None, preset=None) takes the visitor to the screener."""
    draw_style(colors)
    st.html(brand_line)
    with st.container(key="landing"):
        draw_hero(stocks, prices, colors, svg_image, open_screener)
        draw_presets(stocks, prices, open_screener)
        draw_red_flags(open_screener)
        tests = st.container()
        draw_tools(screener_page, pages)
    # Last, because its first run takes a few seconds and nothing else should wait for it.
    with tests:
        draw_backtest(open_screener)

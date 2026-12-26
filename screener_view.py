"""The Strategies page: pick a strategy, see how it would have done, adjust its rules, and look through what is left.

Only drawing happens here; the filters, scores and correlations are in screener_engine.py.
"""

import html
from typing import NamedTuple

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

import backtest_engine as backtest
import backtest_view
import blocks
import countries
import country_choice
import options_view
import option_strategies
import scan_engine
import scans_view
import screener_engine as engine
import site_chart
import stock_view
import strategy_test
import tables
import tool_data
from forensic_view import draw_red_flags, flag_labels
from look import svg_image
from settings import (
    CORRELATION_LIMIT, CORRELATION_STOCKS, DE_OFF, DEFAULT_PRESET, FUNDAMENTAL, GROWTH_OFF, KINDS, PE_OFF, PRESETS, ROE_OFF,
)
from usage import count_event

OPTIONS = "Options"  # the third kind of strategy, which picks no stocks
FLAG_STOCKS = 20  # how many of the top stocks the Red flags view opens with
CONTROL_KEYS = [key for key in PRESETS[DEFAULT_PRESET] if key not in ("about", "kind", "rank_by", "shortlist")]
WEIGHTS = {"w_val": "Value", "w_qual": "Quality", "w_growth": "Growth", "w_risk": "Low risk"}
VIEWS = ["Valuation", "Diversification", "Red flags"]
COLUMNS = ("Forward P/E", "Return on equity", "Operating margin", "Revenue growth")
PRICE_COLUMNS = ("6-month return", "1-year return", "Volatility", "Forward P/E")  # for the technical strategies
# What a strategy that goes by one figure ranks by: a short name, how to show it, and what it means.
FIGURES = {
    "fcfYield": ("Cash yield", "%.1f%%", "Free cash flow over a year as a share of what the whole company is worth. Higher is better"),
    "revenueGrowth": ("Sales growth", "%.0f%%", "Latest quarter against the same quarter a year earlier. Higher is better"),
    "halfTrend": ("Six-month trend", "%.0f%%", "How much the price rose over six months, leaving out the latest one, with dividends"),
    "yearTrend": ("Twelve-month trend", "%.0f%%", "How much the price rose over twelve months, leaving out the latest one, with dividends"),
    "smoothTrend": ("Smoothness", "%.1f", "The twelve-month trend divided by how much the price swings. Higher is a steadier climb"),
    "volatility": ("Volatility", "%.0f%%", "How much the price swings over a year. Lower is calmer"),
}
LISTED_TWINS = 3  # look-alikes named for each stock in the list


# ---------------------------------------------------------------- the visitor's choices
# They live in the session, so the Portfolio page and the stock pages use the same strategy.

def apply_preset():
    for key in CONTROL_KEYS:
        st.session_state[key] = PRESETS[st.session_state["preset"]][key]


def choose_preset():
    apply_preset()
    name = st.session_state["preset"].replace(" / ", " ").replace(" ", "-").lower()
    count_event(f"preset-{name}")


def choose_kind():
    """Open the best strategy of the kind that was picked, or the option strategies."""
    kind = st.session_state["strategy_kind"]
    if kind == OPTIONS:
        options_view.open_strategy()
        return
    for name in ("kind", options_view.PARAM):
        st.query_params.pop(name, None)
    st.session_state["preset"] = next(name for name, rules in PRESETS.items() if rules["kind"] == kind)
    choose_preset()


def start_with(preset):
    """Open a strategy as it comes, with no leftover sector or ticker choices."""
    st.session_state["sectors"] = st.session_state["tickers"] = []
    st.session_state["preset"] = preset
    choose_preset()


def reset_everything():
    st.session_state["preset"] = DEFAULT_PRESET
    st.session_state["sectors"] = []
    st.session_state["tickers"] = []
    apply_preset()


class Screen(NamedTuple):
    preset: str
    filters: dict
    weights: list
    universe: pd.DataFrame  # every stock, scored, best first
    ranked: pd.DataFrame  # those in the chosen sectors and tickers, in the strategy's own order
    passing: pd.DataFrame  # those that also pass every rule


def run_screen(stocks):
    """Score and filter every stock with the visitor's current choices."""
    state = st.session_state
    if "preset" not in state:
        reset_everything()
    for name in ("sectors", "tickers"):  # a visit that began at the option strategies has a preset and not these
        state.setdefault(name, [])
    filters = {
        "max_pe": None if state["max_pe"] == PE_OFF else state["max_pe"],
        "max_de": None if state["max_de"] == DE_OFF else state["max_de"],
        "min_roe": None if state["min_roe"] == ROE_OFF else state["min_roe"] / 100,
        "min_rev_growth": None if state["min_growth"] == GROWTH_OFF else state["min_growth"] / 100,
        "require_positive_fcf": state["fcf"],
        "sp500_only": state["sp500"] and country_choice.current() is countries.US, "core_only": not state["small"],
    }
    weights = [state[key] for key in WEIGHTS]
    ranked = universe = engine.compute_composite_score(stocks, *weights)
    rank_by, shortlist = PRESETS[state["preset"]]["rank_by"], PRESETS[state["preset"]]["shortlist"]
    if rank_by:
        ranked = engine.rank_by_figure(ranked, rank_by)
    if not state["small"]:
        ranked = ranked[engine.in_core(ranked)]
    if state["sectors"]:
        ranked = ranked[ranked["sector"].isin(state["sectors"])]
    if state["tickers"]:
        ranked = ranked[ranked["ticker"].isin(state["tickers"])]
    passing = engine.apply_hard_filters(ranked, **filters)
    if shortlist:
        figure, count = shortlist
        first = engine.rank_by_figure(passing, figure) if figure else engine.compute_composite_score(passing, *weights)
        passing = passing[passing["ticker"].isin(first["ticker"].head(count))]
    return Screen(state["preset"], filters, weights, universe, ranked, passing)


# ---------------------------------------------------------------- strategy and rules

def draw_style(c):
    st.html(f"""
<style>

/* Two big buttons for the kind of strategy */
.st-key-strategy_kind [role="radiogroup"], .st-key-strategy_kind [data-testid="stButtonGroup"] > div {{width: 100%;}}
.st-key-strategy_kind button {{flex: 1; min-height: 3rem;}}
.st-key-strategy_kind button p {{font-size: var(--text); font-weight: 500;}}

/* The best of each kind */
.best p {{margin: 0; line-height: 1.5; color: {c["muted"]};}}
.best .short {{margin-top: .5rem;}}
.best p b {{color: {c["ink"]}; font-weight: 500;}}
.best .about {{min-height: 4.5em;}}
.best .kind {{color: {c["accent"]}; font-weight: 600;}}
.best h3 {{font-size: var(--block-title); font-weight: 600; margin: .1rem 0 .3rem; padding: 0;}}
.best table {{width: 100%; margin: .8rem 0; border-collapse: collapse; font-size: var(--table); font-variant-numeric: tabular-nums;}}
.best td, .best th {{border: 0; border-bottom: 1px solid {c["line"]}; padding: .4rem 0 .4rem .7rem; text-align: right; white-space: nowrap; font-weight: 400; color: {c["muted"]};}}
.best td:first-child {{text-align: left; padding-left: 0; white-space: normal;}}
.best td b {{color: {c["ink"]}; font-weight: 600;}}

/* Who it suits: two panels side by side */
.suits {{display: grid; grid-template-columns: 1fr 1fr; gap: .8rem;}}
.suits section {{border: 1px solid {c["line"]}; border-radius: 14px; padding: 1.1rem 1.25rem;}}
.suits h3 {{font-size: var(--text); font-weight: 600; margin: 0 0 .5rem; padding: 0;}}
.suits dl {{margin: 0; padding: 0; display: grid; grid-template-columns: 1.15fr 1fr; gap: .45rem 1rem; line-height: 1.45;}}
.suits dt {{padding: 0; color: {c["muted"]}; font-weight: 400;}}
.suits dd {{margin: 0; font-weight: 500; text-align: right; font-variant-numeric: tabular-nums;}}
.suits p {{margin: .7rem 0 0; color: {c["muted"]}; line-height: 1.5;}}

/* Strategies as cards side by side. The whole card is clickable. */
.st-key-preset, .st-key-preset [data-testid="stRadio"] {{width: 100%;}}
.st-key-preset [role="radiogroup"] {{display: grid; grid-template-columns: repeat(12, 1fr); gap: .8rem; width: 100%;}}
.st-key-preset [role="radiogroup"] > div {{position: relative; border: 1px solid {c["edge"]}; border-radius: 14px;
  padding: .85rem 1rem; margin: 0; height: 100%; grid-column: span 3;}}
.st-key-preset [role="radiogroup"] > div:nth-child(-n+4) {{grid-column: span 4;}}
.st-key-preset [role="radiogroup"] > div:hover {{border-color: {c["faded"]};}}
.st-key-preset [role="radiogroup"] > div[data-selected] {{border-color: {c["accent"]}; background: {c["tint"]};}}
.st-key-preset [data-testid="stRadioOption"] {{position: static;}}
.st-key-preset [data-testid="stRadioOption"]::after {{content: ""; position: absolute; inset: 0; z-index: 1; cursor: pointer;}}
.st-key-preset [data-testid="stRadioOption"] p {{font-size: var(--text); font-weight: 600;}}
.st-key-preset [data-testid="stRadioCaption"] {{padding: 0; margin: .15rem 0 0;}}
.st-key-preset [data-testid="stRadioCaption"] p {{font-size: var(--table); line-height: 1.45;}}

/* The best of its kind comes first and takes the whole row */
.st-key-preset [role="radiogroup"] > div:first-child {{grid-column: 1 / -1; padding: 1.1rem 1.25rem; border-width: 2px;}}
.st-key-preset [role="radiogroup"] > div:first-child [data-testid="stRadioOption"] p {{font-size: var(--block-title);}}

/* The record: dark panel, then a row of years */
.record {{display: grid; grid-template-columns: 1.25fr 1fr; gap: 1.6rem 2.5rem; align-items: center; background: {c["hero"]};
  color: {c["hero_text"]}; border-radius: 18px; padding: 1.8rem 2rem;}}
.record h2 {{font-family: "Bricolage Grotesque", sans-serif; font-size: var(--page-title); font-weight: 700; line-height: 1.1;
  letter-spacing: -.03em; margin: 0 0 .7rem; padding: 0; color: {c["hero_text"]}; text-wrap: balance;}}
.record p {{color: {c["hero_muted"]}; line-height: 1.55; margin: 0; font-size: var(--text);}}
.record p b {{color: {c["hero_text"]}; font-weight: 500;}}
.race {{display: grid; gap: 1rem;}}
.race div {{display: grid; grid-template-columns: 1fr auto; gap: .35rem 1rem; font-size: var(--text);}}
.race b {{font-size: var(--block-title); font-weight: 700; font-variant-numeric: tabular-nums;}}
.race i {{grid-column: 1 / -1; height: 10px; border-radius: 5px; background: {c["herd"]};}}
.race .own i {{background: {c["glow"]};}}
.years {{display: grid; grid-template-columns: repeat(auto-fit, minmax(84px, 1fr)); gap: .5rem;}}
.years div {{border: 1px solid {c["line"]}; border-radius: 12px; padding: .6rem .5rem; text-align: center; line-height: 1.4;}}
.years .ahead {{background: {c["tint"]}; border-color: {c["accent"]};}}
.years span {{display: block; color: {c["muted"]}; font-size: var(--table);}}
.years b {{font-weight: 500; font-variant-numeric: tabular-nums;}}
.years .ahead b {{color: {c["accent"]};}}

/* Each rule shows its limit and opens to change it */
.st-key-rules {{gap: .5rem;}}
.st-key-rules button {{border-radius: 999px; min-height: 2.25rem; padding: .2rem .9rem;}}

.outcome h2 {{font-size: var(--block-title); font-weight: 600; line-height: 1.25;
  margin: 0 0 .4rem; padding: 0;}}
.outcome p {{color: {c["muted"]}; font-size: var(--text); line-height: 1.55; margin: 0; max-width: 46em;}}
.outcome p b {{color: {c["ink"]}; font-weight: 500;}}

@media (max-width: 1000px) {{
  .record {{grid-template-columns: 1fr; padding: 1.5rem 1.3rem;}}
  .st-key-preset [role="radiogroup"] > div:nth-child(n+2) {{grid-column: span 6;}}
  .suits {{grid-template-columns: 1fr;}}
  .best .about {{min-height: 0;}}
}}
@media (max-width: 640px) {{
  .st-key-strategy_kind button {{padding: 0 .2rem; min-width: 0;}}
  .st-key-strategy_kind button p {{font-size: var(--table);}}
  .st-key-preset [role="radiogroup"] > div:not(:first-child) [data-testid="stRadioCaption"] {{display: none;}}
  .st-key-preset [role="radiogroup"] {{gap: .5rem;}}
  .st-key-preset [role="radiogroup"] > div {{padding: .7rem .75rem;}}
}}
</style>
""")


def load_record():
    """The tests of every strategy, or None if they haven't been run on the visitor's market."""
    if not country_choice.current().tested_strategies:
        return None
    try:
        return backtest_view.load_results()
    except FileNotFoundError:
        return None


def draw_kinds(kind):
    st.session_state["strategy_kind"] = kind
    st.segmented_control(
        "Kind of strategy", [*KINDS, OPTIONS], key="strategy_kind", on_change=choose_kind, required=True, label_visibility="collapsed",
        width="stretch",
    )


def draw_strategies(record):
    kind = PRESETS[st.session_state["preset"]]["kind"]
    draw_kinds(kind)
    st.markdown(f"**{kind}.** {KINDS[kind]}")
    captions, names = [], [name for name, rules in PRESETS.items() if rules["kind"] == kind]
    for name in names:
        rules = PRESETS[name]
        text = tool_data.words(rules["about"])
        if record and name in record["metrics"].index:
            row, market = record["metrics"].loc[name], record["metrics"].loc[backtest.BENCHMARK, "cagr"]
            if row["passed"]:
                text += f" **Beat the S&P 500 in our test: {row['cagr']:.1%} a year against {market:.1%}.**"
            elif row["cagr"] > market:
                failed = len(strategy_test.CHECKS) - sum(bool(row[check]) for check in strategy_test.CHECKS)
                text += f" **{row['cagr']:.1%} a year in our test, but it failed {failed} of {len(strategy_test.CHECKS)} checks.**"
            else:
                text += f" **{row['cagr']:.1%} a year in our test, behind the S&P 500.**"
        captions.append(text)
    with tables.folded(f"See all {len(names)} {kind.lower()} strategies", open=record is None):
        st.radio(
            "Strategy", names, key="preset", on_change=choose_preset, horizontal=True,
            captions=captions, label_visibility="collapsed",
        )


# ---------------------------------------------------------------- how it would have done

def rules_changed():
    preset = PRESETS[st.session_state["preset"]]
    return any(st.session_state[key] != preset[key] for key in CONTROL_KEYS)


def draw_record(record, c):
    """What the chosen strategy would have earned next to the S&P 500, good or bad."""
    preset = st.session_state["preset"]
    if not record or preset not in record["metrics"].index:
        return
    values, name = record["values"], preset
    row, market = record["metrics"].loc[preset], record["metrics"].loc[backtest.BENCHMARK]
    start = backtest_view.STARTING_AMOUNT
    own, other = values[preset].iloc[-1] * start, values[backtest.BENCHMARK].iloc[-1] * start
    gap = (row["cagr"] - market["cagr"]) * 100
    if row["passed"]:
        finding = f"{name} beat the S&P 500"
    elif gap > 0:
        finding = f"{name} was ahead, but not reliably"
    else:
        finding = f"{name} fell behind the S&P 500"
    luck = (
        " The lead is small enough that luck could explain it." if gap > 0 and row["tStatVsSPY"] < backtest_view.LUCK_LIMIT
        else " The gap is small enough that luck could explain it." if gap <= 0 and row["tStatVsSPY"] > -backtest_view.LUCK_LIMIT else ""
    )
    first, last = values.index[0], values.index[-1]
    largest = max(own, other)
    race = "".join(
        f'<div class="{style}"><span>{html.escape(label)}</span><b>${amount:,.0f}</b><i style="width:{amount / largest:.1%}"></i></div>'
        for label, amount, style in ((name, own, "own"), (backtest_view.MARKET, other, ""))
    )
    years = backtest_view.years_ahead(values, preset)
    ahead = int((years[preset] > years[backtest.BENCHMARK]).sum())
    with blocks.block("record", "How it would have done", "Buying its top 20 stocks in the S&P 500 in equal amounts, and choosing again every quarter."):
        st.html(
            f'<section class="record"><div><h2>{html.escape(finding)}</h2><p><b>{row["cagr"]:.1%} a year</b> against '
            f'<b>{market["cagr"]:.1%}</b>, after trading costs and with dividends, from {first:%B %Y} to {last:%B %Y}. '
            f'Its worst fall was {-row["maxDrawdown"]:.0%}, against {-market["maxDrawdown"]:.0%}.{luck}</p></div>'
            f'<div class="race"><p>What ${start:,} became</p>{race}</div></section>'
        )
        growth = (values[[preset, backtest.BENCHMARK]] * start).set_axis([name, backtest_view.MARKET], axis=1)
        site_chart.lines(growth, c, "strategy_growth", height=360, digits=0, candles=True)
        st.caption(site_chart.CANDLES_NOTE)
        st.markdown(f"**Ahead of the S&P 500 in {ahead} of {len(years)} calendar years.**")
        with tables.folded("Year by year, and who it suits"):
            _draw_years_and_fit(values, preset, years, row, market)


def _draw_years_and_fit(values, preset, years, row, market):
    first, last = values.index[0], values.index[-1]
    st.markdown("Points ahead or behind in each year:")
    st.html('<div class="years">' + "".join(
        f'<div class="{"ahead" if points > 0 else ""}"><span>{year}</span><b>{points:+.1f}</b></div>'
        for year, points in ((year, (pair[preset] - pair[backtest.BENCHMARK]) * 100) for year, pair in years.iterrows())
    ) + "</div>")
    note = (
        f"{first.year} starts in {first:%B} and {last.year} runs to {last:%B} {last.day}. This is a test on past data, not a record of real trades, "
        "and past results don't predict future returns. Taxes are left out."
    )
    if rules_changed():
        note = "You changed the rules below. This record is for the strategy as it came. " + note
    st.caption(note)
    draw_suits(row, market)


def wait_words(row):
    """The longest time without a new lead over the S&P 500, such as "5.3 years"."""
    return f"{row['longestBehind'] / 12:.1f} years"


def best_of_each(metrics):
    """{kind: strategy}, the best by the rule in docs/strategy-test-rules-3.md, which a test holds settings.PRESETS to."""
    return {kind: next(name for name, rules in PRESETS.items() if rules["kind"] == kind and name in metrics.index) for kind in KINDS}


def draw_best(record):
    """The three strategies with the most evidence behind them, with what each one costs in patience."""
    if not record:
        return
    metrics, since = record["metrics"], record["values"].index[0]
    market, checks = metrics.loc[backtest.BENCHMARK], list(strategy_test.CHECKS)
    with blocks.block(
        "best", f"The best of the {len(record['holdings'])} strategies we tested",
        "One of each kind, chosen by rules we wrote down before testing. They can lose money, and each had years behind the S&P 500.",
    ):
        for column, (kind, name) in zip(st.columns(len(KINDS)), best_of_each(metrics).items()):
            row = metrics.loc[name]
            count = sum(bool(row[check]) for check in checks)
            facts = [
                (f"Return a year since {since.year}", f"{row['cagr']:.1%}", f"{market['cagr']:.1%}"),
                (f"Return a year, 2012–{since.year % 100}", f"{backtest_view.after_missing(row):.1%}", f"{market['earlyReturn']:.1%}"),
                ("Worst fall", f"{-row['longDrawdown']:.0%}", f"{-market['longDrawdown']:.0%}"),
            ]
            with column, st.container(border=True, key=f"best_{kind.lower()}", height="stretch"):
                detail = (
                    f'<table><tr><td></td><th>Strategy</th><th>S&amp;P 500</th></tr>'
                    + "".join(f"<tr><td>{label}</td><td><b>{own}</b></td><td>{other}</td></tr>" for label, own, other in facts)
                    + f'</table><p>Went up to <b>{wait_words(row)}</b> without getting further ahead of the S&amp;P 500. '
                    f'Passed <b>{"all " if count == len(checks) else ""}{count}{"" if count == len(checks) else f" of {len(checks)}"} checks</b>.</p>'
                )
                # Three full cards would fill three screens of a phone
                detail = tables.folded_words(f'<b>{row["cagr"]:.1%} a year</b> since {since.year}, S&amp;P 500 {market["cagr"]:.1%}', detail)
                st.html(f'<div class="best"><p class="kind">{kind}</p><h3>{html.escape(name)}</h3><p class="about">{html.escape(PRESETS[name]["about"])}</p>{detail}</div>')
                st.button(
                    "Showing below" if st.session_state["preset"] == name else "See its record and stocks", key=f"best_open_{kind.lower()}",
                    on_click=start_with, args=(name,), disabled=st.session_state["preset"] == name, width="stretch",
                )
        also = [name for name in record["holdings"] if metrics.loc[name, "passed"] and name not in PRESETS]
        more = "".join(f" {name} passed every check too: {backtest_view.about_strategy(name)[0].lower()}{backtest_view.about_strategy(name)[1:]}" for name in also)
        st.caption(
            f"A test on past data after trading costs, not real trades. Luck could explain every lead here, and past results don't predict future returns. "
            f"The 2012 to {since.year} figures are lowered to allow for companies missing from free data.{more}"
        )
        tool_data.link_to("Backtest", "See the checks and every result", ":material/arrow_forward:")


def draw_suits(row, market):
    """The same test in the terms each kind of investor plans with."""
    held, year = backtest_view.TOP_N, 4  # stocks owned, and times a year it chooses again
    swapped = round(row["turnover"] / year * held)
    lowest = backtest_view.STARTING_AMOUNT * (1 + row["maxDrawdown"])
    quick = row["turnover"] > 1

    def panel(title, facts, note):
        return f"<section><h3>{title}</h3><dl>" + "".join(
            f"<dt>{html.escape(label)}</dt><dd>{html.escape(value)}</dd>" for label, value in facts
        ) + f"</dl><p>{html.escape(note)}</p></section>"

    st.html('<div class="suits">' + panel("If you invest for yourself", [
        ("What you own", f"{held} stocks, {1 / held:.0%} in each"),
        ("How often you trade", "4 times a year"),
        ("Stocks swapped each time", f"About {swapped} of {held}"),
        ("Worst stretch for $10,000", f"Fell to ${lowest:,.0f}"),
        ("Longest wait to get further ahead", wait_words(row)),
    ], "The average holding is sold within a year, and US tax is usually higher on those gains. A retirement account such as an IRA avoids that."
       if quick else "The average holding stays for more than a year, which keeps taxes and costs down.")
    + panel("If you invest professionally", [
        ("Turnover a year", f"{row['turnover']:.0%}"),
        ("Volatility", f"{row['volatility']:.1%}, S&P 500 {market['volatility']:.1%}"),
        ("Sharpe ratio", f"{row['sharpe']:.2f}, S&P 500 {market['sharpe']:.2f}"),
        ("Three-year stretches ahead", f"{row['windowsAhead']:.0%}"),
        ("t-stat of the lead", f"{row['tStatVsSPY']:.1f}"),
    ], "A t-stat between -2 and 2 means luck could explain the gap.") + "</div>")


# ---------------------------------------------------------------- the rules

def universe_label():
    sectors, tickers = st.session_state["sectors"], st.session_state["tickers"]
    if not sectors:
        label = "All sectors"
    else:
        label = sectors[0] if len(sectors) == 1 else f"{len(sectors)} sectors"
    if st.session_state["sp500"] and country_choice.current() is countries.US:
        label = "S&P 500 only" if not sectors else f"S&P 500, {label}"
    elif st.session_state["small"]:
        label = "All companies" if not sectors else f"All companies, {label}"
    if tickers:
        label += f", {len(tickers)} {'ticker' if len(tickers) == 1 else 'tickers'}"
    return label


def draw_rules(stocks):
    state = st.session_state
    with st.container(horizontal=True, key="rules", vertical_alignment="center"):
        off = state["max_pe"] == PE_OFF
        with st.popover("Any P/E" if off else f"P/E up to {state['max_pe']}", key="rule_pe"):
            st.slider("Highest forward P/E", 5, PE_OFF, key="max_pe")
            st.caption(f"Price divided by next year's expected profit. Lower is cheaper. {PE_OFF} turns this off.")
        off = state["max_de"] == DE_OFF
        with st.popover("Any debt" if off else f"Debt up to {state['max_de']:.1f}x equity", key="rule_de"):
            st.slider("Highest debt to equity", 0.0, DE_OFF, step=0.1, format="%.1fx", key="max_de")
            st.caption(f"Borrowed money compared with what the owners have in the business. {DE_OFF:.0f}x turns this off.")
        off = state["min_roe"] == ROE_OFF
        with st.popover("Any return on equity" if off else f"Return on equity {state['min_roe']}%+", key="rule_roe"):
            st.slider("Lowest return on equity", ROE_OFF, 50, format="%d%%", key="min_roe")
            st.caption(f"Yearly profit as a share of the owners' money. Higher is better. {ROE_OFF}% turns this off.")
        off = state["min_growth"] == GROWTH_OFF
        with st.popover("Any growth" if off else f"Sales growth {state['min_growth']}%+", key="rule_growth"):
            st.slider("Lowest revenue growth", GROWTH_OFF, 50, format="%d%%", key="min_growth")
            st.caption(f"Latest quarter against the same quarter a year earlier. {GROWTH_OFF}% turns this off.")
        with st.popover("Positive cash flow" if state["fcf"] else "Any cash flow", key="rule_fcf"):
            st.toggle("Positive free cash flow only", key="fcf")
            st.caption("Cash left after running the business and paying for equipment.")
        with st.popover(universe_label(), key="rule_universe"):
            if country_choice.current() is countries.US:
                st.toggle("S&P 500 companies only", key="sp500")
            small = int((~engine.in_core(stocks)).sum())
            if small and not state["sp500"]:
                st.toggle(f"Include {small:,} smaller and foreign companies", key="small", help="Most trade less and have more gaps in their figures. No strategy here was tested on them.")
            st.multiselect("Sectors", sorted(stocks["sector"].unique()), key="sectors", placeholder="All sectors")
            st.multiselect(
                "Only these tickers", sorted(stocks["ticker"]), key="tickers", placeholder="Search ticker or company",
                format_func=tool_data.name_of(),
            )
        rank_by = PRESETS[state["preset"]]["rank_by"]
        if rank_by:
            with st.popover(f"Ranked by {FIGURES[rank_by][0].lower()}", key="rule_rank", icon=":material/sort:"):
                st.markdown(f"{FIGURES[rank_by][2]}.")
                shortlist = PRESETS[state["preset"]]["shortlist"]
                if shortlist:
                    st.markdown(f"Only the {shortlist[1]} stocks with the best {FIGURES[shortlist[0]][0].lower()} are ranked.")
                st.caption("This strategy goes by one figure. To mix several, pick a strategy with score weights, such as Balanced GARP.")
        else:
            with st.popover("Score weights", key="rule_weights", icon=":material/tune:"):
                shares = engine.normalize_weights(*(state[key] for key in WEIGHTS))
                for (key, name), share in zip(WEIGHTS.items(), shares):
                    st.slider(f"{name}: {share:.0%} of the score", 0, 100, key=key)
                st.caption("How much each strength counts. The shares always add up to 100%.")
        if rules_changed() or state["sectors"] or state["tickers"]:
            st.button("Undo my changes", on_click=undo_changes, type="tertiary")


def undo_changes():
    st.session_state["sectors"] = st.session_state["tickers"] = []
    apply_preset()


# ---------------------------------------------------------------- what the screen found

def pair_name(pair):
    return " and ".join(html.escape(countries.short(ticker)) for ticker in (pair.ticker_a, pair.ticker_b))


def draw_outcome(screen, pairs):
    """The result in a sentence or two, right above the list."""
    count, total = len(screen.passing), len(screen.ranked)
    if not count:
        return
    pe = screen.passing.loc[screen.passing["forwardPE"] > 0, "forwardPE"]
    roe = screen.passing["returnOnEquity"].dropna()
    detail = []
    if len(pe) and len(roe):
        detail.append(f"On average they trade at <b>{pe.mean():.1f} times</b> next year's profit and earn "
                      f"<b>{roe.mean():.0%}</b> on equity.")
    compared = min(CORRELATION_STOCKS, count)
    if compared > 1:
        if pairs.empty:
            detail.append(f"No two of the top {compared} move closely together.")
        else:
            closest = pairs.iloc[0]
            detail.append(
                f"In the top {compared}, <b>{pair_name(closest)}</b> "
                "move so alike that owning both is close to one bet."
            )
    st.html(
        f'<div class="outcome"><h2>{count:,} of {total:,} stocks {"passes" if count == 1 else "pass"}</h2>'
        f'<p>{" ".join(detail)}</p></div>'
    )


def describe_overlap(compared, pairs):
    """The headline and detail of the Diversification view."""
    if pairs.empty:
        return [f"Your top {compared}", "go their own way."], "No two of them rise and fall closely together."
    closest = pairs.iloc[0]
    count = len(pairs)
    return [f"{count} {'pair' if count == 1 else 'pairs'} in your top {compared}", f"{'moves' if count == 1 else 'move'} together."], (
        f"<b>{pair_name(closest)}</b> rise and fall together so often "
        "that owning both is close to making the same bet twice."
    )


def order_by_links(tickers, pairs):
    """Order the tickers so that linked ones sit next to each other."""
    links = {ticker: set() for ticker in tickers}
    for pair in pairs.itertuples():
        links[pair.ticker_a].add(pair.ticker_b)
        links[pair.ticker_b].add(pair.ticker_a)
    ordered = []

    def visit(ticker):
        if ticker not in ordered:
            ordered.append(ticker)
            for other in sorted(links[ticker], key=tickers.index):
                visit(other)

    for ticker in tickers:
        visit(ticker)
    return ordered


def herd_picture(scanned, passing, pairs, c):
    """Every scanned stock as a dot, with the top picks outside the herd and lines between look-alikes."""
    if len(passing) < 2 or len(scanned) < 50:
        return ""  # too few dots to say anything

    # A sunflower spiral packs the dots evenly. Sorting by ticker keeps each stock in one place.
    stocks = scanned.sort_values("ticker")
    index = np.arange(len(stocks))
    radius, angle = 108 * np.sqrt((index + 0.5) / max(len(stocks), 1)), index * 2.39996
    x, y = 122 + radius * np.cos(angle), 132 + radius * np.sin(angle)
    passes = stocks["ticker"].isin(passing["ticker"]).to_numpy()
    size = float(np.clip(108 / np.sqrt(max(len(stocks), 1)) * 1.15, 2.4, 9))

    def dots(chosen, color):
        # One path of zero-length round strokes is far lighter than a thousand circles.
        path = "".join(f"M{a:.0f} {b:.0f}h0" for a, b in zip(x[chosen], y[chosen]))
        return f'<path d="{path}" stroke="{color}" stroke-width="{size:.1f}" stroke-linecap="round"/>'

    top = order_by_links(passing["ticker"].head(CORRELATION_STOCKS).tolist(), pairs)
    turn = np.linspace(-np.pi / 2, 1.5 * np.pi, len(top), endpoint=False)
    spots = {t: (402 + 88 * np.cos(a), 132 + 88 * np.sin(a)) for t, a in zip(top, turn)}
    lines = "".join(
        '<line x1="{:.0f}" y1="{:.0f}" x2="{:.0f}" y2="{:.0f}"/>'.format(*spots[p.ticker_a], *spots[p.ticker_b])
        for p in pairs.itertuples()
    )
    names = ""
    for ticker, a in zip(top, turn):
        left, high = spots[ticker]
        names += f'<circle cx="{left:.0f}" cy="{high:.0f}" r="8" fill="{c["glow"]}"/>'
        anchor = "middle" if abs(np.cos(a)) < 0.2 else "start" if np.cos(a) > 0 else "end"
        names += (
            f'<text x="{left + 15 * np.cos(a):.0f}" y="{high + 19 * np.sin(a) + 4.5:.0f}" '
            f'text-anchor="{anchor}">{html.escape(countries.short(ticker))}</text>'
        )
    caption = f"Each dot is a stock, and green ones pass. On the right: the top {len(top)}."
    if len(pairs):
        caption += " A line joins two that move together."
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 560 264" fill="none">'
        f'{dots(~passes, c["herd"])}{dots(passes, c["glow"])}'
        f'<g stroke="{c["glow"]}" stroke-width="2.5" stroke-opacity=".75">{lines}</g>'
        f'<g fill="{c["hero_text"]}" font-size="13" font-weight="600" font-family="system-ui, sans-serif">{names}</g></svg>'
    )
    alt = f"{len(passing)} of {len(scanned)} stocks pass, and {len(pairs)} pairs of the top {len(top)} move together"
    return f"<figure>{svg_image(svg, alt)}<figcaption>{caption}</figcaption></figure>"



def find_twins(tickers, prices, most=None):
    """For each ticker, name the others in the list that it is highly correlated with, the closest first.

    most limits how many are named. The rest are counted.
    """
    matrix = engine.compute_correlation_matrix(prices, tickers)
    twins = {ticker: [] for ticker in tickers}
    for pair in engine.flag_concentration_risk(matrix, CORRELATION_LIMIT).itertuples():
        twins[pair.ticker_a].append(pair.ticker_b)
        twins[pair.ticker_b].append(pair.ticker_a)
    def named(others):
        return ", ".join(map(countries.short, others[:most])) + (f" and {len(others) - most} more" if most and len(others) > most else "")

    return [named(twins[ticker]) for ticker in tickers]


def notice(title, body):
    st.html(f'<div class="notice"><b>{html.escape(title)}</b> {body}</div>')


def build_shortlist(top, prices):
    """Every metric with units in the headers, used for the table and the CSV download."""
    country = country_choice.current()
    size, unit = scan_engine.company_unit(country), "$B" if country is countries.US else "₹ crore"
    table = pd.DataFrame({
        "Rank": range(1, len(top) + 1),
        "Ticker": top["ticker"].map(countries.short).to_numpy(),
        "Company": top["company"].to_numpy(),
        "Sector": top["sector"].to_numpy(),
        "Score": top["compositeScore"].to_numpy(),
        "Value": top["valueScore"].to_numpy(),
        "Quality": top["qualityScore"].to_numpy(),
        "Growth": top["growthScore"].to_numpy(),
        "Low risk": top["riskScore"].to_numpy(),
        "Forward P/E": top["forwardPE"].round(1).to_numpy(),
        "Trailing P/E": top["trailingPE"].round(1).to_numpy(),
        "PEG": top["pegRatio"].round(2).to_numpy(),
        "P/B": top["priceToBook"].round(1).to_numpy(),
        "Debt/Equity (x)": top["debtToEquity"].round(2).to_numpy(),
        "ROE (%)": (top["returnOnEquity"] * 100).round(1).to_numpy(),
        "Op. margin (%)": (top["operatingMargins"] * 100).round(1).to_numpy(),
        "Rev. growth (%)": (top["revenueGrowth"] * 100).round(1).to_numpy(),
        f"FCF ({unit})": (top["freeCashflow"] / size).round(2).to_numpy(),
        f"Market cap ({unit})": (top["marketCap"] / size).round(1).to_numpy(),
        "Beta": top["beta"].round(2).to_numpy(),
        "Div. yield (%)": (top["dividendYield"] * 100).round(2).to_numpy(),
        "Moves with": find_twins(top["ticker"].tolist(), prices),
    })
    flags = flag_labels(top["ticker"])
    if flags is not None:
        table["Red flags"] = flags
    return table


AUDIT_PROMPT = """\
The attached CSV is a stock shortlist from a quantitative screener. The figures come from Yahoo \
Finance and may be late or wrong.

For each of the top 5 stocks, use its latest 10-K and 10-Q to:
1. Confirm revenue growth, return on equity, debt and free cash flow. Point out any figure that differs.
2. Compare net income with operating cash flow over the last three years.
3. Explain anything in the "Red flags" column, then look for more: receivables or inventory growing faster than sales, unusual other income, \
share dilution, one-off gains, and changes of auditor or accounting policy.
4. Give the strongest argument against owning the stock.

Then look at the "Moves with" column and say which stocks amount to the same bet.
Cite the filing and section for every claim, and say so when you can't verify something."""



def label_positions(data, near_x, near_y):
    """Pick a side for each ticker label so that neighbors don't print over each other."""
    sides = ("top center", "middle right", "bottom center", "middle left")
    placed, positions = [], []
    for row in data.itertuples():
        neighbors = 0
        if row.label:
            neighbors = sum(
                abs(row.forwardPE - x) < near_x and abs(row.growth - y) < near_y for x, y in placed
            )
            placed.append((row.forwardPE, row.growth))
        positions.append(sides[neighbors % len(sides)])
    return positions


PASSES, FAILS = "Passes your filters", "Filtered out"


def draw_scatter(ranked, passing, filters, c):
    """Plot the whole universe, with passing stocks in the accent color and the rest in gray."""
    data = ranked[
        (ranked["forwardPE"] > 0) & ranked["revenueGrowth"].notna() & (ranked["marketCap"] > 0)
    ].copy()
    data["passes"] = data["ticker"].isin(passing["ticker"])
    if not data["passes"].any():
        st.info("None of the passing stocks has both a forward P/E and revenue growth to plot.")
        return

    data["growth"] = data["revenueGrowth"] * 100
    data["cap"] = data["marketCap"].map(stock_view.dollars)
    data["name"] = data["ticker"].map(countries.short)
    data["status"] = np.where(data["passes"], PASSES, FAILS)

    # Fit the axes to the bulk of the passing stocks so a few extreme ones can't flatten the chart.
    shown = data[data["passes"]]
    usual = min(shown["forwardPE"].max(), shown["forwardPE"].quantile(0.95) * 1.5)
    x_end = max(usual, filters["max_pe"] or 0) * (1.35 if filters["max_pe"] else 1.1)
    y_start = min(shown["growth"].min(), 0) - 8
    y_end = max(min(shown["growth"].max(), shown["growth"].quantile(0.9) * 2), 20) * 1.18
    inside = data["forwardPE"].le(x_end) & data["growth"].between(y_start, y_end)
    filtered_outside = int((~inside & ~data["passes"]).sum())
    passing_outside = data[~inside & data["passes"]].sort_values("compositeScore", ascending=False)
    data = data[inside].sort_values("growth", ascending=False)

    top_tickers = set(passing["ticker"].head(CORRELATION_STOCKS))
    data["label"] = data["name"].where(data["ticker"].isin(top_tickers), "")
    data["side"] = label_positions(data, x_end * 0.07, (y_end - y_start) * 0.07)

    figure = px.scatter(
        data, x="forwardPE", y="growth", size="marketCap", color="status", text="label",
        color_discrete_map={PASSES: c["accent"], FAILS: c["faded"]}, category_orders={"status": [FAILS, PASSES]},
        size_max=44, height=560,
        custom_data=["name", "company", "sector", "cap", "compositeScore", "side"],
        labels={"forwardPE": "Forward P/E", "growth": "Revenue growth (%)", "status": ""},
    )
    figure.update_traces(
        marker={"sizemin": 5, "opacity": 0.8, "line": {"width": 1.5, "color": c["surface"]}},
        hovertemplate=(
            "<b>%{customdata[0]}</b> %{customdata[1]}<br>%{customdata[2]}<br><br>Forward P/E %{x:.1f}<br>"
            "Revenue growth %{y:.1f}%<br>Market cap %{customdata[3]}<br>"
            "Score %{customdata[4]:.0f}<extra></extra>"
        ),
    )
    # With about a thousand filtered-out stocks, solid gray would bury the ones that pass.
    figure.update_traces(marker={"opacity": 0.35, "line": {"width": 0}}, selector={"name": FAILS})
    figure.for_each_trace(
        lambda trace: trace.update(textposition=[row[5] for row in trace.customdata])
    )

    if filters["max_pe"] is not None or filters["min_rev_growth"] is not None:
        figure.add_shape(
            type="rect", layer="below", x0=0, x1=filters["max_pe"] or x_end, y1=y_end,
            y0=y_start if filters["min_rev_growth"] is None else filters["min_rev_growth"] * 100,
            fillcolor=c["zone"], line_width=0,
            label={
                "text": "Inside your P/E and growth limits", "textposition": "top right",
                "font": {"color": c["muted"], "size": 12},
            },
        )
    figure.update_xaxes(range=[0, x_end], showgrid=False)
    figure.update_yaxes(range=[y_start, y_end], gridcolor=c["line"], zeroline=False)
    figure.update_layout(
        margin={"t": 40, "b": 10, "l": 10, "r": 10},
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom", "itemsizing": "constant"},
    )
    st.plotly_chart(figure)

    note = (
        "Higher and further left is better: faster growth at a lower price. Bubble size is market cap. "
        f"Labels mark the top {CORRELATION_STOCKS}."
    )
    if len(passing_outside):
        named = ", ".join(
            f"{stock.name} (P/E {stock.forwardPE:.1f}, growth {stock.growth:.0f}%)"
            for stock in passing_outside.head(5).itertuples()
        )
        more = len(passing_outside) - 5
        note += f" Passing but beyond the axes: {named}{f' and {more} more' if more > 0 else ''}."
    if filtered_outside:
        ending = "stock sits" if filtered_outside == 1 else "stocks sit"
        note += f" {filtered_outside} filtered-out {ending} beyond the axes."
    st.caption(note)


def draw_correlation(passing, matrix, pairs, c):
    """Heatmap of the top stocks, with a warning that names the pairs moving together."""
    if len(matrix) < 2:
        st.info("Correlation needs at least two passing stocks with price history. Loosen a filter.")
        return

    if pairs.empty:
        notice("No hidden overlap.", f"Every pair in the top {len(matrix)} is at or below {CORRELATION_LIMIT}.")
    else:
        listed = ", ".join(
            f"<b>{pair_name(pair)}</b> ({pair.correlation:.2f})"
            for pair in pairs.itertuples()
        )
        notice(
            "Concentration risk.",
            f"These pairs are above {CORRELATION_LIMIT}, so owning both adds less diversification "
            f"than it seems: {listed}.",
        )

    # Every stock matches itself perfectly, so the diagonal is left blank.
    cells = matrix.mask(np.eye(len(matrix), dtype=bool)).rename(index=countries.short, columns=countries.short)
    figure = px.imshow(
        cells, zmin=0, zmax=1, aspect="auto", height=540,
        color_continuous_scale=[c["surface"], c["heat"]], labels={"color": "Correlation"},
    )
    # The numbers are drawn by the browser, which also picks a color that shows on each cell. As annotations, 90 of them
    # took longer than the rest of the page.
    figure.update_traces(
        xgap=2, ygap=2, hoverongaps=False, hovertemplate="%{y} and %{x}: %{z:.2f}<extra></extra>",
        texttemplate="%{z:.2f}", textfont={"size": 9 if tables.on_phone() else 12},
    )
    if tables.on_phone():  # every cell holds its number, so the scale gives its room to them
        figure.update_layout(coloraxis_showscale=False)
    figure.update_xaxes(title=None, side="top", showgrid=False, ticks="")
    figure.update_yaxes(title=None, showgrid=False, ticks="")
    figure.update_layout(margin={"t": 30, "b": 10, "l": 10, "r": 10}, plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(figure)

    note = "Correlation of daily returns over one year. 1 means lockstep. Zero or below has no shading."
    missing = [t for t in passing["ticker"].head(CORRELATION_STOCKS) if t not in matrix.columns]
    if missing:
        note += " Too little price history to compare: " + ", ".join(map(countries.short, missing)) + "."
    st.caption(note)


def draw_list(passing, prices, preset):
    """The passing stocks with the Screener's filters and columns, best score first."""
    table = tool_data.scan_table()
    ranked = passing[passing["ticker"].isin(table.index)].set_index("ticker")
    place = pd.Series(range(1, len(ranked) + 1), index=ranked.index)
    text, number = st.column_config.TextColumn, st.column_config.NumberColumn
    lead = {
        "Rank": (place, number(width=60, help="Place by score. The strategy buys the top 20")),
        "Score": (ranked["compositeScore"], st.column_config.ProgressColumn(
            min_value=0, max_value=100, format="%.0f", width=120, color="primary", help="From 0 to 100. Higher is better",
        )),
    }
    rank_by, words = PRESETS[preset]["rank_by"], []
    score = "How the stock ranks on value, quality, growth and low risk, weighted as this strategy does, from 0 to 100. The BullArrow score on its own page weighs all four the same"
    if rank_by:
        name, pattern, meaning = FIGURES[rank_by]
        shown = ranked["rankedBy"] * (100 if "%%" in pattern else 1)
        lead[name] = (shown, number(format=pattern, width=130, help=meaning))
        words, score = [(name, meaning)], f"How the stock's {name.lower()} ranks against the most-traded stocks, from 0 to 100. Higher is better"
    columns = COLUMNS if PRESETS[preset]["kind"] == FUNDAMENTAL else PRICE_COLUMNS
    twins = pd.Series(find_twins(ranked.index.tolist(), prices, LISTED_TWINS), index=ranked.index)
    extra = {"Moves with": (twins, text(
        width=190, help=f"Stocks in this list whose daily returns correlate above {CORRELATION_LIMIT}. "
                        "Holding several of them is closer to one large position than to a diversified portfolio.",
    ))}
    flags = flag_labels(ranked.index.to_series())
    if flags is not None:
        extra = {"Red flags": (pd.Series(list(flags), index=ranked.index), text(
            width=150, help=tool_data.words("Accounting warning signs in the company's SEC filings. See Red flags below."),
        )), **extra}
    everyone = table if st.session_state["small"] else tool_data.core_table()
    scans_view.draw_found(
        everyone, table.loc[ranked.index], columns, "Score", False, "strategy", order=-place, lead=lead, extra=extra,
        words=[
            ("Score", score), *words,
            ("Red flags", "Warning signs in the company's own reports" + (" to the SEC" if country_choice.current().filings else "")),
            ("Moves with", "Stocks in this list that rise and fall on the same days, so owning both is close to one bet"),
        ],
    )
    with st.popover("Check the top 25 with AI", icon=":material/smart_toy:"):
        st.markdown("Download the top 25 with every figure, attach the file in Claude, Gemini or ChatGPT, then paste this prompt.")
        st.download_button(
            "Download the top 25", build_shortlist(passing.head(25), prices).to_csv(index=False).encode("utf-8"),
            file_name="shortlist.csv", mime="text/csv", icon=":material/download:", on_click=count_event, args=("export-csv",),
        )
        st.code(AUDIT_PROMPT, language=None, wrap_lines=True)


def draw_empty_state():
    st.info(
        "**No stocks pass these rules.** Raise the P/E or debt limit, lower the return on equity or growth limit, "
        "or clear the sector and ticker boxes.",
        icon=":material/search:",
    )
    st.button("Reset everything", on_click=reset_everything, type="primary")


def draw_closer(screen, prices, matrix, pairs, c, asked=False):
    """The list seen three other ways. asked says that the visitor came for one of them, so a phone shows it open."""
    passing = screen.passing
    with blocks.block("closer", "Look closer at this list", "Is the price fair, are the stocks really different, and does anything in the accounts look odd?"), tables.folded("Price, overlap and red flags", open=asked):
        # Bound to the address, so that a link can open a view.
        valuation, diversification, flags = st.tabs(VIEWS, key="tab", bind="query-params")
        with valuation:
            draw_scatter(screen.ranked, passing, screen.filters, c)
        with diversification:
            compared = min(CORRELATION_STOCKS, len(passing))
            if len(matrix) > 1:
                finding, detail = describe_overlap(compared, pairs)
                lines = "".join(f"<span>{html.escape(line)}</span>" for line in finding)
                st.html(
                    f'<section class="hero"><div class="hero-text"><h2 class="finding">{lines}</h2><p>{detail}</p></div>'
                    f"{herd_picture(screen.ranked, passing, pairs, c)}</section>"
                )
            draw_correlation(passing, matrix, pairs, c)
        with flags:
            draw_red_flags(passing, FLAG_STOCKS)


def draw_screener(stocks, prices, c):
    draw_style(c)
    scans_view.draw_style(c)
    if st.query_params.get("kind") == "options":
        options_view.draw_style(c)
        key = st.query_params.get(options_view.PARAM)
        if key in option_strategies.STRATEGIES:
            options_view.draw_strategy(key, c)
            return
        with blocks.block("intro"):
            tool_data.page_title("Strategies", "Option strategies, each explained in a few words with a small example.")
            draw_kinds(OPTIONS)
        options_view.draw_list(c)
        return
    with st.container(key="screener"):
        screen, record, country = run_screen(stocks), load_record(), country_choice.current()
        # A link that names a view of the list came for that view, so it is shown before the rest.
        if "view_first" not in st.session_state:
            st.session_state["view_first"] = st.query_params.get("tab") in VIEWS
        with blocks.block("intro"):
            tool_data.page_title(
                "Strategies", f"A strategy checks {len(screen.ranked):,} stocks against a few rules and puts the best first. "
                + ("Start with one of the best three, or pick another. See how it would have done, then look through its stocks." if country.tested_strategies
                   else f"Pick a kind, then a strategy. We tested these rules on US stocks only, so they have no track record for {country.name}."),
            )
            backtest_view.draw_tabs("Strategies")
        draw_best(record)
        with blocks.block("kinds", "Every strategy we offer"):
            draw_strategies(record)
        passing = screen.passing
        top = passing["ticker"].head(CORRELATION_STOCKS).tolist()
        matrix = engine.compute_correlation_matrix(prices, top)
        pairs = engine.flag_concentration_risk(matrix, CORRELATION_LIMIT)
        first = st.session_state["view_first"] and not passing.empty
        if first:
            draw_closer(screen, prices, matrix, pairs, c, asked=True)
        draw_record(record, c)
        with blocks.block("rules", "Rules a stock must meet", "Click a rule to change it. The list below follows."):
            draw_rules(stocks)
            if passing.empty:
                draw_empty_state()
                return
            draw_outcome(screen, pairs)
        with blocks.block("stocks", "The stocks", f"The strategy buys the first {backtest_view.TOP_N}. Click a ticker or a name to open that stock's page."):
            draw_list(passing, prices, screen.preset)
        if not first:
            draw_closer(screen, prices, matrix, pairs, c)
        st.caption(
            f"Prices through {prices.index.max():%B %d, %Y}. Scores compare each stock with the {int(engine.in_core(stocks).sum()):,} in the big indexes or among the most traded."
        )

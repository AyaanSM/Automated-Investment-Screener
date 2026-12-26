"""The returns side of the Compare page: stocks and funds against a benchmark, and an index built from them."""

import pandas as pd
import streamlit as st

import blocks
import countries
import country_choice
import indian_markets
import price_signals as signals
import site_chart
import tables
import tool_data as data
from compare_view import draw_tabs

MOST = 10
STARTS = {"us": {"AAPL": None, "MSFT": None, "GOOGL": None}, "in": {"TCS.NS": None, "TITAN.NS": None, "RELIANCE.NS": None}}
PERIODS = {"3 months": 3, "6 months": 6, "1 year": 12, "3 years": 36, "5 years": 60, "10 years": 120, "20 years": 240}
INDEX_NAME = "Your index"
EQUAL, SIZE, OWN = "Same amount in each", "By company size", "My own weights"
BENCHMARKS = {"us": {
    "SPY": "S&P 500 (SPY)", "QQQ": "Nasdaq-100 (QQQ)", "DIA": "Dow 30 (DIA)", "IWM": "Small companies (IWM)",
    "VTI": "Whole US market (VTI)", "VT": "Whole world (VT)", "AGG": "US bonds (AGG)", "GLD": "Gold (GLD)",
}, "in": {"NIFTYBEES.NS": "Nifty 50 (NIFTYBEES)", "GOLDBEES.NS": "Gold (GOLDBEES)"}}


def read_holdings(text, known):
    """{ticker: weight or None} from an address such as NVDA:40,AMD:60. Anything unusable is skipped."""
    out = {}
    for part in text.upper().split(","):
        ticker, _, weight = part.strip().partition(":")
        if ticker in known and ticker not in out:
            try:
                number = float(weight)
            except ValueError:
                number = None
            out[ticker] = number if number is not None and 0 < number <= 1000 else None
    return dict(list(out.items())[:MOST])


def write_holdings(tickers, weights=None):
    return ",".join(f"{t}:{weights[t]:g}" if weights else t for t in tickers)


def price_window(names, period, load=data.load_bars):
    """Daily closes of the names, dividends included, for the chosen stretch up to the last close."""
    closes = {name: load(name) for name in dict.fromkeys(names)}
    table = pd.DataFrame({name: bars["close"] for name, bars in closes.items() if len(bars)})
    return table[table.index >= table.index[-1] - pd.DateOffset(months=PERIODS[period])] if len(table) else table


def draw_lines(values, focus, benchmark, colors):
    """The main line first, then the benchmark, then the rest."""
    order = dict.fromkeys([focus, benchmark, *values])
    site_chart.lines(values[list(order)].rename(columns=countries.short), colors, "return_lines", height=440, candles=True)
    st.caption(site_chart.CANDLES_NOTE)


def own_weights(tickers):
    """The table where people type weights. Returns {ticker: percent}, or None while it can't be used."""
    saved = st.session_state["return_weights"]
    even = round(100 / len(tickers), 1)
    start = pd.DataFrame({"Holding": tickers, "Weight": [saved.get(t) or even for t in tickers]})
    # The key names the holdings, so adding one starts a fresh table instead of shifting old edits.
    edited = st.data_editor(
        start, hide_index=True, disabled=["Holding"], key="weights_" + "_".join(tickers), row_height=36, width=320,
        column_config={"Weight": st.column_config.NumberColumn(min_value=0.0, max_value=1000.0, format="%.1f%%", required=True)},
    )
    weights = {t: float(w) for t, w in zip(edited["Holding"], edited["Weight"]) if pd.notna(w) and w > 0}
    total = sum(weights.values())
    if not weights:
        st.info("Give at least one holding a weight above zero.")
        return None
    if abs(total - 100) > 0.5:
        st.caption(f"These add up to {total:.0f}%, so they're scaled to 100%.")
    return weights


def draw_years(names, benchmark, focus, weights):
    stocks, funds = data.load("monthly"), data.load("fund_monthly")
    monthly = stocks.join(funds.drop(columns=[c for c in funds if c in stocks]), how="left") if len(funds) else stocks
    chosen = monthly[[name for name in dict.fromkeys([*names, benchmark]) if name in monthly]]
    years = signals.yearly_table(chosen)
    if weights:
        held = [t for t in weights if t in years]
        share = pd.Series(weights)[held] / sum(weights[t] for t in held)
        years.insert(0, INDEX_NAME, (years[held] * share).sum(axis=1, skipna=False))
    years = years.iloc[::-1].dropna(how="all")
    current = monthly.index[-1]
    years.index = [f"{year} so far" if year == current.year and current.month < 12 else str(year) for year in years.index]
    tables.draw(
        (years * 100).rename(columns=countries.short).rename_axis("Year").reset_index(), hide_index=True, row_height=36, placeholder="n/a",
        column_config={name: st.column_config.NumberColumn(format="%+.1f%%") for name in years.columns.map(countries.short)},
    )
    note = f"Through {current:%B %Y}, dividends included."
    if weights:
        note += f" {INDEX_NAME} goes back to its weights at the start of each year here, unlike in the chart, so the two differ a little."
    st.caption(note)


def draw_returns_page(colors):
    table, funds = data.scan_table(), data.load("fund_list")
    names = {**table["company"].to_dict(), **(dict(zip(funds["ticker"], funds["name"])) if len(funds) else indian_markets.FUNDS)}
    country, kept = country_choice.current(), country_choice.stored("kept_returns")
    benchmarks = BENCHMARKS[country.code]
    if st.session_state.get("return_benchmark", country.benchmark) not in benchmarks:  # picked in another country
        for key in ("return_picks", "return_benchmark"):
            st.session_state.pop(key, None)
    if "return_picks" not in st.session_state:
        asked = read_holdings(st.query_params.get("hold", ""), names)
        chosen = asked or st.session_state.get(kept, STARTS[country.code])
        st.session_state["return_picks"] = [t for t in chosen if t in names]
        st.session_state["return_weights"] = {t: w for t, w in chosen.items() if w}
        if asked and any(asked.values()):
            st.session_state["return_method"] = OWN
        wanted = st.query_params.get("against", country.benchmark).upper()
        st.session_state["return_benchmark"] = wanted if wanted in benchmarks else country.benchmark
    st.session_state.setdefault("return_method", EQUAL)

    with blocks.block("intro"):
        data.page_title("Compare", "Did your picks beat the market? Compare them, or weigh them into your own index.")
        draw_tabs("Returns", st.session_state["return_picks"])
        pick_box, against_box = st.columns([3, 1.3])
        tickers = pick_box.multiselect(
            "Stocks and funds", sorted(names), select_all=False, key="return_picks", max_selections=MOST,
            format_func=lambda t: f"{countries.short(t)}, {names[t]}", placeholder="Search ticker or name",
        )
        benchmark = against_box.selectbox("Compare with", list(benchmarks), key="return_benchmark", format_func=benchmarks.get)
        period = st.segmented_control("Period", list(PERIODS), default="1 year", required=True, key="return_period", label_visibility="collapsed")
    if not tickers:
        st.info("Pick at least one stock or fund to start.")
        return
    prices = price_window([*tickers, benchmark], period)
    long_enough = [t for t in prices if prices[t].notna().sum() >= 0.9 * len(prices) and prices[t].iloc[:3].notna().any()]
    held = [t for t in tickers if t in long_enough]
    left_out = [t for t in tickers if t not in long_enough]
    if left_out:
        st.caption(f"Not trading for the whole period, so left out: {', '.join(map(countries.short, left_out))}.")
    if not held or benchmark not in long_enough:
        st.info("These don't have prices for the whole period. Pick a shorter one.")
        return
    values = signals.growth_of_100(prices[long_enough])

    weights, method = None, st.session_state["return_method"]
    if len(tickers) > 1:
        with st.expander(f"{INDEX_NAME}: {method[0].lower() + method[1:]}", icon=":material/tune:"):
            method = st.segmented_control("Weights", [EQUAL, SIZE, OWN], required=True, key="return_method", label_visibility="collapsed")
            if method == OWN:
                weights = own_weights(tickers)
            elif method == SIZE:
                sizes = table["marketCap"].reindex(tickers).dropna()
                weights = (sizes / sizes.sum() * 100).to_dict()
                if len(sizes) < len(tickers):
                    st.caption("Funds have no company size, so they're left out of the index.")
            else:
                weights = dict.fromkeys(tickers, 100 / len(tickers))
    st.session_state[kept] = {t: (weights or {}).get(t) if method == OWN else None for t in tickers}
    own = weights if method == OWN and weights and set(weights) == set(tickers) else None
    st.query_params["hold"] = write_holdings(tickers, own)
    st.query_params["against"] = benchmark
    usable = pd.Series({t: w for t, w in (weights or {}).items() if t in held}, dtype=float)
    if len(usable) > 1:
        values[INDEX_NAME] = signals.build_index(prices[long_enough].loc[values.index], usable)

    choices = [name for name in values if name != benchmark] or [benchmark]
    default = INDEX_NAME if INDEX_NAME in choices else choices[0]
    results = signals.performance(values)
    gap = results["return"] - results.at[benchmark, "return"]
    result = blocks.block("result")
    if default != benchmark:
        sign = country.sign.replace("$", "\\$")
        verb = "beat" if gap[default] > 0 else "trailed"
        result.markdown(f"**{countries.short(default)} {verb} {countries.short(benchmark)} by {abs(gap[default]) * 100:,.1f} percentage points.** {sign}100 became {sign}{values[default].iloc[-1]:,.0f}, against {sign}{values[benchmark].iloc[-1]:,.0f}.")
    with result:
        draw_lines(values, default, benchmark, colors)

    with blocks.block("numbers", "The numbers", "What each one returned, and how rough the ride was."):
        number, against = st.column_config.NumberColumn, f"Against {countries.short(benchmark)}"
        shown = pd.DataFrame({
            "Name": results.index.map(countries.short), "Return": results["return"] * 100, against: gap * 100,
            "Yearly swings": results["volatility"] * 100, "Worst fall": results["worstFall"] * 100,
        }).sort_values("Return", ascending=False)
        tables.draw(shown, hide_index=True, row_height=36, column_config={
            "Return": number(format="%+.1f%%", help="Over the whole period, dividends included"),
            against: number(format="%+.1f%%", help="Percentage points ahead or behind"),
            "Yearly swings": number(format="%.1f%%", help="Volatility per year"),
            "Worst fall": number(format="%.1f%%", help="Largest drop from a peak within the period"),
        })
        blocks.words([
            ("Return", "How much the value rose or fell, with dividends"), ("Yearly swings", blocks.explain("Volatility")),
            ("Worst fall", "The largest drop from a high point"), ("Your index", "Your picks held together, as if they were one fund"),
        ])
    with st.expander("Year by year", icon=":material/calendar_month:"):
        draw_years(tickers, benchmark, default, dict(usable) if len(usable) > 1 else None)
    note = "The index buys on the first day and never trades again. " if INDEX_NAME in values else ""
    if method == SIZE:
        note += "It uses today's company sizes, which favors past winners. "
    st.caption(note + "You picked these knowing how they did, so beating the market here proves little. This page's address keeps your list.")

"""The Returns page: stocks and funds against a benchmark, and an index built from them."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import price_signals as signals
import tool_data as data

MOST = 10
START = {"AAPL": None, "MSFT": None, "GOOGL": None}
DAILY = {"3 months": signals.QUARTER, "6 months": signals.HALF, "1 year": signals.YEAR}
MONTHLY = {"3 years": 3, "5 years": 5, "10 years": 10}
INDEX_NAME = "Your index"
EQUAL, SIZE, OWN = "Same amount in each", "By company size", "My own weights"
BENCHMARKS = {
    "SPY": "S&P 500 (SPY)", "QQQ": "Nasdaq-100 (QQQ)", "DIA": "Dow 30 (DIA)", "IWM": "Small companies (IWM)",
    "VTI": "Whole US market (VTI)", "VT": "Whole world (VT)", "AGG": "US bonds (AGG)", "GLD": "Gold (GLD)",
}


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


@st.cache_data(show_spinner=False)
def _joined(modified):
    stocks, funds = data.load("prices"), data.load("funds")
    months, fund_months = data.load("monthly"), data.load("fund_monthly")
    daily = stocks.join(funds, how="inner", rsuffix="_fund")
    monthly = months.join(fund_months.drop(columns=[c for c in fund_months if c in months]), how="left") if len(fund_months) else months
    return daily, monthly


def price_window(names, period):
    """(prices of the names, periods per year) for the chosen stretch."""
    daily, monthly = _joined(tuple(data._modified(n) for n in ("prices", "funds", "monthly", "fund_monthly")))
    source, rows, per_year = (daily, DAILY[period] + 1, signals.YEAR) if period in DAILY else (monthly, 12 * MONTHLY[period] + 1, 12)
    return source[[name for name in dict.fromkeys(names) if name in source]].iloc[-rows:], per_year


def draw_lines(values, focus, benchmark, colors):
    """One line in the accent color, the benchmark dotted, the rest gray. Every line is named at its end."""
    figure = go.Figure()
    order = [name for name in values if name not in (focus, benchmark)] + [benchmark, focus]
    for name in dict.fromkeys(order):
        color = colors["accent"] if name == focus else colors["ink"] if name == benchmark else colors["faded"]
        figure.add_scatter(
            x=values.index, y=values[name], name=name, mode="lines", hovertemplate="%{y:.0f}",
            line={"width": 3 if name == focus else 2, "color": color, "dash": "dot" if name == benchmark else "solid"},
        )
    data.plain_layout(figure, colors, 420)
    low, high = values.min().min(), values.max().max()
    gap, place = (high - low) * 0.055, None
    for name, end in values.iloc[-1].sort_values().items():
        place = end if place is None else max(end, place + gap)  # keeps close names apart
        figure.add_annotation(
            x=1.005, xref="paper", y=place, text=f"<b>{name}</b>" if name == focus else name, showarrow=False, xanchor="left",
            font={"size": 12, "color": colors["ink"] if name in (focus, benchmark) else colors["muted"]},
        )
    figure.update_layout(showlegend=False, margin={"r": 84, "t": 12, "b": 10, "l": 10})
    figure.update_yaxes(range=[low - gap, max(high, place) + gap])
    st.plotly_chart(figure, key="return_lines")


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
    _, monthly = _joined(tuple(data._modified(n) for n in ("prices", "funds", "monthly", "fund_monthly")))
    chosen = monthly[[name for name in dict.fromkeys([*names, benchmark]) if name in monthly]]
    years = signals.yearly_table(chosen)
    if weights:
        held = [t for t in weights if t in years]
        share = pd.Series(weights)[held] / sum(weights[t] for t in held)
        years.insert(0, INDEX_NAME, (years[held] * share).sum(axis=1, skipna=False))
    years = years.iloc[::-1].dropna(how="all")
    current = monthly.index[-1]
    years.index = [f"{year} so far" if year == current.year and current.month < 12 else str(year) for year in years.index]
    st.dataframe(
        (years * 100).rename_axis("Year").reset_index(), hide_index=True, row_height=36, placeholder="n/a",
        column_config={name: st.column_config.NumberColumn(format="%+.1f%%") for name in years},
    )
    note = f"Through {current:%B %Y}, dividends included."
    if weights:
        note += f" {INDEX_NAME} goes back to its weights at the start of each year here, unlike in the chart, so the two differ a little."
    st.caption(note)


def draw_returns_page(colors):
    table, funds = data.scan_table(), data.load("fund_list")
    names = {**table["company"].to_dict(), **dict(zip(funds["ticker"], funds["name"]))}
    if "return_picks" not in st.session_state:
        asked = read_holdings(st.query_params.get("hold", ""), names)
        chosen = asked or st.session_state.get("kept_returns", START)
        st.session_state["return_picks"] = [t for t in chosen if t in names]
        st.session_state["return_weights"] = {t: w for t, w in chosen.items() if w}
        if asked and any(asked.values()):
            st.session_state["return_method"] = OWN
        wanted = st.query_params.get("against", "SPY").upper()
        st.session_state["return_benchmark"] = wanted if wanted in BENCHMARKS else "SPY"
    st.session_state.setdefault("return_method", EQUAL)

    with blocks.block("intro"):
        data.page_title("Returns", "Did your picks beat the market? Compare them, or weigh them into your own index.")
        pick_box, against_box = st.columns([3, 1.3])
        tickers = pick_box.multiselect(
            "Stocks and funds", sorted(names), select_all=False, key="return_picks", max_selections=MOST,
            format_func=lambda t: f"{t}, {names[t]}", placeholder="Search ticker or name",
        )
        benchmark = against_box.selectbox("Compare with", list(BENCHMARKS), key="return_benchmark", format_func=BENCHMARKS.get)
        period = st.segmented_control("Period", [*DAILY, *MONTHLY], default="1 year", required=True, key="return_period", label_visibility="collapsed")
    if not tickers:
        st.info("Pick at least one stock or fund to start.")
        return
    prices, per_year = price_window([*tickers, benchmark], period)
    long_enough = [t for t in prices if prices[t].notna().sum() >= 0.9 * len(prices) and prices[t].iloc[:3].notna().any()]
    held = [t for t in tickers if t in long_enough]
    left_out = [t for t in tickers if t not in long_enough]
    if left_out:
        st.caption(f"Not trading for the whole period, so left out: {', '.join(left_out)}.")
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
    st.session_state["kept_returns"] = {t: (weights or {}).get(t) if method == OWN else None for t in tickers}
    own = weights if method == OWN and weights and set(weights) == set(tickers) else None
    st.query_params["hold"] = write_holdings(tickers, own)
    st.query_params["against"] = benchmark
    usable = pd.Series({t: w for t, w in (weights or {}).items() if t in held}, dtype=float)
    if len(usable) > 1:
        values[INDEX_NAME] = signals.build_index(prices[long_enough].loc[values.index], usable)

    choices = [name for name in values if name != benchmark] or [benchmark]
    default = INDEX_NAME if INDEX_NAME in choices else choices[0]
    results = signals.performance(values, per_year)
    gap = results["return"] - results.at[benchmark, "return"]
    result = blocks.block("result")
    if default != benchmark:
        verb = "beat" if gap[default] > 0 else "trailed"
        result.markdown(f"**{default} {verb} {benchmark} by {abs(gap[default]) * 100:,.1f} percentage points.** \\$100 became \\${values[default].iloc[-1]:,.0f}, against \\${values[benchmark].iloc[-1]:,.0f}.")
    with result:
        draw_lines(values, default, benchmark, colors)

    with blocks.block("numbers", "The numbers", "What each one returned, and how rough the ride was."):
        number = st.column_config.NumberColumn
        shown = pd.DataFrame({
            "Name": results.index, "Return": results["return"] * 100, f"Against {benchmark}": gap * 100,
            "Yearly swings": results["volatility"] * 100, "Worst fall": results["worstFall"] * 100,
        }).sort_values("Return", ascending=False)
        st.dataframe(shown, hide_index=True, row_height=36, column_config={
            "Return": number(format="%+.1f%%", help="Over the whole period, dividends included"),
            f"Against {benchmark}": number(format="%+.1f%%", help="Percentage points ahead or behind"),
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
    if period in MONTHLY:
        note += "Longer periods use month-end prices, so the worst fall misses drops within a month. "
    st.caption(note + "You picked these knowing how they did, so beating the market here proves little. This page's address keeps your list.")

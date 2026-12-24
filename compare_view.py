"""The Compare page: stocks side by side, their returns against SPY, and an index built from them."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import price_signals as signals
import scan_engine as scans
import tool_data as data

MOST = 10
START = ["AAPL", "MSFT", "GOOGL"]
DAILY = {"3 months": signals.QUARTER, "6 months": signals.HALF, "1 year": signals.YEAR}
MONTHLY = {"3 years": 3, "5 years": 5, "10 years": 10}
INDEX_NAME = "Your index"
# Metric: whether lower is better. None means neither, so nothing is marked.
SECTIONS = {
    "Valuation": {"Market cap": None, "Forward P/E": True, "P/E": True, "PEG": True, "Price to book": True,
                  "Price to sales": True, "EV to EBITDA": True, "Free cash flow yield": False, "Dividend yield": False},
    "Profitability": {"Return on equity": False, "ROCE": False, "Gross margin": False, "Operating margin": False,
                      "Net margin": False, "Piotroski score": False},
    "Growth": {"Revenue growth": False, "Profit growth": False, "3-year sales growth": False, "5-year sales growth": False,
               "10-year sales growth": False, "5-year profit growth": False},
    "Finances": {"Debt to equity": True, "Current ratio": False, "1-year debt change": True, "3-year share change": True, "Red flags": True},
    "Performance": {"1-month return": False, "3-month return": False, "1-year return": False, "5-year return": False,
                    "Below 52-week high": True, "Strength": False, "Volatility": True, "Beta": None},
    "Owners": {"Insider ownership": None, "Institutional ownership": None, "Short interest": True},
}
MULTIPLES = {"Forward P/E", "P/E", "PEG", "Price to book", "Price to sales", "EV to EBITDA", "Debt to equity"}


def closest_peers(table, ticker, count):
    """The stocks in the same industry nearest in size, falling back to the sector for a rare industry."""
    stock = table.loc[ticker]
    peers = table[table["industry"].eq(stock["industry"])] if pd.notna(stock.get("industry")) else table.iloc[0:0]
    if len(peers) <= 2:
        peers = table[table["sector"].eq(stock["sector"])]
    ratio = (peers["marketCap"] / stock["marketCap"]).drop(ticker)
    return ratio.map(lambda size: max(size, 1 / size)).sort_values().head(count).index.tolist()


def _add_peers(table):
    chosen = st.session_state["compare"]
    room = MOST - len(chosen)
    peers = [t for t in closest_peers(table, chosen[0], MOST) if t not in chosen]
    st.session_state["compare"] = chosen + peers[:min(room, 4)]


def show(value, unit):
    if pd.isna(value):
        return "n/a"
    value = round(value, 2) + 0.0  # turns -0.0 into 0.0
    if unit == scans.PERCENT:
        return f"{round(value, 1) + 0.0:,.1f}%"
    if unit == scans.TIMES:
        return f"{value:.2f}x"
    if unit == scans.BILLIONS:
        return f"${value:,.1f}B"
    return f"{value:.0f}" if unit in (scans.COUNT, scans.DAYS) else f"{value:,.1f}"


def best_of(name, values, lower):
    """The winning ticker, or None. A negative multiple means losses or negative equity, so it can't win."""
    usable = values[values > 0] if name in MULTIPLES else values
    usable = usable.dropna()
    if lower is None or len(usable) < 2 or usable.nunique() < 2:
        return None
    return usable.idxmin() if lower else usable.idxmax()


def side_by_side(table, tickers, section):
    rows, best = [], []
    for name, lower in SECTIONS[section].items():
        values = scans.in_units(table.loc[tickers], name)
        unit = scans.FIELDS[name].unit
        rows.append({"Metric": name, **{t: show(values[t], unit) for t in tickers}, "Median": show(values.median(), unit)})
        best.append(best_of(name, values, lower))
    return pd.DataFrame(rows).set_index("Metric"), best


def price_window(tickers, period):
    """(prices of the tickers and SPY, periods per year) for the chosen stretch."""
    if period in DAILY:
        prices = data.load("prices")
        prices = prices[[t for t in tickers if t in prices]].join(data.load("funds")[[data.BENCHMARK]], how="inner")
        return prices.iloc[-DAILY[period] - 1:], signals.YEAR
    monthly = data.load("monthly")
    columns = [t for t in tickers if t in monthly]
    return monthly[[*columns, data.BENCHMARK]].iloc[-12 * MONTHLY[period] - 1:], 12


def draw_lines(values, focus, colors):
    """One line in the accent color, SPY dashed, the rest gray. Every line is named at its end."""
    figure = go.Figure()
    order = [name for name in values if name not in (focus, data.BENCHMARK)] + [data.BENCHMARK, focus]
    for name in order:
        color = colors["accent"] if name == focus else colors["ink"] if name == data.BENCHMARK else colors["faded"]
        figure.add_scatter(
            x=values.index, y=values[name], name=name, mode="lines",
            line={"width": 3 if name == focus else 2, "color": color, "dash": "dot" if name == data.BENCHMARK else "solid"},
            hovertemplate="%{y:.0f}",
        )
    data.plain_layout(figure, colors, 420)
    ends = values.iloc[-1].sort_values()
    low, high = values.min().min(), values.max().max()
    gap, place = (high - low) * 0.055, None
    for name, end in ends.items():
        place = end if place is None else max(end, place + gap)  # keeps close names apart
        figure.add_annotation(
            x=1.005, xref="paper", y=place, text=f"<b>{name}</b>" if name == focus else name, showarrow=False, xanchor="left",
            font={"size": 12, "color": colors["ink"] if name in (focus, data.BENCHMARK) else colors["muted"]},
        )
    figure.update_layout(showlegend=False, margin={"r": 84, "t": 12, "b": 10, "l": 10})
    figure.update_yaxes(range=[low - gap, max(high, place) + gap])
    st.plotly_chart(figure, key="compare_lines")


def index_weights(table, tickers, method):
    if method == "Same amount in each":
        return pd.Series(1.0, index=tickers)
    return table.loc[tickers, "marketCap"].fillna(0)


def draw_returns(table, tickers, colors):
    st.subheader("Returns against the market", anchor=False)
    left, right = st.columns([2, 1.6], vertical_alignment="bottom")
    period = left.segmented_control("Period", [*DAILY, *MONTHLY], default="1 year", required=True, key="compare_period", label_visibility="collapsed")
    method = right.selectbox("Index of these stocks", ["Same amount in each", "Weighted by company size", "No index"], key="compare_index")
    prices, per_year = price_window(tickers, period)
    long_enough = [t for t in prices if prices[t].notna().sum() >= 0.9 * len(prices)]
    left_out = [t for t in tickers if t not in long_enough]
    held = [t for t in tickers if t in long_enough]
    if left_out:
        st.caption(f"Not trading for the whole period, so left out here: {', '.join(left_out)}.")
    if not held or data.BENCHMARK not in long_enough:
        st.info("None of these stocks has prices for the whole period. Pick a shorter one.")
        return
    values = signals.growth_of_100(prices[long_enough])
    if method != "No index" and len(held) > 1:
        values[INDEX_NAME] = signals.build_index(prices[long_enough].loc[values.index], index_weights(table, held, method))
    names = [name for name in values if name != data.BENCHMARK]
    focus = st.pills("Highlight", names, default=INDEX_NAME if INDEX_NAME in names else names[0], required=True, key="compare_focus")
    st.markdown(f"**What $100 became, starting {values.index[0]:%B %Y}**".replace("$", "\\$"))
    draw_lines(values, focus if focus in names else names[0], colors)

    results = signals.performance(values, per_year)
    gap = results["return"] - results.at[data.BENCHMARK, "return"]
    shown = pd.DataFrame({
        "Name": results.index, "Return": results["return"] * 100, "Against SPY": gap * 100,
        "Yearly swings": results["volatility"] * 100, "Worst fall": results["worstFall"] * 100,
    }).sort_values("Return", ascending=False)
    number = st.column_config.NumberColumn
    st.dataframe(shown, hide_index=True, row_height=36, column_config={
        "Return": number(format="%+.1f%%", help="Over the whole period, dividends included"),
        "Against SPY": number(format="%+.1f%%", help="Percentage points ahead of or behind SPY"),
        "Yearly swings": number(format="%.1f%%", help="Volatility per year"),
        "Worst fall": number(format="%.1f%%", help="Largest drop from a peak within the period"),
    })
    note = "The index buys these stocks on the first day and never trades again. "
    if method == "Weighted by company size":
        note += "It uses today's company sizes, which favors past winners, so its past return is flattered. "
    if period in MONTHLY:
        note += "Longer periods use month-end prices, so the worst fall misses drops within a month. "
    st.caption(note + "You picked these stocks knowing how they did, so beating SPY here proves little.")


def draw_compare(colors):
    data.page_title("Compare", "Put up to ten stocks side by side, and see whether they beat the market.")
    table = data.scan_table()
    if "compare" not in st.session_state:
        asked = st.query_params.get("stocks", "").upper().split(",")
        saved = st.session_state.get("kept_compare", START)
        st.session_state["compare"] = ([t for t in dict.fromkeys(asked) if t in table.index] or [t for t in saved if t in table.index])[:MOST]
    picker, peers = st.columns([4, 1.2], vertical_alignment="bottom")
    tickers = picker.multiselect(
        "Stocks", sorted(table.index), key="compare", max_selections=MOST, format_func=data.name_of(table),
        placeholder="Search ticker or company",
    )
    if not tickers:
        st.info("Pick at least one stock to start.")
        return
    peers.button("Add similar companies", on_click=_add_peers, args=(table,), width="stretch", disabled=len(tickers) >= MOST,
                 help=f"Adds companies from {tickers[0]}'s industry that are closest in size")
    st.session_state["kept_compare"] = tickers
    st.query_params["stocks"] = ",".join(tickers)

    section = st.segmented_control("Metrics", list(SECTIONS), default="Valuation", required=True, key="compare_section", label_visibility="collapsed")
    shown, best = side_by_side(table, tickers, section)
    bold = f"color: {colors['accent']}; font-weight: 700"
    styled = shown.style.apply(lambda row: [bold if t == best[shown.index.get_loc(row.name)] else "" for t in shown.columns], axis=1)
    st.dataframe(styled, row_height=36, height=36 * (len(shown) + 1) + 3, column_config={
        "Metric": st.column_config.TextColumn(width=190), **{t: st.column_config.TextColumn(help=table.at[t, "company"]) for t in tickers},
    })
    export = pd.concat([side_by_side(table, tickers, name)[0].assign(Section=name) for name in SECTIONS])
    st.download_button("Export comparison (CSV)", export.to_csv().encode("utf-8-sig"), "offherd-comparison.csv", "text/csv", icon=":material/download:")
    st.caption("The best value in each row is in green. Bookmark this page's address to keep the list as a watchlist.")
    draw_returns(table, tickers, colors)

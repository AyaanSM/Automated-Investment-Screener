"""Opening a stock's page from anywhere, and that page's sections on its score and on what it moves with.

Only drawing happens here; the math is in stock_detail.py. The page itself is in company_page.py.
"""

import html

import pandas as pd
import streamlit as st

import countries
import country_choice
import screener_engine as engine
import stock_detail as detail
import tables

PARAM = "stock"
NEIGHBORS = 8  # stocks listed as moving most closely with this one
GOOD_SCORE = 60  # the least similar stocks are picked from those with at least this BullArrow score

PILLAR_NAMES = {
    "valueScore": "Value", "qualityScore": "Quality", "growthScore": "Growth", "riskScore": "Low risk",
}
def as_percent(value):
    return f"{value * 100:,.1f}%"


def as_multiple(value):
    return f"{value:,.1f}"


# Label, how to print it, and whether lower is better.
METRICS = {
    "forwardPE": ("Forward P/E", as_multiple, True),
    "pegRatio": ("PEG", lambda value: f"{value:,.2f}", True),
    "priceToBook": ("Price/book", as_multiple, True),
    "fcfYield": ("Free cash flow yield", as_percent, False),
    "returnOnEquity": ("Return on equity", as_percent, False),
    "operatingMargins": ("Operating margin", as_percent, False),
    "revenueGrowth": ("Revenue growth", as_percent, False),
    "beta": ("Beta", lambda value: f"{value:.2f}", True),
    "debtToEquity": ("Debt/equity", lambda value: f"{value:.2f}x", True),
}


# ---------------------------------------------------------------- moving between pages

def open_stock(ticker):
    """Ask for a stock's page. app.py goes there on the redraw that follows."""
    st.session_state["open_stock"] = ticker


def requested_stock():
    return st.query_params.get(PARAM, "").strip().upper()


# ---------------------------------------------------------------- data

@st.cache_data(show_spinner=False, max_entries=200)
def _correlations(ticker, last_day, _prices):
    return detail.correlations_with(_prices, ticker)


# ---------------------------------------------------------------- the score

def dollars(value):
    """A large amount in the visitor's currency: $1.2B, or ₹4,500 crore in India."""
    return countries.money(value, country_choice.current())


def draw_verdict(stock, rank, total):
    st.markdown(f"**{stock.iloc[0]['compositeScore']:.0f} of 100**, number {rank:,} of {total:,}. Value, quality, growth and low risk count the same.")


def notice(title, body):
    st.html(f'<div class="notice"><b>{html.escape(title)}</b> {html.escape(body)}</div>')


def draw_score(pillars, metrics, sector):
    table = pd.DataFrame({
        "Pillar": pillars["pillar"].map(PILLAR_NAMES),
        "Pillar score": pillars["score"],
        "Points added": pillars["points"],
    })
    bar = st.column_config.ProgressColumn
    number = st.column_config.NumberColumn
    left, right = st.columns([1, 1.6])
    left.dataframe(table, hide_index=True, row_height=32, column_config={
        "Pillar score": bar(min_value=0, max_value=100, format="%.0f", color="primary"),
        "Points added": number(
            format="%.1f", help="A quarter of the pillar score. These add up to the stock's score."
        ),
    })

    def show(name, value):
        return "No data" if pd.isna(value) else METRICS[name][1](value)

    parts = pd.DataFrame({
        "Metric": [METRICS[name][0] for name in metrics["metric"]],
        "Pillar": metrics["pillar"].map(PILLAR_NAMES),
        "This stock": [show(*pair) for pair in zip(metrics["metric"], metrics["value"])],
        "Sector median": [show(*pair) for pair in zip(metrics["metric"], metrics["sectorMedian"])],
        "Percentile": metrics["percentile"],
        "Better is": ["Lower" if METRICS[name][2] else "Higher" for name in metrics["metric"]],
    })
    right.dataframe(parts, hide_index=True, row_height=32, placeholder="n/a", column_config={
        "Percentile": bar(
            min_value=0, max_value=100, format="%.0f", color="primary",
            help="Rank against every stock in the universe, where 100 is best.",
        ),
    })
    note = f"Percentiles compare with the whole universe, not only {sector}."
    if metrics["percentile"].isna().any():
        note += " A metric with no data scores a neutral 50."
    st.caption(note)


def nice_step(span):
    """A round gap between ticks that gives about four of them."""
    rough = max(span, 1e-9) / 4
    power = 10.0 ** len(str(int(rough))) / 10 if rough >= 1 else 0.1
    return next(power * factor for factor in (1, 2, 2.5, 5, 10, 20) if power * factor >= rough)


def draw_neighbors(ticker, stocks, prices, limit):
    """stocks comes with every stock's BullArrow score."""
    # Only the core: with 5,000 stocks, a tiny one would often come closest by chance, and few people own it
    compared = set(stocks.loc[engine.in_core(stocks), "ticker"]) | {ticker}
    found = _correlations(ticker, prices.index.max(), prices[[name for name in prices if name in compared]])
    if found.empty:
        notice("Too little price history to compare.", "This needs about three months of trading.")
        return
    details = stocks.set_index("ticker")
    above = int((found > limit).sum())
    closest = found.index[0]
    if above:
        sentence = (
            f"{above} {'stock moves' if above == 1 else 'stocks move'} closely with {countries.short(ticker)}. "
            f"Owning {countries.short(closest)} as well adds little diversification."
        )
    else:
        sentence = f"No stock here moves closely with {countries.short(ticker)}. The nearest is {countries.short(closest)}, at {found.iloc[0]:.2f}."
    st.markdown(f"**{sentence}**")

    def table(chosen):
        return pd.DataFrame({
            "Ticker": chosen.index,
            "Company": details.loc[chosen.index, "company"].to_numpy(),
            "Sector": details.loc[chosen.index, "sector"].to_numpy(),
            "Correlation": chosen.to_numpy(),
        })

    config = {
        "Ticker": st.column_config.TextColumn(width=60),
        "Company": st.column_config.TextColumn(width=150),
        "Sector": st.column_config.TextColumn(width=140),
        "Correlation": st.column_config.NumberColumn(
            format="%.2f", width=80, help="Daily returns over one year. 1 means lockstep, 0 means unrelated.",
        ),
    }
    with tables.folded("See the stocks"):
        _draw_neighbor_tables(ticker, found, stocks, table, config, limit)


def _draw_neighbor_tables(ticker, found, stocks, table, config, limit):
    left, right = st.columns(2, gap="large")
    picks = found[found.index.isin(stocks.loc[stocks["compositeScore"].ge(GOOD_SCORE), "ticker"])]
    for column, title, chosen, key in (
        (left, "Moves most like it", found.head(NEIGHBORS), "near"),
        (right, f"Least like it, among stocks with a BullArrow score of {GOOD_SCORE} or more", picks.tail(NEIGHBORS)[::-1], "far"),
    ):
        with column:
            st.markdown(title)
            if chosen.empty:
                st.caption("None to show.")
            else:
                draw_clickable(table(chosen), f"{key}_{ticker}", column_config=config, row_height=36)
    st.caption(
        f"Correlation of daily returns over one year. Above {limit} counts as moving closely together. "
        "It looks backward, and stocks often move together more in a crash. Click a ticker or a name to open that stock."
    )


def draw_clickable(table, key, styled=None, **options):
    """A table with a Ticker column where clicking a ticker or a company's name opens that stock's page. styled is the same table with its own look."""
    def follow():
        row = tables.opened(st.session_state[key])
        if row is not None:
            open_stock(table["Ticker"].iloc[row])

    if styled is None:
        styled = table.assign(Ticker=table["Ticker"].map(countries.short))
    if countries.ticker_width(table["Ticker"]) > 70:
        options["column_config"] = {**options.get("column_config", {}), "Ticker": st.column_config.TextColumn(width=countries.ticker_width(table["Ticker"]))}
    tables.draw(styled, hide_index=True, key=key, on_select=follow, selection_mode="single-cell", **options)

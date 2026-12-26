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


def failed_rules(stock, filters):
    """A plain sentence for each filter that the stock breaks."""
    checks = engine.check_hard_filters(stock, **filters).iloc[0]
    row = stock.iloc[0]

    def compare(name, value, show, limit, side):
        return f"{name} is missing from the data" if pd.isna(value) else f"{name} of {show(value)} is {side} {limit}"

    reasons = {
        "max_pe": lambda: compare("forward P/E", row["forwardPE"], as_multiple, filters["max_pe"], "above")
        if not row["forwardPE"] <= 0 else "analysts expect a loss, so forward P/E is negative",
        "max_de": lambda: compare(
            "debt/equity", row["debtToEquity"], lambda v: f"{v:.2f}x", f"{filters['max_de']:.1f}x", "above"
        ) if not row["debtToEquity"] < 0 else "shareholder equity is negative",
        "min_roe": lambda: compare(
            "return on equity", row["returnOnEquity"], as_percent, f"{filters['min_roe']:.0%}", "below"
        ),
        "min_rev_growth": lambda: compare(
            "revenue growth", row["revenueGrowth"], as_percent, f"{filters['min_rev_growth']:.0%}", "below"
        ),
        "require_positive_fcf": lambda: "free cash flow is missing from the data"
        if pd.isna(row["freeCashflow"]) else f"free cash flow is {dollars(row['freeCashflow'])}",
        "sp500_only": lambda: "it isn't in the S&P 500",
        "core_only": lambda: "it isn't in a big index or among the most-traded stocks",
    }
    return [reasons[name]() for name, passed in checks.items() if not passed]


def draw_verdict(stock, rank, total, preset, filters):
    failed = failed_rules(stock, filters)
    verdict = f"It fails your {preset} filters: {'; '.join(failed)}." if failed else f"It passes your {preset} filters."
    row = stock.iloc[0]
    st.markdown(f"**{row['compositeScore']:.0f} of 100**, number {rank:,} of {total:,} with your score weights. {verdict}".replace("$", "\\$"))


def notice(title, body):
    st.html(f'<div class="notice"><b>{html.escape(title)}</b> {html.escape(body)}</div>')


def draw_score(pillars, metrics, sector):
    table = pd.DataFrame({
        "Pillar": pillars["pillar"].map(PILLAR_NAMES),
        "Pillar score": pillars["score"],
        "Your weight": pillars["weight"] * 100,
        "Points added": pillars["points"],
    })
    bar = st.column_config.ProgressColumn
    number = st.column_config.NumberColumn
    left, right = st.columns([1, 1.6])
    left.dataframe(table, hide_index=True, row_height=32, column_config={
        "Pillar score": bar(min_value=0, max_value=100, format="%.0f", color="primary"),
        "Your weight": number(format="%.0f%%"),
        "Points added": number(
            format="%.1f", help="Pillar score times weight. These add up to the stock's score."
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


def draw_neighbors(ticker, stocks, passing, prices, limit):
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
        _draw_neighbor_tables(ticker, found, passing, table, config, limit)


def _draw_neighbor_tables(ticker, found, passing, table, config, limit):
    left, right = st.columns(2, gap="large")
    picks = found[found.index.isin(passing["ticker"])]
    for column, title, chosen, key in (
        (left, "Moves most like it", found.head(NEIGHBORS), "near"),
        (right, "Least like it, among stocks passing your filters", picks.tail(NEIGHBORS)[::-1], "far"),
    ):
        with column:
            st.markdown(title)
            if chosen.empty:
                st.caption("No other stock passes your filters.")
            else:
                draw_clickable(table(chosen), f"{key}_{ticker}", column_config=config, row_height=36)
    st.caption(
        f"Correlation of daily returns over one year. Above {limit} counts as moving closely together. "
        "It looks backward, and stocks often move together more in a crash. Click a row to open that stock."
    )


def draw_clickable(table, key, styled=None, **options):
    """A table with a Ticker column where clicking any cell opens that stock's page. styled is the same table with its own look."""
    def follow():
        cells = st.session_state[key].selection.cells
        if cells:
            open_stock(table["Ticker"].iloc[cells[0][0]])

    if styled is None:
        styled = table.assign(Ticker=table["Ticker"].map(countries.short))
    if countries.ticker_width(table["Ticker"]) > 70:
        options["column_config"] = {**options.get("column_config", {}), "Ticker": st.column_config.TextColumn(width=countries.ticker_width(table["Ticker"]))}
    tables.draw(styled, hide_index=True, key=key, on_select=follow, selection_mode="single-cell", **options)

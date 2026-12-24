"""One stock's page. Only drawing happens here; the math is in stock_detail.py.

The page has its own address (/stock?stock=AAPL), so a link to it can be shared.
"""

import html
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import screener_engine as engine
import stock_detail as detail
from forensic_view import draw_stock_flags

HISTORY_FILE = Path(__file__).resolve().parent / "data" / "company_history.csv.gz"
PARAM = "stock"
SECTIONS = ["Summary", "Financials", "Red flags", "Overlap", "Owners", "Filings"]
NEIGHBORS = 8  # stocks listed as moving most closely with this one

PILLAR_NAMES = {
    "valueScore": "Value", "qualityScore": "Quality", "growthScore": "Growth", "riskScore": "Low risk",
}
STRENGTHS = {
    "valueScore": "Attractively priced", "qualityScore": "Highly profitable",
    "growthScore": "Growing fast", "riskScore": "Lower risk",
}
WEAKNESSES = {
    "valueScore": "expensive", "qualityScore": "weak on profitability",
    "growthScore": "short on growth", "riskScore": "higher risk",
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


def _open_found(key):
    """Open the stock picked in a search box, then empty the box for the next search."""
    if st.session_state[key]:
        open_stock(st.session_state[key])
        st.session_state[key] = None


def requested_stock():
    return st.query_params.get(PARAM, "").strip().upper()


def draw_search(stocks, key, placeholder="Open any stock's page"):
    names = stocks.set_index("ticker")["company"]
    st.selectbox(
        "Open a stock's page", sorted(names.index), index=None, key=key, placeholder=placeholder,
        label_visibility="collapsed", on_change=_open_found, args=(key,),
        format_func=lambda ticker: f"{ticker}, {names[ticker]}",
    )


# ---------------------------------------------------------------- data

# The file's modified time is part of the cache key, so refreshed data is picked up at once.
@st.cache_data(show_spinner=False)
def _load_history(modified):
    return pd.read_csv(HISTORY_FILE, keep_default_na=False, na_values=[""])


@st.cache_data(show_spinner=False, max_entries=200)
def _correlations(ticker, last_day, _prices):
    return detail.correlations_with(_prices, ticker)


def load_history(ticker):
    """The company's yearly figures with ratios added, or an empty table."""
    try:
        history = _load_history(HISTORY_FILE.stat().st_mtime_ns)
    except FileNotFoundError:
        return pd.DataFrame()
    return detail.add_trend_ratios(history[history["ticker"].eq(ticker)])


# ---------------------------------------------------------------- opening panel

def dollars(value):
    if pd.isna(value):
        return "n/a"
    for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(value) >= size:
            return f"{'-' if value < 0 else ''}${abs(value) / size:,.1f}{unit}"
    return f"{'-' if value < 0 else ''}${abs(value):,.0f}"


def headline(pillars):
    """A sentence or two on what drives the score."""
    strong, weak = detail.strengths_and_weaknesses(pillars)
    if strong and weak:
        return [f"{STRENGTHS[strong[0]]},", f"but {WEAKNESSES[weak[0]]}."]
    if strong:
        return [f"{STRENGTHS[strong[0]]}.", "No weak pillar."]
    if weak:
        words = WEAKNESSES[weak[0]]
        return [f"{words[0].upper()}{words[1:]}.", "No strong pillar."]
    return ["Middle of the herd."]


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
    }
    return [reasons[name]() for name, passed in checks.items() if not passed]


def draw_opening(stock, pillars, rank, total, preset, filters):
    row = stock.iloc[0]
    lines = "".join(f"<span>{html.escape(line)}</span>" for line in headline(pillars))
    failed = failed_rules(stock, filters)
    verdict = (
        f"It fails your {html.escape(preset)} filters: {html.escape('; '.join(failed))}."
        if failed else f"It passes your {html.escape(preset)} filters."
    )
    st.html(
        f'<section class="hero"><div class="hero-text"><p><b>{html.escape(row["company"])}</b> '
        f'&nbsp;{html.escape(row["ticker"])} · {html.escape(row["sector"])}</p>'
        f'<h1 class="finding" style="margin-top:.7rem">{lines}</h1>'
        f"<p>Ranks <b>{rank:,} of {total:,}</b> with your score weights. {verdict}</p></div></section>"
    )


def draw_kpis(row, prices):
    change, since = detail.price_change(prices, row["ticker"])
    columns = st.container(border=True, key="kpis").columns(4)
    columns[0].metric("Score", f"{row['compositeScore']:.0f} / 100")
    columns[1].metric("Market cap", dollars(row["marketCap"]))
    columns[2].metric("Forward P/E", as_multiple(row["forwardPE"]) if row["forwardPE"] > 0 else "n/a")
    columns[3].metric(
        "One-year return" if since is None else f"Return since {since:%b %Y}",
        "n/a" if pd.isna(change) else f"{change:+.0%}", help="Dividends included.",
    )


# ---------------------------------------------------------------- sections

def notice(title, body):
    st.html(f'<div class="notice"><b>{html.escape(title)}</b> {html.escape(body)}</div>')


def draw_score(pillars, metrics, sector):
    st.subheader("Why it scores this way")
    table = pd.DataFrame({
        "Pillar": pillars["pillar"].map(PILLAR_NAMES),
        "Pillar score": pillars["score"],
        "Your weight": pillars["weight"] * 100,
        "Points added": pillars["points"],
    })
    bar = st.column_config.ProgressColumn
    number = st.column_config.NumberColumn
    st.dataframe(table, hide_index=True, row_height=36, column_config={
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
    st.dataframe(parts, hide_index=True, row_height=36, placeholder="n/a", column_config={
        "Percentile": bar(
            min_value=0, max_value=100, format="%.0f", color="primary",
            help="Rank against every stock in the universe, where 100 is best.",
        ),
    })
    note = f"Percentiles compare with the whole universe, not only {sector}."
    if metrics["percentile"].isna().any():
        note += " A metric with no data scores a neutral 50."
    st.caption(note)


def draw_years(history, series, percent, colors, key):
    """Lines or bars over fiscal years. series maps each column to (name, color)."""
    figure = go.Figure()
    # A year that ends in the first days of January belongs to the year before.
    ends = pd.to_datetime(history["fiscalYearEnd"]) - pd.Timedelta(days=10)
    years = [f"FY{end.year}" for end in ends]
    for column, (name, color) in series.items():
        values = history[column]
        if percent:
            figure.add_scatter(
                x=years, y=values, name=name, mode="lines+markers", line={"width": 2, "color": color},
                marker={"size": 8, "color": color, "line": {"width": 2, "color": colors["surface"]}},
                hovertemplate="%{y:.1%}",
            )
        else:
            figure.add_bar(
                x=years, y=values, name=name, marker={"color": color, "cornerradius": 4},
                customdata=[dollars(value) for value in values], hovertemplate="%{customdata}",
            )
    figure.update_xaxes(type="category", showgrid=False)
    figure.update_yaxes(
        gridcolor=colors["line"], zeroline=True, zerolinecolor=colors["line"], nticks=5,
        tickformat=".0%" if percent else "$.2s",
    )
    if not percent:
        # Plotly writes billions as G. Building the ticks here keeps the usual B.
        largest = history[list(series)].abs().max().max()
        size, unit = next(((s, u) for s, u in ((1e12, "T"), (1e9, "B"), (1e6, "M")) if largest >= s), (1, ""))
        low, high = min(history[list(series)].min().min(), 0), max(history[list(series)].max().max(), 0)
        step = nice_step((high - low) / size)
        ticks = [n * step for n in range(int(low / size // step), int(-(-high / size // step)) + 1)]
        figure.update_yaxes(
            tickvals=[tick * size for tick in ticks],
            ticktext=[f"{'-' if tick < 0 else ''}${abs(tick):,g}{unit if tick else ''}" for tick in ticks],
            range=[ticks[0] * size, ticks[-1] * size],
        )
    figure.update_layout(
        height=260, hovermode="x unified", margin={"t": 34 if len(series) > 1 else 12, "b": 10, "l": 10, "r": 10}, bargap=0.35,
        bargroupgap=0.08, showlegend=len(series) > 1,
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom"},
    )
    st.plotly_chart(figure, key=key)


def nice_step(span):
    """A round gap between ticks that gives about four of them."""
    rough = max(span, 1e-9) / 4
    power = 10.0 ** len(str(int(rough))) / 10 if rough >= 1 else 0.1
    return next(power * factor for factor in (1, 2, 2.5, 5, 10, 20) if power * factor >= rough)


def describe_trend(history):
    growth, years = detail.yearly_growth(history, "revenue")
    if not years:
        return ""
    text = f"Revenue {'grew' if growth >= 0 else 'shrank'} {abs(growth):.0%} a year over {years} years"
    profit, profit_years = detail.yearly_growth(history, "netIncome")
    if profit_years == years:
        return f"{text}, and net income {'grew' if profit >= 0 else 'shrank'} {abs(profit):.0%} a year."
    if history["netIncome"].iloc[-1] < 0:
        return f"{text}, and the latest year ended in a loss."
    return f"{text}."


def draw_trend(history, sector, colors):
    st.subheader("The last several years")
    if len(history) < 2:
        notice(
            "No yearly history for this company.",
            "It may be newly listed, or it doesn't file US-style annual figures in dollars with the SEC.",
        )
        return
    sentence = describe_trend(history)
    if sentence:
        st.markdown(f"**{sentence}**")

    accent, ink, muted = colors["accent"], colors["ink"], colors["muted"]
    # Customer deposits run through a bank's cash flow, so it says nothing about its earnings.
    has_cash = sector != "Financials" and history["freeCashflow"].notna().sum() >= 2
    margin = "operatingMargin" if history["operatingMargin"].notna().sum() >= 2 else "netMargin"
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("Revenue")
        if history["revenue"].notna().sum() >= 2:
            draw_years(history, {"revenue": ("Revenue", accent)}, False, colors, "trend_revenue")
            st.markdown("Operating margin" if margin == "operatingMargin" else "Net margin")
            draw_years(history, {margin: ("Margin", accent)}, True, colors, "trend_margin")
        else:
            st.caption("Left blank, because this company has no revenue or labels it in an unusual way.")
    with right:
        st.markdown("Net income and free cash flow" if has_cash else "Net income")
        profits = {"netIncome": ("Net income", colors["faded"] if has_cash else accent)}
        if has_cash:
            profits["freeCashflow"] = ("Free cash flow", accent)
        draw_years(history, profits, False, colors, "trend_profit")
        st.markdown("Return on equity")
        if history["returnOnEquity"].notna().sum() >= 2:
            draw_years(history, {"returnOnEquity": ("Return on equity", accent)}, True, colors, "trend_roe")
        else:
            st.caption("Not meaningful, because shareholder equity is negative or not reported.")

    notes = (
        f"Fiscal years through {pd.Timestamp(history['fiscalYearEnd'].iloc[-1]):%B %Y}, from SEC filings, "
        "using restated figures where a company restated them. Mergers and spin-offs can cause jumps."
    )
    if has_cash:
        notes += " Free cash flow that stays well below net income is worth a closer look."
    elif sector == "Financials":
        notes += " Free cash flow is left out, because customer money distorts it for financial companies."
    st.caption(notes)
    with st.expander("See the figures"):
        money = {"revenue": "Revenue", "operatingIncome": "Operating income", "netIncome": "Net income"}
        if has_cash:
            money |= {"operatingCashflow": "Operating cash flow", "freeCashflow": "Free cash flow"}
        table = pd.DataFrame({"Fiscal year ended": history["fiscalYearEnd"]})
        for column, name in money.items():
            table[name] = history[column].map(dollars)
        for column, name in {margin: "Margin", "returnOnEquity": "Return on equity"}.items():
            table[name] = history[column].map(lambda v: "n/a" if pd.isna(v) else as_percent(v))
        st.dataframe(table, hide_index=True)


def draw_neighbors(ticker, stocks, passing, found, limit):
    st.subheader("What it moves with")
    if found.empty:
        notice("Too little price history to compare.", "This needs about three months of trading.")
        return
    details = stocks.set_index("ticker")
    above = int((found > limit).sum())
    closest = found.index[0]
    if above:
        sentence = (
            f"{above} {'stock moves' if above == 1 else 'stocks move'} closely with {ticker}. "
            f"Owning {closest} as well adds little diversification."
        )
    else:
        sentence = f"No stock here moves closely with {ticker}. The nearest is {closest}, at {found.iloc[0]:.2f}."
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


def draw_clickable(table, key, **options):
    """A table with a Ticker column where clicking any cell opens that stock's page."""
    def follow():
        cells = st.session_state[key].selection.cells
        if cells:
            open_stock(table["Ticker"].iloc[cells[0][0]])

    st.dataframe(table, hide_index=True, key=key, on_select=follow, selection_mode="single-cell", **options)


# ---------------------------------------------------------------- the page

def draw_stock_page(ticker, stocks, prices, screen, limit, colors, draw_scans, draw_owners, draw_filings):
    """Draw the page. screen holds the visitor's strategy and its results. The draw_ functions fill whole sections."""
    ranked, passing = screen.universe, screen.passing
    position = int(ranked.index[ranked["ticker"].eq(ticker)][0])
    stock = ranked.iloc[[position]]
    row = stock.iloc[0]
    pillars, metrics = detail.explain_score(stocks, ticker, screen.weights)

    draw_opening(stock, pillars, position + 1, len(ranked), screen.preset, screen.filters)
    draw_kpis(row, prices)

    # Bound to the address, so that a link can open a section.
    summary, figures, flags, overlap, owners, filings = st.tabs(SECTIONS, key="section", bind="query-params")
    with summary:
        st.subheader("Where it stands out")
        draw_scans()
        draw_score(pillars, metrics, row["sector"])
    with figures:
        draw_trend(load_history(ticker), row["sector"], colors)
    with flags:
        draw_stock_flags(ticker)
    with overlap:
        draw_neighbors(ticker, stocks, passing, _correlations(ticker, prices.index.max(), prices), limit)
    with owners:
        draw_owners()
    with filings:
        draw_filings()
    st.caption(
        "Current metrics come from Yahoo Finance and yearly figures from SEC filings. Either can be late or "
        f"wrong, so check the [filings](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={ticker}&type=10-K) "
        "before acting. This is a starting point for research, not advice."
    )

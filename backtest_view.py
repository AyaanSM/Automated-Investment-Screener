"""The Backtest page. Only drawing happens here; the math is in backtest_engine.py."""

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import backtest_engine as backtest
import blocks
import tool_data as data

DATA_DIR = Path(__file__).resolve().parent / "data"
SNAPSHOTS_FILE = DATA_DIR / "backtest_snapshots.csv.gz"
PRICES_FILE = DATA_DIR / "backtest_prices.csv.gz"
COVERAGE_FILE = DATA_DIR / "backtest_coverage.csv"

TOP_N = 20
COST_BPS = 10
STARTING_AMOUNT = 10_000
LUCK_LIMIT = 2  # t-statistics inside +/-2 are what chance alone often produces


# The file's modified time and the rules are part of the cache key, so any change reruns the test.
@st.cache_data(show_spinner="Running the backtest")
def load_results(modified, strategies):
    snapshots = pd.read_csv(SNAPSHOTS_FILE, keep_default_na=False, na_values=[""])
    prices = pd.read_csv(PRICES_FILE, index_col="date", parse_dates=["date"])
    return backtest.run_backtest(snapshots, prices, strategies, TOP_N, COST_BPS)


@st.cache_data(show_spinner=False)
def load_coverage(modified):
    return pd.read_csv(COVERAGE_FILE, keep_default_na=False)


def describe(metrics, names):
    """One sentence on whether the strategies beat SPY, and whether luck could explain it."""
    spy = metrics.loc[backtest.BENCHMARK, "cagr"]
    winners = [name for name in names if metrics.loc[name, "cagr"] > spy]
    clear = [name for name in winners if metrics.loc[name, "tStatVsSPY"] > LUCK_LIMIT]
    if not winners:
        behind = [name for name in names if metrics.loc[name, "tStatVsSPY"] < -LUCK_LIMIT]
        text = "None of the strategies beat SPY over this period."
        return text if behind else f"{text} The gaps are small enough that luck could explain them."
    count = f"{len(winners)} of {len(names)} strategies beat SPY"
    if not clear:
        return f"{count}, but not by enough to rule out luck."
    if len(clear) == len(winners):
        return f"{count}, by more than luck would usually explain."
    return f"{count}. Only {' and '.join(clear)} did so by more than luck would usually explain."


def draw_table(metrics):
    spy = metrics.loc[backtest.BENCHMARK, "cagr"]
    table = pd.DataFrame({
        "Portfolio": metrics.index,
        "Yearly return": metrics["cagr"] * 100,
        "Versus SPY": (metrics["cagr"] - spy) * 100,
        "Volatility": metrics["volatility"] * 100,
        "Sharpe ratio": metrics["sharpe"],
        "Worst drop": metrics["maxDrawdown"] * 100,
        "t-stat vs SPY": metrics["tStatVsSPY"],
        "t-stat vs equal weight": metrics["tStatVsUniverse"],
    })
    table.loc[backtest.BENCHMARK, "Versus SPY"] = None
    number = st.column_config.NumberColumn
    st.dataframe(table, hide_index=True, placeholder="–", column_config={
        "Yearly return": number(format="%.1f%%", help="Compound annual growth rate (CAGR), dividends included"),
        "Versus SPY": number(format="%+.1f pts", help="Yearly return minus SPY's, in percentage points"),
        "Volatility": number(format="%.1f%%", help="How much returns swing, as an annual rate"),
        "Sharpe ratio": number(format="%.2f", help="Return above Treasury bills per unit of volatility"),
        "Worst drop": number(format="%.1f%%", help="Maximum drawdown: the largest fall from a high"),
        "t-stat vs SPY": number(
            format="%.1f", help="Between -2 and 2, the gap to SPY could easily be luck",
        ),
        "t-stat vs equal weight": number(
            format="%.1f",
            help="The same test against owning every stock equally. This benchmark is missing the "
                 "same companies as the strategies, so it is the fairer comparison.",
        ),
    })


def draw_lines(frame, styles, y_title, y_format, height):
    figure = go.Figure()
    for name in frame:
        figure.add_scatter(
            x=frame.index, y=frame[name], name=name, mode="lines", line={"width": 2, **styles[name]},
            hovertemplate=f"%{{y:{y_format}}}",
        )
    figure.update_xaxes(showgrid=False, hoverformat="%b %d, %Y")
    figure.update_yaxes(title=y_title, tickformat=y_format, zeroline=False)
    figure.update_layout(
        height=height, hovermode="x unified", margin={"t": 40, "b": 10, "l": 10, "r": 10},
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom"},
    )
    st.plotly_chart(figure, key=y_title)


def draw_limits(coverage):
    first, last = coverage.iloc[0], coverage.iloc[-1]
    missing = sorted({
        name for names in coverage["missingCompanies"] for name in names.split("; ") if name
    })
    st.markdown(
        f"""
- **Some companies are missing.** Free price history disappears when a company is bought or fails. The
  test covers {first['used']} of {first['members']} index listings at the start and {last['used']} of
  {last['members']} at the end. The rest have no prices, have filings that couldn't be read, or are a second
  share class of a company already counted. Failed banks such as SVB and First Republic are among the missing, which
  flatters results. So are many buyouts at a premium, which can hurt them.
- **Trailing P/E replaces forward P/E, and PEG is left out,** because past analyst forecasts aren't free.
  Growth compares the last twelve months with the twelve before, not the latest quarter.
- **This is a wider pool than the live screener.** The test picks from the S&P 500 as it stood on each
  date. The live list was chosen today, so testing it would only include companies that did well.
- **The strategies were written recently,** by people who know how these years turned out.
- **The period is short.** It holds one bear market and one long rally led by a few very large companies.
- **Taxes are ignored,** and trading costs are assumed to be {COST_BPS / 100:.2f}% of each trade.
- **Filings can hold tagging errors.** A value that can't be read is left blank, which fails
  its filter or scores a neutral 50.
        """
    )
    with st.popover(f"Companies without price history ({len(missing)})"):
        st.write(", ".join(missing))


def draw_backtest(strategies, accent, ink, muted):
    """Draw the page. strategies maps each preset name to its filters and weights."""
    try:
        modified = (SNAPSHOTS_FILE.stat().st_mtime_ns, PRICES_FILE.stat().st_mtime_ns)
        results = load_results(modified, strategies)
        coverage = load_coverage(COVERAGE_FILE.stat().st_mtime_ns)
    except FileNotFoundError:
        st.info("**No backtest data yet.** Run `python fetch_backtest_data.py` to create it.")
        return

    values, metrics = results["values"], results["metrics"]
    names = list(strategies)
    with blocks.block("intro"):
        data.page_title("Backtest", "How the four strategies would have done against the S&P 500.")
        st.markdown(
            f"**{describe(metrics, names)}** Each strategy buys its top {TOP_N} S&P 500 stocks in equal amounts "
            f"and refreshes them every quarter, using only numbers companies had already filed with the SEC. "
            f"{values.index[0]:%B %Y} to {values.index[-1]:%B %Y}."
        )
    with blocks.block("table", "How each one did"):
        draw_table(metrics)
        st.caption("A hypothetical test, not a record of real trades. Past results don't predict future returns.")
        blocks.words([
            ("SPY", "A fund that follows the S&P 500, about 500 of the largest US companies"),
            ("Volatility", "How much the value swings over a year. Higher is a bumpier ride"),
            ("Sharpe ratio", "Return earned for each unit of swing. Higher is better"), ("Worst drop", "The largest fall from a high point"),
            ("t-stat", "How sure the test can be that a gap wasn't luck. Between -2 and 2, it could easily be luck"),
            ("Equal weight", "Owning the same amount of every stock"),
        ])

    with blocks.block("chart", "Over the years"):
        chosen = st.selectbox("Strategy to chart", names, key="backtest_preset")
        lines = [chosen, backtest.BENCHMARK, backtest.UNIVERSE]
        styles = {
            chosen: {"color": accent, "width": 2.5},
            backtest.BENCHMARK: {"color": ink},
            backtest.UNIVERSE: {"color": muted, "dash": "dot"},
        }
        shown = values[lines]
        st.markdown(f"**Growth of ${STARTING_AMOUNT:,}**")
        draw_lines(shown * STARTING_AMOUNT, styles, "Portfolio value", "$,.0f", 400)
        st.markdown("**Drop from the previous high**")
        draw_lines(backtest.drawdown(shown), styles, "Drawdown", ".0%", 260)

    with blocks.block("held", "What the strategy held"):
        picks = results["holdings"][chosen]
        date = st.selectbox(
            "Quarter end", sorted(picks, reverse=True), format_func=lambda d: f"{d:%B %d, %Y}",
            key="backtest_date",
        )
        held = picks[date]
        st.write(", ".join(held) if held else "No stock passed the filters, so the strategy held Treasury bills.")
        if 0 < len(held) * backtest.MAX_WEIGHT < 1:
            cash = 1 - len(held) * backtest.MAX_WEIGHT
            st.caption(f"With so few stocks passing, {cash:.0%} sat in Treasury bills.")
        st.download_button(
            "Download daily values (CSV)", values.round(5).to_csv().encode(), "backtest_daily_values.csv",
            "text/csv",
        )

    with blocks.block("limits", "What this test can't tell you"):
        draw_limits(coverage)

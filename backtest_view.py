"""The test results on the Strategies page, and the record of each strategy that other pages show. Only drawing happens here.

fetch_backtest_data.py runs the tests and saves the results, because the prices behind them are too large for the app.
The math is in backtest_engine.py and the pass mark in strategy_test.py.
"""

from pathlib import Path

import pandas as pd
import streamlit as st

import backtest_engine as backtest
import blocks
import country_choice
import site_chart
import strategy_test
import tables
import technical_engine as technical
import tool_data as data
from settings import ABOUT_TESTED, PRESETS

DATA_DIR = Path(__file__).resolve().parent / "data"
VALUES_FILE = DATA_DIR / "strategy_values.csv.gz"
RESULTS_FILE = DATA_DIR / "strategy_results.csv"
HOLDINGS_FILE = DATA_DIR / "strategy_holdings.csv"
COVERAGE_FILE = DATA_DIR / "backtest_coverage.csv"

TOP_N = 20
COST_BPS = strategy_test.COST_BPS
STARTING_AMOUNT = 10_000
LUCK_LIMIT = 2  # t-statistics inside +/-2 are what chance alone often produces
MARKET = "S&P 500"
EVERYTHING = "Equal-weight S&P 500"


@st.cache_data(show_spinner=False)
def _load(modified):
    holdings = {}
    for row in pd.read_csv(HOLDINGS_FILE, keep_default_na=False, parse_dates=["date"]).itertuples():
        holdings.setdefault(row.name, {})[row.date] = row.tickers.split()
    return {
        "values": pd.read_csv(VALUES_FILE, index_col="date", parse_dates=["date"]),
        "metrics": pd.read_csv(RESULTS_FILE, index_col="name"), "holdings": holdings,
    }


def load_results():
    """values (daily, one column each), metrics (one row each) and holdings of every tested strategy and of SPY.

    Raises FileNotFoundError when the tests haven't been run.
    """
    return _load(tuple(path.stat().st_mtime_ns for path in (VALUES_FILE, RESULTS_FILE, HOLDINGS_FILE)))


@st.cache_data(show_spinner=False)
def load_coverage(modified):
    return pd.read_csv(COVERAGE_FILE, keep_default_na=False)


def plain_name(name):
    return MARKET if name == backtest.BENCHMARK else name


def describe(metrics, names):
    """One or two sentences on which strategies beat the S&P 500, and whether luck could explain it."""
    winners = [name for name in names if metrics.loc[name, "passed"]]
    if not winners:
        return f"None of the {len(names)} strategies beat the S&P 500 in every check."
    *others, last = [plain_name(name) for name in winners]
    listed = f"{', '.join(others)} and {last}" if others else last
    text = f"{len(winners)} of {len(names)} strategies beat the S&P 500 in every check: {listed}."
    if (metrics.loc[winners, "tStatVsSPY"] < LUCK_LIMIT).any():
        text += " The lead is small enough that luck could explain it."
    return text


def years_ahead(values, name):
    """Return in each calendar year for a strategy and for SPY. The first and last years can be partial."""
    pair = values[[name, backtest.BENCHMARK]]
    closes = pd.concat([pair.iloc[[0]], pair.resample("YE").last()])
    yearly = closes.pct_change().iloc[1:]
    return yearly.set_axis(yearly.index.year)


def about_strategy(name):
    return (PRESETS[name]["about"] if name in PRESETS else ABOUT_TESTED[name]).rstrip(".") + "."


def draw_table(metrics):
    metrics = metrics.sort_values("cagr", ascending=False)
    spy = metrics.loc[backtest.BENCHMARK, "cagr"]
    checks = metrics[list(strategy_test.CHECKS)].sum(axis=1).astype(int)
    own = metrics.index.isin([backtest.BENCHMARK, EVERYTHING])
    split = strategy_test.SPLIT.year
    first, second = f"To end of {split}", f"Since {split + 1}"
    table = pd.DataFrame({
        "Strategy": [plain_name(name) for name in metrics.index],
        "Kind": metrics["kind"].to_numpy(),
        "Yearly return": metrics["cagr"] * 100,
        "Against S&P 500": ((metrics["cagr"] - spy) * 100).where(metrics.index != backtest.BENCHMARK),
        first: metrics["firstReturn"] * 100,
        second: metrics["secondReturn"] * 100,
        "Worst drop": metrics["maxDrawdown"] * 100,
        "Checks passed": [None if skip else f"{'All ' if count == len(strategy_test.CHECKS) else ''}{count}" + (
            "" if count == len(strategy_test.CHECKS) else f" of {len(strategy_test.CHECKS)}") for count, skip in zip(checks, own)],
        "t-stat": metrics["tStatVsSPY"],
    })
    number = st.column_config.NumberColumn
    tables.draw(table, hide_index=True, placeholder="–", row_height=38, height=38 * (len(table) + 1) + 3, column_config={
        "Strategy": st.column_config.TextColumn(width=190),
        "Kind": st.column_config.TextColumn(width=110, help="Fundamental goes by company figures, technical by price alone, mixed by both"),
        "Yearly return": number(format="%.1f%%", help="Average per year, dividends included"),
        "Against S&P 500": number(format="%+.1f pts", help="Yearly return minus the S&P 500's, in percentage points"),
        first: number(format="%.1f%%", help="Yearly return in the first period"),
        second: number(format="%.1f%%", help="Yearly return in the second period, kept aside to see whether a lead held up"),
        "Worst drop": number(format="%.0f%%", help="The largest fall from a high point"),
        "t-stat": number(format="%.1f", help="Between -2 and 2, the gap to the S&P 500 could easily be luck"),
    })


def draw_limits(coverage, tried):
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
- **The test picks from the S&P 500 as it stood on each date.** The live list was chosen today, so testing it would
  only include companies that did well. The Strategies page keeps to the S&P 500 too, except for Balanced GARP, Deep Value,
  Quality Compounder and Defensive / Low Beta, which look at every stock.
- **The strategies were picked recently,** by people who know how these years turned out. Trying {tried} also gives luck
  {tried} chances, so one or two good-looking results would be expected even if none of them worked.
- **The period is short.** It starts in 2017, because before that too many companies are missing. It holds two sharp
  falls and one long rally led by a few very large companies. The years 2012 to 2017 are only used as an extra check, since a
  quarter to a third of the companies are missing there.
- **Real funds with the same ideas did about as well as the S&P 500.** Of five we compared with it since they opened, two finished
  ahead (MTUM slightly, SPMO clearly) and three behind (QUAL, SPHQ and COWZ). They charge fees and follow other rules than ours,
  but it shows how hard a lead is to keep.
- **Today's list uses fresher figures.** It takes the operating margin of the latest quarter from Yahoo Finance, where
  the test used twelve months from SEC filings, so the two can pick slightly different stocks.
- **Taxes are ignored,** and trading costs are assumed to be {COST_BPS / 100:.2f}% of each trade.
- **Filings can hold tagging errors.** A value that can't be read is left blank, which fails
  its filter or scores a neutral 50.
        """
    )
    with st.popover(f"Companies without price history ({len(missing)})"):
        st.write(", ".join(missing))


def after_missing(row):
    """The return in the years before the first test date, less the allowance for missing companies."""
    return row["earlyReturn"] - max(row["earlyAllowance"], 0)


def early_years(row, market):
    """The fifth check in numbers. It has two parts, so a strategy can be ahead of the S&P 500 and still fail."""
    text = f"{after_missing(row):.1%} a year against {market['earlyReturn']:.1%} from 2012 to early 2017, after taking off {max(row['earlyAllowance'], 0):.1%}"
    if not row["earlyYears"] and after_missing(row) > market["earlyReturn"]:
        text += ", but behind owning every stock in our data"
    return text


def draw_checks(row, market):
    """What the strategy had to do to count as having beaten the S&P 500, with its numbers."""
    allowance = max(row["allowance"], 0)
    split = strategy_test.SPLIT.year
    numbers = {
        "firstPeriod": f"{row['firstReturn']:.1%} a year against {market['firstReturn']:.1%}, up to the end of {split}",
        "secondPeriod": f"{row['secondReturn']:.1%} a year against {market['secondReturn']:.1%}, from {split + 1} to today",
        "afterAllowance": f"{row['costlyReturn'] - allowance:.1%} a year against {market['cagr']:.1%}, after taking off {allowance:.1%}",
        "otherMonths": f"The weaker of the two finished {abs(row['worstOtherGap']) * 100:.1f} points a year "
                       f"{'ahead' if row['worstOtherGap'] > 0 else 'behind'}",
        "earlyYears": early_years(row, market),
    }
    for key, title in strategy_test.CHECKS.items():
        icon = ":material/check_circle:" if row[key] else ":material/cancel:"
        st.markdown(f"{icon} **{title.replace('SPY', 'the S&P 500')}.** {'Yes' if row[key] else 'No'}. {numbers[key]}.")


def draw_tabs(current):
    """The tests belong to the strategies, so the two pages link to each other at the top."""
    if country_choice.has("Backtest"):
        data.page_tabs(current, {"Strategies": ("Pick a strategy", {}), "Backtest": ("All test results", {})})


def draw_backtest(colors):
    try:
        results = load_results()
        coverage = load_coverage(COVERAGE_FILE.stat().st_mtime_ns)
    except FileNotFoundError:
        st.info("**No backtest data yet.** Run `python fetch_backtest_data.py` to create it.")
        return

    values, metrics = results["values"], results["metrics"]
    names = sorted(results["holdings"], key=lambda name: -metrics.loc[name, "cagr"])
    with blocks.block("intro"):
        data.page_title("Strategies", f"How {len(names)} strategies would have done against the S&P 500, including the ones that failed.")
        draw_tabs("Backtest")
        st.markdown(
            f"**{describe(metrics, names)}** Most strategies buy their top {TOP_N} S&P 500 stocks in equal amounts "
            f"and refresh them every quarter, using only prices and SEC filings that were already out. "
            f"{values.index[0]:%B %Y} to {values.index[-1]:%B %Y}."
        )
    with blocks.block("table", "How each one did", "The rules and the pass mark were written down before any test was run, and every result is shown."):
        draw_table(metrics)
        with st.expander("What each strategy does"):
            st.markdown("\n".join(f"- **{name}:** {about_strategy(name)}" for name in sorted(names)))
        st.caption("A hypothetical test, not a record of real trades. Past results don't predict future returns.")
        blocks.words([
            ("S&P 500", "About 500 of the largest US companies. Its results here are those of SPY, a fund that follows it"),
            ("Trend", "How much a stock rose over the past twelve months, leaving out the latest one"),
            ("Worst drop", "The largest fall from a high point"),
            ("t-stat", "How sure the test can be that a gap wasn't luck. Between -2 and 2, it could easily be luck"),
            ("Equal-weight S&P 500", "Owning the same amount of every stock in the index"),
        ])

    with blocks.block("chart", "One strategy over the years"):
        chosen = st.selectbox("Strategy to chart", names, key="backtest_preset", format_func=plain_name)
        shown = values[[chosen, backtest.BENCHMARK, EVERYTHING]].rename(columns=plain_name)
        st.markdown(f"**Growth of ${STARTING_AMOUNT:,}**")
        site_chart.lines(shown * STARTING_AMOUNT, colors, "backtest_growth", height=420, digits=0, candles=True)
        st.caption(site_chart.CANDLES_NOTE)
        st.markdown("**Drop from the previous high**")
        site_chart.lines(backtest.drawdown(shown) * 100, colors, "backtest_falls", unit="%", together=False, height=300)

    with blocks.block("checks", f"Did {plain_name(chosen)} beat the S&P 500?", "It had to pass all five checks to count."):
        draw_checks(metrics.loc[chosen], metrics.loc[backtest.BENCHMARK])
        waits = " and ".join(str(days) for days in strategy_test.WAITS)
        st.caption(
            f"Trading later means one and two months later, or {waits} trading days for a strategy that trades every month. "
            "The allowance is there because companies that failed or were bought are missing from free price data. It is how much "
            "owning every stock in our data beat RSP, a real fund that owns the S&P 500 in equal amounts. "
            "Strategies that only own funds need none."
        )

    with blocks.block("held", "What the strategy held"):
        picks = results["holdings"][chosen]
        date = st.selectbox(
            "Date", sorted(picks, reverse=True), format_func=lambda d: f"{d:%B %d, %Y}",
            key="backtest_date",
        )
        held = picks[date]
        st.write(", ".join(held) if held else "The strategy held Treasury bills.")
        if "funds" not in technical.RULES.get(chosen, {}) and 0 < len(held) * backtest.MAX_WEIGHT < 1:
            cash = 1 - len(held) * backtest.MAX_WEIGHT
            st.caption(f"With so few stocks passing, {cash:.0%} sat in Treasury bills.")
        st.download_button(
            "Download daily values (CSV)", values.round(5).to_csv().encode(), "backtest_daily_values.csv",
            "text/csv",
        )

    with blocks.block("limits", "What this test can't tell you"):
        draw_limits(coverage, len(names))

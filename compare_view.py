"""The Compare page: stocks side by side. Its second tab, their returns, is returns_view.py."""

import numpy as np
import pandas as pd
import streamlit as st

import blocks
import countries
import country_choice
import scan_engine as scans
import tables
import tool_data as data

MOST = 10
OTHER_BUSINESS = 20
START = {"us": ["AAPL", "MSFT", "GOOGL"], "in": ["TCS.NS", "INFY.NS", "HCLTECH.NS"]}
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
    """The companies most like this one in business and size, closest first.

    A company of the same industry comes first unless another one of the sector is OTHER_BUSINESS times closer in size.
    Without that, the peers of a giant in a small industry would be companies a thousandth of its size.
    """
    stock = table.loc[ticker]
    industry = table["industry"].eq(stock["industry"]) if pd.notna(stock.get("industry")) else pd.Series(False, index=table.index)
    others = table[(industry | table["sector"].eq(stock["sector"])) & table["company"].ne(stock["company"]) & (table["marketCap"] > 0)]
    distance = np.abs(np.log(others["marketCap"] / stock["marketCap"])) + np.where(industry[others.index], 0, np.log(OTHER_BUSINESS))
    return distance.sort_values().head(count).index.tolist()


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
        return f"${value:,.1f}B" if country_choice.current() is countries.US else f"₹{countries.grouped(value, 0, countries.INDIA)} cr"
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
    known = data.metrics()
    for name, lower in SECTIONS[section].items():
        if name not in known:
            continue
        values = scans.in_units(table.loc[tickers], name)
        unit = scans.FIELDS[name].unit
        rows.append({"Metric": name, **{countries.short(t): show(values[t], unit) for t in tickers}, "Median": show(values.median(), unit)})
        best.append(best_of(name, values, lower))
    return pd.DataFrame(rows).set_index("Metric"), best


def draw_tabs(current, tickers):
    """The numbers and the returns of the same stocks are two pages, with the list carried from one to the other."""
    data.page_tabs(current, {"Compare": ("Key numbers", {"stocks": ",".join(tickers)}), "Returns": ("Returns", {"hold": ",".join(tickers)})})


def draw_compare(colors):
    table, kept = data.scan_table(), country_choice.stored("kept_compare")
    if "compare" in st.session_state and not set(st.session_state["compare"]) <= set(table.index):  # from another country
        del st.session_state["compare"]
    if "compare" not in st.session_state:
        asked = st.query_params.get("stocks", "").upper().split(",")
        saved = st.session_state.get(kept, START[country_choice.current().code])
        st.session_state["compare"] = ([t for t in dict.fromkeys(asked) if t in table.index] or [t for t in saved if t in table.index])[:MOST]
    with blocks.block("intro"):
        data.page_title("Compare", "Put up to ten stocks side by side, and see which is best on each number.")
        draw_tabs("Compare", st.session_state["compare"])
        picker, peers = st.columns([4, 1.2], vertical_alignment="bottom")
        tickers = picker.multiselect(
            "Stocks", sorted(table.index), select_all=False, key="compare", max_selections=MOST, format_func=data.name_of(),
            placeholder="Search ticker or company",
        )
        if not tickers:
            st.info("Pick at least one stock to start.")
            return
        peers.button("Add similar companies", on_click=_add_peers, args=(table,), width="stretch", disabled=len(tickers) >= MOST,
                     help=f"Adds companies from {countries.short(tickers[0])}'s industry that are closest in size")
    st.session_state[kept] = tickers
    st.query_params["stocks"] = ",".join(tickers)

    with blocks.block("table", "Side by side", "The best value in each row is in green."):
        sections = [name for name, metrics in SECTIONS.items() if set(metrics) & set(data.metrics())]
        section = st.segmented_control("Metrics", sections, default="Valuation", required=True, key="compare_section", label_visibility="collapsed")
        shown, best = side_by_side(table, tickers, section)
        short_best = [ticker and countries.short(ticker) for ticker in best]
        bold = f"color: {colors['accent']}; font-weight: 600"
        styled = shown.style.apply(lambda row: [bold if t == short_best[shown.index.get_loc(row.name)] else "" for t in shown.columns], axis=1)
        tables.draw(styled, row_height=36, height=36 * (len(shown) + 1) + 3, column_config={
            "Metric": st.column_config.TextColumn(width=190), **{countries.short(t): st.column_config.TextColumn(help=table.at[t, "company"]) for t in tickers},
        })
        data.explain(shown.index)
        export = pd.concat([side_by_side(table, tickers, name)[0].assign(Section=name) for name in sections])
        st.download_button("Export comparison (CSV)", export.to_csv().encode("utf-8-sig"), "bullknight-comparison.csv", "text/csv", icon=":material/download:", type="primary")
        st.caption("This page's address keeps the list.")

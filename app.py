"""Streamlit dashboard. Reads the saved CSVs only and never calls Yahoo Finance.

Run with:  streamlit run app.py
"""

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import screener_engine as engine

DATA_DIR = Path(__file__).resolve().parent / "data"
STOCKS_FILE = DATA_DIR / "stock_data.csv"
PRICES_FILE = DATA_DIR / "prices.csv"

CORRELATION_LIMIT = 0.75
CORRELATION_STOCKS = 10
STALE_AFTER_DAYS = 14

# Slider ranges. The loosest end of each slider switches that filter off.
PE_OFF, DE_OFF, ROE_OFF, GROWTH_OFF = 80, 5.0, -10, -20

PRESETS = {
    "Balanced GARP (Default)": {
        "about": "Growth at a reasonable price: solid growth and quality without overpaying.",
        "max_pe": 35, "max_de": 2.0, "min_roe": 10, "min_growth": 3, "fcf": True,
        "w_val": 30, "w_qual": 30, "w_growth": 25, "w_risk": 15,
    },
    "Deep Value": {
        "about": "Low prices relative to earnings, book value and cash flow.",
        "max_pe": 18, "max_de": 2.5, "min_roe": 5, "min_growth": GROWTH_OFF, "fcf": True,
        "w_val": 60, "w_qual": 20, "w_growth": 5, "w_risk": 15,
    },
    "Quality Compounder": {
        "about": "Highly profitable businesses that keep growing, even at a higher price.",
        "max_pe": 50, "max_de": 1.5, "min_roe": 20, "min_growth": 5, "fcf": True,
        "w_val": 10, "w_qual": 50, "w_growth": 30, "w_risk": 10,
    },
    "Defensive / Low Beta": {
        "about": "Steadier stocks that tend to move less than the market.",
        "max_pe": 30, "max_de": 2.0, "min_roe": 8, "min_growth": 0, "fcf": False,
        "w_val": 15, "w_qual": 15, "w_growth": 0, "w_risk": 70,
    },
}
DEFAULT_PRESET = next(iter(PRESETS))
CONTROL_KEYS = [key for key in PRESETS[DEFAULT_PRESET] if key != "about"]

# Each sector keeps its color no matter which sectors are on screen.
SECTOR_COLORS = {
    "Information Technology": "#257de0",
    "Communication Services": "#f47230",
    "Consumer Discretionary": "#00b894",
    "Consumer Staples": "#f2a600",
    "Health Care": "#ee7fac",
    "Financials": "#008a17",
    "Industrials": "#6a4ce2",
    "Energy": "#ec4647",
    "Utilities": "#19a7c7",
    "Real Estate": "#a0622d",
    "Materials": "#7a8796",
}
OTHER_COLOR = "#b0b0b0"

st.set_page_config(page_title="US Fundamental Screener", page_icon="📊", layout="wide")
st.html("<style>.block-container {padding-top: 3rem; max-width: 1400px;}</style>")


# ---------------------------------------------------------------- data

# The file's modified time is part of the cache key, so refreshed data is picked up at once.
@st.cache_data(show_spinner=False)
def load_stocks(modified):
    return pd.read_csv(STOCKS_FILE, keep_default_na=False, na_values=[""])


@st.cache_data(show_spinner=False)
def load_prices(modified):
    return pd.read_csv(PRICES_FILE, index_col="date", parse_dates=["date"]).sort_index()


def load_data():
    try:
        stocks = load_stocks(STOCKS_FILE.stat().st_mtime_ns)
        prices = load_prices(PRICES_FILE.stat().st_mtime_ns)
    except FileNotFoundError:
        st.title("US Fundamental Screener")
        st.info(
            "**No data yet.** Run `python fetch_data.py` once to create the `data/` folder, "
            "then refresh this page. If the app is deployed, commit `data/` to GitHub too.",
            icon="📥",
        )
        st.stop()
    except (ValueError, KeyError) as error:
        st.error(f"The files in `data/` could not be read. Rerun `python fetch_data.py`. ({error})")
        st.stop()
    if stocks.empty or prices.empty:
        st.error("The files in `data/` are empty. Rerun `python fetch_data.py`.")
        st.stop()
    return stocks, prices


# ---------------------------------------------------------------- sidebar

def apply_preset():
    for key in CONTROL_KEYS:
        st.session_state[key] = PRESETS[st.session_state["preset"]][key]


def reset_everything():
    st.session_state["preset"] = DEFAULT_PRESET
    st.session_state["sectors"] = []
    st.session_state["tickers"] = []
    apply_preset()


def draw_sidebar(stocks):
    """Draw the controls and return the chosen settings."""
    if "preset" not in st.session_state:
        reset_everything()

    with st.sidebar:
        st.header("Strategy")
        preset = st.selectbox("Preset", list(PRESETS), key="preset", on_change=apply_preset)
        st.caption(PRESETS[preset]["about"])
        if any(st.session_state[key] != PRESETS[preset][key] for key in CONTROL_KEYS):
            st.button("Undo my changes to this preset", on_click=apply_preset, width="stretch")

        st.header("Universe")
        sectors = st.multiselect(
            "GICS sectors", sorted(stocks["sector"].unique()), key="sectors", placeholder="All sectors"
        )
        names = stocks.set_index("ticker")["company"].to_dict()
        tickers = st.multiselect(
            "Tickers", sorted(names), key="tickers", placeholder="Search by ticker or company",
            format_func=lambda ticker: f"{ticker} · {names.get(ticker, '')}",
        )

        st.header("Hard filters")
        st.caption("Slide to the loosest end to turn a filter off.")
        max_pe = st.slider("Max forward P/E", 5, PE_OFF, key="max_pe")
        max_de = st.slider("Max debt/equity", 0.0, DE_OFF, step=0.1, format="%.1fx", key="max_de")
        min_roe = st.slider("Min ROE", ROE_OFF, 50, format="%d%%", key="min_roe")
        min_growth = st.slider("Min revenue growth", GROWTH_OFF, 50, format="%d%%", key="min_growth")
        fcf = st.toggle("Positive free cash flow only", key="fcf")

        st.header("Score weights")
        weights = (
            st.slider("Value", 0, 100, key="w_val"),
            st.slider("Quality", 0, 100, key="w_qual"),
            st.slider("Growth", 0, 100, key="w_growth"),
            st.slider("Low risk", 0, 100, key="w_risk"),
        )
        shares = engine.normalize_weights(*weights)
        st.caption(
            "Scaled to 100%: "
            + " · ".join(
                f"{label} {share:.0%}"
                for label, share in zip(("Value", "Quality", "Growth", "Low risk"), shares)
            )
        )

    filters = {
        "max_pe": None if max_pe == PE_OFF else max_pe,
        "max_de": None if max_de == DE_OFF else max_de,
        "min_roe": None if min_roe == ROE_OFF else min_roe / 100,
        "min_rev_growth": None if min_growth == GROWTH_OFF else min_growth / 100,
        "require_positive_fcf": fcf,
    }
    return sectors, tickers, filters, weights


# ---------------------------------------------------------------- main page

def draw_header(prices):
    st.title("US Fundamental Screener")
    last_day = prices.index.max()
    st.caption(f"Ranks US large caps on value, quality, growth and risk. Prices through {last_day:%b %d, %Y}.")
    age = (pd.Timestamp.now().normalize() - last_day).days
    if age > STALE_AFTER_DAYS:
        st.warning(f"This data is {age} days old. Rerun `fetch_data.py` to refresh it.", icon="🕒")


def draw_kpis(scanned, passing):
    pe = passing.loc[passing["forwardPE"] > 0, "forwardPE"]
    roe = passing["returnOnEquity"].dropna() * 100
    columns = st.columns(4)
    columns[0].metric("Total scanned", len(scanned), border=True)
    columns[1].metric("Passing filters", len(passing), border=True)
    columns[2].metric(
        "Avg forward P/E", f"{pe.mean():.1f}" if len(pe) else "n/a", border=True,
        help=f"Average of the passing stocks. Median: {pe.median():.1f}" if len(pe) else None,
    )
    columns[3].metric(
        "Avg ROE", f"{roe.mean():.1f}%" if len(roe) else "n/a", border=True,
        help=(
            f"Average of the passing stocks. Median: {roe.median():.1f}%. "
            "Large buybacks can push a few companies' ROE very high."
        ) if len(roe) else None,
    )


def build_shortlist(top):
    """Table with units in the headers, used on screen and in the CSV download."""
    return pd.DataFrame({
        "Rank": range(1, len(top) + 1),
        "Ticker": top["ticker"].to_numpy(),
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
        "FCF ($B)": (top["freeCashflow"] / 1e9).round(2).to_numpy(),
        "Market cap ($B)": (top["marketCap"] / 1e9).round(1).to_numpy(),
        "Beta": top["beta"].round(2).to_numpy(),
        "Div. yield (%)": (top["dividendYield"] * 100).round(2).to_numpy(),
    })


def draw_leaderboard(passing):
    title, picker, download = st.columns([5, 2, 2], vertical_alignment="bottom")
    title.subheader("Leaderboard")
    rows = picker.selectbox("Stocks to show", (15, 20, 25), index=1, format_func=lambda n: f"Top {n}")
    shortlist = build_shortlist(passing.head(rows))
    download.download_button(
        "Download Shortlist CSV", shortlist.to_csv(index=False).encode("utf-8"),
        file_name="shortlist.csv", mime="text/csv", icon=":material/download:",
        type="primary", width="stretch", on_click="ignore",
        help="Upload it to Claude, Gemini or ChatGPT for a 10-K and red-flag review.",
    )

    formats = {
        "Forward P/E": "%.1f", "Trailing P/E": "%.1f", "PEG": "%.2f", "P/B": "%.1f",
        "Debt/Equity (x)": "%.2f", "ROE (%)": "%.1f", "Op. margin (%)": "%.1f",
        "Rev. growth (%)": "%.1f", "FCF ($B)": "%.1f", "Market cap ($B)": "%,.0f",
        "Beta": "%.2f", "Div. yield (%)": "%.2f", "Value": "%.0f", "Quality": "%.0f",
        "Growth": "%.0f", "Low risk": "%.0f",
    }
    config = {name: st.column_config.NumberColumn(format=fmt) for name, fmt in formats.items()}
    config["Rank"] = st.column_config.NumberColumn(width="small", pinned=True)
    config["Ticker"] = st.column_config.TextColumn(width="small", pinned=True)
    config["Score"] = st.column_config.ProgressColumn(
        min_value=0, max_value=100, format="%.1f", color="blue"
    )
    st.dataframe(shortlist, hide_index=True, column_config=config, height=460)


def label_positions(data):
    """Pick a side for each ticker label so that neighbors don't print over each other."""
    sides = ("top center", "middle right", "bottom center", "middle left")
    near_x = max(data["forwardPE"].max() - data["forwardPE"].min(), 1) * 0.06
    near_y = max(data["growth"].max() - data["growth"].min(), 1) * 0.08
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


def draw_scatter(passing):
    st.subheader("Valuation vs. growth")
    data = passing[
        (passing["forwardPE"] > 0) & passing["revenueGrowth"].notna() & (passing["marketCap"] > 0)
    ].copy()
    if data.empty:
        st.info("None of the passing stocks has both a forward P/E and revenue growth to plot.")
        return

    data["growth"] = data["revenueGrowth"] * 100
    data["cap"] = data["marketCap"] / 1e9
    top_tickers = set(passing["ticker"].head(CORRELATION_STOCKS))
    data["label"] = data["ticker"].where(data["ticker"].isin(top_tickers), "")
    data = data.sort_values("growth", ascending=False)
    data["side"] = label_positions(data)
    colors = {sector: SECTOR_COLORS.get(sector, OTHER_COLOR) for sector in data["sector"].unique()}

    figure = px.scatter(
        data, x="forwardPE", y="growth", size="cap", color="sector", text="label",
        color_discrete_map=colors, category_orders={"sector": list(SECTOR_COLORS)},
        size_max=46, height=560, custom_data=["ticker", "company", "cap", "compositeScore", "side"],
        labels={"forwardPE": "Forward P/E", "growth": "Revenue growth (%)", "sector": "Sector"},
    )
    figure.update_traces(
        marker={"sizemin": 5, "opacity": 0.8, "line": {"width": 1.5, "color": "white"}},
        hovertemplate=(
            "<b>%{customdata[0]}</b> · %{customdata[1]}<br>Forward P/E %{x:.1f}<br>"
            "Revenue growth %{y:.1f}%<br>Market cap $%{customdata[2]:,.0f}B<br>"
            "Score %{customdata[3]:.1f}<extra></extra>"
        ),
    )
    figure.for_each_trace(lambda trace: trace.update(textposition=[row[4] for row in trace.customdata]))
    figure.update_layout(margin={"t": 20, "b": 10}, legend_title_text="")
    st.plotly_chart(figure)

    note = "Top left is the sweet spot: faster growth at a lower price. Bubble size is market cap. "
    note += f"Labels mark the top {CORRELATION_STOCKS} ranked stocks."
    hidden = len(passing) - len(data)
    if hidden:
        note += f" Not shown because of missing or negative figures: {hidden}."
    st.caption(note)


def draw_correlation(passing, prices):
    st.subheader(f"How the top {CORRELATION_STOCKS} move together")
    top = passing["ticker"].head(CORRELATION_STOCKS).tolist()
    matrix = engine.compute_correlation_matrix(prices, top)
    if len(matrix) < 2:
        st.info("Correlation needs at least two passing stocks with price history. Loosen a filter.")
        return

    pairs = engine.flag_concentration_risk(matrix, CORRELATION_LIMIT)
    if pairs.empty:
        st.success(f"No pair is above {CORRELATION_LIMIT}. These stocks diversify each other.", icon="✅")
    else:
        listed = ", ".join(
            f"**{pair.ticker_a} / {pair.ticker_b}** ({pair.correlation:.2f})"
            for pair in pairs.itertuples()
        )
        st.warning(
            f"**Concentration risk.** Pairs with correlation above {CORRELATION_LIMIT}: {listed}. "
            "Owning both adds less diversification than it seems.",
            icon="⚠️",
        )

    figure = px.imshow(
        matrix, zmin=-1, zmax=1, text_auto=".2f", aspect="auto", height=560,
        color_continuous_scale=["#257de0", "#efefef", "#ec4647"], labels={"color": "Correlation"},
    )
    figure.update_traces(
        xgap=2, ygap=2, hovertemplate="%{y} and %{x}: %{z:.2f}<extra></extra>"
    )
    figure.update_xaxes(title=None, side="top")
    figure.update_yaxes(title=None)
    figure.update_layout(margin={"t": 40, "b": 10})
    st.plotly_chart(figure)

    caption = "Daily returns over one year. 1 means two stocks move in lockstep, 0 means no link."
    missing = [ticker for ticker in top if ticker not in matrix.columns]
    if missing:
        caption += " No price history: " + ", ".join(missing) + "."
    st.caption(caption)


def draw_methodology():
    st.subheader("How the ranking works")
    with st.expander("1. Score every stock from 0 to 100", expanded=True):
        st.markdown(
            """
Each metric becomes a percentile rank against every stock in the universe, so 90 means better than
about 90% of them. Ranks keep one extreme number from dominating the result.

| Pillar | Metrics | Better is |
|---|---|---|
| **Value** | Forward P/E, PEG, price/book, free cash flow yield | Low multiples, high yield |
| **Quality** | Return on equity, operating margin | High |
| **Growth** | Revenue growth, latest quarter vs. a year earlier | High |
| **Low risk** | Beta (counts double), debt/equity | Low |

**Composite score** = the weighted average of the four pillars, using the sidebar weights scaled to 100%.

- A negative P/E, PEG or price/book ranks as the worst value, not the cheapest.
- A missing metric scores a neutral 50.
- Scores always compare against the full universe, so moving a filter never changes a stock's score.
            """
        )
    with st.expander("2. Remove stocks that break a rule"):
        st.markdown(
            """
A stock must pass every hard filter to be ranked. Missing data fails the filter, because it can't be
checked. The exception is Financials with no reported debt/equity or free cash flow, since customer
deposits make those figures meaningless for banks.
            """
        )
    with st.expander("3. Check that the winners are different from each other"):
        st.markdown(
            f"""
The correlation tab compares one year of daily returns for the top {CORRELATION_STOCKS} stocks and
flags any pair above {CORRELATION_LIMIT}. Ten stocks that all move together behave like one large bet.
            """
        )
    with st.expander("Limits to know about"):
        st.markdown(
            """
- **This is a starting list, not advice.** Read the 10-K before acting on any result.
- **Sectors aren't adjusted for.** Utilities carry more debt and software earns higher margins by
  nature. Use the sector filter to compare like with like.
- **REIT earnings look weak** because depreciation is deducted, so their P/E is less useful.
- **Heavy investment can fail the cash flow filter.** Utilities and companies building data centers
  can show negative free cash flow while still being profitable. Turn the toggle off to include them.
- **The data comes from Yahoo Finance** and can be late or wrong. Confirm key figures in SEC filings.
- **The weights are judgment calls** and have not been backtested.
            """
        )
    with st.expander("Stage 2 roadmap"):
        st.markdown(
            """
| Layer | Stage 1 (now) | Stage 2 |
|---|---|---|
| Data | `fetch_data.py` writes CSV files | The same script on a schedule, writing to PostgreSQL |
| Logic | `screener_engine.py` | **Unchanged**, imported by FastAPI |
| Interface | `app.py` in Streamlit | Next.js and React calling the API |

The engine has no Streamlit code, no network calls and no file access, so it can move as is.
            """
        )


def main():
    stocks, prices = load_data()
    sectors, tickers, filters, weights = draw_sidebar(stocks)

    ranked = engine.compute_composite_score(stocks, *weights)
    if sectors:
        ranked = ranked[ranked["sector"].isin(sectors)]
    if tickers:
        ranked = ranked[ranked["ticker"].isin(tickers)]
    passing = engine.apply_hard_filters(ranked, **filters)

    draw_header(prices)
    draw_kpis(ranked, passing)

    if passing.empty:
        st.info(
            "**No stocks pass these filters.** Raise the maximum P/E or debt/equity, "
            "lower the minimum ROE or growth, or clear the sector and ticker boxes.",
            icon="🔍",
        )
        st.button("Reset everything", on_click=reset_everything, type="primary")
    else:
        draw_leaderboard(passing)

    scatter_tab, correlation_tab, method_tab = st.tabs(
        ["Valuation vs. Growth", "Correlation Heatmap", "Methodology & Roadmap"]
    )
    with scatter_tab:
        if passing.empty:
            st.caption("Nothing to plot yet.")
        else:
            draw_scatter(passing)
    with correlation_tab:
        if passing.empty:
            st.caption("Nothing to compare yet.")
        else:
            draw_correlation(passing, prices)
    with method_tab:
        draw_methodology()


main()

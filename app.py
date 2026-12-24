"""Streamlit dashboard. Reads the saved CSVs only and never calls Yahoo Finance.

Run with:  streamlit run app.py
"""

import html
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

import screener_engine as engine

DATA_DIR = Path(__file__).resolve().parent / "data"
STOCKS_FILE = DATA_DIR / "stock_data.csv"
PRICES_FILE = DATA_DIR / "prices.csv"

CORRELATION_LIMIT = 0.75
CORRELATION_STOCKS = 10
QUICK_CHECK_STOCKS = 5
STALE_AFTER_DAYS = 14

# Slider ranges. The loosest end of each slider switches that filter off.
PE_OFF, DE_OFF, ROE_OFF, GROWTH_OFF = 80, 5.0, -10, -20

PRESETS = {
    "Balanced GARP (Default)": {
        "about": "Growth at a reasonable price: solid growth and quality without overpaying.",
        "max_pe": 25, "max_de": 1.0, "min_roe": 15, "min_growth": 5, "fcf": True,
        "w_val": 35, "w_qual": 35, "w_growth": 20, "w_risk": 10,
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
    "Information Technology": "#2dd4bf",
    "Financials": "#4b8df8",
    "Health Care": "#a970f0",
    "Industrials": "#4cc764",
    "Communication Services": "#f58a4b",
    "Consumer Discretionary": "#f472b6",
    "Consumer Staples": "#facc15",
    "Energy": "#ef6464",
    "Utilities": "#38c6f4",
    "Real Estate": "#c08a5a",
    "Materials": "#94a3b8",
}
OTHER_COLOR = "#cbd5e1"
# Low correlation is green (diversifying) and high correlation is red (concentrated).
CORRELATION_SCALE = ["#4fa998", "#cfe39a", "#fbe79a", "#f9b27c", "#f4775f"]

CSS = """
<style>
:root {--bar: 68px; --panel: #1e293b; --line: #334155; --muted: #94a3b8;}

/* Title bar across the full width, above the sidebar */
.topbar {position: fixed; inset: 0 0 auto 0; height: var(--bar); z-index: 999980; padding: 10px 24px;
  background: var(--panel); border-bottom: 1px solid var(--line); pointer-events: none;
  box-sizing: border-box; overflow: hidden;}
.topbar h1 {font-size: 1.25rem; font-weight: 700; line-height: 1.4; margin: 0; padding: 0; white-space: nowrap;}
.topbar p {font-size: .82rem; color: var(--muted); margin: 0; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis;}
.topbar .tag {background: #334155; border-radius: 4px; padding: 1px 7px; margin-left: 6px; font-size: .75rem;}
[data-testid="stHeader"] {background: transparent; z-index: 999985;}
[data-testid="stSidebar"] {top: var(--bar); height: calc(100% - var(--bar)); border-right: 1px solid var(--line);}
[data-testid="stExpandSidebarButton"] {position: fixed; top: calc(var(--bar) + 6px); left: 10px;}
.block-container {padding: calc(var(--bar) + 28px) 1.6rem 3rem; max-width: 1500px;}

/* Cards */
[data-testid="stMetric"], [class*="st-key-card"] {background: var(--panel); border-color: var(--line);}
[data-testid="stMetricLabel"] {color: var(--muted);}
[data-testid="stMetricValue"] {font-size: 1.4rem; font-weight: 700;}
.card-title {font-weight: 600; font-size: 1rem;}

/* Sidebar rows: name on the left, value on the right */
.section {color: var(--muted); font-size: .8rem; letter-spacing: .03em;}
.row {display: flex; justify-content: space-between; font-size: .88rem; margin-bottom: -.7rem;}
.row b {font-family: ui-monospace, Menlo, Consolas, monospace; font-weight: 500;}
[data-testid="stSidebarHeader"] {height: 2rem; padding-top: .3rem; margin: 0;}
[data-testid="stSidebarUserContent"] {padding-top: 0;}
[data-testid="stSidebar"] hr {margin: .3rem 0;}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {gap: .4rem;}
/* The value sits in the row above, so the bubble only shows while a slider is in use */
[data-testid="stSidebar"] [data-testid="stSliderThumbValue"] {opacity: 0;}
[data-testid="stSlider"]:is(:active, :has(:active, :focus-visible)) [data-testid="stSliderThumbValue"] {opacity: 1;}
[data-testid="stSidebar"] [data-testid="stSliderTickBar"] {display: none;}

@media (max-width: 640px) {
  .topbar {padding: 10px 14px;}
  .topbar h1 {font-size: .86rem;}
  .topbar p {font-size: .75rem; max-width: 72%;}
  .topbar .tag {display: none;}
}
</style>
"""

st.set_page_config(page_title="US Automated Fundamental Screener", page_icon="📊", layout="wide")
st.html(CSS)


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
        draw_header()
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


def section(title):
    st.divider()
    st.html(f'<div class="section">{title}</div>')


def slider_row(name, value, *args, **kwargs):
    """A slider with its name on the left and its current value on the right."""
    st.html(f'<div class="row"><span>{html.escape(name)}</span><b>{value}</b></div>')
    return st.slider(name, *args, label_visibility="collapsed", **kwargs)


def draw_sidebar(stocks):
    """Draw the controls. Returns the settings and a slot for the download button."""
    if "preset" not in st.session_state:
        reset_everything()
    state = st.session_state

    with st.sidebar:
        preset = st.selectbox(
            "Preset Strategy", list(PRESETS), key="preset", on_change=apply_preset,
            help="\n\n".join(f"**{name}:** {values['about']}" for name, values in PRESETS.items()),
        )
        if any(state[key] != PRESETS[preset][key] for key in CONTROL_KEYS):
            st.button("Undo my changes to this preset", on_click=apply_preset, width="stretch")

        section("HARD FILTERS")
        max_pe = slider_row(
            "Max Forward P/E", "Off" if state["max_pe"] == PE_OFF else f"{state['max_pe']:.1f}",
            5, PE_OFF, key="max_pe",
        )
        max_de = slider_row(
            "Max Debt-to-Equity", "Off" if state["max_de"] == DE_OFF else f"{state['max_de']:.2f}",
            0.0, DE_OFF, step=0.1, format="%.1f", key="max_de",
        )
        min_roe = slider_row(
            "Min ROE %", "Off" if state["min_roe"] == ROE_OFF else f"{state['min_roe']:.1f}%",
            ROE_OFF, 50, format="%d%%", key="min_roe",
        )
        min_growth = slider_row(
            "Min Revenue Growth % (YoY)",
            "Off" if state["min_growth"] == GROWTH_OFF else f"{state['min_growth']:.1f}%",
            GROWTH_OFF, 50, format="%d%%", key="min_growth",
        )
        fcf = st.toggle("Positive Free Cash Flow (FCF)", key="fcf")
        st.caption("Slide a filter to its loosest end to turn it off.")

        section("SCORING WEIGHTS (Total 100%)")
        weight_rows = {
            "w_val": "Valuation (P/E, PEG, P/B, FCF)",
            "w_qual": "Quality (ROE, Margins)",
            "w_growth": "Growth (Revenue)",
            "w_risk": "Risk & Balance Sheet",
        }
        shares = engine.normalize_weights(*(state[key] for key in weight_rows))
        weights = [
            slider_row(name, f"{share:.0%}", 0, 100, key=key)
            for (key, name), share in zip(weight_rows.items(), shares)
        ]

        st.divider()
        all_sectors = sorted(stocks["sector"].unique())
        sectors = st.multiselect(
            "Sector Filter", all_sectors, key="sectors", placeholder=f"All {len(all_sectors)} Sectors Selected"
        )
        names = stocks.set_index("ticker")["company"].to_dict()
        tickers = st.multiselect(
            "Ticker Search", sorted(names), key="tickers", placeholder="Ticker or company",
            format_func=lambda ticker: f"{ticker} · {names.get(ticker, '')}",
        )
        st.divider()
        download_slot = st.empty()

    filters = {
        "max_pe": None if max_pe == PE_OFF else max_pe,
        "max_de": None if max_de == DE_OFF else max_de,
        "min_roe": None if min_roe == ROE_OFF else min_roe / 100,
        "min_rev_growth": None if min_growth == GROWTH_OFF else min_growth / 100,
        "require_positive_fcf": fcf,
    }
    return sectors, tickers, filters, weights, download_slot


# ---------------------------------------------------------------- main page

def draw_header(prices=None):
    dated = f" • Prices through {prices.index.max():%b %d, %Y}" if prices is not None else ""
    st.html(
        '<div class="topbar"><h1>US Automated Fundamental Screener</h1>'
        f"<p>Stage 1 • Quantitative Equity Research &amp; Portfolio Selection{dated}"
        '<span class="tag">Wharton Mode / General Investor</span></p></div>'
    )


def warn_if_stale(prices):
    age = (pd.Timestamp.now().normalize() - prices.index.max()).days
    if age > STALE_AFTER_DAYS:
        st.warning(f"This data is {age} days old. Rerun `fetch_data.py` to refresh it.", icon="🕒")


def card(name):
    return st.container(border=True, key=f"card-{name}")


def card_title(text):
    st.html(f'<div class="card-title">{html.escape(text)}</div>')


def draw_kpis(scanned, passing):
    pe = passing.loc[passing["forwardPE"] > 0, "forwardPE"]
    roe = passing["returnOnEquity"].dropna() * 100
    share = len(passing) / len(scanned) if len(scanned) else 0
    columns = st.columns(4)
    columns[0].metric("Total Scanned", f"{len(scanned)} Stocks", border=True)
    columns[1].metric("Passing Filters", f"{len(passing)} / {len(scanned)} ({share:.1%})", border=True)
    columns[2].metric(
        "Avg Forward P/E", f"{pe.mean():.1f}x" if len(pe) else "n/a", border=True,
        help=f"Average of the passing stocks. Median: {pe.median():.1f}x" if len(pe) else None,
    )
    columns[3].metric(
        "Avg Return on Equity", f"{roe.mean():.1f}%" if len(roe) else "n/a", border=True,
        help=(
            f"Average of the passing stocks. Median: {roe.median():.1f}%. "
            "Large buybacks can push a few companies' ROE very high."
        ) if len(roe) else None,
    )


def build_shortlist(top):
    """Every metric with units in the headers, for the CSV download."""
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


def draw_download(slot, shortlist):
    slot.download_button(
        "Download Shortlist (CSV)", shortlist.to_csv(index=False).encode("utf-8"),
        file_name="shortlist.csv", mime="text/csv", icon=":material/download:",
        width="stretch", on_click="ignore", disabled=shortlist.empty,
        help="Holds every metric. Upload it to Claude, Gemini or ChatGPT for a 10-K and red-flag review.",
    )


def draw_leaderboard(passing):
    """Draw the ranked table and return how many stocks it shows."""
    with card("table"):
        title, picker = st.columns([5, 1], vertical_alignment="center")
        with title:
            card_title("Top Shortlisted Stocks (Sorted by Composite Score)")
        rows = picker.selectbox(
            "Stocks to show", (15, 20, 25), index=1, format_func=lambda n: f"Top {n}",
            label_visibility="collapsed",
        )
        top = passing.head(rows)
        table = pd.DataFrame({
            "Rank": range(1, len(top) + 1),
            "Ticker": top["ticker"].to_numpy(),
            "Company": top["company"].to_numpy(),
            "Sector": top["sector"].to_numpy(),
            "Fwd P/E": top["forwardPE"].to_numpy(),
            "ROE %": (top["returnOnEquity"] * 100).to_numpy(),
            "Rev Growth %": (top["revenueGrowth"] * 100).to_numpy(),
            "D/E": top["debtToEquity"].to_numpy(),
            "FCF (M$)": (top["freeCashflow"] / 1e6).to_numpy(),
            "Score (/100)": top["compositeScore"].to_numpy(),
        })
        number, text = st.column_config.NumberColumn, st.column_config.TextColumn
        config = {
            "Rank": number(width=50),
            "Ticker": text(width=65),
            "Company": text(width=165),
            "Sector": text(width=175),
            "Fwd P/E": number(format="%.1f", width=70),
            "ROE %": number(format="%.1f%%", width=75),
            "Rev Growth %": number(
                format="%.1f%%", width=105, help="Latest quarter compared with a year earlier"
            ),
            "D/E": number(format="%.2f", width=55),
            "FCF (M$)": number(format="$%,.0fM", width=95),
            "Score (/100)": number(format="%.1f", width=100, help="Composite score"),
        }
        visible_rows = min(len(table), 8)
        st.dataframe(
            table, hide_index=True, column_config=config, row_height=35,
            height=35 * (visible_rows + 1) + 3,
        )
    return rows


def label_positions(data, near_x, near_y):
    """Pick a side for each ticker label so that neighbors don't print over each other."""
    sides = ("top center", "middle right", "bottom center", "middle left")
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


def draw_scatter(ranked, passing, filters, height, key, legend_below=False):
    """Plot the whole universe, with passing stocks bright and the rest faded."""
    data = ranked[
        (ranked["forwardPE"] > 0) & ranked["revenueGrowth"].notna() & (ranked["marketCap"] > 0)
    ].copy()
    data["passes"] = data["ticker"].isin(passing["ticker"])
    if not data["passes"].any():
        st.info("None of the passing stocks has both a forward P/E and revenue growth to plot.")
        return

    data["growth"] = data["revenueGrowth"] * 100
    data["cap"] = data["marketCap"] / 1e9
    data["status"] = np.where(data["passes"], "Passes your filters", "Filtered out")

    # Fit the axes to the passing stocks so one extreme outlier can't flatten the chart.
    shown = data[data["passes"]]
    x_end = max(shown["forwardPE"].max(), filters["max_pe"] or 0) * 1.35
    y_start = min(shown["growth"].min(), 0) - 8
    y_end = max(shown["growth"].max(), 20) * 1.18
    inside = data["forwardPE"].le(x_end) & data["growth"].between(y_start, y_end)
    outside = int((~inside).sum())
    data = data[inside].sort_values("growth", ascending=False)

    top_tickers = set(passing["ticker"].head(CORRELATION_STOCKS))
    data["label"] = data["ticker"].where(data["ticker"].isin(top_tickers), "")
    data["side"] = label_positions(data, x_end * 0.07, (y_end - y_start) * 0.07)
    data["opacity"] = np.where(data["passes"], 0.85, 0.22)
    colors = {sector: SECTOR_COLORS.get(sector, OTHER_COLOR) for sector in data["sector"].unique()}

    figure = px.scatter(
        data, x="forwardPE", y="growth", size="cap", color="sector", text="label",
        color_discrete_map=colors, category_orders={"sector": list(SECTOR_COLORS)},
        size_max=34, height=height,
        custom_data=["ticker", "company", "cap", "compositeScore", "status", "side", "opacity"],
        labels={"forwardPE": "Forward P/E", "growth": "Revenue growth (%)", "sector": "Sector"},
    )
    figure.update_traces(
        marker={"sizemin": 5, "line": {"width": 1, "color": "#1e293b"}},
        hovertemplate=(
            "<b>%{customdata[0]}</b> · %{customdata[1]}<br>Forward P/E %{x:.1f}<br>"
            "Revenue growth %{y:.1f}%<br>Market cap $%{customdata[2]:,.0f}B<br>"
            "Score %{customdata[3]:.1f}<br>%{customdata[4]}<extra></extra>"
        ),
    )
    figure.for_each_trace(lambda trace: trace.update(
        textposition=[row[5] for row in trace.customdata],
        marker_opacity=[row[6] for row in trace.customdata],
        showlegend=False,
    ))
    # Separate legend entries, so that sectors with faded stocks still get a readable color.
    for sector in [name for name in SECTOR_COLORS if name in colors] + sorted(set(colors) - set(SECTOR_COLORS)):
        figure.add_scatter(
            x=[None], y=[None], mode="markers", name=sector, legendgroup=sector,
            marker={"color": colors[sector], "size": 9},
        )

    if filters["max_pe"] is not None or filters["min_rev_growth"] is not None:
        is_garp = st.session_state["preset"] == DEFAULT_PRESET
        figure.add_shape(
            type="rect", layer="below", x0=0, x1=filters["max_pe"] or x_end, y1=y_end,
            y0=y_start if filters["min_rev_growth"] is None else filters["min_rev_growth"] * 100,
            fillcolor="rgba(45, 212, 191, 0.12)", line={"color": "#2dd4bf", "width": 1, "dash": "dot"},
            label={
                "text": "GARP Target Zone" if is_garp else "Target Zone",
                "textposition": "top right", "font": {"color": "#94a3b8", "size": 11},
            },
        )
    figure.update_xaxes(range=[0, x_end])
    figure.update_yaxes(range=[y_start, y_end])
    legend = {"title_text": "", "itemsizing": "constant"}
    if legend_below:
        legend |= {"orientation": "h", "yanchor": "top", "y": -0.2, "x": 0, "font_size": 11}
    figure.update_layout(
        margin={"t": 10, "b": 10, "l": 10, "r": 10}, paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", legend=legend,
    )
    st.plotly_chart(figure, key=key)

    note = (
        "The shaded zone is your P/E and growth limits. Faded stocks fail at least one filter. "
        f"Labels mark the top {CORRELATION_STOCKS}."
    )
    if outside:
        note += f" {outside} filtered-out stocks sit beyond the axes."
    st.caption(note)


def draw_correlation(passing, prices, count, height, key):
    """Heatmap of the top stocks, plus a pass or warning message."""
    top = passing["ticker"].head(count).tolist()
    matrix = engine.compute_correlation_matrix(prices, top)
    if len(matrix) < 2:
        st.info("Correlation needs at least two passing stocks with price history. Loosen a filter.")
        return

    # Every stock matches itself perfectly, so the diagonal is left blank.
    cells = matrix.mask(np.eye(len(matrix), dtype=bool))
    figure = px.imshow(
        cells, zmin=-0.5, zmax=1, text_auto=".2f", aspect="auto", height=height,
        color_continuous_scale=CORRELATION_SCALE, labels={"color": "Correlation"},
    )
    figure.update_traces(
        xgap=1, ygap=1, textfont={"color": "#0f172a"}, hoverongaps=False,
        hovertemplate="%{y} and %{x}: %{z:.2f}<extra></extra>",
    )
    figure.update_xaxes(title=None, side="top", showgrid=False)
    figure.update_yaxes(title=None, showgrid=False)
    figure.update_layout(
        margin={"t": 30, "b": 5, "l": 5, "r": 5}, paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", coloraxis_showscale=count > QUICK_CHECK_STOCKS,
    )
    st.plotly_chart(figure, key=key)

    pairs = engine.flag_concentration_risk(matrix, CORRELATION_LIMIT)
    if pairs.empty:
        st.markdown(f"✅ **Diversification Check: Pass**  \n(No pairs > {CORRELATION_LIMIT} correlation)")
    else:
        listed = ", ".join(
            f"**{pair.ticker_a} / {pair.ticker_b}** ({pair.correlation:.2f})"
            for pair in pairs.itertuples()
        )
        st.warning(f"**Diversification Check: Warning**  \nPairs > {CORRELATION_LIMIT}: {listed}", icon="⚠️")

    note = f"Top {len(matrix)} stocks, daily returns over one year. Green moves independently, red moves together."
    missing = [ticker for ticker in top if ticker not in matrix.columns]
    if missing:
        note += " No price history: " + ", ".join(missing) + "."
    st.caption(note)


def draw_methodology():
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


def draw_empty_state():
    st.info(
        "**No stocks pass these filters.** Raise the maximum P/E or debt-to-equity, "
        "lower the minimum ROE or growth, or clear the sector and ticker boxes.",
        icon="🔍",
    )
    st.button("Reset everything", on_click=reset_everything, type="primary")


def main():
    stocks, prices = load_data()
    draw_header(prices)
    sectors, tickers, filters, weights, download_slot = draw_sidebar(stocks)

    ranked = engine.compute_composite_score(stocks, *weights)
    if sectors:
        ranked = ranked[ranked["sector"].isin(sectors)]
    if tickers:
        ranked = ranked[ranked["ticker"].isin(tickers)]
    passing = engine.apply_hard_filters(ranked, **filters)

    warn_if_stale(prices)
    draw_kpis(ranked, passing)
    leaderboard_tab, scatter_tab, correlation_tab, method_tab = st.tabs(
        ["Leaderboard & Rankings", "Valuation vs Growth", "Correlation Heatmap", "Methodology"]
    )
    with method_tab:
        draw_methodology()

    if passing.empty:
        draw_download(download_slot, build_shortlist(passing))
        with leaderboard_tab:
            draw_empty_state()
        for tab in (scatter_tab, correlation_tab):
            tab.caption("Nothing to show until at least one stock passes the filters.")
        return

    with leaderboard_tab:
        rows = draw_leaderboard(passing)
        draw_download(download_slot, build_shortlist(passing.head(rows)))
        left, right = st.columns([7, 4])
        with left, card("scatter-small"):
            card_title("Valuation vs. Revenue Growth (Bubble size = Market Cap)")
            draw_scatter(ranked, passing, filters, 460, "scatter-small", legend_below=True)
        with right, card("correlation-small"):
            card_title("Quick Risk & Correlation Check")
            draw_correlation(passing, prices, QUICK_CHECK_STOCKS, 260, "correlation-small")
    with scatter_tab, card("scatter-large"):
        card_title("Valuation vs. Revenue Growth (Bubble size = Market Cap)")
        draw_scatter(ranked, passing, filters, 600, "scatter-large")
    with correlation_tab, card("correlation-large"):
        card_title(f"How the Top {CORRELATION_STOCKS} Move Together")
        draw_correlation(passing, prices, CORRELATION_STOCKS, 540, "correlation-large")


main()

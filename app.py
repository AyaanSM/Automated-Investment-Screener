"""Streamlit dashboard. Reads the saved CSVs only and never calls Yahoo Finance.

Run with:  streamlit run app.py
"""

import base64
import html
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

import fresh_code

fresh_code.forget_changed_modules()  # before the app's own imports, so a deploy never mixes old and new code

import screener_engine as engine
import stock_view
from backtest_view import draw_backtest
from calculators_view import draw_calculators
from charts_view import draw_charts
from compare_view import draw_compare
from filings_view import draw_filings_page, draw_stock_filings
from forensic_view import draw_flag_methodology, draw_red_flags, flag_labels
from funds_view import draw_funds
from landing_view import draw_landing
from listings_view import draw_listings
from markets_view import draw_markets
from owners_view import draw_owners, draw_stock_owners
from portfolio_view import draw_portfolio, draw_portfolio_method
from returns_view import draw_returns_page
from scans_view import draw_scans, draw_scans_method, draw_stock_scans
from settings import (
    BRAND, CORRELATION_LIMIT, CORRELATION_STOCKS, DE_OFF, DEFAULT_PRESET, GROWTH_OFF, PE_OFF, PRESETS, ROE_OFF,
    TAGLINE, preset_rules,
)
from tool_data import keep_pages, scan_matches
from watchlist_view import draw_watchlist

DATA_DIR = Path(__file__).resolve().parent / "data"
STOCKS_FILE = DATA_DIR / "stock_data.csv"
PRICES_FILE = DATA_DIR / "prices.csv"

FLAG_STOCKS = 20  # how many of the top stocks the Red flags tab opens with
STALE_AFTER_DAYS = 14

# Usage counts. Leave empty to switch them off.
GOATCOUNTER_CODE = ""  # "myscreener" if your GoatCounter address is myscreener.goatcounter.com

CONTROL_KEYS = [key for key in PRESETS[DEFAULT_PRESET] if key != "about"]

st.set_page_config(page_title=f"{BRAND}: {TAGLINE.lower()}", page_icon="🐑", layout="wide")

# One accent color carries every highlight. Everything else is white, ink or gray.
# The opening panel is the only large dark area, and GLOW is the same green made readable on it.
IS_DARK = st.context.theme.type == "dark"
if IS_DARK:
    ACCENT, HEAT, ZONE, SURFACE, PANEL, INK, MUTED, LINE, FADED = (
        "#4cc79b", "#1c7d5d", "rgba(76, 199, 155, 0.10)", "#16181a", "#212427", "#eceeee", "#a0a6ab",
        "#34383b", "#5b6166",
    )
    HERO, TINT = "#0f3529", "#1b2f28"
else:
    ACCENT, HEAT, ZONE, SURFACE, PANEL, INK, MUTED, LINE, FADED = (
        "#0b6b4f", "#0b6b4f", "rgba(11, 107, 79, 0.06)", "#ffffff", "#f3f5f4", "#202124", "#5f6670",
        "#e3e6e8", "#c3c8cc",
    )
    HERO, TINT = "#0a2b21", "#e9f4ef"
GLOW, HERO_TEXT, HERO_MUTED, HERD = "#5fe0ad", "#ffffff", "#b9cfc6", "#46695c"

st.html(f"""
<style>
.block-container {{max-width: 1320px; padding: 4.6rem 2.5rem 4rem;}}
[data-testid="stHeader"] {{background: transparent;}}

h1, h2, h3, .brand, .finding {{font-family: "Bricolage Grotesque", sans-serif;}}

/* Brand line, then a panel that says what the current screen found */
.brand-line {{display: flex; align-items: center; gap: .6rem; margin-bottom: .2rem;}}
.brand {{font-size: 1.55rem; font-weight: 700; letter-spacing: -.03em; line-height: 1;}}
.tagline {{color: {MUTED}; font-size: .95rem; margin-left: .35rem; padding-top: .3rem;}}
.hero {{background: {HERO}; color: {HERO_TEXT}; border-radius: 22px; padding: 2.2rem 2.4rem;
  display: flex; flex-wrap: wrap; align-items: center; gap: 1.5rem 2.5rem;}}
.hero-text {{flex: 1 1 380px; min-width: 0;}}
.finding {{color: {HERO_TEXT}; font-size: clamp(2rem, 3.9vw, 3.1rem); font-weight: 700; line-height: 1.04;
  letter-spacing: -.035em; margin: 0 0 1rem; padding: 0; text-wrap: balance;}}
.finding span {{display: block;}}
.hero p {{color: {HERO_MUTED}; font-size: 1.05rem; line-height: 1.55; margin: 0; max-width: 34em;}}
.hero p b {{color: {HERO_TEXT}; font-weight: 600;}}
.hero figure {{flex: 1 1 400px; min-width: 0; margin: 0;}}
.hero img {{display: block; width: 100%; height: auto;}}
.hero figcaption {{color: {HERO_MUTED}; font-size: .85rem; line-height: 1.45; margin-top: .5rem;}}

/* Pages other than the screener open with a plain title */
.page-title {{font-size: clamp(2rem, 3.6vw, 2.8rem); font-weight: 700; letter-spacing: -.035em; line-height: 1.05;
  margin: .4rem 0 .5rem; padding: 0;}}
.page-lead {{color: {MUTED}; font-size: 1.08rem; line-height: 1.5; margin: 0; max-width: 40em;}}
.result-title {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.75rem; font-weight: 700;
  letter-spacing: -.03em; line-height: 1.15; margin-bottom: .4rem;}}

/* Neutral notice, so that warnings don't bring in a second color */
.notice {{background: {TINT}; border-radius: 14px; padding: 1rem 1.2rem; line-height: 1.5;}}
.pixel {{position: absolute; width: 1px; height: 1px; opacity: 0;}}

[data-testid="stMetricLabel"] {{color: {MUTED};}}
[data-testid="stMetricValue"] {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.9rem;
  font-weight: 700; letter-spacing: -.02em;}}
[data-testid="stVerticalBlock"].st-key-kpis {{padding: 1.1rem 1.5rem;}}

/* Tabs as one segmented control */
[data-testid="stTabs"] [role="tablist"] {{background: {PANEL}; border-radius: 14px; padding: 5px; gap: 4px;
  width: fit-content; max-width: 100%;}}
[data-testid="stTab"] {{border-radius: 10px; padding: .55rem 1.05rem; height: auto; font-weight: 500;}}
[data-testid="stTab"][aria-selected="true"] {{background: {SURFACE}; color: {INK};
  box-shadow: 0 1px 3px rgba(0, 0, 0, .12);}}
[data-testid="stTab"][aria-selected="true"] p {{font-weight: 600;}}
[data-testid="stTabs"] :is(.react-aria-SelectionIndicator, [data-baseweb="tab-highlight"], [data-baseweb="tab-border"]) {{display: none;}}

/* Strategy choices as selectable rows */
[data-testid="stSidebar"] :is([data-testid="stRadio"], [data-testid="stElementContainer"]:has([role="radiogroup"])) {{width: 100%;}}
[data-testid="stSidebar"] [role="radiogroup"] {{gap: .4rem; width: 100%; align-items: stretch;}}
[data-testid="stSidebar"] [role="radiogroup"] label {{width: 100%; border: 1px solid {LINE};
  background: {SURFACE}; border-radius: 12px; padding: .55rem .8rem; margin: 0;}}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {{border-color: {ACCENT};
  background: {TINT};}}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p {{font-weight: 600;}}

/* Sidebar rows: name on the left, value on the right */
[data-testid="stSidebar"] {{border-right: 1px solid {LINE};}}
[data-testid="stSidebarHeader"] {{height: 2.6rem; margin: 0;}}
[data-testid="stSidebarUserContent"] {{padding-top: 0;}}
[data-testid="stSidebar"] h2 {{font-size: 1.05rem; padding: 0;}}
[data-testid="stSidebar"] [data-testid="stHeading"] {{padding-bottom: .5rem;}}
[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(h2) {{margin: .9rem 0 .5rem;}}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{gap: .5rem;}}
.row {{display: flex; justify-content: space-between; font-size: .92rem; margin-bottom: -.6rem;}}
.row b {{font-weight: 600; font-variant-numeric: tabular-nums;}}
/* The value sits in the row above, so the bubble only shows while a slider is in use */
[data-testid="stSidebar"] [data-testid="stSliderThumbValue"] {{opacity: 0;}}
[data-testid="stSlider"]:is(:active, :has(:active, :focus-visible)) [data-testid="stSliderThumbValue"] {{opacity: 1;}}
[data-testid="stSidebar"] [data-testid="stSliderTickBar"] {{display: none;}}

@media (max-width: 640px) {{
  .block-container {{padding: 4.4rem 1.1rem 3rem;}}
  .tagline {{display: none;}}
  .st-key-kpis [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap;}}
  .st-key-kpis [data-testid="stColumn"] {{flex: 1 1 40%; min-width: 40%;}}
  .hero {{padding: 1.5rem 1.3rem; border-radius: 18px;}}
}}
</style>
""")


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
        draw_opening(["No data yet."], "Create the data folder to start screening.")
        st.info(
            "Run `python fetch_data.py` once to create the `data/` folder, "
            "then refresh this page. If the app is deployed, commit `data/` to GitHub too.",
            icon=":material/download:",
        )
        st.stop()
    except (ValueError, KeyError) as error:
        st.error(f"The files in `data/` could not be read. Rerun `python fetch_data.py`. ({error})")
        st.stop()
    if stocks.empty or prices.empty:
        st.error("The files in `data/` are empty. Rerun `python fetch_data.py`.")
        st.stop()
    return stocks, prices


# ---------------------------------------------------------------- usage counts

def count_event(name):
    """Queue an anonymous event, such as an export. It is sent on the next redraw."""
    st.session_state.setdefault("events", []).append(name)


def send_events():
    """Report queued events through GoatCounter's image pixel, which sets no cookies.

    Only the event name is sent, never a visitor's tickers or slider settings.
    """
    if "counted_visit" not in st.session_state:
        st.session_state["counted_visit"] = True
        count_event("visit")
    events = st.session_state.pop("events", [])
    if GOATCOUNTER_CODE and events:
        # The random value stops browsers from reusing a cached pixel.
        st.html("".join(
            f'<img class="pixel" alt="" src="https://{GOATCOUNTER_CODE}.goatcounter.com/count'
            f'?p={name}&e={"false" if name == "visit" else "true"}&rnd={uuid.uuid4().hex}">'
            for name in events
        ))


# ---------------------------------------------------------------- sidebar

def apply_preset():
    for key in CONTROL_KEYS:
        st.session_state[key] = PRESETS[st.session_state["preset"]][key]


def choose_preset():
    apply_preset()
    name = st.session_state["preset"].split(" (")[0].replace(" / ", " ").replace(" ", "-").lower()
    count_event(f"preset-{name}")


def reset_everything():
    st.session_state["preset"] = DEFAULT_PRESET
    st.session_state["sectors"] = []
    st.session_state["tickers"] = []
    apply_preset()


def slider_row(name, value, *args, **kwargs):
    """A slider with its name on the left and its current value on the right."""
    st.html(f'<div class="row"><span>{html.escape(name)}</span><b>{value}</b></div>')
    return st.slider(name, *args, label_visibility="collapsed", **kwargs)


def draw_sidebar(stocks):
    """Draw the controls and return the chosen settings."""
    if "preset" not in st.session_state:
        reset_everything()
    state = st.session_state

    with st.sidebar:
        st.header("Strategy")
        preset = st.radio(
            "Strategy", list(PRESETS), key="preset", on_change=choose_preset, label_visibility="collapsed"
        )
        st.caption(PRESETS[preset]["about"])
        if any(state[key] != PRESETS[preset][key] for key in CONTROL_KEYS):
            st.button("Undo my changes", on_click=apply_preset, width="stretch")

        st.header("Filters", help="Slide a filter to its loosest end to turn it off.")
        max_pe = slider_row(
            "Max forward P/E", "Off" if state["max_pe"] == PE_OFF else f"{state['max_pe']}",
            5, PE_OFF, key="max_pe",
        )
        max_de = slider_row(
            "Max debt to equity", "Off" if state["max_de"] == DE_OFF else f"{state['max_de']:.1f}x",
            0.0, DE_OFF, step=0.1, format="%.1f", key="max_de",
        )
        min_roe = slider_row(
            "Min return on equity", "Off" if state["min_roe"] == ROE_OFF else f"{state['min_roe']}%",
            ROE_OFF, 50, format="%d%%", key="min_roe",
        )
        min_growth = slider_row(
            "Min revenue growth",
            "Off" if state["min_growth"] == GROWTH_OFF else f"{state['min_growth']}%",
            GROWTH_OFF, 50, format="%d%%", key="min_growth",
        )
        fcf = st.toggle("Positive free cash flow only", key="fcf")

        st.header("Universe")
        sectors = st.multiselect(
            "Sectors", sorted(stocks["sector"].unique()), key="sectors", placeholder="All sectors"
        )
        names = stocks.set_index("ticker")["company"].to_dict()
        tickers = st.multiselect(
            "Tickers", sorted(names), key="tickers", placeholder="Search ticker or company",
            format_func=lambda ticker: f"{ticker}, {names.get(ticker, '')}",
        )

        st.header("Score weights", help="Weights are scaled so that they always total 100%.")
        weight_rows = {"w_val": "Value", "w_qual": "Quality", "w_growth": "Growth", "w_risk": "Low risk"}
        shares = engine.normalize_weights(*(state[key] for key in weight_rows))
        weights = [
            slider_row(name, f"{share:.0%}", 0, 100, key=key)
            for (key, name), share in zip(weight_rows.items(), shares)
        ]

    filters = {
        "max_pe": None if max_pe == PE_OFF else max_pe,
        "max_de": None if max_de == DE_OFF else max_de,
        "min_roe": None if min_roe == ROE_OFF else min_roe / 100,
        "min_rev_growth": None if min_growth == GROWTH_OFF else min_growth / 100,
        "require_positive_fcf": fcf,
    }
    return sectors, tickers, filters, weights


# ---------------------------------------------------------------- main page

def svg_image(svg, alt, size=""):
    """Wrap a drawing as an image, because Streamlit strips inline SVG from HTML."""
    data = base64.b64encode(svg.encode()).decode()
    return f'<img src="data:image/svg+xml;base64,{data}" alt="{html.escape(alt)}" {size}>'


def brand_mark(size=34):
    """A small herd, and one dot that has left it."""
    herd = "".join(
        f'<circle cx="{x}" cy="{y}" r="3.4"/>' for x, y in ((6, 15), (14, 11), (6, 24), (14, 20), (14, 29), (22, 25))
    )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36">'
        f'<g fill="{INK}">{herd}</g><circle cx="29" cy="8" r="5" fill="{ACCENT}"/></svg>'
    )
    return svg_image(svg, "", f'width="{size}" height="{size}"')


def brand_line():
    return (
        f'<div class="brand-line">{brand_mark()}<span class="brand">{BRAND}</span>'
        f'<span class="tagline">{TAGLINE}</span></div>'
    )


def draw_brand():
    st.html(brand_line())


def draw_opening(finding, detail="", picture=""):
    """The page opens with what the screen found. finding is a list of short sentences."""
    lines = "".join(f"<span>{html.escape(line)}</span>" for line in finding)
    draw_brand()
    st.html(
        f'<section class="hero"><div class="hero-text"><h1 class="finding">{lines}</h1>'
        f"<p>{detail}</p></div>{picture}</section>"
    )


def describe_result(scanned, passing, pairs, preset):
    """Return the headline sentences and the sentence of plain detail below them."""
    if passing.empty:
        return ["Nothing stands out."], (
            f"None of the {len(scanned):,} stocks in this universe pass your filters. Loosen one to see some."
        )
    count, compared = len(passing), min(CORRELATION_STOCKS, len(passing))
    headline = [f"{count:,} {'stock stands' if count == 1 else 'stocks stand'} out."]
    detail = (
        f"<b>{count:,} of {len(scanned):,}</b> US-listed stocks {'passes' if count == 1 else 'pass'} "
        f"your {html.escape(preset)} filters."
    )
    if compared < 2:
        return headline, detail
    if pairs.empty:
        headline.append(f"The top {compared} go their own way.")
        return headline, f"{detail} No two of the top {compared} rise and fall closely together."
    headline.append(f"{len(pairs)} {'pair' if len(pairs) == 1 else 'pairs'} still {'moves' if len(pairs) == 1 else 'move'} together.")
    closest = pairs.iloc[0]
    detail += (
        f" But in the top {compared}, <b>{html.escape(closest.ticker_a)} and {html.escape(closest.ticker_b)}</b> "
        "rise and fall together so often that owning both is close to making the same bet twice."
    )
    return headline, detail


def order_by_links(tickers, pairs):
    """Order the tickers so that linked ones sit next to each other."""
    links = {ticker: set() for ticker in tickers}
    for pair in pairs.itertuples():
        links[pair.ticker_a].add(pair.ticker_b)
        links[pair.ticker_b].add(pair.ticker_a)
    ordered = []

    def visit(ticker):
        if ticker not in ordered:
            ordered.append(ticker)
            for other in sorted(links[ticker], key=tickers.index):
                visit(other)

    for ticker in tickers:
        visit(ticker)
    return ordered


def herd_picture(scanned, passing, pairs):
    """Every scanned stock as a dot, with the top picks outside the herd and lines between look-alikes."""
    if len(passing) < 2 or len(scanned) < 50:
        return ""  # too few dots to say anything

    # A sunflower spiral packs the dots evenly. Sorting by ticker keeps each stock in one place.
    stocks = scanned.sort_values("ticker")
    index = np.arange(len(stocks))
    radius, angle = 108 * np.sqrt((index + 0.5) / max(len(stocks), 1)), index * 2.39996
    x, y = 122 + radius * np.cos(angle), 132 + radius * np.sin(angle)
    passes = stocks["ticker"].isin(passing["ticker"]).to_numpy()
    size = float(np.clip(108 / np.sqrt(max(len(stocks), 1)) * 1.15, 2.4, 9))

    def dots(chosen, color):
        # One path of zero-length round strokes is far lighter than a thousand circles.
        path = "".join(f"M{a:.0f} {b:.0f}h0" for a, b in zip(x[chosen], y[chosen]))
        return f'<path d="{path}" stroke="{color}" stroke-width="{size:.1f}" stroke-linecap="round"/>'

    top = order_by_links(passing["ticker"].head(CORRELATION_STOCKS).tolist(), pairs)
    turn = np.linspace(-np.pi / 2, 1.5 * np.pi, len(top), endpoint=False)
    spots = {t: (402 + 88 * np.cos(a), 132 + 88 * np.sin(a)) for t, a in zip(top, turn)}
    lines = "".join(
        '<line x1="{:.0f}" y1="{:.0f}" x2="{:.0f}" y2="{:.0f}"/>'.format(*spots[p.ticker_a], *spots[p.ticker_b])
        for p in pairs.itertuples()
    )
    names = ""
    for ticker, a in zip(top, turn):
        left, high = spots[ticker]
        names += f'<circle cx="{left:.0f}" cy="{high:.0f}" r="8" fill="{GLOW}"/>'
        anchor = "middle" if abs(np.cos(a)) < 0.2 else "start" if np.cos(a) > 0 else "end"
        names += (
            f'<text x="{left + 15 * np.cos(a):.0f}" y="{high + 19 * np.sin(a) + 4.5:.0f}" '
            f'text-anchor="{anchor}">{html.escape(ticker)}</text>'
        )
    caption = f"Each dot is a stock, and green ones pass. On the right: the top {len(top)}."
    if len(pairs):
        caption += " A line joins two that move together."
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 560 264" fill="none">'
        f'{dots(~passes, HERD)}{dots(passes, GLOW)}'
        f'<g stroke="{GLOW}" stroke-width="2.5" stroke-opacity=".75">{lines}</g>'
        f'<g fill="{HERO_TEXT}" font-size="13" font-weight="600" font-family="system-ui, sans-serif">{names}</g></svg>'
    )
    alt = f"{len(passing)} of {len(scanned)} stocks pass, and {len(pairs)} pairs of the top {len(top)} move together"
    return f"<figure>{svg_image(svg, alt)}<figcaption>{caption}</figcaption></figure>"


def warn_if_stale(prices):
    age = (pd.Timestamp.now().normalize() - prices.index.max()).days
    if age > STALE_AFTER_DAYS:
        st.warning(f"This data is {age} days old. Rerun `fetch_data.py` to refresh it.", icon=":material/schedule:")


def draw_kpis(scanned, passing):
    pe = passing.loc[passing["forwardPE"] > 0, "forwardPE"]
    roe = passing["returnOnEquity"].dropna() * 100
    columns = st.container(border=True, key="kpis").columns(4)
    columns[0].metric("Total scanned", f"{len(scanned):,}")
    columns[1].metric("Passing filters", f"{len(passing):,}")
    columns[2].metric(
        "Avg forward P/E", f"{pe.mean():.1f}" if len(pe) else "n/a",
        help=f"Average of the passing stocks. Median: {pe.median():.1f}" if len(pe) else None,
    )
    columns[3].metric(
        "Avg ROE", f"{roe.mean():.1f}%" if len(roe) else "n/a",
        help=(
            f"Average of the passing stocks. Median: {roe.median():.1f}%. "
            "Large buybacks can push a few companies' ROE very high."
        ) if len(roe) else None,
    )


def find_twins(tickers, prices):
    """For each ticker, name the others in the list that it is highly correlated with."""
    matrix = engine.compute_correlation_matrix(prices, tickers)
    twins = {ticker: [] for ticker in tickers}
    for pair in engine.flag_concentration_risk(matrix, CORRELATION_LIMIT).itertuples():
        twins[pair.ticker_a].append(pair.ticker_b)
        twins[pair.ticker_b].append(pair.ticker_a)
    return [", ".join(twins[ticker]) for ticker in tickers]


def notice(title, body):
    st.html(f'<div class="notice"><b>{html.escape(title)}</b> {body}</div>')


def build_shortlist(top, prices):
    """Every metric with units in the headers, used for the table and the CSV download."""
    table = pd.DataFrame({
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
        "Moves with": find_twins(top["ticker"].tolist(), prices),
    })
    flags = flag_labels(top["ticker"])
    if flags is not None:
        table["Red flags"] = flags
    return table


AUDIT_PROMPT = """\
The attached CSV is a stock shortlist from a quantitative screener. The figures come from Yahoo \
Finance and may be late or wrong.

For each of the top 5 stocks, use its latest 10-K and 10-Q to:
1. Confirm revenue growth, return on equity, debt and free cash flow. Point out any figure that differs.
2. Compare net income with operating cash flow over the last three years.
3. Explain anything in the "Red flags" column, then look for more: receivables or inventory growing faster than sales, unusual other income, \
share dilution, one-off gains, and changes of auditor or accounting policy.
4. Give the strongest argument against owning the stock.

Then look at the "Moves with" column and say which stocks amount to the same bet.
Cite the filing and section for every claim, and say so when you can't verify something."""


def draw_shortlist(passing, prices):
    title, picker, prompt, export = st.columns([4.6, 1.4, 1.8, 2], vertical_alignment="bottom")
    title.subheader("Shortlist, ranked by score")
    rows = picker.selectbox(
        "Stocks to show", (15, 20, 25), index=1, format_func=lambda n: f"Top {n}",
        label_visibility="collapsed",
    )
    shortlist = build_shortlist(passing.head(rows), prices)
    with prompt.popover("AI audit prompt", width="stretch"):
        st.markdown("Export the shortlist, attach it in Claude, Gemini or ChatGPT, then paste this prompt.")
        st.code(AUDIT_PROMPT, language=None, wrap_lines=True)
    export.download_button(
        "Export shortlist (CSV)", shortlist.to_csv(index=False).encode("utf-8"),
        file_name="shortlist.csv", mime="text/csv", icon=":material/download:",
        type="primary", width="stretch", on_click=count_event, args=("export-csv",),
        help="Every metric for the stocks shown, ready for a spreadsheet or an AI assistant.",
    )

    number, text = st.column_config.NumberColumn, st.column_config.TextColumn
    config = {
        "Rank": number(" ", width=35),
        "Ticker": text(width=60),
        "Company": text(width=165),
        "Sector": text(width=165),
        "Score": st.column_config.ProgressColumn(
            min_value=0, max_value=100, format="%.0f", width=120, color="primary"
        ),
        "Forward P/E": number("Fwd P/E", format="%.1f", width=70),
        "ROE (%)": number("ROE", format="%.0f%%", width=60),
        "Rev. growth (%)": number(
            "Growth", format="%.0f%%", width=70,
            help="Revenue growth, latest quarter compared with a year earlier",
        ),
        "Debt/Equity (x)": number("D/E", format="%.2f", width=55),
        "FCF ($B)": number("FCF ($B)", format="%.1f", width=75),
        "Red flags": text(
            width=110, help="Accounting warning signs in the company's SEC filings. See the Red flags tab.",
        ),
        "Moves with": text(
            width=150, help=f"Listed stocks whose daily returns correlate above {CORRELATION_LIMIT}",
        ),
    }
    stock_view.draw_clickable(
        shortlist, "shortlist", column_config=config,
        column_order=[name for name in config if name in shortlist],
        row_height=36, placeholder="n/a", height=36 * (len(shortlist) + 1) + 3,
    )
    st.caption(
        "**Click a row** to open that stock's page. **Moves with** names other stocks in this list that rise and fall with that one. "
        "Holding several of them is closer to one large position than to a diversified portfolio."
    )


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


PASSES, FAILS = "Passes your filters", "Filtered out"


def draw_scatter(ranked, passing, filters):
    """Plot the whole universe, with passing stocks in the accent color and the rest in gray."""
    data = ranked[
        (ranked["forwardPE"] > 0) & ranked["revenueGrowth"].notna() & (ranked["marketCap"] > 0)
    ].copy()
    data["passes"] = data["ticker"].isin(passing["ticker"])
    if not data["passes"].any():
        st.info("None of the passing stocks has both a forward P/E and revenue growth to plot.")
        return

    data["growth"] = data["revenueGrowth"] * 100
    data["cap"] = data["marketCap"] / 1e9
    data["status"] = np.where(data["passes"], PASSES, FAILS)

    # Fit the axes to the bulk of the passing stocks so a few extreme ones can't flatten the chart.
    shown = data[data["passes"]]
    x_end = max(shown["forwardPE"].max(), filters["max_pe"] or 0) * 1.35
    y_start = min(shown["growth"].min(), 0) - 8
    y_end = max(min(shown["growth"].max(), shown["growth"].quantile(0.9) * 2), 20) * 1.18
    inside = data["forwardPE"].le(x_end) & data["growth"].between(y_start, y_end)
    filtered_outside = int((~inside & ~data["passes"]).sum())
    passing_outside = data[~inside & data["passes"]].sort_values("compositeScore", ascending=False)
    data = data[inside].sort_values("growth", ascending=False)

    top_tickers = set(passing["ticker"].head(CORRELATION_STOCKS))
    data["label"] = data["ticker"].where(data["ticker"].isin(top_tickers), "")
    data["side"] = label_positions(data, x_end * 0.07, (y_end - y_start) * 0.07)

    figure = px.scatter(
        data, x="forwardPE", y="growth", size="cap", color="status", text="label",
        color_discrete_map={PASSES: ACCENT, FAILS: FADED}, category_orders={"status": [FAILS, PASSES]},
        size_max=44, height=560,
        custom_data=["ticker", "company", "sector", "cap", "compositeScore", "side"],
        labels={"forwardPE": "Forward P/E", "growth": "Revenue growth (%)", "status": ""},
    )
    figure.update_traces(
        marker={"sizemin": 5, "opacity": 0.8, "line": {"width": 1.5, "color": SURFACE}},
        hovertemplate=(
            "<b>%{customdata[0]}</b> %{customdata[1]}<br>%{customdata[2]}<br><br>Forward P/E %{x:.1f}<br>"
            "Revenue growth %{y:.1f}%<br>Market cap $%{customdata[3]:,.0f}B<br>"
            "Score %{customdata[4]:.0f}<extra></extra>"
        ),
    )
    # With about a thousand filtered-out stocks, solid gray would bury the ones that pass.
    figure.update_traces(marker={"opacity": 0.35, "line": {"width": 0}}, selector={"name": FAILS})
    figure.for_each_trace(
        lambda trace: trace.update(textposition=[row[5] for row in trace.customdata])
    )

    if filters["max_pe"] is not None or filters["min_rev_growth"] is not None:
        figure.add_shape(
            type="rect", layer="below", x0=0, x1=filters["max_pe"] or x_end, y1=y_end,
            y0=y_start if filters["min_rev_growth"] is None else filters["min_rev_growth"] * 100,
            fillcolor=ZONE, line_width=0,
            label={
                "text": "Inside your P/E and growth limits", "textposition": "top right",
                "font": {"color": MUTED, "size": 12},
            },
        )
    figure.update_xaxes(range=[0, x_end], showgrid=False)
    figure.update_yaxes(range=[y_start, y_end], gridcolor=LINE, zeroline=False)
    figure.update_layout(
        margin={"t": 40, "b": 10, "l": 10, "r": 10},
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom", "itemsizing": "constant"},
    )
    st.plotly_chart(figure)

    note = (
        "Higher and further left is better: faster growth at a lower price. Bubble size is market cap. "
        f"Labels mark the top {CORRELATION_STOCKS}."
    )
    if len(passing_outside):
        named = ", ".join(
            f"{stock.ticker} (P/E {stock.forwardPE:.1f}, growth {stock.growth:.0f}%)"
            for stock in passing_outside.head(5).itertuples()
        )
        more = len(passing_outside) - 5
        note += f" Passing but beyond the axes: {named}{f' and {more} more' if more > 0 else ''}."
    if filtered_outside:
        ending = "stock sits" if filtered_outside == 1 else "stocks sit"
        note += f" {filtered_outside} filtered-out {ending} beyond the axes."
    st.caption(note)


def draw_correlation(passing, matrix, pairs):
    """Heatmap of the top stocks, with a warning that names the pairs moving together."""
    if len(matrix) < 2:
        st.info("Correlation needs at least two passing stocks with price history. Loosen a filter.")
        return

    if pairs.empty:
        notice("No hidden overlap.", f"Every pair in the top {len(matrix)} is at or below {CORRELATION_LIMIT}.")
    else:
        listed = ", ".join(
            f"<b>{html.escape(pair.ticker_a)} and {html.escape(pair.ticker_b)}</b> ({pair.correlation:.2f})"
            for pair in pairs.itertuples()
        )
        notice(
            "Concentration risk.",
            f"These pairs are above {CORRELATION_LIMIT}, so owning both adds less diversification "
            f"than it seems: {listed}.",
        )

    # Every stock matches itself perfectly, so the diagonal is left blank.
    cells = matrix.mask(np.eye(len(matrix), dtype=bool))
    figure = px.imshow(
        cells, zmin=0, zmax=1, aspect="auto", height=540,
        color_continuous_scale=[SURFACE, HEAT], labels={"color": "Correlation"},
    )
    figure.update_traces(
        xgap=2, ygap=2, hoverongaps=False, hovertemplate="%{y} and %{x}: %{z:.2f}<extra></extra>"
    )
    for row in cells.index:
        for column in cells.columns:
            value = cells.at[row, column]
            if pd.notna(value):
                color = "#ffffff" if value > 0.5 else INK
                figure.add_annotation(
                    x=column, y=row, text=f"{value:.2f}", showarrow=False, font={"color": color, "size": 12}
                )
    figure.update_xaxes(title=None, side="top", showgrid=False, ticks="")
    figure.update_yaxes(title=None, showgrid=False, ticks="")
    figure.update_layout(margin={"t": 30, "b": 10, "l": 10, "r": 10}, plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(figure)

    note = "Correlation of daily returns over one year. 1 means lockstep. Zero or below has no shading."
    missing = [t for t in passing["ticker"].head(CORRELATION_STOCKS) if t not in matrix.columns]
    if missing:
        note += " Too little price history to compare: " + ", ".join(missing) + "."
    st.caption(note)


def draw_methodology():
    with st.expander("Which stocks are covered"):
        st.markdown(
            """
The list holds every member of the S&P 500, S&P MidCap 400, Nasdaq-100 and Dow 30, topped up to about
1,200 with the most-traded other US companies. Most traded means average daily volume over three
months times share price.

- **One share class per company**, the most traded one. Alphabet appears as GOOGL, not GOOG.
- **The top-up leaves out** foreign companies, funds and preferred shares.
- **Stocks without usable Yahoo data are skipped**, so the number scanned can be slightly lower.
- **Sectors** are the official GICS ones for the S&P 500 and Yahoo's closest match for the rest.
- **Index lists are free community copies** and can lag an official change by a few days.
- **Only today's members and most-traded names are here**, so companies that failed or were bought are
  missing. That is survivorship bias.
            """
        )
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
flags any pair above {CORRELATION_LIMIT}. Ten stocks that all move together behave like one large bet. The Moves with column applies
the same test to every stock shown in the shortlist.
            """
        )
    with st.expander("4. Look for red flags in the filings"):
        draw_flag_methodology()
    with st.expander("How to read a stock's page"):
        st.markdown(
            f"""
Click any row in the shortlist, or search above the tabs. The page has its own address, so you can share it.

- **Why it scores this way** splits the score into the points each pillar adds, using your weights.
- **The last several years** uses annual figures from SEC filings, restated where the company restated
  them. Years after a merger or spin-off may not compare with the years before.
- **Return on equity by year** divides by year-end equity, so it can differ from the current figure, which
  comes from Yahoo Finance.
- **Some companies have no yearly history:** recent listings, and foreign companies that don't file US-style
  accounts in dollars. A figure filed under an unusual label is left blank, not guessed.
- **What it moves with** compares one year of daily returns with every other stock covered. Above
  {CORRELATION_LIMIT} counts as close. Among about 1,200 stocks, a few matches will be coincidence.
            """
        )
    draw_scans_method()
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
- **The weights are judgment calls.** The Backtest tab shows how the presets would have done, and why
  that is weak evidence.
- **Survivorship bias:** the list holds companies that are large today, so past failures are missing.
- **Correlation is backward-looking.** It covers one year, and stocks often move together more in a crash.
- **Heavy trading isn't quality.** Some of the most-traded stocks are speculative or unprofitable. The
  hard filters are what remove them.
- **Foreign reporters have gaps.** Price/book and free cash flow are left blank for the few companies
  that don't report in US dollars, such as ASML.
- **Red flags are only a first look.** They catch six patterns in reported numbers and never affect the score.
            """
        )
    if GOATCOUNTER_CODE:
        with st.expander("What this app counts"):
            st.markdown(
                "Visits, preset changes, exports and X-ray runs are counted with GoatCounter, without cookies. "
                "Your tickers, holdings and filter settings are never sent."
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
        icon=":material/search:",
    )
    st.button("Reset everything", on_click=reset_everything, type="primary")


def open_screener(tab=None, preset=None):
    """Leave the landing page for the screener, on a given tab or with a given strategy."""
    if preset:
        st.session_state["sectors"] = st.session_state["tickers"] = []
        st.session_state["preset"] = preset
        choose_preset()
    st.switch_page(SCREENER, query_params={"tab": tab} if tab else None)


# Streamlit forgets a control once the visitor is on a page without it, so the screener keeps a copy.
KEPT_KEYS = ("preset", "sectors", "tickers", "xray_text", "xray_unit", *CONTROL_KEYS)


def restore_choices():
    for key, value in st.session_state.get("kept", {}).items():
        if key not in st.session_state:
            st.session_state[key] = value


def keep_choices():
    kept = st.session_state.setdefault("kept", {})
    kept.update({key: st.session_state[key] for key in KEPT_KEYS if key in st.session_state})


def landing_page():
    stocks, prices = load_data()
    colors = {
        "accent": ACCENT, "ink": INK, "muted": MUTED, "line": LINE, "faded": FADED, "hero": HERO,
        "hero_text": HERO_TEXT, "hero_muted": HERO_MUTED, "glow": GLOW, "herd": HERD,
    }
    draw_landing(stocks, prices, colors, brand_line(), svg_image, SCREENER, open_screener, TOOL_PAGES)


def screener_page():
    restore_choices()
    stocks, prices = load_data()
    sectors, tickers, filters, weights = draw_sidebar(stocks)

    ranked = universe = engine.compute_composite_score(stocks, *weights)
    if sectors:
        ranked = ranked[ranked["sector"].isin(sectors)]
    if tickers:
        ranked = ranked[ranked["ticker"].isin(tickers)]
    passing = engine.apply_hard_filters(ranked, **filters)
    matrix = engine.compute_correlation_matrix(prices, passing["ticker"].head(CORRELATION_STOCKS).tolist())
    pairs = engine.flag_concentration_risk(matrix, CORRELATION_LIMIT)

    preset = st.session_state["preset"].removesuffix(" (Default)")

    ticker = stock_view.requested_stock()
    if ticker in set(stocks["ticker"]):
        keep_choices()
        draw_brand()
        colors = {"accent": ACCENT, "ink": INK, "muted": MUTED, "line": LINE, "faded": FADED, "surface": SURFACE}
        stock_view.draw_stock_page(
            ticker, stocks, prices, universe, passing, filters, weights, preset, CORRELATION_LIMIT, colors,
            draw_stock_extras,
        )
        return
    if ticker:
        st.warning(f"{ticker} isn't one of the {len(stocks):,} stocks covered here.", icon=":material/search_off:")

    finding, detail = describe_result(ranked, passing, pairs, preset)
    detail += f" Prices through {prices.index.max():%B %d, %Y}."
    draw_opening(finding, detail, herd_picture(ranked, passing, pairs))
    warn_if_stale(prices)
    draw_kpis(ranked, passing)
    stock_view.draw_search(stocks, "screen_search")

    shortlist_tab, portfolio_tab, valuation_tab, diversification_tab, flags_tab, backtest_tab, method_tab = st.tabs(
        ["Shortlist", "Portfolio X-ray", "Valuation", "Diversification", "Red flags", "Backtest", "Methodology"],
        key="tab", bind="query-params",  # so that a link can open a tab
    )
    with method_tab:
        draw_methodology()
        draw_portfolio_method()
    with portfolio_tab:
        colors = {"accent": ACCENT, "ink": INK, "muted": MUTED, "line": LINE, "tint": TINT}
        draw_portfolio(stocks, prices, passing, CORRELATION_LIMIT, colors, lambda: count_event("xray"))
    keep_choices()

    if passing.empty:
        with shortlist_tab:
            draw_empty_state()
        for tab in (valuation_tab, diversification_tab, flags_tab):
            tab.caption("Nothing to show until at least one stock passes the filters.")
    else:
        with shortlist_tab:
            draw_shortlist(passing, prices)
        with valuation_tab:
            st.subheader("Valuation and growth")
            draw_scatter(ranked, passing, filters)
        with diversification_tab:
            st.subheader(f"How the top {min(CORRELATION_STOCKS, len(passing))} move together")
            draw_correlation(passing, matrix, pairs)
        with flags_tab:
            draw_red_flags(passing, FLAG_STOCKS)

    # Last, because its first run takes a few seconds and the other tabs shouldn't wait for it.
    with backtest_tab:
        draw_backtest(preset_rules(), ACCENT, INK, MUTED)


def draw_stock_extras(ticker):
    """What the other pages know about one stock."""
    st.subheader("Where it stands out")
    draw_stock_scans(ticker, scan_matches())
    st.subheader("Who owns and trades it")
    draw_stock_owners(ticker)
    st.subheader("Latest filings")
    draw_stock_filings(ticker)


def tool_page(draw, *args):
    """A page that shares the look of the screener but none of its sidebar."""
    draw_brand()
    draw(*args)


CHART_COLORS = {"accent": ACCENT, "ink": INK, "muted": MUTED, "line": LINE, "faded": FADED, "surface": SURFACE}


def scans_page():
    tool_page(draw_scans)


def markets_page():
    tool_page(draw_markets, CHART_COLORS)


def compare_page():
    tool_page(draw_compare, CHART_COLORS)


def returns_page():
    tool_page(draw_returns_page, CHART_COLORS)


def charts_page():
    tool_page(draw_charts, CHART_COLORS)


def listings_page():
    tool_page(draw_listings, CHART_COLORS)


def funds_page():
    tool_page(draw_funds, CHART_COLORS)


def watchlist_page():
    tool_page(draw_watchlist, CHART_COLORS)


def owners_page():
    tool_page(draw_owners)


def filings_page():
    tool_page(draw_filings_page)


def calculators_page():
    tool_page(draw_calculators, CHART_COLORS)


HOME = st.Page(landing_page, title="Home", default=True)
SCREENER = st.Page(screener_page, title="Screener", url_path="screener")
TOOL_PAGES = {
    "Scans": st.Page(scans_page, title="Scans", url_path="scans"),
    "Markets": st.Page(markets_page, title="Markets", url_path="markets"),
    "New listings": st.Page(listings_page, title="New listings", url_path="listings"),
    "Funds": st.Page(funds_page, title="Funds", url_path="funds"),
    "Watchlist": st.Page(watchlist_page, title="Watchlist", url_path="watchlist"),
    "Charts": st.Page(charts_page, title="Charts", url_path="charts"),
    "Returns": st.Page(returns_page, title="Returns", url_path="returns"),
    "Compare": st.Page(compare_page, title="Compare", url_path="compare"),
    "Owners": st.Page(owners_page, title="Owners", url_path="owners"),
    "Results and filings": st.Page(filings_page, title="Results and filings", url_path="filings"),
    "Calculators": st.Page(calculators_page, title="Calculators", url_path="calculators"),
}

keep_pages({"Screener": SCREENER, **TOOL_PAGES})
send_events()
page = st.navigation([HOME, SCREENER, *TOOL_PAGES.values()], position="top")
# Every table links to a stock by adding ?stock= to the address, and only the screener page draws one.
if stock_view.requested_stock() and page is not SCREENER:
    st.switch_page(SCREENER, query_params={stock_view.PARAM: stock_view.requested_stock()})
page.run()

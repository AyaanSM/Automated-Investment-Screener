"""One stock's page: a board of framed blocks, the smaller ones side by side.

A block shows the main lines and the newest periods, and a button in it opens the full table over the page, so
nothing is left out and the page stays short. Only drawing happens here. The statements come from
data/statements.parquet, and the math is in statement_tables.py and stock_detail.py. The page has its own address
(/stock?stock=AAPL), and a block can be added to it, as in /stock?stock=AAPL#balance-sheet.
"""

import html
import io
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import browser_store
import chart_engine as charts
import scan_engine as scans
import stock_detail as detail
import statement_tables as tables
import stock_view
import tool_data as data
from compare_view import closest_peers, show
from forensic_view import draw_stock_flags, stock_flags
from statements import LATEST, QUARTER, YEAR
from stock_view import draw_clickable, dollars
from today_view import draw_live_price, quote

STATEMENTS_FILE = data.DATA_DIR / "statements.parquet"
# The rows a statement's block shows. The full table has the rest.
MAIN_ROWS = {
    "Sales", "Revenue", "Operating Profit", "OPM %", "Profit before tax", "Margin %", "Net Profit", "EPS in $",
    "Equity Capital", "Reserves", "Equity", "Borrowings", "Other Liabilities", "Fixed Assets", "Total Assets",
    "Cash from Operating Activity", "Cash from Investing Activity", "Cash from Financing Activity", "Net Cash Flow", "Free Cash Flow",
    "Debtor Days", "Inventory Days", "Days Payable", "Cash Conversion Cycle", "ROCE %",
    "ROE %", "Return on assets %", "Equity to assets %", "Loans to deposits %",
    "Shares, millions", "Change %", "Spent on buybacks", "Paid as dividends",
}
SHORT_NAMES = {
    "Cash from Operating Activity": "Operations", "Cash from Investing Activity": "Investing", "Cash from Financing Activity": "Financing",
    "Cash Conversion Cycle": "Cash Cycle", "Spent on buybacks": "Buybacks", "Paid as dividends": "Dividends",
}
NEWEST = 3  # periods in a block
PEERS = 5
MOST_EXTRA = 6  # ratios a visitor can add to the grid
SPANS = {"1M": 1, "6M": 6, "1Yr": 12, "3Yr": 36, "5Yr": 60, "10Yr": 120}
DAILY_MONTHS = 24  # daily bars cover two years; longer charts use month ends
PRICE, SALES = "Price", "Sales & margin"
MULTIPLES = {"PE ratio": "pe", "EV / EBITDA": "evEbitda", "Price to book": "pb", "Market cap / Sales": "ps"}
ABOUT_MULTIPLES = {
    "pe": "Price against the last twelve months' earnings per share. Losses and multiples above 200 are left blank.",
    "evEbitda": "Company value with net debt, against operating profit before depreciation.",
    "pb": "Market value against shareholders' equity.",
    "ps": "Market value against the last twelve months' sales.",
}


# ---------------------------------------------------------------- data


@st.cache_data(show_spinner=False, max_entries=300)
def _periods(ticker, modified):
    return pd.read_parquet(STATEMENTS_FILE, filters=[("ticker", "==", ticker)]).reset_index(drop=True)


def load_periods(ticker):
    return _periods(ticker, STATEMENTS_FILE.stat().st_mtime_ns) if STATEMENTS_FILE.exists() else pd.DataFrame()


def at_live_price(table, ticker):
    """The scan table with everything that depends on this stock's price moved to the newest quote."""
    now = quote(ticker)
    before = table.at[ticker, "price"]
    if not now or not before > 0:
        return table
    table, moved = table.copy(), now["price"] / before
    table.at[ticker, "price"] = now["price"]
    for column in ("marketCap", "trailingPE", "forwardPE", "priceToBook", "priceToSales"):
        table.at[ticker, column] *= moved
    table.at[ticker, "dividendYield"] /= moved
    return table


# ---------------------------------------------------------------- styles and small pieces


def _style(c):
    st.html(f"""<style>
    /* Each block has its own frame */
    [class*="st-key-block_"] {{border-radius: 16px; padding: 1.35rem 1.5rem 1.45rem;}}
    [class*="st-key-block_"] .co-table {{border-radius: 0; border-width: 1px 0 0;}}
    [class*="st-key-block_"] .co-table :is(th, td):first-child {{min-width: 7.4rem; white-space: normal;}}
    /* The watchlist's hidden link to the browser takes no room between the buttons */
    .st-key-stock_actions > :has(.st-key-browser-store-watchlist) {{position: absolute;}}
    .co-top {{display: flex; flex-wrap: wrap; align-items: baseline; gap: .2rem .9rem;}}
    .co-top h1 {{font-size: clamp(1.7rem, 3vw, 2.2rem); font-weight: 700; letter-spacing: -.035em; line-height: 1.1; margin: 0; padding: 0;}}
    .co-links {{display: flex; flex-wrap: wrap; gap: .25rem 1.2rem; font-size: .95rem; color: {c["muted"]};}}
    .co-links a, .co-doc a, .co-note a {{color: {c["accent"]}; text-decoration: none; font-weight: 500;}}
    .co-links a:hover, .co-doc a:hover, .co-note a:hover {{text-decoration: underline;}}
    .co-head {{scroll-margin-top: 7rem;}}
    .co-head h2 {{font-size: 1.3rem; font-weight: 700; letter-spacing: -.03em; line-height: 1.2; margin: 0; padding: 0;}}
    .co-head p, .co-note {{color: {c["muted"]}; font-size: .9rem; line-height: 1.45; margin: .2rem 0 0;}}

    .co-ratios {{display: grid; grid-template-columns: repeat(3, 1fr); gap: 0 2.2rem; margin: 0 !important; padding: 0 !important; list-style: none;}}
    .co-ratios li {{display: flex; justify-content: space-between; gap: .6rem; padding: .72rem 0; margin: 0; border-bottom: 1px solid {c["line"]};}}
    .co-ratios.stacked {{gap: 0 1rem;}}
    .co-ratios.stacked li {{flex-direction: column; gap: .05rem; padding: .3rem 0 .6rem;}}
    .co-ratios span {{color: {c["muted"]};}}
    .co-ratios b {{font-weight: 600; white-space: nowrap;}}
    .co-about h3 {{font-size: .82rem; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: {c["muted"]}; margin: 0 0 .3rem; padding: 0;}}
    .co-about p {{margin: 0 0 1rem; line-height: 1.5;}}
    .co-about ul {{margin: 0; padding-left: 1.05rem; line-height: 1.5;}}
    .co-about li {{margin: 0 0 .25rem; font-size: 1rem;}}

    .co-table {{overflow-x: auto; border: 1px solid {c["line"]}; border-radius: 12px;}}
    .co-table table {{border-collapse: separate; border-spacing: 0; width: 100%; font-size: .9rem; font-variant-numeric: tabular-nums; margin: 0;}}
    .co-table :is(th, td) {{padding: .48rem .56rem; text-align: right; white-space: nowrap; border: 0; border-bottom: 1px solid {c["line"]}; background: {c["surface"]};}}
    .co-table tbody:last-of-type tr:last-child > * {{border-bottom: 0;}}
    .co-table thead th {{color: {c["muted"]}; font-weight: 600; font-size: .84rem;}}
    .co-table :is(th, td):first-child {{position: sticky; left: 0; z-index: 1; text-align: left; font-weight: 500; min-width: 11.4rem;
      color: {c["ink"]}; border-right: 1px solid {c["line"]};}}
    .co-table tr.strong > * {{font-weight: 700; background: {c["panel"]};}}
    .co-table tr:hover > * {{background: {c["tint"]};}}
    .co-table tbody.more {{display: none;}}
    .co-table tbody:has(input:checked) + tbody.more {{display: table-row-group;}}
    .co-table tbody.more :is(th, td) {{color: {c["muted"]}; font-size: .86rem; font-weight: 400;}}
    .co-table tbody.more th:first-child {{padding-left: 1.6rem;}}
    .co-table label {{cursor: pointer; display: block;}}
    .co-table label::after {{content: "+"; color: {c["accent"]}; font-weight: 700; margin-left: .35rem;}}
    .co-table label:has(input:checked)::after {{content: "\\2212";}}
    .co-table input {{position: absolute; opacity: 0; width: 1px; height: 1px;}}
    .co-table label:has(input:focus-visible) {{outline: 2px solid {c["accent"]}; outline-offset: 2px; border-radius: 4px;}}
    .co-table td a {{color: {c["accent"]}; text-decoration: none; font-weight: 500;}}

    .co-sides {{display: grid; grid-template-columns: 1fr 1fr; gap: 1.4rem 2.2rem;}}
    .co-side {{border-top: 3px solid {c["faded"]}; padding: .9rem 0 0;}}
    .co-side.good {{border-top-color: {c["accent"]};}}
    .co-side h3 {{font-size: .95rem; font-weight: 700; margin: 0 0 .5rem; padding: 0;}}
    .co-side ul {{margin: 0; padding-left: 1.1rem; line-height: 1.55;}}
    .co-side li {{margin: 0 0 .3rem; font-size: 1rem;}}
    .co-docs {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 1.4rem 2rem;}}
    .co-doc {{min-width: 0;}}
    .co-doc h3 {{font-size: 1rem; font-weight: 700; margin: 0 0 .4rem; padding: 0;}}
    .co-doc ul {{list-style: none; margin: 0 !important; padding: 0 .8rem 0 0 !important; max-height: 13.5rem; overflow-y: auto; scrollbar-width: thin;}}
    .co-doc li {{margin: 0; padding: .5rem 0; border-top: 1px solid {c["line"]}; font-size: .95rem; line-height: 1.35;}}
    .co-doc small {{display: block; color: {c["muted"]}; font-size: .84rem;}}
    @media (max-width: 1000px) {{
      .co-docs {{grid-template-columns: 1fr 1fr;}}
      .co-ratios {{grid-template-columns: 1fr 1fr;}}
    }}
    @media (max-width: 640px) {{
      [class*="st-key-block_"] {{padding: 1rem;}}
      .co-sides, .co-docs {{grid-template-columns: 1fr;}}
      .co-ratios {{gap: 0 1.2rem;}}
      .co-ratios li {{flex-direction: column; gap: .05rem; padding: .5rem 0;}}
      .co-table :is(th, td):first-child {{min-width: 9.5rem; max-width: 9.5rem; white-space: normal;}}
    }}
    </style>""")


# Starts wide tables at their newest column, and brings the block named in the address into view. Addresses from the
# short time this page had tabs (?section=Peers) lead to the matching block. The page works without it.
_SCRIPT = """<script>
(() => {
  const page = () => document.querySelector('[data-testid="stMain"]');
  const settle = () => document.querySelectorAll('.co-table:not([data-set])').forEach(box => {
    if (!box.clientWidth) return;
    box.dataset.set = 1;
    box.scrollLeft = box.scrollWidth;
  });
  const soon = () => [60, 400, 1200, 3000].forEach(wait => setTimeout(settle, wait));
  window.offherdClicked && document.removeEventListener('click', window.offherdClicked, true);
  window.offherdClicked = soon;
  document.addEventListener('click', soon, true);
  const old = {'Quarters': 'quarters', 'Profit & Loss': 'profit-loss', 'Balance Sheet': 'balance-sheet', 'Cash Flow': 'cash-flow', 'Ratios': 'ratios',
    'Financials': 'quarters', 'Peers': 'peers', 'Owners': 'investors', 'Documents': 'documents', 'Score': 'score'};
  const asked = new URLSearchParams(location.search);
  const section = asked.get('section');
  const aim = location.hash.slice(1) || old[section === 'Financials' && asked.get('statement') || section];
  const stock = STOCK;
  if (window.offherdStock !== stock) {
    // Only the first stock can be aimed at a block. Any other one opened later starts at the top.
    if (aim && !window.offherdStock) [800, 1800, 3000].forEach(wait => setTimeout(() => document.getElementById(aim)?.scrollIntoView(), wait));
    else page()?.scrollTo(0, 0);
  }
  window.offherdStock = stock;
  soon();
})();
</script>"""


def _start_script(ticker):
    # Only the ticker, checked against the saved list, comes from outside this file.
    st.html(_SCRIPT.replace("STOCK", json.dumps(ticker)), unsafe_allow_javascript=True)


def heading(key, title, note=""):
    note = f"<p>{note}</p>" if note else ""
    st.html(f'<div class="co-head" id="{key}"><h2>{html.escape(title)}</h2>{note}</div>')


def block(key, title, note=""):
    """A framed part of the page with its own heading, for use in a with statement. Neighbors get the same height."""
    frame = st.container(border=True, key=f"block_{key}", height="stretch")
    with frame:
        heading(key, title, note)
    return frame


def _month(column):
    if column == "TTM":
        return column
    # A period that ends in the first days of a month belongs to the month before.
    return f"{pd.Timestamp(column) - pd.Timedelta(days=5):%b %Y}"


def _figure(value, unit, small=False):
    """small shows a decimal, for rows where every figure is under 100."""
    if not np.isfinite(value):
        return ""
    if unit == tables.PERCENT:
        return f"{value * 100:,.0f}%" if abs(value) >= 0.095 else f"{value * 100:,.1f}%".replace("-0.0%", "0.0%")
    if unit == tables.PER_SHARE:
        return f"{value:,.2f}"
    # Adding zero turns -0.0 into 0.0.
    return f"{round(value, 1) + 0.0:,.1f}" if small and unit != tables.DAYS else f"{round(value) + 0.0:,.0f}"


def table_html(table, links=None):
    """A statement with periods across and a + on rows that open. links holds an address for each column."""
    def line(row, tag=""):
        about = f' title="{html.escape(row.about)}"' if row.about else ""
        name = html.escape(row.label)
        if row.parts:
            name = f'<label><input type="checkbox" aria-label="Show what is in {name}">{name}</label>'
        small = np.nanmax(np.abs(row.values)) < 100
        cells = "".join(f"<td>{_figure(value, row.unit, small)}</td>" for value in row.values)
        return f'<tr{" class=strong" if row.strong else ""}><th scope="row"{about}>{name}</th>{cells}</tr>'

    head = "".join(f'<th scope="col">{_month(column)}</th>' for column in table.columns)
    body = ""
    for row in table.rows:
        body += f"<tbody>{line(row)}</tbody>"
        if row.parts:
            body += f'<tbody class="more">{"".join(line(part) for part in row.parts)}</tbody>'
    if links and any(links):
        cells = "".join(f'<td>{_link(url, "Open") if url else ""}</td>' for url in links)
        body += f'<tbody><tr><th scope="row">Filing</th>{cells}</tr></tbody>'
    return f'<div class="co-table" tabindex="0"><table><thead><tr><th></th>{head}</tr></thead>{body}</table></div>'


def in_short(table):
    """The main rows and newest periods of a statement, without the rows behind each +."""
    rows = [row for row in table.rows if row.label in MAIN_ROWS] or table.rows[:6]
    rows = [row._replace(label=SHORT_NAMES.get(row.label, row.label), values=row.values[-NEWEST:], parts=()) for row in rows]
    return table._replace(columns=table.columns[-NEWEST:], rows=[row for row in rows if np.isfinite(row.values).any()])


@st.fragment
def opener(key, label, title, draw):
    """A button that opens the rest of a block over the page."""
    def over_the_page():
        draw()
        # A click on a stock in there asks for its page, which only a redraw of the whole app can open.
        if "open_stock" in st.session_state:
            st.rerun()

    if st.button(label, key=f"open_{key}", icon=":material/open_in_full:", type="tertiary"):
        st.dialog(title, width="large")(over_the_page)()


def statement_block(key, title, table, links=None, note="Millions of dollars"):
    """The short version of a statement, and a button that opens all of it."""
    with block(key, title, note):
        if not table.rows:
            st.caption("These figures can't be read from the company's filings.")
            return
        st.html(table_html(in_short(table)))
        opener(key, "Open the full table", title, lambda: _full_table(table, links))


def _full_table(table, links):
    st.caption("From SEC filings, in millions of dollars unless a row says otherwise. Click a row with a + to open it.")
    draw_table(table, links)


def _link(url, text):
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(text)}</a>'


def draw_table(table, links=None, empty="These figures can't be read from the company's filings."):
    if not table.rows:
        st.caption(empty)
        return
    st.html(table_html(table, links))
    if table.notes:
        st.html(f'<p class="co-note">{html.escape(" ".join(table.notes))}</p>')


# ---------------------------------------------------------------- the top


def export(ticker, company, sheets):
    """Every statement as an Excel workbook, with the rows behind each + included."""
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    formats = {tables.PERCENT: "0.0%", tables.PER_SHARE: "0.00", tables.DAYS: "0", tables.SHARES: "#,##0.0", tables.MONEY: "#,##0"}
    file = io.BytesIO()
    with pd.ExcelWriter(file, engine="openpyxl") as writer:
        for name, table in sheets.items():
            if not table.rows:
                continue
            rows = [(row, level) for top in table.rows for row, level in ((top, 0), *((part, 1) for part in top.parts))]
            frame = pd.DataFrame([row.values for row, _ in rows], columns=[c if c == "TTM" else pd.Timestamp(c).date() for c in table.columns])
            frame.insert(0, f"{company} ({ticker}), $ millions", [f"{'    ' * level}{row.label}" for row, level in rows])
            frame.to_excel(writer, sheet_name=name, index=False)
            sheet = writer.sheets[name]
            sheet.freeze_panes = "B2"
            sheet.column_dimensions["A"].width = 44
            for column in range(2, len(table.columns) + 2):
                sheet.column_dimensions[get_column_letter(column)].width = 12
            for i, (row, _) in enumerate(rows, start=2):
                for cell in sheet[i]:
                    cell.font = Font(bold=row.strong)
                    if cell.column > 1:
                        cell.number_format = formats[row.unit]
    return file.getvalue()


def _place(row):
    city, state, country = (row.get(name) for name in ("city", "state", "country"))
    parts = [city, state if country == "United States" else country]
    return ", ".join(str(part) for part in parts if pd.notna(part))


def _industry(row):
    """Banks - Diversified as banks (diversified)."""
    if pd.isna(row.get("industry")):
        return ""
    name, _, kind = str(row["industry"]).lower().partition(" - ")
    return f"{name} ({kind})" if kind else name


def about(row):
    """A few sentences put together from plain facts, because no free source allows its descriptions to be copied."""
    industry = _industry(row)
    text = f"{row['company']} is in the {row['sector'].lower()} sector"
    text += f", in {industry}." if industry and industry != row["sector"].lower() else "."
    place, staff = _place(row), row.get("employees")
    facts = [f"is based in {place}" if place else "", f"has about {staff:,.0f} employees" if pd.notna(staff) else ""]
    facts = " and ".join(fact for fact in facts if fact)
    return f"{text} It {facts}." if facts else text


def key_points(table, ticker, today):
    row, points = table.loc[ticker], []
    if pd.notna(row.get("industry")):
        peers = table[table["industry"].eq(row["industry"])]["marketCap"]
        rank = int((peers > row["marketCap"]).sum()) + 1
        if len(peers) > 2:
            place = "The largest" if rank == 1 else f"Number {rank} by size"
            points.append(f"{place} of the {len(peers)} companies here in {_industry(row)}.")
    if pd.notna(row.get("indexes")):
        names = [name.strip() for name in str(row["indexes"]).split(";")]
        points.append(f"Part of the {' and '.join([', '.join(names[:-1]), names[-1]] if len(names) > 1 else names)}.")
    listed = pd.to_datetime(row.get("listedSince"))
    if pd.notna(listed):
        points.append(f"Traded since {listed:%B %Y}.")
    coming = pd.to_datetime(row.get("nextEarnings"))
    if pd.notna(coming) and coming >= today:
        guess = str(row.get("nextEarningsIsEstimate")).lower() == "true"
        points.append(f"Next results {'expected around' if guess else 'due on'} {coming:%B} {coming.day}.")
    return points


def ratio_grid(row, extra):
    """The nine key ratios, then any the visitor added."""
    price = row["price"]
    high, low = (max(row["yearHigh"], price), min(row["yearLow"], price)) if pd.notna(row.get("yearHigh")) else (np.nan, np.nan)

    def percent(value):
        return "n/a" if pd.isna(value) else f"{value * 100:,.1f}%"

    book = price / row["priceToBook"] if row["priceToBook"] > 0 else np.nan
    pairs = [
        ("Market Cap", dollars(row["marketCap"])), ("Current Price", f"${price:,.2f}"),
        ("High / Low", "n/a" if pd.isna(high) else f"${high:,.0f} / {low:,.0f}" if low >= 10 else f"${high:,.2f} / {low:,.2f}"),
        ("Stock P/E", f"{row['trailingPE']:,.1f}" if row["trailingPE"] > 0 else "n/a"),
        ("Book Value", "n/a" if pd.isna(book) else f"${book:,.2f}"), ("Dividend Yield", percent(row["dividendYield"])),
        ("ROCE", percent(row["roce"])), ("ROE", percent(row["returnOnEquity"])),
        ("Forward P/E", f"{row['forwardPE']:,.1f}" if row["forwardPE"] > 0 else "n/a"),
    ]
    frame = row.to_frame().T
    pairs += [(name, show(scans.in_units(frame, name).iloc[0], scans.FIELDS[name].unit)) for name in extra]
    st.html('<ul class="co-ratios">' + "".join(f"<li><span>{html.escape(a)}</span><b>{html.escape(b)}</b></li>" for a, b in pairs) + "</ul>")


def _keep_ratios():
    browser_store.write("ratios", st.session_state["extra_ratios"])


def draw_top(ticker, table, sheets, score, came_back, watch_button, colors):
    row = table.loc[ticker]
    came_back()
    title, buttons = st.columns([1.5, 1], vertical_alignment="center")
    title.html(f'<div class="co-top"><h1>{html.escape(row["company"])}</h1></div>')
    with buttons.container(horizontal=True, horizontal_alignment="right", key="stock_actions"):
        st.download_button(
            "Export to Excel", lambda: export(ticker, row["company"], sheets), f"{ticker}-statements.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", on_click="ignore", icon=":material/download:",
            disabled=not any(sheet.rows for sheet in sheets.values()),
        )
        watch_button(ticker)
    draw_live_price(ticker, colors)
    site = row.get("website")
    links = [_link(site, site.split("//")[-1].removeprefix("www.").strip("/"))] if isinstance(site, str) and site.startswith("http") else []
    market = row.get("exchange")
    if str(market).startswith("Nasdaq"):  # Yahoo names Nasdaq's tiers, as in NasdaqGS
        market = "Nasdaq"
    links.append(f"<span>{html.escape(f'{market}: {ticker}' if pd.notna(market) else ticker)}</span>")
    links.append(_link(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={ticker}&type=10-K", "SEC filings"))
    links.append(f'<a href="#score" target="_self">Offherd score {score:.0f} of 100</a>')
    st.html(f'<div class="co-links">{"".join(links)}</div>')

    names = [name for name in scans.FIELDS if name not in ("Price", "Market cap", "P/E", "Forward P/E", "Dividend yield", "ROCE", "Return on equity")]
    saved = browser_store.read("ratios", [])
    saved = [name for name in saved if name in names][:MOST_EXTRA] if isinstance(saved, list) else []
    if st.session_state.get("extra_ratios_from") != saved:
        st.session_state["extra_ratios"] = st.session_state["extra_ratios_from"] = saved
    with st.container(border=True, key="block_key_ratios"):
        ratio_grid(row, saved)
        with st.popover("Add ratios", icon=":material/add:", type="tertiary"):
            st.multiselect(
                "Ratios to add", names, key="extra_ratios", max_selections=MOST_EXTRA, on_change=_keep_ratios,
                placeholder="Search 90 ratios", help="Shown on every stock's page, and kept in this browser",
            )


# ---------------------------------------------------------------- sections


def _price_figure(ticker, months, colors):
    """Price with volume behind it and two averages, from daily bars or from month ends."""
    figure = go.Figure()
    if months <= DAILY_MONTHS:
        bars = data.load_bars(ticker)
        if bars.empty:
            return None, ""
        since = bars.index[-1] - pd.DateOffset(months=months)
        shown = bars[bars.index >= since]
        figure.add_bar(x=shown.index, y=shown["volume"], name="Volume", marker={"color": colors["line"], "line": {"width": 0}},
                       hovertemplate="%{y:.3s}")
        for count, dash in ((50, "dash"), (200, "dot")):
            average = charts.average(bars["close"], count)[bars.index >= since]
            if average.notna().any() and months >= 6:
                figure.add_scatter(x=shown.index, y=average, name=f"{count}-day average", mode="lines", yaxis="y2",
                                   line={"width": 1.4, "dash": dash, "color": colors["muted"]}, hovertemplate="$%{y:,.2f}")
        closes = shown["close"]
        busiest = shown["volume"].max() or 1
        # Volume keeps to the bottom quarter and has no scale of its own: it is there for its shape.
        figure.update_layout(yaxis={"range": [0, busiest * 4], "visible": False}, yaxis2={"overlaying": "y", "side": "left", "tickmode": "auto"})
        note = "Daily closes, adjusted for splits and dividends. Gray bars show shares traded."
    else:
        closes = data.load("monthly_closes")
        closes = closes[ticker].dropna().iloc[-months - 1:] if ticker in closes else pd.Series(dtype=float)
        if len(closes) < 3:
            return None, ""
        note = "Month-end prices, adjusted for splits. Dividends are left out."
        if len(closes) < months:
            note += f" Trading began in {closes.index[0]:%B %Y}."
    figure.add_scatter(x=closes.index, y=closes, name="Price", mode="lines", yaxis="y2" if months <= DAILY_MONTHS else "y", line={"width": 2.2, "color": colors["accent"]}, hovertemplate="$%{y:,.2f}")
    figure.update_yaxes(tickprefix="$")
    return figure, f"{closes.iloc[-1] / closes.iloc[0] - 1:+.0%} over the period shown. {note}"


def _multiple_figure(ticker, periods, name, months, colors):
    closes = data.load("monthly_closes")
    if ticker not in closes or periods.empty:
        return None, ""
    column = MULTIPLES[name]
    values = tables.valuation_history(periods, closes[ticker])[column].iloc[-max(months, 12) - 1:]
    if values.notna().sum() < 3:
        return None, ""
    middle = values.median()
    figure = go.Figure(go.Scatter(x=values.index, y=values, name=name, mode="lines", line={"width": 2.2, "color": colors["accent"]}, hovertemplate="%{y:,.1f}"))
    figure.add_hline(y=middle, line={"width": 1.4, "dash": "dash", "color": colors["muted"]}, annotation_text=f"Median {middle:,.1f}",
                     annotation_position="top left", annotation_font_color=colors["muted"])
    figure.update_yaxes(rangemode="tozero")
    return figure, f"{ABOUT_MULTIPLES[column]} Month by month, using results that were out by then."


def _sales_figure(periods, colors):
    """Two charts on one time axis, because dollars and percentages can't share a scale."""
    from plotly.subplots import make_subplots

    quarters = tables.pick(periods, QUARTER) if len(periods) else periods
    if len(quarters) < 4 or quarters["revenue"].notna().sum() < 4:
        return None, ""
    lines, basis, _ = tables.earnings(quarters)
    names = [_month(end) for end in quarters["periodEnd"]]
    figure = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08, row_heights=[0.6, 0.4])
    figure.add_bar(x=names, y=lines["sales"], name="Sales", marker={"color": colors["accent"], "cornerradius": 4},
                   customdata=[dollars(value * 1e6) for value in lines["sales"]], hovertemplate="%{customdata}", row=1, col=1)
    label = "Pretax margin" if basis == "bank" else "Operating margin"
    for title, values, dash in ((label, lines["operating"], "solid"), ("Net margin", quarters["netIncome"], "dash")):
        figure.add_scatter(x=names, y=values / lines["sales"].where(lines["sales"] > 0), name=title, mode="lines+markers", hovertemplate="%{y:.0%}",
                           line={"width": 2, "dash": dash, "color": colors["ink" if dash == "solid" else "muted"]}, marker={"size": 6}, row=2, col=1)
    figure.update_yaxes(tickformat=".0%", row=2, col=1)
    figure.update_layout(bargap=0.4)
    largest = lines["sales"].max()
    step = stock_view.nice_step(largest / 1000 if largest >= 2000 else largest)
    size, unit = (1000, "B") if largest >= 2000 else (1, "M")
    ticks = [n * step for n in range(int(largest / size // step) + 2)]
    figure.update_yaxes(tickvals=[tick * size for tick in ticks], ticktext=[f"${tick:,g}{unit}" if tick else "0" for tick in ticks], row=1, col=1)
    return figure, "Each quarter's sales, with margins underneath."


@st.fragment
def draw_chart(ticker, periods, colors):
    kinds, spans = st.container(), st.container()
    kind = kinds.segmented_control("Show", [PRICE, *list(MULTIPLES)[:1], SALES, *list(MULTIPLES)[1:]], default=PRICE, required=True, key="co_kind", label_visibility="collapsed")
    span = spans.segmented_control("Time", list(SPANS), default="1Yr", required=True, key="co_span", label_visibility="collapsed", disabled=kind == SALES)
    months = SPANS[span]
    if kind == PRICE:
        figure, note = _price_figure(ticker, months, colors)
    elif kind == SALES:
        figure, note = _sales_figure(periods, colors)
    else:
        if months < 12:
            months = 12
        figure, note = _multiple_figure(ticker, periods, kind, months, colors)
    if figure is None:
        st.info("There isn't enough data for this chart. The company may be newly listed, or its filings can't be read.")
        return
    data.plain_layout(figure, colors, 360, top=34)
    figure.update_layout(showlegend=len(figure.data) > 1)
    st.plotly_chart(figure, key="co_chart")
    st.caption(note)
    data.link_to("Charts", "Open the full chart, with candles and more averages", ":material/candlestick_chart:", symbol=ticker)


def draw_about(ticker, table, today):
    points = "".join(f"<li>{html.escape(point)}</li>" for point in key_points(table, ticker, today))
    points = f"<div><h3>Key points</h3><ul>{points}</ul></div>" if points else ""
    st.html(f'<div class="co-about"><p>{html.escape(about(table.loc[ticker]))}</p>{points}</div>')


def draw_analysis(periods, row):
    good, bad = tables.pros_and_cons(periods, row) if len(periods) else ([], [])
    unread = "" if len(periods) else "Not checked, because this company's statements can't be read yet."

    def box(title, points, empty, kind):
        items = "".join(f"<li>{html.escape(point)}</li>" for point in points) or f"<li>{empty}</li>"
        return f'<div class="co-side {kind}"><h3>{title}</h3><ul>{items}</ul></div>'

    st.html('<div class="co-sides">' + box("Pros", good, unread or "Nothing stood out in these checks.", "good")
            + box("Cons", bad, unread or "Nothing stood out. That doesn't make it safe.", "bad") + "</div>")
    st.html('<p class="co-note">Written by fixed rules from reported figures, not by an analyst. A starting point for questions, not advice.</p>')


def _trail(row):
    return " › ".join(html.escape(str(part)) for part in dict.fromkeys((row["sector"], row["industry"])) if pd.notna(part))


def draw_peers(ticker, table):
    row = table.loc[ticker]
    same = table[table["industry"].eq(row["industry"])] if pd.notna(row.get("industry")) else table.iloc[0:0]
    group, name = (same, row["industry"]) if len(same) > 2 else (table[table["sector"].eq(row["sector"])], row["sector"])
    count = len(group)
    everyone = count > PEERS + 1 and st.toggle(f"Show all {count} in {_industry(row) if name == row['industry'] else name.lower()}", key="co_all_peers")
    chosen = group if everyone else table.loc[[ticker, *closest_peers(table, ticker, PEERS)]]
    chosen = chosen.sort_values("marketCap", ascending=False)
    columns = {
        "Price": chosen["price"], "P/E": chosen["trailingPE"].where(chosen["trailingPE"] > 0), "Market cap": chosen["marketCap"] / 1e9,
        "Div yield": chosen["dividendYield"] * 100, "Profit, quarter": chosen["quarterIncome"] / 1e6,
        "Profit growth": chosen["quarterIncomeGrowth"] * 100, "Sales, quarter": chosen["quarterSales"] / 1e6,
        "Sales growth": chosen["quarterSalesGrowth"] * 100, "ROCE": chosen["roce"] * 100,
    }
    shown = pd.DataFrame({"No.": [str(n) for n in range(1, len(chosen) + 1)], "Ticker": chosen.index, "Company": chosen["company"].to_numpy(),
                          **{title: pd.to_numeric(values).to_numpy() for title, values in columns.items()}})
    median = {"No.": "", "Ticker": "", "Company": f"Median of {len(chosen)}", **shown[list(columns)].median().to_dict()}
    shown = pd.concat([shown, pd.DataFrame([median])], ignore_index=True)
    number = st.column_config.NumberColumn
    percent = {title: number(format="%.1f%%", width=78) for title in ("Div yield", "ROCE")}
    growth = {title: number(format="%+.1f%%", width=95, help="Latest quarter against the same one a year earlier") for title in ("Profit growth", "Sales growth")}
    styled = shown.style.apply(lambda line: ["font-weight: 700" if line["Ticker"] in ("", ticker) else ""] * len(line), axis=1)
    draw_clickable(
        shown, f"peers_{ticker}", styled=styled, row_height=36, placeholder="n/a", height=36 * (min(len(shown), 16) + 1) + 3,
        column_config={
            "No.": st.column_config.TextColumn(width=38), "Ticker": st.column_config.TextColumn(width=60),
            "Company": st.column_config.TextColumn(width=170), "Price": number(format="$%,.2f", width=80), "P/E": number(format="%,.1f", width=60),
            "Market cap": number(format="$%,.1fB", width=88), "Profit, quarter": number(format="$%,.0fM", width=98),
            "Sales, quarter": number(format="$%,.0fM", width=98), **percent, **growth,
        },
    )
    st.caption("Click a row to open that company." if everyone or count <= PEERS + 1 else f"The {PEERS} closest in size. Click a row to open that company.")
    others = [t for t in chosen.index if t != ticker][:5]
    data.link_to("Compare", "Detailed comparison", ":material/compare_arrows:", stocks=",".join([ticker, *others]))


def reports_of(ticker):
    listed = data.load("reports")
    return listed[listed["ticker"].eq(ticker)] if len(listed) else pd.DataFrame(columns=["kind", "filed", "period", "url"])


def _filing_links(columns, reports):
    """The report behind each quarter, matched by the date its period ended."""
    filed = reports[reports["kind"].isin(["annual", "quarterly"])].dropna(subset=["period"])
    ends = pd.to_datetime(filed["period"])
    links = []
    for column in columns:
        near = (ends - pd.Timestamp(column)).abs() <= pd.Timedelta(days=10)
        links.append(filed.loc[near, "url"].iloc[0] if near.any() else None)
    return links


GROWTH_NAMES = {"Compounded Sales Growth": "Sales", "Compounded Profit Growth": "Profit", "Stock Price CAGR": "Share price", "Return on Equity": "ROE"}


def draw_growth(periods, ticker, price):
    """Yearly growth over four spans, one column each for sales, profit and price, and the average return on equity."""
    closes = data.load("monthly_closes")
    closes = closes[ticker] if ticker in closes else pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    boxes = tables.growth_boxes(periods, closes, price)
    head = "".join(f'<th scope="col" title="{title}">{GROWTH_NAMES[title]}</th>' for title in boxes)
    body = ""
    for name, *rates in zip(("10 years", "5 years", "3 years", "Latest year"), *boxes.values()):
        cells = "".join(f"<td>{'n/a' if pd.isna(rate) else f'{rate:.0%}'}</td>" for _, rate in rates)
        body += f'<tr><th scope="row">{name}</th>{cells}</tr>'
    st.html(f'<div class="co-table"><table><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def draw_investors(row, draw_institutions):
    insiders, funds = row.get("insiderShare"), row.get("institutionShare")
    if pd.notna(insiders) and pd.notna(funds):
        # Shares lent to short sellers are counted twice, so institutions can add up to more than everything.
        rest = max(1 - insiders - funds, 0)
        parts = {"Insiders": insiders, "Institutions": min(funds, 1), "Others": rest}
        st.html('<ul class="co-ratios stacked">' + "".join(f"<li><span>{name}</span><b>{value:.1%}</b></li>" for name, value in parts.items()) + "</ul>")
    draw_institutions()


def draw_flags(ticker):
    """What was raised. The details are a click away."""
    summary, flags = stock_flags(ticker)
    if summary is None or summary["status"] == "unavailable" or flags.empty:
        draw_stock_flags(ticker)
        return
    st.html('<div class="co-about"><ul>' + "".join(f"<li>{html.escape(flag.title)}</li>" for flag in flags.itertuples()) + "</ul></div>")
    opener("flags", "Open the details", "Red flags in the filings", lambda: draw_stock_flags(ticker))


def draw_documents(ticker, reports):
    listed = data.load("filings")
    news = listed[listed["ticker"].eq(ticker) & listed["form"].str.startswith("8-K")] if len(listed) else listed

    def day(value):
        when = pd.Timestamp(value)
        return f"{when:%b} {when.day}, {when.year}"

    def box(title, items):
        lines = "".join(f"<li>{_link(url, text)}<small>{html.escape(note)}</small></li>" for text, note, url in items)
        return f'<div class="co-doc"><h3>{title}</h3><ul>{lines or "<li><small>None on record.</small></li>"}</ul></div>'

    def of(kind):
        return reports[reports["kind"].eq(kind)].itertuples()

    # A year that ends in the first days of January belongs to the year before.
    boxes = [
        box("Announcements", [(r.topic, day(r.filed), r.url) for r in news.itertuples()]),
        box("Annual reports", [(f"Fiscal year {(pd.Timestamp(r.period) - pd.Timedelta(days=10)).year}", f"10-K, {day(r.filed)}", r.url) for r in of("annual")]),
        box("Quarterly reports", [(f"Quarter to {_month(r.period)}", f"10-Q, {day(r.filed)}", r.url) for r in of("quarterly")]),
        box("Results releases", [(day(r.filed), "8-K, with the press release attached", r.url) for r in of("release")]),
    ]
    st.html(f'<div class="co-docs">{"".join(boxes)}</div>')


# ---------------------------------------------------------------- the page


def draw_company_page(ticker, stocks, prices, screen, limit, colors, came_back, watch_button, draw_scans, draw_institutions, draw_trades):
    """screen holds the visitor's strategy and its results. The functions passed in draw parts that other files own."""
    _style(colors)
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    table = at_live_price(data.scan_table(), ticker)
    row, periods, reports = table.loc[ticker], load_periods(ticker), reports_of(ticker)
    has = len(periods) > 0
    quarters, years = (tables.pick(periods, QUARTER), tables.pick(periods, YEAR)) if has else (periods, periods)
    with_ttm = pd.concat([years, tables.pick(periods, LATEST)], ignore_index=True) if has else periods
    none = tables.Table([], [], [])
    sheets = {
        "Quarters": tables.income_table(quarters) if len(quarters) else none,
        "Profit & Loss": tables.income_table(with_ttm) if has else none,
        "Balance Sheet": tables.balance_table(periods) if has else none,
        "Cash Flow": tables.cash_table(years, row["sector"]) if has else none,
        "Ratios": tables.ratio_table(years) if has else none,
    }

    # Where the scan data has no ROCE, the newest year in the ratio table stands in.
    if pd.isna(row["roce"]) and has:
        found = next((line for line in sheets["Ratios"].rows if line.label == "ROCE %"), None)
        if found:
            table = table.copy()
            table.at[ticker, "roce"] = found.values[-1]
            row = table.loc[ticker]

    ranked = screen.universe
    position = int(ranked.index[ranked["ticker"].eq(ticker)][0])
    stock = ranked.iloc[[position]]

    draw_top(ticker, table, sheets, stock.iloc[0]["compositeScore"], came_back, watch_button, colors)
    _start_script(ticker)

    wide, narrow = st.columns([2, 1])
    with wide, block("chart", "Chart"):
        draw_chart(ticker, periods, colors)
    with narrow:
        with block("about", "About"):
            draw_about(ticker, table, today)
        with block("flags", "Red flags"):
            draw_flags(ticker)
    left, right = st.columns(2)
    with left, block("analysis", "Pros and cons"):
        draw_analysis(periods, row)
    with right, block("growth", "Growth and returns", "Growth a year, and average return on equity (ROE)"):
        if has:
            draw_growth(periods, ticker, row["price"])
        else:
            st.caption("Not enough history in the company's filings yet.")

    statements = [
        ("quarters", "Quarterly results", sheets["Quarters"], _filing_links(sheets["Quarters"].columns, reports)),
        ("profit-loss", "Profit & Loss", sheets["Profit & Loss"]),
        ("balance-sheet", "Balance Sheet", sheets["Balance Sheet"]),
        ("cash-flow", "Cash Flows", sheets["Cash Flow"]),
        ("ratios", "Ratios", sheets["Ratios"], None, "At each fiscal year end"),
        ("shares", "Shares and payouts", tables.share_table(periods) if has else none),
    ]
    if not has:
        with block("quarters", "Financial statements"):
            st.caption("This company's statements can't be read from its SEC filings yet. That is common for new listings and foreign companies.")
    for start in (0, 3) if has else ():
        for column, statement in zip(st.columns(3), statements[start:start + 3]):
            with column:
                statement_block(*statement)

    with block("peers", "Peer comparison", _trail(row)):
        draw_peers(ticker, table)
    left, middle, right = st.columns(3)
    with left, block("investors", "Who owns it"):
        draw_investors(row, draw_institutions)
    with middle, block("trades", "Insider trades", "Open-market trades in the past six months"):
        draw_trades()
    with right, block("overlap", "What it moves with"):
        neighbors = (ticker, stocks, screen.passing, prices, limit)
        if stock_view.draw_neighbors(*neighbors, short=True):
            opener("overlap", "Open both lists", "What it moves with", lambda: stock_view.draw_neighbors(*neighbors))
    with block("documents", "Documents", "Straight from the SEC"):
        draw_documents(ticker, reports)
    left, right = st.columns(2)
    with left, block("score", "Offherd score"):
        stock_view.draw_verdict(stock, position + 1, len(ranked), screen.preset, screen.filters)
        pillars, metrics = detail.explain_score(stocks, ticker, screen.weights)
        stock_view.draw_pillars(pillars)
        opener("score", "Open every metric", "What the score is made of", lambda: stock_view.draw_metrics(metrics, row["sector"]))
    with right, block("screens", "Ready-made screens it is in"):
        draw_scans()
    st.caption(
        "Prices and ratios come from Yahoo Finance and statements from SEC filings. Either can be late or wrong, "
        "so check the filings before acting. This is a starting point for research, not advice."
    )

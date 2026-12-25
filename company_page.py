"""One stock's page: white blocks in one column, under a bar of links to them.

The price comes first, then what the company does, its key numbers, the chart, the news and its pros and cons.
The statements after that follow the order Screener.in uses.

Only drawing happens here. The statements come from data/statements.parquet, and the math is in
statement_tables.py, stock_facts.py and stock_detail.py. The page has its own address (/stock?stock=AAPL), and a block
can be linked to, as in /stock?stock=AAPL#balance-sheet.
"""

import html
import io
import re

import numpy as np
import pandas as pd
import streamlit as st

import blocks
import browser_store
import company_news
import scan_engine as scans
import site_chart
import stock_detail as detail
import statement_tables as tables
import stock_facts as facts
import stock_view
import tool_data as data
from compare_view import closest_peers, show
from forensic_view import draw_stock_flags
from statements import LATEST, QUARTER, YEAR
from stock_view import dollars
from today_view import price_now, quote

STATEMENTS_FILE = data.DATA_DIR / "statements.parquet"
SECTIONS = {
    "about": "About", "key-numbers": "Key numbers", "chart": "Chart", "news": "News", "analysis": "Pros & cons", "peers": "Peers", "quarters": "Quarters", "profit-loss": "Profit & Loss",
    "balance-sheet": "Balance Sheet", "cash-flow": "Cash Flow", "ratios": "Ratios", "investors": "Investors",
    "documents": "Documents", "score": "Score",
}
PLAIN_ROWS = {  # what a line in a statement means, where statement_tables.py has no note on it
    "Sales": "Everything customers paid or owe for the period",
    "Expenses": "The cost of making the products and running the company",
    "Interest": "Paid on borrowed money",
    "Depreciation": "Wear on buildings and equipment, counted as a cost each year",
    "Profit before tax": "What is left after every cost except tax",
    "Margin %": "Profit before tax as a share of revenue",
    "Tax %": "Share of the profit before tax that goes to tax",
    "Net Profit": "What is left for the owners after every cost and tax",
    "EPS in $": "Earnings per share: the net profit that belongs to one share",
    "Dividend Payout %": "Share of the net profit paid out to shareholders",
    "Equity": "What would belong to the owners if every debt were paid",
    "Other Liabilities": "Everything else the company owes, such as unpaid bills",
    "Total Assets": "Everything the company owns",
    "Fixed Assets": "Things kept for years, such as buildings, equipment and brands",
    "Other Assets": "Cash, stock to sell, money owed by customers and the rest",
    "Cash from Operating Activity": "Cash the business itself brought in",
    "Cash from Investing Activity": "Cash spent on or raised from equipment, companies and investments",
    "Cash from Financing Activity": "Cash raised from or returned to lenders and shareholders",
    "ROE %": "Yearly profit as a share of the owners' money in the business",
    "Return on assets %": "Yearly profit as a share of everything the company owns",
    "Equity to assets %": "Share of the company paid for with the owners' money. Higher is safer",
    "Loans to deposits %": "How much of its customers' deposits a bank has lent out",
    "Spent on buybacks": "Cash used to buy its own shares, so that fewer remain",
    "Paid as dividends": "Cash paid out to shareholders",
}
QUIET_ROWS = {"Free Cash Flow", "CFO/OP %"}  # rows in gray, because they are worked out from the ones above
PEERS = 6
LOWEST_BOOK = 0.02  # anything lower is a mistake: Yahoo divides Berkshire's book value by its other kind of shares
RIVALS = 5  # shown among the key numbers
ANNOUNCEMENT_DAYS = 90  # how far back the company's own filings can fill up a short list of news
CHART_HEIGHT = 480
MOST_EXTRA = 6  # ratios a visitor can add to the grid
PRICE, SALES = "Price", "Sales & margin"
MULTIPLES = {"PE ratio": "pe", "EV / EBITDA": "evEbitda", "Price to book": "pb", "Price to sales": "ps"}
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
    if table.at[ticker, "priceToBook"] < LOWEST_BOOK:
        table = table.copy()
        table.at[ticker, "priceToBook"] = np.nan
    now = quote(ticker)
    before = table.at[ticker, "price"]
    if not now or not before > 0:
        return table
    table, moved = table.copy(), now["price"] / before
    table.at[ticker, "price"] = now["price"]
    for column in ("marketCap", "trailingPE", "forwardPE", "priceToBook", "priceToSales"):
        table.at[ticker, column] *= moved
    table.at[ticker, "enterpriseValue"] += table.at[ticker, "marketCap"] * (1 - 1 / moved)
    table.at[ticker, "dividendYield"] /= moved
    return table


# ---------------------------------------------------------------- styles and small pieces


def _style(c):
    """The layout and spacing follow Screener.in's company page. Blocks, buttons, text and colors come from look.py."""
    down = "#b3261e" if c["surface"] == "#ffffff" else "#f28b82"
    st.html(f"""<style>
    .block-container:has(.co-nav) {{max-width: 1360px; padding: var(--bar-full) 48px 4rem;}}
    .block-container:has(.co-nav) > [data-testid="stVerticalBlock"] {{gap: 0;}}
    .st-key-company {{gap: 24px;}}

    /* The bar of links under the app's own bar */
    .st-key-co_bar {{position: sticky; top: var(--bar); z-index: 90; height: 44px; gap: 0; background: {c["surface"]};
      box-shadow: 0 0 0 100vmax {c["surface"]}; clip-path: inset(0 -100vmax);}}
    .st-key-co_bar > :has(.co-nav) {{min-width: 0; flex: 1 1 0;}}
    .co-nav {{display: flex; overflow-x: auto; scrollbar-width: none; height: 44px;}}
    .co-nav a {{flex: none; padding: 10px 14px 8px; font-size: 15px; font-weight: 500; line-height: 24px; color: {c["soft"]}; text-decoration: none; border-bottom: 2px solid transparent;}}
    .co-nav a:hover {{color: {c["ink"]};}}
    .co-nav a.on {{color: {c["accent"]}; font-weight: 600; border-color: {c["accent"]};}}
    .st-key-co_bar button {{min-height: 44px; height: 44px; padding: 0 0 0 12px;}}
    .st-key-co_bar button p {{font-size: 15px;}}

    /* Blocks */
    .st-key-company [class*="st-key-block_"] {{padding: 24px; gap: 12px;}}
    .st-key-company :is(.block-anchor, .block-head) {{scroll-margin-top: calc(var(--bar) + 84px);}}
    .co-short {{font-size: 17px; line-height: 27px; margin: 4px 0 0; max-width: 62em; color: {c["ink"]};}}
    .co-note {{color: {c["muted"]}; font-size: 15px; line-height: 23px; margin: 8px 0 0;}}

    /* The top block */
    .st-key-block_top > [data-testid="stHorizontalBlock"]:first-child {{align-items: flex-start;}}
    .co-top {{display: flex; flex-wrap: wrap; align-items: center; gap: 4px 28px;}}
    .co-top h1 {{font-size: 40px; font-weight: 700; letter-spacing: -.03em; line-height: 46px; margin: 0; padding: 0; color: {c["ink"]};}}
    .co-price b {{font-size: 28px; font-weight: 600; letter-spacing: -.01em; line-height: 34px; margin-right: 8px;}}
    .co-price span {{font-size: 18px; font-weight: 600; color: {c["muted"]};}}
    .co-price span.up {{color: {c["accent"]};}}
    .co-price span.down {{color: {down};}}
    .co-price small {{display: block; font-size: 14px; line-height: 20px; color: {c["muted"]};}}
    .co-links {{display: flex; flex-wrap: wrap; gap: 4px 36px; font-size: 16px; font-weight: 500; line-height: 28px; color: {c["muted"]};}}
    .co-links a, .co-doc a, .co-sub a {{color: {c["accent"]}; text-decoration: none;}}
    .co-links a:hover, .co-doc a:hover, .co-sub a:hover {{text-decoration: underline;}}
    /* The watchlist's hidden link to the browser takes no room between the buttons */
    .st-key-stock_actions {{gap: 8px; flex-wrap: nowrap;}}
    .st-key-stock_actions > :has(.st-key-browser-store-watchlist) {{position: absolute;}}
    .st-key-stock_actions button {{min-height: 44px; padding: 10px 16px;}}
    .st-key-stock_actions button p {{white-space: nowrap;}}
    .st-key-co_ratios {{gap: 20px;}}
    .st-key-co_ratios [data-testid="stMultiSelect"] {{max-width: 480px;}}
    .st-key-co_ratios [data-testid="stWidgetLabel"] p {{font-size: 15px; font-weight: 500;}}
    .st-key-co_ratios [data-testid="stMultiSelect"] [role="group"] {{border: 1px solid {c["edge"]}; border-radius: 6px; min-height: 46px; padding-left: 8px; background: transparent;}}
    .st-key-co_ratios [data-testid="stMultiSelect"] input {{font-size: 15px;}}
    .co-ratios {{display: grid; grid-template-columns: repeat(3, 1fr); gap: 0 24px; margin: 0 !important; padding: 0 !important; list-style: none;}}
    .co-ratios li {{display: flex; justify-content: space-between; gap: 12px; padding: 12px; margin: 0; border-radius: 8px; font-size: 16px; font-weight: 500; line-height: 24px; color: {c["ink"]};}}
    .co-ratios small {{display: block; font-size: 14px; font-weight: 400; line-height: 19px; color: {c["muted"]};}}
    .co-ratios b {{font-weight: 600; white-space: nowrap; color: {c["ink"]};}}
    .co-ratios b u {{font-weight: 400; text-decoration: none; color: {c["soft"]};}}
    .co-about {{display: grid; grid-template-columns: 1.25fr 1fr; gap: 24px 56px; align-items: start;}}
    .co-about p {{font-size: 17px; line-height: 28px; margin: 0; color: {c["ink"]};}}
    .co-about p.co-credit {{font-size: 14px; line-height: 20px; margin-top: 12px; color: {c["muted"]};}}
    .co-about :is(p, dd) a, .co-credit a {{color: {c["accent"]}; text-decoration: none;}}
    .co-about :is(p, dd) a:hover, .co-credit a:hover {{text-decoration: underline;}}
    .co-about dl {{margin: -8px 0 0 !important; padding: 0; font-size: 16px; line-height: 24px;}}
    .co-about dl div {{display: flex; justify-content: space-between; gap: 20px; padding: 8px 0; border-bottom: 1px solid {c["rule"]};}}
    .co-about dl div:last-child {{border-bottom: 0;}}
    .co-about dt {{color: {c["muted"]}; font-weight: 400; flex: none;}}
    .co-about dd {{margin: 0; font-weight: 500; text-align: right; color: {c["ink"]};}}

    /* The cards with key numbers */
    .co-cards {{display: grid; grid-template-columns: repeat(24, 1fr); gap: 24px;}}
    .co-card {{background: {c["surface"]}; border: 1px solid {c["line"]}; border-radius: 16px; padding: 20px 24px 12px; min-width: 0;}}
    .co-card.w13 {{grid-column: span 13;}} .co-card.w11 {{grid-column: span 11;}} .co-card.w10 {{grid-column: span 10;}} .co-card.w7 {{grid-column: span 7;}}
    .co-card h3 {{font-size: 20px; font-weight: 600; line-height: 28px; margin: 0 0 8px; padding: 0; color: {c["ink"]};}}
    .co-card table {{width: 100%; border-collapse: collapse; margin: 0; font-variant-numeric: tabular-nums;}}
    .co-card :is(th, td) {{padding: 10px 0 10px 12px; border: 0; border-top: 1px solid {c["rule"]}; font-size: 16px; line-height: 22px; text-align: right; font-weight: 500; white-space: nowrap; color: {c["ink"]};}}
    .co-card :is(th, td):first-child {{text-align: left; padding-left: 0; font-weight: 400; color: {c["muted"]};}}
    .co-card thead th {{border-top: 0; font-size: 15px; padding-top: 4px; color: {c["muted"]};}}
    .co-card thead small {{display: block; font-size: 13px; line-height: 16px; font-weight: 400;}}
    .co-card tr.sub th:first-child {{padding-left: 14px;}}
    .co-card td.up {{color: {c["accent"]};}}
    .co-card td.down {{color: {down};}}
    .co-card td.none {{font-weight: 400; color: {c["soft"]};}}
    .co-card p {{font-size: 14px; line-height: 20px; margin: 8px 0 4px; color: {c["muted"]};}}
    .co-pairs {{display: grid; grid-template-columns: 1fr 1fr; gap: 0 32px;}}
    .co-pairs > div {{display: flex; justify-content: space-between; gap: 12px; padding: 10px 0; border-top: 1px solid {c["rule"]}; font-size: 16px; line-height: 22px; color: {c["muted"]};}}
    .co-pairs > div:nth-child(-n+2) {{border-top: 0;}}
    .co-pairs > div.wide {{grid-column: 1 / -1;}}
    .co-pairs b {{font-weight: 500; text-align: right; color: {c["ink"]};}}
    .co-pairs a {{color: {c["accent"]}; text-decoration: none; margin-left: 16px;}}
    .co-pairs a:hover {{text-decoration: underline;}}
    .co-range {{border-top: 1px solid {c["rule"]}; padding: 12px 0 6px; font-size: 14px; line-height: 20px; color: {c["muted"]};}}
    .co-range > div {{display: flex; justify-content: space-between;}}
    .co-range i {{display: block; position: relative; height: 6px; border-radius: 3px; margin: 10px 0 8px; background: linear-gradient(to right, {c["accent"]} var(--at), {c["rule"]} var(--at));}}
    .co-range i::after {{content: ""; position: absolute; left: var(--at); top: 50%; width: 14px; height: 14px; border-radius: 50%; transform: translate(-50%, -50%); background: {c["accent"]}; border: 3px solid {c["surface"]}; box-sizing: content-box;}}
    .st-key-co_key_words {{padding: 0 24px; margin: -14px 0;}}

    /* News */
    .co-news {{list-style: none; margin: 0 !important; padding: 0 !important;}}
    .co-news li {{margin: 0; padding: 14px 0; border-top: 1px solid {c["rule"]};}}
    .co-news li:first-child {{border-top: 0; padding-top: 4px;}}
    .co-news a {{font-size: 18px; font-weight: 500; line-height: 26px; color: {c["ink"]}; text-decoration: none;}}
    .co-news a:hover {{color: {c["accent"]}; text-decoration: underline;}}
    .co-news small {{display: block; font-size: 15px; line-height: 22px; margin-top: 2px; color: {c["muted"]};}}

    /* The chart's switches */
    .st-key-co_switches [data-testid="stButtonGroup"] {{flex-wrap: wrap;}}
    .st-key-co_switches button p {{font-size: 15px; font-weight: 500;}}

    /* Tables reach the block's edges */
    .co-table {{overflow-x: auto; margin: 0 -24px 8px;}}
    .co-table table {{border-collapse: separate; border-spacing: 0; width: 100%; font-size: 15px; font-variant-numeric: tabular-nums; margin: 0;}}
    .co-table :is(th, td) {{padding: 9px 8px; text-align: right; white-space: nowrap; border: 0; font-size: 15px; line-height: 20px; font-weight: 400; color: {c["ink"]}; background: {c["surface"]};}}
    .co-table thead th {{color: {c["muted"]}; font-weight: 500; border-bottom: 1px solid {c["rule"]}; vertical-align: bottom;}}
    .co-table thead small {{display: block; font-size: 14px; font-weight: 400;}}
    .co-table :is(th, td):first-child {{position: sticky; left: 0; z-index: 1; text-align: left; padding-left: 24px; min-width: 152px; max-width: 200px; white-space: normal;}}
    .co-table :is(th, td):last-child {{padding-right: 24px;}}
    .co-table tr.odd > * {{background: {c["stripe"]};}}
    .co-table :is(th, td).q {{background: {c["stripe"]};}}
    .co-table tr.odd > td.q {{background: {c["stripe2"]};}}
    .co-table tr.strong > * {{font-weight: 600; border-top: 2px solid {c["rule"]};}}
    .co-table tr.quiet > * {{color: {c["muted"]};}}
    .co-table tbody.more {{display: none;}}
    .co-table tbody:has(input:checked) + tbody.more {{display: table-row-group;}}
    .co-table tbody.more :is(th, td) {{color: {c["muted"]}; font-size: 14px;}}
    .co-table tbody.more th:first-child {{padding-left: 36px;}}
    .co-table label {{cursor: pointer; display: block;}}
    .co-table label::after {{content: "+"; color: {c["accent"]}; margin-left: 4px;}}
    .co-table label:has(input:checked)::after {{content: "\\2212";}}
    .co-table input {{position: absolute; opacity: 0; width: 1px; height: 1px;}}
    .co-table label:has(input:focus-visible) {{outline: 2px solid {c["accent"]}; outline-offset: 2px; border-radius: 4px;}}
    .co-table :is(th, td) a {{color: {c["accent"]}; text-decoration: none;}}
    .co-table :is(th, td) a:hover {{text-decoration: underline;}}
    .co-table tfoot :is(th, td) {{color: {c["muted"]}; font-size: 14px; font-weight: 500; border-top: 1px solid {c["rule"]}; padding-top: 16px; padding-bottom: 16px;}}
    .co-table tr.own > * {{font-weight: 500;}}
    .co-table tr.quiet a {{color: {c["muted"]};}}
    [class*="st-key-co_peer_buttons"] {{display: none;}}

    .co-boxes {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 24px;}}
    .co-boxes > div {{border: 1px solid {c["rule"]}; border-radius: 8px; padding: 16px 20px;}}
    .co-boxes table {{width: 100%; border-collapse: collapse; margin: 0;}}
    .co-boxes :is(th, td) {{padding: 4px 0; border: 0; text-align: left; font-size: 15px; line-height: 20px; color: {c["muted"]};}}
    .co-boxes th {{font-size: 16px; font-weight: 600; line-height: 22px; padding: 0 0 6px; color: {c["ink"]};}}
    .co-boxes tbody td:last-child {{text-align: right; font-weight: 500; color: {c["ink"]};}}
    .co-sides {{display: grid; grid-template-columns: 1fr 1fr; gap: 32px;}}
    .co-side {{border: 2px solid {c["bad"]}; border-radius: 8px; padding: 16px 16px 12px;}}
    .co-side.good {{border-color: {c["good"]};}}
    .co-side h3 {{font-size: 18px; font-weight: 600; line-height: 25px; margin: 0 0 10px; padding: 0; color: {c["ink"]};}}
    .co-side ul {{margin: 0; padding-left: 16px;}}
    .co-side li {{margin: 0 0 4px; font-size: 16px; line-height: 25px; color: {c["muted"]};}}
    .co-docs {{display: grid; grid-template-columns: 368fr 260fr 260fr 260fr; gap: 24px;}}
    .co-docs.three {{grid-template-columns: 1fr 1.3fr 1.3fr; margin-top: 16px;}}
    .co-doc {{border: 1px solid {c["rule"]}; border-radius: 8px; padding: 12px 0 12px 16px; min-width: 0;}}
    .co-doc h3 {{font-size: 18px; font-weight: 600; line-height: 23px; margin: 0 0 8px; padding: 0; color: {c["ink"]};}}
    .co-doc ul {{list-style: none; margin: 0 !important; padding: 0 16px 0 0 !important; max-height: 300px; overflow-y: auto; scrollbar-width: thin;}}
    .co-doc li {{margin: 0; padding: 8px 0; font-size: 16px; line-height: 25px; color: {c["ink"]};}}
    .co-doc li.pair {{display: flex; justify-content: space-between; gap: 12px; font-size: 15px; line-height: 22px;}}
    .co-doc li.pair b {{font-weight: 500; white-space: nowrap; text-align: right;}}
    .co-doc small {{display: block; color: {c["muted"]}; font-size: 14px; line-height: 20px;}}
    @media (min-width: 1251px) {{ .co-ratios li:is(:nth-child(6n+4), :nth-child(6n+5), :nth-child(6n)) {{background: {c["stripe"]};}} }}
    @media (max-width: 1500px) {{ .st-key-co_bar button p {{display: none;}} }}
    @media (max-width: 1250px) {{
      .co-ratios {{grid-template-columns: 1fr 1fr;}}
      .co-cards .w13 {{grid-column: 1 / -1;}}
      .co-cards :is(.w11, .w10, .w7) {{grid-column: span 12;}}
    }}
    @media (max-width: 1000px) {{
      .co-boxes, .co-docs, .co-docs.three {{grid-template-columns: 1fr 1fr;}}
      .co-ratios {{grid-template-columns: 1fr;}}
      .co-ratios li {{padding: 11px 0; border-radius: 0; border-bottom: 1px solid {c["rule"]};}}
      .co-about {{grid-template-columns: 1fr;}}
      .co-cards {{grid-template-columns: minmax(0, 1fr);}}
      .co-cards .co-card {{grid-column: auto;}}
    }}
    @media (max-width: 640px) {{
      .block-container:has(.co-nav) {{padding: var(--bar-full) 0 2rem;}}
      .st-key-company {{gap: 16px;}}
      .st-key-co_bar {{padding-right: 12px;}}
      .st-key-company [class*="st-key-block_"] {{padding: 20px; border-radius: 0; border-width: 1px 0;}}
      .co-table {{margin: 0 -20px 8px;}}
      .co-table :is(th, td):first-child {{padding-left: 20px; min-width: 113px; max-width: 113px;}}
      .co-top h1 {{font-size: 28px; line-height: 34px;}}
      .co-links {{gap: 2px 20px;}}
      .co-boxes, .co-sides, .co-docs, .co-docs.three {{grid-template-columns: 1fr;}}
      .st-key-stock_actions {{justify-content: flex-start; flex-wrap: wrap;}}
      .co-top {{flex-direction: column; align-items: flex-start;}}
      .co-cards {{gap: 16px;}}
      .co-card {{padding: 18px 20px 10px; border-radius: 0; border-width: 1px 0;}}
      .co-pairs {{grid-template-columns: minmax(0, 1fr);}}
      .co-card :is(th, td) {{font-size: 15px; padding-left: 8px;}}
      .st-key-co_switches [data-testid="stButtonGroup"] > div {{flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none;}}
      .st-key-co_switches [data-testid="stButtonGroup"] button {{flex: none;}}
      .co-pairs a {{margin-left: 12px;}}
      .co-pairs > div:nth-child(2) {{border-top: 1px solid {c["rule"]};}}
      .co-pairs > div.wide {{grid-column: auto;}}
      .co-news a {{font-size: 17px; line-height: 25px;}}
      .st-key-co_key_words {{padding: 0 20px;}}
      .st-key-company > [data-testid="stElementContainer"]:last-child {{padding: 0 20px;}}
    }}
    </style>""")


# Marks the section in view, and starts wide tables at their newest column. The page works without it.
_SCRIPT = """<script>
(() => {
  const nav = [...document.querySelectorAll('.co-nav')].pop();
  if (!nav) return;
  const links = [...nav.querySelectorAll('a')];
  const heads = () => links.map(a => document.getElementById(a.hash.slice(1)));
  const mark = () => {
    let open = 0;
    heads().forEach((head, i) => { if (head && head.getBoundingClientRect().top < 210) open = i; });
    const page = document.querySelector('[data-testid="stMain"]');
    if (page && page.scrollTop > 0 && page.scrollTop + page.clientHeight >= page.scrollHeight - 4) open = links.length - 1;
    links.forEach((a, i) => {
      if (a.classList.contains('on') === (i === open)) return;
      a.classList.toggle('on', i === open);
      if (i === open) nav.scrollTo({left: a.offsetLeft - nav.offsetLeft - 60, behavior: 'smooth'});
    });
  };
  window.offherdMark && document.removeEventListener('scroll', window.offherdMark, true);
  window.offherdMark = mark;
  // A company in the peer table opens through a hidden button, so that the app keeps the visitor's choices.
  window.offherdPeer && document.removeEventListener('click', window.offherdPeer, true);
  window.offherdPeer = event => {
    const link = event.target.closest?.('a[data-peer]');
    const button = link && document.querySelector(`.st-key-peer_${link.dataset.peer} button`);
    if (button) { event.preventDefault(); button.click(); }
  };
  document.addEventListener('click', window.offherdPeer, true);
  document.addEventListener('scroll', mark, true);
  const settle = () => {
    document.querySelectorAll('.co-table:not([data-set]):not(:has(tfoot))').forEach(box => { box.dataset.set = 1; box.scrollLeft = box.scrollWidth; });
    mark();
  };
  // A newly opened stock starts at the top, or at the section named in the address.
  const stock = links[0].textContent;
  if (window.offherdStock !== stock) {
    window.offherdStock = stock;
    const page = document.querySelector('[data-testid="stMain"]');
    const aim = location.hash.slice(1);
    if (!aim && page) page.scrollTo(0, 0);
    // The sections below are still being drawn, so the place moves for a moment.
    if (aim) [800, 1800, 3000].forEach(wait => setTimeout(() => document.getElementById(aim)?.scrollIntoView(), wait));
  }
  // Tables can arrive late on a slow connection, so the page is watched instead of timed.
  window.offherdWatch && window.offherdWatch.disconnect();
  window.offherdWatch = new MutationObserver(() => requestAnimationFrame(settle));
  window.offherdWatch.observe(document.querySelector('[data-testid="stMain"]') || document.body, {childList: true, subtree: true});
  settle();
})();
</script>"""


def _nav(ticker, company):
    links = f'<a href="#top" target="_self">{html.escape(company)}</a>'
    links += "".join(f'<a href="#{key}" target="_self">{html.escape(name)}</a>' for key, name in SECTIONS.items())
    # Only the ticker, checked against the saved list, comes from outside this file.
    st.html(f'<nav class="co-nav" aria-label="Sections">{links}</nav>{_SCRIPT}', unsafe_allow_javascript=True)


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


def table_html(table, links=None, seasons=False):
    """A statement with periods across and a + on rows that open.

    links holds an address for each column. seasons shades the quarters that match the newest one.
    """
    last = len(table.columns) - 1
    shade = [' class="q"' if seasons and (last - i) % 4 == 0 else "" for i in range(last + 1)]

    def line(row, odd=False):
        about = f' title="{html.escape(row.about)}"' if row.about else ""
        name = html.escape(row.label)
        if row.parts:
            name = f'<label><input type="checkbox" aria-label="Show what is in {name}">{name}</label>'
        small = np.nanmax(np.abs(row.values)) < 100
        cells = "".join(f"<td{q}>{_figure(value, row.unit, small)}</td>" for value, q in zip(row.values, shade))
        kind = " ".join(name for name, wanted in (("strong", row.strong and row.label not in QUIET_ROWS), ("quiet", row.label in QUIET_ROWS), ("odd", odd)) if wanted)
        return f'<tr{f' class="{kind}"' if kind else ""}><th scope="row"{about}>{name}</th>{cells}</tr>'

    head = "".join(f'<th scope="col"{q}>{_month(column)}</th>' for column, q in zip(table.columns, shade))
    body = ""
    for i, row in enumerate(table.rows):
        body += f"<tbody>{line(row, i % 2 == 0)}</tbody>"
        if row.parts:
            body += f'<tbody class="more">{"".join(line(part) for part in row.parts)}</tbody>'
    if links and any(links):
        cells = "".join(f'<td{q}>{_link(url, "Open") if url else ""}</td>' for url, q in zip(links, shade))
        body += f'<tbody><tr class="quiet"><th scope="row">Filing</th>{cells}</tr></tbody>'
    return f'<div class="co-table" tabindex="0"><table><thead><tr><th></th>{head}</tr></thead>{body}</table></div>'


def _link(url, text):
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(text)}</a>'


def draw_table(table, links=None, seasons=False, empty="These figures can't be read from the company's filings."):
    if not table.rows:
        st.caption(empty)
        return
    st.html(table_html(table, links, seasons))
    if table.notes:
        st.html(f'<p class="co-note">{html.escape(" ".join(table.notes))}</p>')
    lines = [line for row in table.rows for line in (row, *row.parts)]
    blocks.words([(line.label, line.about or PLAIN_ROWS.get(line.label, "")) for line in lines])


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


def company_facts(table, ticker, chief, today):
    """What to know about the company at a glance, as (name, HTML)."""
    row, out = table.loc[ticker], []

    def add(name, value):
        if value:
            out.append((name, value))

    add("Chief executive", html.escape(chief))
    add("Headquarters", html.escape(_place(row)))
    add("Employees", f"{row['employees']:,.0f}" if pd.notna(row.get("employees")) else "")
    add("Sector", html.escape(row["sector"]))
    if pd.notna(row.get("industry")):
        peers = table[table["industry"].eq(row["industry"])]["marketCap"]
        rank = int((peers > row["marketCap"]).sum()) + 1
        if len(peers) > 2:
            add("Size in its industry", f"Largest of {len(peers)} here" if rank == 1 else f"Number {rank} of {len(peers)} here")
    if pd.notna(row.get("indexes")):
        names = [name.strip() for name in str(row["indexes"]).split(";")]
        add("Part of", html.escape(", ".join(name for name in names if name != "Most traded")))  # a group of our own, not an index
    listed, coming = pd.to_datetime(row.get("listedSince")), pd.to_datetime(row.get("nextEarnings"))
    add("Traded since", f"{listed:%B %Y}" if pd.notna(listed) else "")
    if pd.notna(coming) and coming >= today:
        guess = str(row.get("nextEarningsIsEstimate")).lower() == "true"
        add("Next results", f"{'Around ' if guess else ''}{coming:%B} {coming.day}, {coming.year}")
    return out


def draw_about(table, ticker, chief, today):
    row, known = table.loc[ticker], data.about_company(ticker)
    text = known["text"] if known else about(row)
    credit = (
        f'<p class="co-credit">Shortened from {_link(known["url"], f"the Wikipedia article on {known['title']}")}, '
        f'{_link("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA 4.0")}.</p>'
    ) if known else ""
    lines = "".join(f"<div><dt>{name}</dt><dd>{value}</dd></div>" for name, value in company_facts(table, ticker, chief, today))
    st.html(f'<div class="co-about"><div><p>{html.escape(text)}</p>{credit}</div><dl>{lines}</dl></div>')


def in_short(row, table):
    """The stock in two or three plain sentences: what its profit costs, how it is growing and how the price has moved."""
    peers = table[table["sector"].eq(row["sector"])]
    typical = peers["trailingPE"].where(peers["trailingPE"] > 0).median()
    paid, text = row["trailingPE"], []
    if paid > 0 and typical > 0:
        side = "about the same as" if abs(paid / typical - 1) < 0.05 else "more than" if paid > typical else "less than"
        text.append(f"You pay ${paid:,.2f} for each $1 of yearly profit, {side} the ${typical:,.2f} that is typical in its sector.")
    elif row["profitMargins"] < 0:
        text.append("It lost money over the past year.")
    sales, change = row["revenueGrowth"], row["return1y"]
    parts = []
    if pd.notna(sales):
        parts.append(f"sales in the latest quarter were {'up' if sales >= 0 else 'down'} {abs(sales):.0%} on a year earlier")
    if pd.notna(change):
        parts.append(f"the share price {'rose' if change >= 0 else 'fell'} {abs(change):.0%} over the past year")
    if parts:
        sentence = " and ".join(parts)
        text.append(f"{sentence[0].upper()}{sentence[1:]}.")
    return " ".join(text)


def ratio_grid(row, extra):
    """The nine key ratios, then any the visitor added."""
    price = row["price"]
    high, low = (max(row["yearHigh"], price), min(row["yearLow"], price)) if pd.notna(row.get("yearHigh")) else (np.nan, np.nan)

    def percent(value):
        return "n/a" if pd.isna(value) else f"{value * 100:,.1f}%"

    book = price / row["priceToBook"] if row["priceToBook"] > 0 else np.nan
    pairs = [
        ("Market Cap", "What the whole company is worth", dollars(row["marketCap"])),
        ("Current Price", "What one share costs", f"${price:,.2f}"),
        ("High / Low", "Range over the past year", "n/a" if pd.isna(high) else f"${high:,.0f} / {low:,.0f}" if low >= 10 else f"${high:,.2f} / {low:,.2f}"),
        ("Stock P/E", "Price against the past year's profit", f"{row['trailingPE']:,.1f}" if row["trailingPE"] > 0 else "n/a"),
        ("Book Value", "What it owns per share, after debts", "n/a" if pd.isna(book) else f"${book:,.2f}"),
        ("Dividend Yield", "Cash paid to you a year, against the price", percent(row["dividendYield"])),
        ("ROCE", "Yearly profit on all money put in", percent(row["roce"])),
        ("ROE", "Yearly profit on the owners' money", percent(row["returnOnEquity"])),
        ("Forward P/E", "Price against next year's expected profit", f"{row['forwardPE']:,.1f}" if row["forwardPE"] > 0 else "n/a"),
    ]
    frame = row.to_frame().T
    pairs += [(name, blocks.explain(name), show(scans.in_units(frame, name).iloc[0], scans.FIELDS[name].unit)) for name in extra]
    st.html('<ul class="co-ratios">' + "".join(f"<li><span>{html.escape(name)}<small>{html.escape(meaning)}</small></span><b>{_with_units(value)}</b></li>" for name, meaning, value in pairs) + "</ul>")


def _with_units(value):
    """The figure in ink, and its currency sign, scale or percent sign in gray."""
    sign, figure, unit = re.fullmatch(r"([-+]?\$?)(.*?)([BMT%x]?)", value).groups()
    return f"{f'<u>{sign}</u> ' if sign == '$' else sign}{html.escape(figure)}{f' <u>{unit}</u>' if unit else ''}"


def _keep_ratios():
    browser_store.write("ratios", st.session_state["extra_ratios"])


def _price_line(ticker):
    now = price_now(ticker)
    if now is None:
        return ""
    price, change, detail = now
    kind = ' class="up"' if change > 0 else ' class="down"' if change < 0 else ""
    return f'<div class="co-price"><b>${price:,.2f}</b><span{kind}>{change:+.2%}</span><small>{html.escape(detail)}</small></div>'


def draw_top(ticker, table, sheets, score, watch_button):
    row = table.loc[ticker]
    title, buttons = st.columns([1.6, 1])
    title.html(f'<div class="co-top"><h1>{html.escape(row["company"])}</h1>{_price_line(ticker)}</div>')
    with buttons.container(horizontal=True, horizontal_alignment="right", key="stock_actions"):
        st.download_button(
            "Export to Excel", lambda: export(ticker, row["company"], sheets), f"{ticker}-statements.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", on_click="ignore", icon=":material/download:",
            disabled=not any(sheet.rows for sheet in sheets.values()),
        )
        watch_button(ticker)
    site = row.get("website")
    links = [_link(site, site.split("//")[-1].removeprefix("www.").strip("/"))] if isinstance(site, str) and site.startswith("http") else []
    market = row.get("exchange")
    if str(market).startswith("Nasdaq"):  # Yahoo names Nasdaq's tiers, as in NasdaqGS
        market = "Nasdaq"
    links.append(f"<span>{html.escape(f'{market}: {ticker}' if pd.notna(market) else ticker)}</span>")
    links.append(_link(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={ticker}&type=10-K", "SEC filings"))
    links.append(score)
    st.html(f'<div class="co-links">{"".join(links)}</div>')
    summary = in_short(row, table)
    if summary:
        st.html(f'<p class="co-short">{html.escape(summary)}</p>')


def draw_ratios(row):
    names = [name for name in scans.FIELDS if name not in ("Price", "Market cap", "P/E", "Forward P/E", "Dividend yield", "ROCE", "Return on equity")]
    saved = browser_store.read("ratios", [])
    saved = [name for name in saved if name in names][:MOST_EXTRA] if isinstance(saved, list) else []
    if st.session_state.get("extra_ratios_from") != saved:
        st.session_state["extra_ratios"] = st.session_state["extra_ratios_from"] = saved
    with st.container(key="co_ratios"):
        ratio_grid(row, saved)
        st.multiselect(
            "Add ratio to table", names, key="extra_ratios", max_selections=MOST_EXTRA, on_change=_keep_ratios,
            placeholder="Such as operating margin",
        )


# ---------------------------------------------------------------- sections


def draw_cards(table, ticker, expected, today):
    """Key data, returns, valuation, capital and estimates: the numbers a data terminal puts on its first screen."""
    row = table.loc[ticker]

    def cell(text, kind=""):
        return f'<td class="{kind if text else "none"}">{text or "n/a"}</td>'

    def plain(value, form):
        return "" if pd.isna(value) else form.format(value)

    def moved(value):
        return cell(plain(value * 100, "{:+,.1f}%"), "up" if value > 0 else "down" if value < 0 else "")

    def money(value):
        size, unit = next(((size, unit) for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")) if abs(value) >= size), (1, ""))
        return "" if pd.isna(value) else f"{'-' if value < 0 else ''}${abs(value) / size:,.2f}{unit}"

    def grid(head, body):
        head = f'<thead><tr><th></th>{"".join(f"<th scope='col'>{name}</th>" for name in head)}</tr></thead>' if head else ""
        rows = "".join(f'<tr{" class='sub'" if sub else ""}><th scope="row">{name}</th>{"".join(cells)}</tr>' for name, cells, sub in body)
        return f"<table>{head}<tbody>{rows}</tbody></table>"

    def card(width, title, inside):
        return f'<section class="co-card w{width}"><h3>{title}</h3>{inside}</section>'

    rivals = closest_peers(table, ticker, RIVALS)
    links = " ".join(f'<a href="?stock={html.escape(other)}" data-peer="r{i}" target="_self" title="{html.escape(str(table.at[other, "company"]))}">{html.escape(other)}</a>' for i, other in enumerate(rivals))
    pairs = [
        ("Dividend yield", plain(row["dividendYield"] * 100, "{:.2f}%")), ("Average volume (10 days)", plain(row["averageVolume10d"] / 1e6, "{:,.2f}M")),
        ("Beta (5 years)", plain(row["beta"], "{:.2f}")), ("Volatility (1 year)", plain(row["volatility"] * 100, "{:.1f}%")),
        ("Shares outstanding", money(row["sharesOutstanding"]).replace("$", "")), ("Short interest", plain(row["shortShare"] * 100, "{:.1f}%")),
    ]
    inside = "".join(f"<div>{name}<b>{value or 'n/a'}</b></div>" for name, value in pairs)
    if pd.notna(row.get("industry")):
        inside += f'<div class="wide">Industry<b>{html.escape(str(row["industry"]))}</b></div>'
    inside += f'<div class="wide">Competitors<b>{links}</b></div>'
    out = card(13, "Key data", f'<div class="co-pairs">{inside}</div>')

    returns = facts.returns(row, data.price_only(ticker))
    lines = [(name, [moved(pair[i]) for pair in returns.values()], False) for i, name in enumerate(("Price", "Total"))]
    out += card(11, "Performance returns", grid(returns, lines) + _year_range(row))

    lines = [(name, [cell(plain(value, "{:,.1f}x")) for value in pair], False) for name, pair in facts.valuation(row, expected, today).items()]
    out += card(7, "Valuation", grid(["Last 12 months", "Next 12 months"], lines).replace("12 months", "<small>12 months</small>"))
    out += card(7, "Capital structure", grid([], [
        *((name, [cell(money(value))], False) for name, value in facts.capital(row).items()),
        ("Debt to equity", [cell(plain(row["debtToEquity"], "{:.2f}x"))], False),
    ]))

    years = facts.estimates(expected)
    if years:
        lines = [
            ("Sales", [cell(money(year.sales)) for year in years], False), ("Change", [moved(year.sales_growth) if year.forecast else "<td></td>" for year in years], True),
            ("EPS", [cell(plain(year.eps, "{:,.2f}")) for year in years], False), ("Change", [moved(year.eps_growth) if year.forecast else "<td></td>" for year in years], True),
        ]
        asked = facts.number(expected, "thisAnalysts")
        note = f"<p>The average of {asked:.0f} analysts.</p>" if asked > 1 else ""
        inside = grid([f"{year.name}<small>{'forecast' if year.forecast else 'reported'}</small>" for year in years], lines) + note
    else:
        inside = "<p>No analyst forecasts on record.</p>"
    out += card(10, "Analyst estimates", inside)
    st.html(f'<div class="co-cards">{out}</div>')
    with st.container(key="co_peer_buttons_rivals"):
        for i, other in enumerate(rivals):
            st.button(other, key=f"peer_r{i}", on_click=stock_view.open_stock, args=(other,))
    with st.container(key="co_key_words"):
        blocks.words([
            ("Total", "The change in price with dividends added, as if they were used to buy more shares"), ("Beta", blocks.explain("Beta")), ("Volatility", blocks.explain("Volatility")),
            ("Short interest", "Share of the tradable shares that is borrowed and sold by people who expect the price to fall"),
            ("P/E", blocks.explain("P/E")), ("EV", "Enterprise value: the market value plus debt, minus cash. It is what buying the whole company would cost"),
            ("Debt to equity", blocks.explain("Debt to equity") or "What it owes against the owners' money in the business"), ("EBITDA", "Profit before interest, tax and wear on equipment"), ("EPS", "Earnings per share: the profit that belongs to one share"),
            ("Next 12 months", "Worked out from what analysts expect for this fiscal year and the next. Analysts leave out one-off costs, so their earnings can differ from the reported ones"),
            ("n/a", "Not available. The figure is missing, or it would mean nothing, such as a P/E after a loss or company value for a bank"),
        ])


def _year_range(row):
    """Where today's price sits between the past year's lowest and highest."""
    price, low, high = row["price"], min(row["yearLow"], row["price"]), max(row["yearHigh"], row["price"])
    if not high > low:
        return ""
    at = (price - low) / (high - low)
    return (f'<div class="co-range"><div><span>Lowest in a year</span><span>Highest in a year</span></div><i style="--at: {at:.1%}"></i>'
            f"<div><span>${low:,.2f}</span><span>${high:,.2f}</span></div></div>")


def _multiples(ticker, periods, name):
    """A multiple month by month next to its median, as a table for the shared chart. None if there are too few."""
    closes = data.load("monthly_closes")
    if ticker not in closes or periods.empty:
        return None
    values = tables.valuation_history(periods, closes[ticker])[MULTIPLES[name]].dropna()
    if len(values) < 3:
        return None
    return pd.DataFrame({name: values, "Median": values.median()})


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
    if "open_stock" in st.session_state:  # another stock was picked in the chart, and only a full redraw can open it
        st.rerun()
    with st.container(key="co_switches"):
        kind = st.segmented_control("Show", [PRICE, *MULTIPLES, SALES], default=PRICE, required=True, key="co_kind", label_visibility="collapsed")
    if kind == PRICE:
        drawn, note = site_chart.stock(ticker, colors, "stock_chart", change=stock_view.open_stock, height=CHART_HEIGHT), ""
    elif kind == SALES:
        figure, note = _sales_figure(periods, colors)
        drawn = figure is not None
        if drawn:
            data.plain_layout(figure, colors, CHART_HEIGHT, top=30)
            figure.update_layout(font={"family": "Inter, sans-serif", "size": 12}, legend={"orientation": "h", "x": 0.5, "xanchor": "center", "y": -0.12, "yanchor": "top", "font": {"size": 14}})
            st.plotly_chart(figure, key="co_sales")
    else:
        table = _multiples(ticker, periods, kind)
        drawn, note = table is not None, f"{ABOUT_MULTIPLES[MULTIPLES[kind]]} Month by month, using results that were out by then."
        if drawn:
            site_chart.lines(table, colors, f"stock_{MULTIPLES[kind]}", unit="", together=False, height=CHART_HEIGHT)
    if not drawn:
        st.info("There isn't enough data for this chart. The company may be newly listed, or its filings can't be read.")
    elif note:
        st.caption(note)


def draw_news(ticker, company, now):
    """The newest headlines. A company that is seldom in the news gets its own announcements as well."""
    seen = set()
    items = [(item["title"], f"{item['publisher']} · {company_news.ago(item['time'], now)}", item["link"], item["time"]) for item in company_news.top(data.news_of(ticker))]
    if len(items) < company_news.SHOWN:
        filed = data.load("filings")
        filed = filed[filed["ticker"].eq(ticker) & filed["form"].str.startswith("8-K")] if len(filed) else filed
        for r in filed.itertuples():
            when = int(pd.Timestamp(r.filed).timestamp())
            if len(items) < company_news.SHOWN and now - when < ANNOUNCEMENT_DAYS * 86400 and (r.topic, when) not in seen:
                seen.add((r.topic, when))
                items.append((r.topic, f"Announced by {company} to the SEC · {company_news.ago(when, now)}", r.url, when))
    if not items:
        st.html('<p class="co-note">No headlines in the past weeks.</p>')
        return
    items.sort(key=lambda item: -item[3])
    st.html('<ul class="co-news">' + "".join(f"<li>{_link(url, title)}<small>{html.escape(source)}</small></li>" for title, source, url, _ in items) + "</ul>")
    st.html(f'<p class="co-note co-credit">Headlines open on the publisher\'s site. Found through {_link("https://www.gdeltproject.org/", "the GDELT Project")} and picked by rules, so one can be off the mark.</p>')


def draw_analysis(periods, row):
    good, bad = tables.pros_and_cons(periods, row) if len(periods) else ([], [])
    unread = "" if len(periods) else "Not checked, because this company's statements can't be read yet."

    def box(title, points, empty, kind):
        items = "".join(f"<li>{html.escape(point)}</li>" for point in points) or f"<li>{empty}</li>"
        return f'<div class="co-side {kind}"><h3>{title}</h3><ul>{items}</ul></div>'

    st.html('<div class="co-sides">' + box("Pros", good, unread or "Nothing stood out in these checks.", "good")
            + box("Cons", bad, unread or "Nothing stood out. That doesn't make it safe.", "bad") + "</div>")
    st.html('<p class="co-note">Written by fixed rules from the figures below, not by an analyst.</p>')


def _trail(row):
    return " › ".join(html.escape(str(part)) for part in dict.fromkeys((row["sector"], row["industry"])) if pd.notna(part))


def draw_peers(ticker, table):
    row = table.loc[ticker]
    same = table[table["industry"].eq(row["industry"])] if pd.notna(row.get("industry")) else table.iloc[0:0]
    group = same if len(same) > 2 else table[table["sector"].eq(row["sector"])]
    everyone = st.session_state.get("co_all_peers", False) and len(group) > PEERS + 1
    chosen = group if everyone else table.loc[[ticker, *closest_peers(table, ticker, PEERS)]]
    chosen = chosen.sort_values("marketCap", ascending=False)
    columns = [
        ("$", "Price", chosen["price"], "{:,.2f}"), ("", "P/E", chosen["trailingPE"].where(chosen["trailingPE"] > 0), "{:,.1f}"),
        ("$ billion", "Mar Cap", chosen["marketCap"] / 1e9, "{:,.1f}"), ("", "Div Yld", chosen["dividendYield"] * 100, "{:.1f}%"),
        ("$ million", "Profit Qtr", chosen["quarterIncome"] / 1e6, "{:,.0f}"), ("a year", "Profit growth", chosen["quarterIncomeGrowth"] * 100, "{:,.0f}%"),
        ("$ million", "Sales Qtr", chosen["quarterSales"] / 1e6, "{:,.0f}"), ("a year", "Sales growth", chosen["quarterSalesGrowth"] * 100, "{:,.0f}%"),
        ("", "ROCE", chosen["roce"] * 100, "{:.0f}%"),
    ]

    def cells(at):
        found = (pd.to_numeric(values).pipe(at) for _, _, values, _ in columns)
        return "".join(f"<td>{'' if pd.isna(value) else form.format(value)}</td>" for value, (*_, form) in zip(found, columns))

    head = "".join(f'<th scope="col"><small>{unit}</small>{name}</th>' for unit, name, *_ in columns)
    body = ""
    for i, (other, line) in enumerate(chosen.iterrows()):
        name = html.escape(str(line["company"]))
        name = name if other == ticker else f'<a href="?stock={html.escape(other)}" data-peer="{i}" target="_self">{name}</a>'
        kind = " ".join(word for word, wanted in (("odd", i % 2 == 0), ("own", other == ticker)) if wanted)
        body += f'<tr class="{kind}"><th scope="row">{name}</th>{cells(lambda values, i=i: values.iloc[i])}</tr>'
    foot = f'<tr><th scope="row">Median of {len(chosen)}</th>{cells(lambda values: values.median())}</tr>'
    st.html(f'<div class="co-table"><table><thead><tr><th>Company</th>{head}</tr></thead><tbody>{body}</tbody><tfoot>{foot}</tfoot></table></div>')
    with st.container(key="co_peer_buttons"):
        for i, other in enumerate(chosen.index):
            st.button(other, key=f"peer_{i}", on_click=stock_view.open_stock, args=(other,))
    blocks.words([
        ("P/E", blocks.explain("P/E")), ("Mar Cap", "What the whole company is worth"), ("Div Yld", blocks.explain("Dividend yield")),
        ("Qtr", "The latest three months reported"), ("ROCE", blocks.explain("ROCE")),
        ("Median", "The middle of the list, with half above it and half below"),
    ])
    left, right = st.columns(2, vertical_alignment="center")
    if len(group) > PEERS + 1:
        left.toggle(f"Show all {len(group)}", key="co_all_peers")
    others = [t for t in chosen.index if t != ticker][:5]
    with right.container(horizontal=True, horizontal_alignment="right"):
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


def draw_boxes(periods, ticker, price):
    closes = data.load("monthly_closes")
    closes = closes[ticker] if ticker in closes else pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    out = ""
    for title, rates in tables.growth_boxes(periods, closes, price).items():
        lines = "".join(f"<tr><td>{label}:</td><td>{'n/a' if pd.isna(rate) else f'{rate:.0%}'}</td></tr>" for label, rate in rates)
        out += f'<div><table><thead><tr><th colspan="2">{title}</th></tr></thead><tbody>{lines}</tbody></table></div>'
    st.html(f'<div class="co-boxes">{out}</div>')
    st.html('<p class="co-note">Growth here is the average rise per year. CAGR is the same thing for the share price.</p>')


def draw_investors(ticker, table, periods):
    """The share count over the years, then who holds the shares now."""
    row, trades, owners = table.loc[ticker], data.load("trades"), data.load("owners")
    if len(periods):
        shares = tables.share_table(periods)
        if shares.rows:
            draw_table(shares)

    def box(title, pairs, empty):
        lines = "".join(f'<li class="pair"><span>{html.escape(a)}<small>{html.escape(note)}</small></span><b>{b}</b></li>' for a, note, b in pairs)
        return f'<div class="co-doc"><h3>{title}</h3><ul>{lines or f"<li><small>{empty}</small></li>"}</ul></div>'

    insiders, funds, parts = row.get("insiderShare"), row.get("institutionShare"), []
    if pd.notna(insiders) and pd.notna(funds):
        # Shares lent to short sellers are counted twice, so institutions can add up to more than everything.
        rest = max(1 - insiders - funds, 0)
        parts = [("Insiders", "Managers and directors", f"{insiders:.1%}"), ("Institutions", "Funds, banks and pensions", f"{min(funds, 1):.1%}"), ("Public", "Everyone else", f"{rest:.1%}")]
    held = [(str(r.holder), "" if pd.isna(r.change) else f"{r.change:+.1%} since the quarter before", f"{r.share:.1%}") for r in owners[owners["ticker"].eq(ticker)].itertuples()]
    traded = [(str(r.insider), f"{r.kind}, {pd.Timestamp(r.date):%b} {pd.Timestamp(r.date).day}", dollars(r.value)) for r in trades[trades["ticker"].eq(ticker)].itertuples()]
    st.html('<div class="co-docs three">' + box("Who owns it", parts, "Not on record.") + box("Largest institutions", held, "No owners on record.")
            + box("Insider trades", traded, "No open-market trades in the past six months.") + "</div>")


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


def draw_company_page(ticker, stocks, prices, screen, limit, colors, came_back, watch_button, draw_scans):
    """screen holds the visitor's strategy and its results. The functions passed in draw parts that other files own."""
    _style(colors)
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    table = at_live_price(data.scan_table(), ticker)
    row, periods, reports, expected = table.loc[ticker], load_periods(ticker), reports_of(ticker), data.estimates_of(ticker)
    has = len(periods) > 0
    quarters, years = (tables.pick(periods, QUARTER), tables.pick(periods, YEAR)) if has else (periods, periods)
    with_ttm = pd.concat([years, tables.pick(periods, LATEST)], ignore_index=True) if has else periods
    none = tables.Table([], [], [])
    sheets = {
        "Quarters": tables.income_table(quarters) if len(quarters) else none,
        "Profit and loss": tables.income_table(with_ttm) if has else none,
        "Balance sheet": tables.balance_table(periods) if has else none,
        "Cash flow": tables.cash_table(years, row["sector"]) if has else none,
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
    score = f'<a href="#score" target="_self">Offherd score {stock.iloc[0]["compositeScore"]:.0f} of 100</a>'
    latest = "TTM is the latest twelve months. " if "TTM" in sheets["Profit and loss"].columns else ""
    units = "In millions of dollars, from SEC filings."

    with st.container(key="company"):
        with st.container(key="co_bar", horizontal=True, vertical_alignment="center"):
            _nav(ticker, row["company"])
            came_back()
        with blocks.block("top"):
            draw_top(ticker, table, sheets, score, watch_button)
        with blocks.block("about", "About"):
            draw_about(table, ticker, str(expected["chief"]) if expected is not None and pd.notna(expected["chief"]) else "", today)
        with blocks.block("key-numbers", "Key numbers"):
            draw_ratios(row)
        draw_cards(table, ticker, expected, today)
        with blocks.block("chart", "Chart"):
            draw_chart(ticker, periods, colors)
        with blocks.block("news", "Latest news"):
            draw_news(ticker, row["company"], int(pd.Timestamp.now(tz="UTC").timestamp()))
        with blocks.block("analysis", "Pros and cons"):
            draw_analysis(periods, row)
        with blocks.block("peers", "Peer comparison", f"Similar companies side by side. {_trail(row)}"):
            draw_peers(ticker, table)
        with blocks.block("quarters", "Quarterly Results", f"What it sold and earned in each three months. {units}"):
            draw_table(sheets["Quarters"], _filing_links(sheets["Quarters"].columns, reports), seasons=True)
        with blocks.block("profit-loss", "Profit & Loss", f"What it sold, spent and kept each year. {latest}{units}"):
            draw_table(sheets["Profit and loss"])
            if has:
                draw_boxes(periods, ticker, row["price"])
        with blocks.block("balance-sheet", "Balance Sheet", f"What it owns and what it owes. {units}"):
            draw_table(sheets["Balance sheet"])
        with blocks.block("cash-flow", "Cash Flows", f"Where cash came from and where it went. {units}"):
            draw_table(sheets["Cash flow"])
        with blocks.block("ratios", "Ratios", "How well it uses its money, worked out from the statements above."):
            draw_table(sheets["Ratios"])
        with blocks.block("investors", "Shareholders", "The share count and payouts by year, then the latest holdings. US companies don't publish holdings by quarter in one place."):
            draw_investors(ticker, table, periods)
        with blocks.block("documents", "Documents", "The company's own reports, on the SEC's website."):
            draw_documents(ticker, reports)

        # What Screener.in doesn't have comes after everything it does.
        with blocks.block("score", "Offherd score", "How it ranks against every other stock here, from 0 to 100. Higher is better."):
            stock_view.draw_verdict(stock, position + 1, len(ranked), screen.preset, screen.filters)
            pillars, metrics = detail.explain_score(stocks, ticker, screen.weights)
            stock_view.draw_score(pillars, metrics, row["sector"])
            blocks.words([(name, blocks.explain_column(column)) for column, (name, *_) in stock_view.METRICS.items()])
            with st.expander("Ready-made screens it is in"):
                draw_scans()
        with blocks.block("flags", "Red flags in the filings", "Warning signs in the company's own reports to the SEC."):
            draw_stock_flags(ticker)
        with blocks.block("overlap", "What it moves with", "Stocks that rise and fall on the same days are partly the same bet."):
            stock_view.draw_neighbors(ticker, stocks, screen.passing, prices, limit)
        st.caption(
            "Prices and ratios come from Yahoo Finance and statements from SEC filings. Either can be late or wrong, "
            "so check the filings before acting. This is a starting point for research, not advice."
        )

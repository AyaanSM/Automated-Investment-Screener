"""One stock's page: white blocks in one column, under a bar of links to them.

The price comes first, then what the company does, its key numbers, the chart, the news and its pros and cons.
The statements after that follow the order Screener.in uses.

Only drawing happens here. The statements come from data/statements.parquet, and the math is in
statement_tables.py, stock_facts.py and stock_detail.py. The page has its own address (/stock?stock=AAPL), and a block
can be linked to, as in /stock?stock=AAPL#balance-sheet.
"""

import html
import io
import json
import re

import numpy as np
import pandas as pd
import streamlit as st

import blocks
import browser_store
import calls_view
import company_news
import company_ratios
import countries
import country_choice
import scan_engine as scans
import site_chart
import stock_detail as detail
import statement_tables as tables
import stock_facts as facts
import stock_view
import tool_data as data
from compare_view import closest_peers, show
from forensic_view import draw_stock_flags
from screener_engine import LISTED, in_core
from statements import LATEST, QUARTER, YEAR
from stock_view import dollars
from today_view import price_now, quote

SECTIONS = {
    "about": "About", "key-numbers": "Key numbers", "chart": "Chart", "news": "News", "analysis": "Pros & cons", "returns": "Returns",
    "peers": "Peers", "financials": "Financials", "calls": "Earnings calls", "investors": "Investors", "documents": "Documents", "score": "Score",
}
# The tabs of the financials block, by the name an address can use, as in /stock?stock=AAPL#balance-sheet
FINANCIALS = {"quarters": "Quarterly P&L", "profit-loss": "Yearly P&L", "balance-sheet": "Balance Sheet", "cash-flow": "Cash Flow", "ratios": "Ratios"}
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
    "Spent on buybacks": "Cash used to buy its own shares, so that fewer remain",
    "Paid as dividends": "Cash paid out to shareholders",
}
QUIET_ROWS = {"Free Cash Flow", "CFO/OP %"}  # rows in gray, because they are worked out from the ones above
PEERS = 6
LOWEST_BOOK = 0.02  # anything lower is a mistake: Yahoo divides Berkshire's book value by its other kind of shares
RIVALS = 5  # shown among the key numbers
ANNOUNCEMENT_DAYS = 90  # how far back the company's own filings can fill up a short list of news
CHART_HEIGHT = 480
SHOWN = ("Price", "Market cap", "P/E", "Forward P/E", "Dividend yield", "ROCE", "Return on equity", "Beta", "Volatility")  # already among the key numbers
MOST_EXTRA = 6  # ratios a visitor can add to the grid
INVESTED = 10_000  # the example amount under Historical returns
OWN_GROUPS = ("Most traded", LISTED)  # what tickers.csv says about a stock that is in no index


def _market():
    """The index a stock is held against, as people call it."""
    return country_choice.current().index_name


def _exact(value, digits=2):
    """A price or another amount in full, in the visitor's currency."""
    return countries.exact(value, country_choice.current(), digits)


def _count(value):
    """A number of shares in the words that amounts use: 1.2B or 88.7 crore."""
    return dollars(value).replace(country_choice.current().sign, "")


def _written(value, form):
    """form.format(value), with the digits grouped the Indian way in India."""
    digits = {"{:,.0f}": 0, "{:,.1f}": 1, "{:,.2f}": 2}.get(form)
    country = country_choice.current()
    return form.format(value) if digits is None or country is countries.US else countries.grouped(value, digits, country)


def _in_crores(table):
    """A statement in India's units. The files hold millions of rupees and of shares, and a crore is ten million."""
    def change(row):
        scale = 10 if row.unit in (tables.MONEY, tables.SHARES) else 1
        return row._replace(label=row.label.replace("in $", "in ₹").replace("millions", "crore"), values=[value / scale for value in row.values], parts=tuple(map(change, row.parts)))

    return table._replace(rows=[change(row) for row in table.rows])


# ---------------------------------------------------------------- data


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
    .block-container:has(.co-nav) {{max-width: 1360px; padding: var(--bar-full) 48px 3rem;}}
    .block-container:has(.co-nav) > [data-testid="stVerticalBlock"] {{gap: 0;}}
    .st-key-company {{gap: 16px;}}

    /* The bar of links under the app's own bar */
    /* Streamlit wraps the bar in a box of its own height, so the box has to stick. */
    [data-testid="stLayoutWrapper"]:has(> .st-key-co_bar) {{position: sticky; top: var(--bar); z-index: 90;}}
    .st-key-co_bar {{height: 44px; gap: 0; background: {c["surface"]};
      box-shadow: 0 0 0 100vmax {c["surface"]}; clip-path: inset(0 -100vmax);}}
    .st-key-co_bar > :has(.co-nav) {{min-width: 0; flex: 1 1 0;}}
    .co-nav {{display: flex; overflow-x: auto; scrollbar-width: none; height: 44px;}}
    .co-nav a {{flex: none; padding: 10px 14px 8px; font-size: var(--bar-text); font-weight: 500; line-height: 24px; color: {c["soft"]}; text-decoration: none; border-bottom: 2px solid transparent;}}
    .co-nav a:hover {{color: {c["ink"]};}}
    .co-nav a.on {{color: {c["accent"]}; border-color: {c["accent"]};}}
    .st-key-co_bar button {{min-height: 44px; height: 44px; padding: 0 0 0 12px;}}
    .st-key-co_bar button p {{font-size: var(--text);}}

    /* Blocks */
    .st-key-company [class*="st-key-block_"] {{padding: 18px 24px; gap: 10px;}}
    .st-key-company :is(.block-anchor, .block-head) {{scroll-margin-top: calc(var(--bar) + 72px);}}
    .st-key-company .block-title {{font-size: var(--block-title); line-height: 26px;}}
    .st-key-company .block-note {{font-size: var(--text); line-height: 22px; margin: 0; max-width: none;}}
    .co-overview {{display: grid; grid-template-columns: 1fr 340px; gap: 8px 56px; align-items: center;}}
    .co-short {{font-size: var(--text); line-height: 25px; margin: 0; color: {c["ink"]};}}
    .co-note {{color: {c["muted"]}; font-size: var(--text); line-height: 23px; margin: 8px 0 0;}}

    /* The top block */
    .st-key-block_top > [data-testid="stHorizontalBlock"]:first-child {{align-items: flex-start;}}
    .co-top {{display: flex; flex-wrap: wrap; align-items: center; gap: 4px 28px;}}
    .co-top h1 {{font-size: var(--page-title); font-weight: 700; letter-spacing: -.02em; line-height: 1.25; margin: 0; padding: 0; color: {c["ink"]};}}
    .co-price b {{font-size: var(--number); font-weight: 700; letter-spacing: -.01em; line-height: 1.25; margin-right: 8px;}}
    .co-price span {{font-size: var(--block-title); font-weight: 500; color: {c["muted"]};}}
    .co-price span.up {{color: {c["accent"]};}}
    .co-price span.down {{color: {down};}}
    .co-price small {{display: block; font-size: var(--small); line-height: 20px; color: {c["muted"]};}}
    .co-links {{display: flex; flex-wrap: wrap; gap: 4px 36px; font-size: var(--text); font-weight: 500; line-height: 28px; color: {c["muted"]};}}
    .co-links a, .co-doc a, .co-sub a {{color: {c["link"]}; text-decoration: none;}}
    .co-links a:hover, .co-doc a:hover, .co-sub a:hover {{text-decoration: underline;}}
    /* The watchlist's hidden link to the browser takes no room between the buttons */
    .st-key-stock_actions {{gap: 8px; flex-wrap: nowrap;}}
    .st-key-stock_actions > :has(.st-key-browser-store-watchlist) {{position: absolute;}}
    .st-key-stock_actions button {{min-height: 44px; padding: 10px 16px;}}
    .st-key-stock_actions button p {{white-space: nowrap;}}
    .co-ratios {{display: grid; grid-template-columns: repeat(7, 1fr); gap: 14px 24px; margin: 0 !important; padding: 0 !important; list-style: none;}}
    .co-ratios li {{margin: 0; min-width: 0; font-size: var(--table); line-height: 20px; color: {c["muted"]};}}
    .co-ratios b {{display: block; font-size: var(--block-title); font-weight: 500; line-height: 26px; white-space: nowrap; font-variant-numeric: tabular-nums; color: {c["ink"]};}}
    .co-ratios b u {{font-weight: 400; text-decoration: none; color: {c["soft"]};}}
    .co-kin {{display: flex; flex-wrap: wrap; gap: 4px 40px; font-size: var(--text); line-height: 24px; padding-top: 10px; border-top: 1px solid {c["rule"]}; color: {c["muted"]};}}
    .co-kin b {{font-weight: 500; margin-left: 8px; color: {c["ink"]};}}
    .co-kin a {{color: {c["link"]}; text-decoration: none; margin-left: 10px; font-weight: 500;}}
    .co-kin a:hover {{text-decoration: underline;}}
    .co-about p {{font-size: var(--text); line-height: 25px; margin: 0; color: {c["ink"]};}}
    .co-about p.co-credit {{font-size: var(--small); line-height: 20px; margin-top: 2px; color: {c["muted"]};}}
    .co-about :is(p, dd) a, .co-credit a {{color: {c["link"]}; text-decoration: none;}}
    .co-about :is(p, dd) a:hover, .co-credit a:hover {{text-decoration: underline;}}
    .co-about dl {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px 24px; margin: 14px 0 0 !important; padding: 12px 0 0; border-top: 1px solid {c["rule"]};}}
    .co-about dt {{font-size: var(--table); font-weight: 400; line-height: 20px; color: {c["muted"]};}}
    .co-about dd {{margin: 0; font-size: var(--text); font-weight: 500; line-height: 22px; color: {c["ink"]};}}

    /* The cards with key numbers */
    .co-cards {{display: grid; grid-template-columns: 7fr 7fr 10fr; gap: 16px;}}
    .co-card {{background: {c["surface"]}; border: 1px solid {c["line"]}; border-radius: 16px; padding: 16px 24px 10px; min-width: 0;}}
    .co-card h3, .co-returns h3 {{font-size: var(--block-title); font-weight: 600; line-height: 26px; margin: 0 0 4px; padding: 0; color: {c["ink"]};}}
    .co-returns h3 {{font-size: var(--text); line-height: 22px;}}
    .co-numbers {{overflow-x: auto; scrollbar-width: thin;}}
    :is(.co-card, .co-returns) table {{width: 100%; border-collapse: collapse; margin: 0; font-variant-numeric: tabular-nums;}}
    :is(.co-card, .co-returns) :is(th, td) {{padding: 7px 0 7px 12px; border: 0; border-top: 1px solid {c["rule"]}; font-size: var(--table); line-height: 20px; text-align: right; font-weight: 400; white-space: nowrap; color: {c["ink"]};}}
    :is(.co-card, .co-returns) :is(th, td):first-child {{text-align: left; padding-left: 0; font-weight: 400; color: {c["muted"]};}}
    :is(.co-card, .co-returns) thead th {{border-top: 0; vertical-align: bottom; font-size: var(--small); padding-top: 4px; color: {c["muted"]};}}
    :is(.co-card, .co-returns) thead small {{display: block; font-size: var(--small); line-height: 16px; font-weight: 400;}}
    :is(.co-card, .co-returns) tr.sub th:first-child {{padding-left: 14px;}}
    :is(.co-card, .co-returns) td.up {{color: {c["accent"]};}}
    :is(.co-card, .co-returns) td.down {{color: {down};}}
    :is(.co-card, .co-returns) td.none {{font-weight: 400; color: {c["soft"]};}}
    :is(.co-card, .co-returns) p {{font-size: var(--small); line-height: 20px; margin: 8px 0 4px; color: {c["muted"]};}}
    .co-returns {{display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(0, 1fr); gap: 16px 56px;}}
    .co-returns > .all {{grid-column: 1 / -1;}}
    .co-returns .key {{display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 8px; background: {c["accent"]};}}
    .co-returns .key.market {{background: {c["soft"]};}}
    /* Bars above a table's figures: --z is where zero lies, and --a and --b are the two ends of a bar, all from the top */
    .co-returns tr.bars > * {{border-top: 0; padding-top: 6px; padding-bottom: 6px;}}
    .co-returns tr.bars td > div {{position: relative; height: 72px;}}
    .co-returns tr.bars td > div::before {{content: ""; position: absolute; left: -12px; right: 0; top: var(--z); border-top: 1px solid {c["soft"]};}}
    .co-returns tr.bars i {{position: absolute; right: 18px; width: 14px; top: var(--a); bottom: calc(100% - var(--b)); min-height: 1px; background: {c["accent"]}; border-radius: 3px 3px 0 0;}}
    .co-returns tr.bars i.market {{right: 2px; background: {c["soft"]};}}
    .co-returns tr.bars i.below {{border-radius: 0 0 3px 3px;}}
    .co-tiles {{display: grid; grid-template-columns: 1.5fr 1fr 1fr 1fr 1.2fr; gap: 14px 24px; margin: 0 0 16px;}}
    .co-tiles div {{font-size: var(--table); line-height: 20px; color: {c["muted"]};}}
    .co-tiles b {{display: block; font-size: var(--block-title); line-height: 26px; font-weight: 500; color: {c["ink"]}; font-variant-numeric: tabular-nums;}}
    .co-range {{ font-size: var(--small); line-height: 20px; color: {c["muted"]};}}
    .co-range > div {{display: flex; justify-content: space-between;}}
    .co-range i {{display: block; position: relative; height: 6px; border-radius: 3px; margin: 7px 0 6px; background: linear-gradient(to right, {c["accent"]} var(--at), {c["rule"]} var(--at));}}
    .co-range i::after {{content: ""; position: absolute; left: var(--at); top: 50%; width: 14px; height: 14px; border-radius: 50%; transform: translate(-50%, -50%); background: {c["accent"]}; border: 3px solid {c["surface"]}; box-sizing: content-box;}}

    /* News */
    .co-news {{list-style: none; margin: 0 !important; padding: 0 !important;}}
    .co-news li {{margin: 0; padding: 9px 0; border-top: 1px solid {c["rule"]};}}
    .co-news li:first-child {{border-top: 0; padding-top: 2px;}}
    .co-news a {{font-size: var(--text); font-weight: 500; line-height: 23px; color: {c["ink"]}; text-decoration: none;}}
    .co-news a:hover {{text-decoration: underline;}}
    .co-news small {{display: block; font-size: var(--small); line-height: 20px; margin-top: 1px; color: {c["muted"]};}}

    /* Tables reach the block's edges */
    .co-table {{overflow-x: auto; margin: 0 -24px 8px;}}
    .co-table table {{border-collapse: separate; border-spacing: 0; width: 100%; font-size: var(--table); font-variant-numeric: tabular-nums; margin: 0;}}
    .co-table :is(th, td) {{padding: 6px 8px; text-align: right; white-space: nowrap; border: 0; font-size: var(--table); line-height: 20px; font-weight: 400; color: {c["ink"]}; background: {c["surface"]};}}
    .co-table thead th {{color: {c["muted"]}; font-weight: 500; border-bottom: 1px solid {c["rule"]}; vertical-align: bottom;}}
    .co-table thead small {{display: block; font-size: var(--small); font-weight: 400;}}
    .co-table :is(th, td):first-child {{position: sticky; left: 0; z-index: 1; text-align: left; padding-left: 24px; min-width: 152px; max-width: 200px; white-space: normal;}}
    .co-table :is(th, td):last-child {{padding-right: 24px;}}
    .co-table tr.odd > * {{background: {c["stripe"]};}}
    .co-table :is(th, td).q {{background: {c["stripe"]};}}
    .co-table tr.odd > td.q {{background: {c["stripe2"]};}}
    .co-table tr.strong > * {{font-weight: 500; border-top: 2px solid {c["rule"]};}}
    .co-table tr.quiet > * {{color: {c["muted"]};}}
    .co-table tbody.more {{display: none;}}
    .co-table tbody:has(input:checked) + tbody.more {{display: table-row-group;}}
    .co-table tbody.more :is(th, td) {{color: {c["muted"]}; font-size: var(--small);}}
    .co-table tbody.more th:first-child {{padding-left: 36px;}}
    .co-table label {{cursor: pointer; display: block;}}
    .co-table label::after {{content: "+"; color: {c["accent"]}; margin-left: 4px;}}
    .co-table label:has(input:checked)::after {{content: "\\2212";}}
    .co-table input {{position: absolute; opacity: 0; width: 1px; height: 1px;}}
    .co-table label:has(input:focus-visible) {{outline: 2px solid {c["accent"]}; outline-offset: 2px; border-radius: 4px;}}
    .co-table :is(th, td) a {{color: {c["link"]}; text-decoration: none;}}
    .co-table :is(th, td) a:hover {{text-decoration: underline;}}
    .co-groups {{display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 12px;}}
    .co-groups label {{cursor: pointer; padding: 6px 14px; border: 1px solid {c["rule"]}; border-radius: 999px; font-size: var(--text); line-height: 20px; font-weight: 500; white-space: nowrap; color: {c["ink"]};}}
    .co-groups label:has(:checked) {{color: {c["accent"]}; border-color: {c["accent"]}; background: {c["stripe2"]};}}
    .co-groups label:has(:focus-visible) {{outline: 2px solid {c["accent"]}; outline-offset: 2px;}}
    .co-groups input {{position: absolute; opacity: 0; width: 1px; height: 1px;}}
    .co-groups:not(:has(.all:checked)) + .co-table tbody:is(.group, .g0, .g1, .g2, .g3, .g4, .g5) {{display: none;}}
    {" ".join(f".co-groups:has(.g{i}:checked) + .co-table tbody.g{i}{',' if i < 5 else ''}" for i in range(6))} {{display: table-row-group !important;}}
    .co-table tbody.group > tr > * {{padding-top: 16px; font-weight: 500;}}
    .co-table tfoot :is(th, td) {{color: {c["muted"]}; font-size: var(--small); font-weight: 500; border-top: 1px solid {c["rule"]}; padding-top: 10px; padding-bottom: 10px;}}
    .co-table tr.own > * {{font-weight: 500;}}
    .co-groups + .co-table :is(th, td):first-child {{min-width: 184px;}}
    .co-table tr.quiet a {{color: {c["muted"]};}}
    [class*="st-key-co_peer_buttons"], :has(> [class*="st-key-co_peer_buttons"]) {{display: none;}}
    .st-key-company :is(:has(> [data-testid="stHtml"] > .block-anchor), :has(> [class*="st-key-browser-store"])) {{position: absolute; width: 1px;}}

    .co-sides {{display: grid; gap: 14px;}}
    .co-side {{border: 2px solid {c["bad"]}; border-radius: 8px; padding: 12px 16px 10px;}}
    .co-side.good {{border-color: {c["good"]};}}
    .co-side h3 {{font-size: var(--text); font-weight: 600; line-height: 22px; margin: 0 0 6px; padding: 0; color: {c["ink"]};}}
    .co-side ul {{margin: 0; padding-left: 16px;}}
    .co-side li {{margin: 0 0 4px; font-size: var(--text); line-height: 25px; color: {c["muted"]};}}
    .co-docs {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px;}}
    .co-docs.three {{grid-template-columns: 1fr 1.3fr 1.3fr; margin-top: 8px;}}
    .co-doc {{border: 1px solid {c["rule"]}; border-radius: 8px; padding: 12px 0 12px 16px; min-width: 0;}}
    .co-doc h3 {{font-size: var(--text); font-weight: 600; line-height: 23px; margin: 0 0 8px; padding: 0; color: {c["ink"]};}}
    .co-doc ul {{list-style: none; margin: 0 !important; padding: 0 16px 0 0 !important; max-height: 300px; overflow-y: auto; scrollbar-width: thin;
      mask-image: linear-gradient(#000 calc(100% - 28px), transparent);}}
    .co-doc ul::after {{content: ""; display: block; height: 16px;}}  /* so the last line can scroll clear of the fade */
    .co-doc li {{margin: 0; padding: 5px 0; font-size: var(--table); line-height: 22px; color: {c["ink"]};}}
    .co-doc li.pair {{display: flex; justify-content: space-between; gap: 12px;}}
    .co-doc li.pair b {{font-weight: 500; white-space: nowrap; text-align: right;}}
    .co-doc small {{display: block; color: {c["muted"]}; font-size: var(--small); line-height: 20px;}}
    @media (max-width: 1500px) {{ .st-key-co_bar button p {{display: none;}} }}
    @media (max-width: 1250px) {{
      .co-ratios {{grid-template-columns: repeat(5, 1fr);}}
      .co-cards {{grid-template-columns: 1fr 1fr;}}
      .co-card:last-child {{grid-column: 1 / -1;}}
      .co-returns {{grid-template-columns: minmax(0, 1fr);}}
    }}
    @media (max-width: 1000px) {{
      .co-docs, .co-docs.three {{grid-template-columns: 1fr 1fr;}}
      .co-ratios {{grid-template-columns: repeat(4, 1fr);}}
      .co-about dl {{grid-template-columns: 1fr 1fr;}}
      .co-overview {{grid-template-columns: 1fr;}}
      .st-key-co_reading [data-testid="stHorizontalBlock"] {{flex-direction: column;}}
      .st-key-co_reading [data-testid="stColumn"] {{width: 100%; flex: none;}}
    }}
    @media (max-width: 640px) {{
      .block-container:has(.co-nav) {{padding: var(--bar-full) 0 2rem;}}
      .st-key-company {{gap: 10px;}}
      .st-key-co_reading :is([data-testid="stHorizontalBlock"], [data-testid="stColumn"] > [data-testid="stVerticalBlock"]) {{gap: 10px;}}
      .st-key-co_bar {{padding-right: 12px;}}
      .st-key-company [class*="st-key-block_"] {{padding: 14px 16px; border-radius: 0; border-width: 1px 0;}}
      .co-table {{margin: 0 -16px 8px;}}
      .co-table :is(th, td):first-child {{padding-left: 16px; min-width: 113px; max-width: 113px;}}
      .co-groups + .co-table :is(th, td):first-child {{min-width: 128px; max-width: 128px;}}
      .co-top {{flex-direction: column; align-items: flex-start;}}
      .co-links {{gap: 0 20px;}}
      .co-ratios {{grid-template-columns: 1fr 1fr; gap: 10px 20px;}}
      .co-tiles {{grid-template-columns: 1fr 1fr; gap: 10px 20px;}}
      .co-tiles div:first-child {{grid-column: 1 / -1;}}
      .co-groups {{flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin-right: -16px; padding-right: 16px;}}
      .co-about dl {{gap: 8px 16px;}}
      .co-cards {{grid-template-columns: minmax(0, 1fr); gap: 10px;}}
      .co-card {{padding: 14px 16px 8px; border-radius: 0; border-width: 1px 0;}}
      .co-card :is(th, td) {{font-size: var(--text);}}
      :is(.co-card, .co-returns) :is(th, td) {{padding-left: 10px;}}
      .co-returns :is(th, td):first-child {{position: sticky; left: 0; z-index: 1; padding-right: 8px; background: {c["surface"]};}}
      .st-key-stock_actions {{justify-content: flex-start;}}
      .st-key-stock_actions button {{padding: 8px 12px;}}
      /* These lists sit side by side and are swiped, so that they don't make the page longer */
      .co-docs, .co-docs.three {{display: flex; gap: 12px; overflow-x: auto; scroll-snap-type: x proximity; margin-right: -16px; padding-right: 16px;}}
      .co-doc {{flex: 0 0 78%; scroll-snap-align: start;}}
      .st-key-company > [data-testid="stElementContainer"]:last-child {{padding: 0 16px;}}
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
  // Goes to the block named in the address once it is there, and stays with it while the blocks above still grow.
  const goThere = () => {
    const aim = window.offherdAim, block = aim && document.getElementById(aim.id);
    if (!block) return;
    if (aim.tab >= 0) {
      const tab = document.querySelectorAll('.st-key-block_financials [role="tab"]')[aim.tab];
      if (!tab) return;
      aim.tab = -1;
      tab.click();
    }
    aim.until ??= Date.now() + 3000;
    if (Date.now() > aim.until) window.offherdAim = null;
    else block.scrollIntoView();
  };
  const settle = () => {
    // A table in a closed tab has no width yet, so it is done when its tab opens.
    document.querySelectorAll(':is(.co-table, .co-returns .all .co-numbers):not([data-set]):not(:has(tfoot))').forEach(box => {
      if (box.offsetWidth) { box.dataset.set = 1; box.scrollLeft = box.scrollWidth; }
    });
    goThere();
    mark();
  };
  // A newly opened stock starts at the top, or at the section named in the address.
  const stock = links[0].textContent;
  if (window.offherdStock !== stock) {
    window.offherdStock = stock;
    const page = document.querySelector('[data-testid="stMain"]');
    const name = location.hash.slice(1), tab = FINANCIALS.indexOf(name);
    window.offherdAim = name ? {id: tab >= 0 ? 'financials' : name, tab} : null;
    if (!name && page) page.scrollTo(0, 0);
    ['wheel', 'touchmove', 'keydown'].forEach(kind => window.addEventListener(kind, () => { window.offherdAim = null; }, {once: true, passive: true}));
  }
  // Tables can arrive late on a slow connection, so the page is watched instead of timed.
  window.offherdWatch && window.offherdWatch.disconnect();
  window.offherdWatch = new MutationObserver(() => requestAnimationFrame(settle));
  window.offherdWatch.observe(document.querySelector('[data-testid="stMain"]') || document.body, {childList: true, subtree: true, attributes: true, attributeFilter: ['aria-selected']});
  settle();
})();
</script>"""


def _nav(ticker, company):
    links = f'<a href="#top" target="_self">{html.escape(company)}</a>'
    links += "".join(f'<a href="#{key}" target="_self">{html.escape(name)}</a>' for key, name in SECTIONS.items()
                     if country_choice.current().filings or key not in ("news", "documents"))
    # Only the ticker, checked against the saved list, comes from outside this file.
    st.html(f'<nav class="co-nav" aria-label="Sections">{links}</nav>{_SCRIPT.replace("FINANCIALS", json.dumps(list(FINANCIALS)))}', unsafe_allow_javascript=True)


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
        return _written(value, "{:,.2f}")
    if unit == tables.TIMES:
        return f"{value:,.2f}" if abs(value) < 10 else f"{value:,.1f}"
    # Adding zero turns -0.0 into 0.0.
    return _written(round(value, 1) + 0.0, "{:,.1f}") if small and unit != tables.DAYS else _written(round(value) + 0.0, "{:,.0f}")


def table_html(table, links=None, seasons=False):
    """A statement with periods across and a + on rows that open.

    links holds an address for each column. seasons shades the quarters that match the newest one.
    Rows with groups are shown one group at a time, picked with buttons above the table.
    """
    groups = list(dict.fromkeys(row.group for row in table.rows if row.group))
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
    place = 0  # within the group, for the stripes
    for i, row in enumerate(table.rows):
        kind = f' class="g{groups.index(row.group)}"' if groups else ""
        place = place + 1 if i and row.group == table.rows[i - 1].group else 0
        if groups and not place:
            body += f'<tbody class="group"><tr><th scope="rowgroup">{html.escape(row.group)}</th>{"<td></td>" * len(table.columns)}</tr></tbody>'
        body += f"<tbody{kind}>{line(row, place % 2 == 0)}</tbody>"
        if row.parts:
            body += f'<tbody class="more">{"".join(line(part) for part in row.parts)}</tbody>'
    if links and any(links):
        cells = "".join(f'<td{q}>{_link(url, "Open") if url else ""}</td>' for url, q in zip(links, shade))
        body += f'<tbody><tr class="quiet"><th scope="row">Filing</th>{cells}</tr></tbody>'
    pick = "".join(
        f'<label><input type="radio" name="co-group" class="{key}"{" checked" if key == "g0" else ""}>{html.escape(name)}</label>'
        for key, name in ((*((f"g{i}", name) for i, name in enumerate(groups)), ("all", "Everything")))
    ) if groups else ""
    pick = f'<div class="co-groups" role="radiogroup" aria-label="Kind of ratio">{pick}</div>' if pick else ""
    return f'{pick}<div class="co-table" tabindex="0"><table><thead><tr><th></th>{head}</tr></thead>{body}</table></div>'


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
    blocks.words([(line.label, line.about or PLAIN_ROWS.get(line.label.replace("₹", "$"), "")) for line in lines])


# ---------------------------------------------------------------- the top


def export(ticker, company, sheets):
    """Every statement as an Excel workbook, with the rows behind each + included."""
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    formats = {tables.PERCENT: "0.0%", tables.PER_SHARE: "0.00", tables.DAYS: "0", tables.SHARES: "#,##0.0", tables.TIMES: "0.00", tables.MONEY: "#,##0"}
    file = io.BytesIO()
    with pd.ExcelWriter(file, engine="openpyxl") as writer:
        for name, table in sheets.items():
            if not table.rows:
                continue
            rows = [(row, level) for top in table.rows for row, level in ((top, 0), *((part, 1) for part in top.parts))]
            frame = pd.DataFrame([row.values for row, _ in rows], columns=[c if c == "TTM" else pd.Timestamp(c).date() for c in table.columns])
            frame.insert(0, f"{company} ({countries.short(ticker)}), {'$ millions' if country_choice.current() is countries.US else '₹ crore'}", [f"{'    ' * level}{row.label}" for row, level in rows])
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
        add("Part of", html.escape(", ".join(name for name in names if name not in OWN_GROUPS)))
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
    st.html(f'<div class="co-about"><p>{html.escape(text)}</p>{credit}<dl>{lines}</dl></div>')


def in_short(row, table):
    """The stock in two or three plain sentences: what its profit costs, how it is growing and how the price has moved."""
    peers = table[in_core(table) & table["sector"].eq(row["sector"])]
    typical = peers["trailingPE"].where(peers["trailingPE"] > 0).median()
    paid, text = row["trailingPE"], []
    if paid > 0 and typical > 0:
        side = "about the same as" if abs(paid / typical - 1) < 0.05 else "more than" if paid > typical else "less than"
        text.append(f"You pay {_exact(paid)} for each {_exact(1, 0)} of yearly profit, {side} the {_exact(typical)} that is typical in its sector.")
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
    """The key numbers, then any the visitor added."""
    price = row["price"]
    high, low = (max(row["yearHigh"], price), min(row["yearLow"], price)) if pd.notna(row.get("yearHigh")) else (np.nan, np.nan)

    def percent(value):
        return "n/a" if pd.isna(value) else f"{value * 100:,.1f}%"

    def plain(value, form):
        return "n/a" if pd.isna(value) else form.format(value)

    book = price / row["priceToBook"] if row["priceToBook"] > 0 else np.nan
    pairs = [
        ("Market cap", dollars(row["marketCap"])),
        ("Price", _exact(price)),
        ("Year high / low", "n/a" if pd.isna(high) else f"{_exact(high, 0)} / {_written(low, '{:,.0f}')}" if low >= 10 else f"{_exact(high)} / {low:,.2f}"),
        ("P/E", f"{row['trailingPE']:,.1f}" if row["trailingPE"] > 0 else "n/a"),
        ("Forward P/E", f"{row['forwardPE']:,.1f}" if row["forwardPE"] > 0 else "n/a"),
        ("Book value", _exact(book)),
        ("Dividend yield", plain(row["dividendYield"] * 100, "{:.2f}%")),
        ("ROCE", percent(row["roce"])),
        ("ROE", percent(row["returnOnEquity"])),
        ("Beta (5 years)", plain(row["beta"], "{:.2f}")),
        ("Volatility (1 year)", percent(row["volatility"])),
        ("Volume (10 days)", _count(row["averageVolume10d"])),
        ("Shares", _count(row["sharesOutstanding"])),
        ("Short interest", percent(row["shortShare"])),
    ]
    if not country_choice.current().filings:  # nobody publishes it for India
        pairs.pop()
    frame = row.to_frame().T
    pairs += [(data.words(name), show(scans.in_units(frame, name).iloc[0], scans.FIELDS[name].unit)) for name in extra]
    st.html('<ul class="co-ratios">' + "".join(f"<li>{html.escape(name)}<b>{_with_units(value)}</b></li>" for name, value in pairs) + "</ul>")


def _with_units(value):
    """The figure in ink, and its currency sign, scale or percent sign in gray."""
    sign, figure, unit = re.fullmatch(r"([-+]?[$₹]?)(.*?)([BMT%x]| lakh crore| crore| lakh| cr)?", value).groups()
    return f"{f'<u>{sign}</u> ' if sign in ('$', '₹') else sign}{html.escape(figure)}{f' <u>{unit.strip()}</u>' if unit else ''}"


def _keep_ratios():
    browser_store.write("ratios", st.session_state["extra_ratios"])


def _price_line(ticker):
    now = price_now(ticker)
    if now is None:
        return ""
    price, change, detail = now
    kind = ' class="up"' if change > 0 else ' class="down"' if change < 0 else ""
    return f'<div class="co-price"><b>{_exact(price)}</b><span{kind}>{change:+.2%}</span><small>{html.escape(detail)}</small></div>'


def draw_top(ticker, table, sheets, score, watch_button):
    row = table.loc[ticker]
    title, buttons = st.columns([1.6, 1])
    title.html(f'<div class="co-top"><h1>{html.escape(row["company"])}</h1>{_price_line(ticker)}</div>')
    with buttons.container(horizontal=True, horizontal_alignment="right", key="stock_actions"):
        st.download_button(
            "Export to Excel", lambda: export(ticker, row["company"], sheets), f"{countries.short(ticker)}-statements.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", on_click="ignore", icon=":material/download:",
            disabled=not any(sheet.rows for sheet in sheets.values()),
        )
        watch_button(ticker)
    site = row.get("website")
    links = [_link(site, site.split("//")[-1].removeprefix("www.").strip("/"))] if isinstance(site, str) and site.startswith("http") else []
    market = row.get("exchange")
    if str(market).startswith("Nasdaq"):  # Yahoo names Nasdaq's tiers, as in NasdaqGS
        market = "Nasdaq"
    links.append(f"<span>{html.escape(f'{market}: {countries.short(ticker)}' if pd.notna(market) else countries.short(ticker))}</span>")
    if country_choice.current().filings:
        links.append(_link(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={ticker}&type=10-K", "SEC filings"))
    links.append(score)
    st.html(f'<div class="co-links">{"".join(links)}</div>')
    summary = in_short(row, table)
    if summary:
        summary = f'<p class="co-short">{html.escape(summary)}</p>'
    st.html(f'<div class="co-overview"><div>{summary}</div>{_year_range(row)}</div>')


def draw_key_numbers(table, ticker):
    """The key numbers, with the industry and its nearest competitors underneath."""
    row = table.loc[ticker]
    names = [name for name in data.metrics() if name not in SHOWN]
    saved = browser_store.read("ratios", [])
    saved = [name for name in saved if name in names][:MOST_EXTRA] if isinstance(saved, list) else []
    if st.session_state.get("extra_ratios_from") != saved:
        st.session_state["extra_ratios"] = st.session_state["extra_ratios_from"] = saved
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.html('<h2 class="block-title">Key numbers</h2>', width="content")
        with st.popover("Add a number", icon=":material/add:", type="tertiary"):
            st.multiselect(
                "Numbers to add", names, key="extra_ratios", max_selections=MOST_EXTRA, on_change=_keep_ratios,
                placeholder="Such as operating margin", format_func=data.words,
            )
    ratio_grid(row, saved)
    rivals = closest_peers(table, ticker, RIVALS)
    links = " ".join(f'<a href="?stock={html.escape(other)}" data-peer="r{i}" target="_self" title="{html.escape(str(table.at[other, "company"]))}">{html.escape(countries.short(other))}</a>' for i, other in enumerate(rivals))
    industry = f'<span>Industry<b>{html.escape(str(row["industry"]))}</b></span>' if pd.notna(row.get("industry")) else ""
    st.html(f'<div class="co-kin">{industry}<span>Competitors{links}</span></div>')
    with st.container(key="co_peer_buttons_rivals"):
        for i, other in enumerate(rivals):
            st.button(countries.short(other), key=f"peer_r{i}", on_click=stock_view.open_stock, args=(other,))
    blocks.words([
        ("P/E", blocks.explain("P/E")), ("Forward P/E", blocks.explain("Forward P/E")), ("Book value", "What the company owns per share, after its debts"),
        ("Dividend yield", blocks.explain("Dividend yield")), ("ROCE", blocks.explain("ROCE")), ("ROE", blocks.explain("Return on equity")),
        ("Beta", blocks.explain("Beta")), ("Volatility", blocks.explain("Volatility")), ("Volume", "Shares traded on an average day"),
        ("Short interest", "Share of the tradable shares that is borrowed and sold by people who expect the price to fall"),
        *((data.words(name), data.words(blocks.explain(name))) for name in saved),
        ("EV", "Enterprise value: the market value plus debt, minus cash. It is what buying the whole company would cost"),
        ("EBITDA", "Profit before interest, tax and wear on equipment"), ("Debt to equity", blocks.explain("Debt to equity")),
        ("EPS", "Earnings per share: the profit that belongs to one share"),
        ("Next 12 months", "Worked out from what analysts expect for this fiscal year and the next. Analysts leave out one-off costs, so their earnings can differ from the reported ones"),
        ("n/a", "Not available. The figure is missing, or it would mean nothing, such as a P/E after a loss or company value for a bank"),
    ])


# ---------------------------------------------------------------- sections


def _cell(text, kind=""):
    return f'<td class="{kind if text else "none"}">{text or "n/a"}</td>'


def _moved(value):
    """A change in percent, green when it is up and red when it is down."""
    return _cell("" if pd.isna(value) else f"{value * 100:+,.1f}%", "up" if value > 0 else "down" if value < 0 else "")


def _bars(pairs):
    """A row of paired bars, the stock's and the market's, to stand above their figures in the same columns."""
    known = [value for pair in pairs for value in pair if pd.notna(value)]
    top, bottom = max([0, *known]), min([0, *known])
    if top == bottom:
        return ""

    def spot(value):
        return f"{(top - value) / (top - bottom):.1%}"

    def bar(value, kind):
        if pd.isna(value):
            return ""
        return f'<i class="{kind}{" below" if value < 0 else ""}" style="--a: {spot(max(value, 0))}; --b: {spot(min(value, 0))}"></i>'

    cells = "".join(f'<td><div style="--z: {spot(0)}">{bar(own, "")}{bar(market, "market")}</div></td>' for own, market in pairs)
    return f'<tr class="bars" aria-hidden="true"><th></th>{cells}</tr>'


def _numbers(head, body, bars=""):
    """A small table. head holds the columns' titles as HTML, and body holds (name, cells, whether it belongs to the row above)."""
    head = f'<thead><tr><th></th>{"".join(f"<th scope='col'>{name}</th>" for name in head)}</tr></thead>' if head else ""
    rows = "".join(f'<tr{" class='sub'" if sub else ""}><th scope="row">{name}</th>{"".join(cells)}</tr>' for name, cells, sub in body)
    return f'<div class="co-numbers"><table>{head}<tbody>{bars}{rows}</tbody></table></div>'


def draw_cards(row, expected, today):
    """Valuation, capital and estimates side by side."""
    def plain(value, form):
        return "" if pd.isna(value) else form.format(value)

    def money(value):
        if country_choice.current() is not countries.US:
            return "" if pd.isna(value) else dollars(value)
        size, unit = next(((size, unit) for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")) if abs(value) >= size), (1, ""))
        return "" if pd.isna(value) else f"{'-' if value < 0 else ''}${abs(value) / size:,.2f}{unit}"

    def card(title, inside):
        return f'<section class="co-card"><h3>{title}</h3>{inside}</section>'

    lines = [(name, [_cell(plain(value, "{:,.1f}x")) for value in pair], False) for name, pair in facts.valuation(row, expected, today).items()]
    out = card("Valuation", _numbers(["Last<small>12 months</small>", "Next<small>12 months</small>"], lines))
    out += card("Capital structure", _numbers([], [
        *((name, [_cell(money(value))], False) for name, value in facts.capital(row).items()),
        ("Debt to equity", [_cell(plain(row["debtToEquity"], "{:.2f}x"))], False),
    ]))
    years = facts.estimates(expected)
    if years:
        lines = [
            ("Sales", [_cell(money(year.sales)) for year in years], False), ("Change", [_moved(year.sales_growth) if year.forecast else "<td></td>" for year in years], True),
            ("EPS", [_cell(plain(year.eps, "{:,.2f}")) for year in years], False), ("Change", [_moved(year.eps_growth) if year.forecast else "<td></td>" for year in years], True),
        ]
        asked = facts.number(expected, "thisAnalysts")
        inside = _numbers([f"{year.name}<small>{'forecast' if year.forecast else 'reported'}</small>" for year in years], lines)
        inside += f"<p>The average of {asked:.0f} analysts.</p>" if asked > 1 else ""
    else:
        inside = "<p>No analyst forecasts on record.</p>"
    st.html(f'<div class="co-cards">{out}{card("Analyst estimates", inside)}</div>')


def _closes_of(ticker):
    """Month-end prices without dividends. Empty for a new listing."""
    closes = data.load("monthly_closes")
    return closes[ticker] if ticker in closes else pd.Series(dtype=float, index=pd.DatetimeIndex([]))


def _tiles(found, years, monthly, ticker):
    """What the returns come down to, in five figures. years holds full calendar years only."""
    out = []
    span = facts.longest(found)
    if span:
        count, own, market = span
        ago = "a year ago" if count == 1 else f"{count} years ago"
        out.append((f"{dollars(INVESTED)} put in {ago} is now", dollars(facts.grown(own, count, INVESTED)), f"{dollars(facts.grown(market, count, INVESTED))} in the {_market()}"))
    if len(years) > 1:
        ahead, best, worst = int((years["stock"] > years["market"]).sum()), years["stock"].idxmax(), years["stock"].idxmin()
        out += [
            (f"Beat the {_market()} in", f"{ahead} of {len(years)} years", "Full calendar years"),
            ("Best year", f"{years.at[best, 'stock']:+.1%}", str(best)), ("Worst year", f"{years.at[worst, 'stock']:+.1%}", str(worst)),
        ]
    fall = facts.deepest_fall(monthly[ticker]) if ticker in monthly else None
    if fall:
        share, high, low = fall
        out.append(("Deepest fall", f"{share:+.1%}", f"{high:%b %Y} to {low:%b %Y}"))
    return "".join(f"<div>{html.escape(name)}<b>{value}</b>{html.escape(note)}</div>" for name, value, note in out)


def draw_returns(ticker, row, periods, today):
    """What the stock returned over each period and in each year, next to the S&P 500, and how the business grew."""
    spans, *_ = data.market_race()
    market = {key: span.market for key, span in spans.items()}
    monthly = data.load("monthly")
    found = facts.returns(row, data.price_only(ticker), _closes_of(ticker), market, today)
    own, other = f'<span class="key"></span>{html.escape(countries.short(ticker))}', f'<span class="key market"></span>{html.escape(_market())}'
    head = [f"{name}<small>{'a year' if name in ('3Y', '5Y', '10Y') else ''}</small>" for name in found]
    lines = [(name, [_moved(three[i]) for three in found.values()], sub) for i, name, sub in ((1, own, False), (0, "Without dividends", True), (2, other, False))]
    out = f"<div><h3>Over time</h3>{_numbers(head, lines, _bars([(with_paid, index) for _, with_paid, index in found.values()]))}</div>"

    if len(periods):
        growth = tables.growth_boxes(periods)
        head = [f"{label}<small>{'a year' if label.endswith('Y') else ''}</small>" for label, _ in next(iter(growth.values()))]
        lines = [(name, [_cell("" if pd.isna(rate) else f"{rate * 100:,.0f}%") if name == tables.EQUITY_RETURN else _moved(rate) for _, rate in rates], False) for name, rates in growth.items()]
        out += f"<div><h3>The business</h3>{_numbers(head, lines)}</div>"

    years = facts.calendar_years(monthly, ticker, data.benchmark())
    years = years[years.index < today.year]
    tiles = _tiles(found, years, monthly, ticker)
    if len(years):
        shown = pd.concat([years, pd.DataFrame({"stock": [found["YTD"][1]], "market": [found["YTD"][2]]}, index=[today.year])])
        head = [f"{year}{'<small>so far</small>' if year == today.year else ''}" for year in shown.index]
        lines = [(name, [_moved(value) for value in shown[column]], False) for name, column in ((own, "stock"), (other, "market"))]
        out += f'<div class="all"><h3>Year by year</h3>{_numbers(head, lines, _bars(list(zip(shown["stock"], shown["market"]))))}</div>'
    st.html((f'<div class="co-tiles">{tiles}</div>' if tiles else "") + f'<div class="co-returns">{out}</div>')


def _year_range(row):
    """Where today's price sits between the past year's lowest and highest."""
    price, low, high = row["price"], min(row["yearLow"], row["price"]), max(row["yearHigh"], row["price"])
    if not high > low:
        return ""
    at = (price - low) / (high - low)
    return (f'<div class="co-range"><div><span>Lowest in a year</span><span>Highest in a year</span></div><i style="--at: {at:.1%}"></i>'
            f"<div><span>{_exact(low)}</span><span>{_exact(high)}</span></div></div>")


@st.fragment
def draw_chart(ticker, colors):
    if "open_stock" in st.session_state:  # another stock was picked in the chart, and only a full redraw can open it
        st.rerun()
    if not site_chart.stock(ticker, colors, "stock_chart", change=stock_view.open_stock, height=CHART_HEIGHT):
        st.info("There isn't enough data for this chart. The company may be newly listed.")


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
    country = country_choice.current()
    sign, large, billion, small, million = ("$", "$ billion", 1e9, "$ million", 1e6) if country is countries.US else ("₹", "₹ crore", countries.CRORE, "₹ crore", countries.CRORE)
    columns = [
        (sign, "Price", chosen["price"], "{:,.2f}"), ("", "P/E", chosen["trailingPE"].where(chosen["trailingPE"] > 0), "{:,.1f}"),
        (large, "Mar Cap", chosen["marketCap"] / billion, "{:,.1f}" if country is countries.US else "{:,.0f}"), ("", "Div Yld", chosen["dividendYield"] * 100, "{:.1f}%"),
        (small, "Profit Qtr", chosen["quarterIncome"] / million, "{:,.0f}"), ("a year", "Profit growth", chosen["quarterIncomeGrowth"] * 100, "{:,.0f}%"),
        (small, "Sales Qtr", chosen["quarterSales"] / million, "{:,.0f}"), ("a year", "Sales growth", chosen["quarterSalesGrowth"] * 100, "{:,.0f}%"),
        ("", "ROCE", chosen["roce"] * 100, "{:.0f}%"),
    ]

    def cells(at):
        found = (pd.to_numeric(values).pipe(at) for _, _, values, _ in columns)
        return "".join(f"<td>{'' if pd.isna(value) else _written(value, form)}</td>" for value, (*_, form) in zip(found, columns))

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
            st.button(countries.short(other), key=f"peer_{i}", on_click=stock_view.open_stock, args=(other,))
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


def draw_investors(ticker, table, periods):
    """The share count over the years, then who holds the shares now."""
    row, trades, owners = table.loc[ticker], data.load("trades"), data.load("owners")
    if len(periods):
        shares = tables.share_table(periods)
        if shares.rows:
            draw_table(_in_crores(shares) if country_choice.current() is countries.INDIA else shares)

    def box(title, pairs, empty):
        lines = "".join(f'<li class="pair"><span>{html.escape(a)}<small>{html.escape(note)}</small></span><b>{b}</b></li>' for a, note, b in pairs)
        return f'<div class="co-doc"><h3>{title}</h3><ul>{lines or f"<li><small>{empty}</small></li>"}</ul></div>'

    insiders, funds, parts = row.get("insiderShare"), row.get("institutionShare"), []
    if pd.notna(insiders) and pd.notna(funds):
        # Shares lent to short sellers are counted twice, so institutions can add up to more than everything.
        rest = max(1 - insiders - funds, 0)
        parts = [("Insiders", "Managers and directors" if country_choice.current().filings else "Founders, parent companies and managers", f"{insiders:.1%}"), ("Institutions", "Funds, banks and pensions", f"{min(funds, 1):.1%}"), ("Public", "Everyone else", f"{rest:.1%}")]
    held = [(str(r.holder), "" if pd.isna(r.change) else f"{r.change:+.1%} since the quarter before", f"{r.share:.1%}") for r in owners[owners["ticker"].eq(ticker)].itertuples()]
    traded = [(str(r.insider), f"{r.kind}, {pd.Timestamp(r.date):%b} {pd.Timestamp(r.date).day}", dollars(r.value)) for r in trades[trades["ticker"].eq(ticker)].itertuples()]
    if not country_choice.current().filings:
        st.html(f'<div class="co-docs">{box("Who owns it", parts, "Not on record.")}</div>')
        return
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
        box("Results releases", [(day(r.filed), "8-K with press release", r.url) for r in of("release")]),
    ]
    st.html(f'<div class="co-docs">{"".join(boxes)}</div>')


# ---------------------------------------------------------------- the page


def draw_company_page(ticker, stocks, prices, screen, limit, colors, came_back, watch_button, draw_scans):
    """screen holds the visitor's strategy and its results. The functions passed in draw parts that other files own."""
    _style(colors)
    today = pd.Timestamp.now(tz=country_choice.current().zone).tz_localize(None).normalize()
    table = at_live_price(data.scan_table(), ticker)
    row, periods, reports, expected = table.loc[ticker], data.load_periods(ticker), reports_of(ticker), data.estimates_of(ticker)
    has = len(periods) > 0
    quarters, years = (tables.pick(periods, QUARTER), tables.pick(periods, YEAR)) if has else (periods, periods)
    with_ttm = pd.concat([years, tables.pick(periods, LATEST)], ignore_index=True) if has else periods
    none = tables.Table([], [], [])
    sheets = {
        "Quarters": tables.income_table(quarters) if len(quarters) else none,
        "Profit and loss": tables.income_table(with_ttm) if has else none,
        "Balance sheet": tables.balance_table(periods) if has else none,
        "Cash flow": tables.cash_table(years, row["sector"]) if has else none,
        "Ratios": company_ratios.ratio_table(periods, _closes_of(ticker), row["sector"], facts.multiples(row)) if has else none,
    }
    country = country_choice.current()
    if country is countries.INDIA:
        sheets = {name: _in_crores(sheet) for name, sheet in sheets.items()}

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
    units = ("In millions of dollars, from SEC filings." if country is countries.US else "In crores of rupees, from the company's reports through Yahoo Finance.") + (" TTM is the latest twelve months." if "TTM" in sheets["Profit and loss"].columns else "")

    with st.container(key="company"):
        with st.container(key="co_bar", horizontal=True, vertical_alignment="center"):
            _nav(ticker, row["company"])
            came_back()
        with blocks.block("top"):
            draw_top(ticker, table, sheets, score, watch_button)
        with blocks.block("about", "About"):
            draw_about(table, ticker, str(expected["chief"]) if expected is not None and pd.notna(expected["chief"]) else "", today)
        with blocks.block("key-numbers"):
            draw_key_numbers(table, ticker)
        draw_cards(row, expected, today)
        with blocks.block("chart", "Chart"):
            draw_chart(ticker, colors)
        with st.container(key="co_reading"):
            if country.filings:
                left, right = st.columns([1.25, 1], gap="small")
                with left, blocks.block("news", "Latest news", fill=True):
                    draw_news(ticker, row["company"], int(pd.Timestamp.now(tz="UTC").timestamp()))
                pros = flagged = right
            else:  # no news is collected for India
                pros, flagged = st.columns([1.25, 1], gap="small")
            with pros, blocks.block("analysis", "Pros and cons", fill=not country.filings):
                draw_analysis(periods, row)
            with flagged, blocks.block("flags", "Red flags in the filings" if country.filings else "Red flags in the accounts",
                                       "Warning signs in its reports to the SEC." if country.filings else "Warning signs in its yearly reports.", fill=True):
                draw_stock_flags(ticker)
        with blocks.block("returns", "Historical returns"):
            draw_returns(ticker, row, periods, today)
        with blocks.block("peers", "Peer comparison", f"Similar companies side by side. {_trail(row)}"):
            draw_peers(ticker, table)
        with blocks.block("financials", "Financials", units):
            tabs = dict(zip(FINANCIALS, st.tabs(list(FINANCIALS.values()))))
            with tabs["quarters"]:
                draw_table(sheets["Quarters"], _filing_links(sheets["Quarters"].columns, reports), seasons=True)
            with tabs["profit-loss"]:
                draw_table(sheets["Profit and loss"])
            with tabs["balance-sheet"]:
                draw_table(sheets["Balance sheet"])
            with tabs["cash-flow"]:
                draw_table(sheets["Cash flow"])
            with tabs["ratios"]:
                draw_table(sheets["Ratios"])
        with blocks.block("calls", "Earnings calls", "After each quarter, managers explain the results and take questions. Here is how each one went, and where to read or hear it."):
            calls_view.draw(ticker, row, periods, reports, colors)
        with blocks.block("investors", "Shareholders", "The share count and payouts by year, then the latest holdings."):
            draw_investors(ticker, table, periods)
        if country.filings:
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
        with blocks.block("overlap", "What it moves with", "Stocks that rise and fall on the same days are partly the same bet."):
            stock_view.draw_neighbors(ticker, stocks, screen.passing, prices, limit)
        st.caption(
            f"Prices and ratios come from Yahoo Finance{' and statements from SEC filings' if country.filings else ', and so do the statements'}. Either can be late or wrong, "
            "so check the filings before acting. This is a starting point for research, not advice."
        )

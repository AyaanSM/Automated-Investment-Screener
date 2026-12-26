"""The visitor's portfolio, shared by the Portfolio page and Home, and what is needed to price it.

It is kept in the visitor's own browser (browser_store.py) and in this visit's session. No account, and no copy on
the server. The rules for what a portfolio can hold are in portfolio_book.py.
"""

from pathlib import Path

import pandas as pd
import streamlit as st

import browser_store
import countries
import country_choice
import indian_markets
import portfolio_book as book
import portfolio_engine as xray
import today_view
import tool_data
from funds_engine import FACTS as FUND_FACTS
from market_today import all_prices, session_date

DATA_DIR = Path(__file__).resolve().parent / "data"
FUNDS_FILE = DATA_DIR / "funds.csv"
FUND_HOLDINGS_FILE = DATA_DIR / "fund_holdings.csv"
FUND_PRICES_FILE = DATA_DIR / "fund_prices.csv"

SAVED = "portfolio"  # its name in the visitor's browser
LOTS = "portfolio_lots"
NOTE = "portfolio_note"
UNITS = {"Shares": "shares", "Dollars": "dollars", "Percent": "percent"}
NOTIONAL = 10_000  # dollars, for a portfolio that was typed in percentages

_EXAMPLES = {"us": {
    "VOO": 40, "NVDA": 60, "AAPL": 40, "MSFT": 20, "AVGO": 15, "TSLA": 15, "JPM": 20, "COST": 4, "XOM": 40, "KO": 50, "LLY": 5,
    "NKE": 60, "GLD": 10, "BND": 60,
}, "in": {
    "NIFTYBEES.NS": 200, "RELIANCE.NS": 40, "HDFCBANK.NS": 50, "TCS.NS": 12, "INFY.NS": 25, "ICICIBANK.NS": 30, "TITAN.NS": 8,
    "SUNPHARMA.NS": 15, "MARUTI.NS": 2, "ITC.NS": 80, "LT.NS": 8, "NTPC.NS": 60, "GOLDBEES.NS": 150,
}}


# The files' modified times are part of the cache key, so refreshed data is picked up at once.
@st.cache_data(show_spinner=False)
def load_funds(modified):
    read = {"keep_default_na": False, "na_values": [""]}
    # What is left is the name, the share in stocks and one column per sector, as portfolio_engine.py expects.
    funds = pd.read_csv(FUNDS_FILE, **read).set_index("ticker").drop(columns=list(FUND_FACTS), errors="ignore")
    holdings = pd.read_csv(FUND_HOLDINGS_FILE, **read)
    prices = pd.read_csv(FUND_PRICES_FILE, index_col="date", parse_dates=["date"])
    return funds, holdings, prices


def _indian_funds():
    """The same three tables for India. Yahoo doesn't say what is inside its funds, so the one that follows the Nifty 50
    gets the sectors of all companies by their size, and the gold fund holds no stocks."""
    stocks = tool_data.load("stocks")
    sectors = stocks.groupby("sector")["marketCap"].sum() / stocks["marketCap"].sum()
    funds = pd.DataFrame({ticker: {"name": name, "stockShare": 0.0 if "Gold" in name else 1.0, **(sectors * ("Gold" not in name))}
                          for ticker, name in indian_markets.FUNDS.items()}).T
    return funds, pd.DataFrame(columns=["fund", "ticker", "weight"]), tool_data.load("funds")


def fund_table():
    """load_funds with the files as they are now."""
    if country_choice.current() is countries.INDIA:
        return _indian_funds()
    return load_funds(tuple(file.stat().st_mtime_ns for file in (FUNDS_FILE, FUND_HOLDINGS_FILE, FUND_PRICES_FILE)))


def quotes(fund_prices):
    """The newest price and today's change of every stock and fund. A fund whose newest price is older than the
    stocks' has no change, because yesterday's would be passed off as today's."""
    snapshot = today_view.latest()
    table = pd.DataFrame({"price": fund_prices.ffill().iloc[-1], "change": fund_prices.iloc[-1] / fund_prices.iloc[-2] - 1})
    if snapshot is None:
        return table
    if fund_prices.index[-1].date() != pd.Timestamp(session_date(snapshot)).date():
        table["change"] = float("nan")
    live = pd.DataFrame(snapshot.get("funds", []), columns=["ticker", "price", "change"]).set_index("ticker").astype(float)
    live = pd.concat([all_prices(snapshot), live.dropna(subset="price")])
    return pd.concat([live, table.drop(index=[ticker for ticker in table.index if ticker in live.index])])


def market_data(stocks):
    """(names, quotes) of everything with prices. Raises FileNotFoundError if there is no fund data."""
    funds, _, fund_prices = fund_table()
    names = {**stocks.set_index("ticker")["company"].to_dict(), **funds["name"].to_dict()}
    table = quotes(fund_prices)
    if today_view.latest() is None:  # without a snapshot, stocks fall back on the last saved close
        prices = tool_data.load("prices").ffill()
        closes = pd.DataFrame({"price": prices.iloc[-1], "change": prices.iloc[-1] / prices.iloc[-2] - 1})
        table = pd.concat([table, closes[~closes.index.isin(table.index)]])
    return names, table


# ---------------------------------------------------------------- the saved portfolio

def restore(stocks):
    """Bring back the portfolio this browser kept. Call it on every run, before lots()."""
    saved = browser_store.read(country_choice.stored(SAVED), {})
    if is_ready() or not browser_store.is_ready(country_choice.stored(SAVED)):
        return
    saved = saved if isinstance(saved, dict) else {}
    lots = book.clean_lots(saved.get("lots"))
    if not lots and isinstance(saved.get("text"), str):
        lots = _from_text(saved, stocks)
    st.session_state[country_choice.stored(LOTS)] = lots


def _from_text(saved, stocks):
    """Until December 25, 2026 the page kept what was typed, such as "AAPL 10 @ 150"."""
    try:
        names, table = market_data(stocks)
    except FileNotFoundError:
        return []
    rows, _ = xray.parse_holdings(saved["text"][:20_000], names, UNITS.get(saved.get("unit"), "shares"))
    lots, _ = book.lots_from_rows(rows, table["price"].to_dict(), NOTIONAL)
    if lots and (rows["unit"].eq("percent").any() or rows["amount"].isna().all()):
        st.session_state[NOTE] = (
            f"Your portfolio was saved in percentages. They are now shares of a ${NOTIONAL:,} portfolio, so that it can be valued. "
            "Edit your holdings to enter the real numbers."
        )
    return lots


def is_ready():
    """Whether it is known what this browser kept."""
    return country_choice.stored(LOTS) in st.session_state


def lots():
    return st.session_state.get(country_choice.stored(LOTS), [])


def save(new):
    """Keep the portfolio. Follow it with a redraw, because the browser is told on the next restore()."""
    new = book.clean_lots(new)
    browser_store.write(country_choice.stored(SAVED), {"lots": new})
    st.session_state[country_choice.stored(LOTS)] = new
    st.session_state.pop(NOTE, None)


def example():
    return [{"ticker": ticker, "shares": float(shares), "cost": None, "date": None} for ticker, shares in _EXAMPLES[country_choice.current().code].items()]

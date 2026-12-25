"""The countries whose stock markets Offherd covers, and everything that differs between them.

Pure logic: no Streamlit, no network, and no file access. country_choice.py knows which country a visitor picked.

An Indian stock keeps Yahoo's ending as its ticker everywhere in the app (TITAN.NS), so that one ticker means one stock in
links, watchlists, portfolios and charts. short() leaves the ending out where a ticker is shown.

The holidays are the exchanges' own full closing days. India's list has to be extended every December, when the
National Stock Exchange (NSE) publishes the next year. The evening session on Diwali, about an hour long, counts as closed.
"""

import datetime
import math
from typing import NamedTuple

import pandas as pd


class Country(NamedTuple):
    code: str  # also the value in the address, as in ?country=in
    name: str
    people: str  # as in "Indian stocks"
    folder: str  # inside data/
    suffix: str  # at the end of its tickers
    currency: str  # as Yahoo writes it
    sign: str
    zone: str
    city: str  # whose time the page names
    opens: datetime.time
    closes: datetime.time
    benchmark: str  # the fund that stands for the whole market
    benchmark_name: str
    index: str  # the number people quote
    index_name: str
    filings: bool  # whether the regulator's filings are read: insider trades, named owners, links to reports
    tested_strategies: bool  # whether the strategies' records were measured on this market
    holidays: frozenset = frozenset()


def _days(*texts):
    return frozenset(datetime.date.fromisoformat(text) for text in texts)


US = Country(
    "us", "USA", "US", "", "", "USD", "$", "America/New_York", "New York", datetime.time(9, 30), datetime.time(16, 0),
    "SPY", "SPY", "^GSPC", "S&P 500", True, True,
)
INDIA = Country(
    "in", "India", "Indian", "in", ".NS", "INR", "₹", "Asia/Kolkata", "India", datetime.time(9, 15), datetime.time(15, 30),
    "NIFTYBEES.NS", "Nifty 50 fund", "^NSEI", "Nifty 50", False, False,
    # Weekdays only. 2026 has just Christmas left. NSE's list for 2027 as reported by INDmoney and Angel One.
    _days("2026-12-25", "2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26", "2027-04-14", "2027-04-15", "2027-04-19",
          "2027-05-17", "2027-06-16", "2027-10-29"),
)
COUNTRIES = {country.code: country for country in (US, INDIA)}


def named(code):
    """The country with a code from an address or a browser. Anything unknown is the USA."""
    return COUNTRIES.get(code.strip().lower(), US) if isinstance(code, str) else US


def of(ticker):
    """The country a ticker belongs to."""
    return INDIA if str(ticker).upper().endswith(INDIA.suffix) else US


def short(ticker):
    """A ticker as people write it: TITAN for TITAN.NS."""
    suffix = of(ticker).suffix
    return ticker[:-len(suffix)] if suffix else ticker


# ---------------------------------------------------------------- money

LAKH, CRORE = 1e5, 1e7
SIZES = {  # largest first
    "us": ((1e12, "T"), (1e9, "B"), (1e6, "M")),
    "in": ((1e12, " lakh crore"), (CRORE, " crore"), (LAKH, " lakh")),
}


def grouped(value, digits=0, country=US):
    """A number with its commas: 1,234,567 in the USA and 12,34,567 in India."""
    text = f"{abs(value):,.{digits}f}"
    if country.code == "in":
        whole, dot, rest = text.replace(",", "").partition(".")
        head, tail = whole[:-3], whole[-3:]
        pairs = [head[max(end - 2, 0):end] for end in range(len(head), 0, -2)][::-1]
        text = ",".join([*pairs, tail]) + dot + rest
    return f"-{text}" if value < 0 and text.strip("0.,") else text


def _signed(text, country):
    return f"-{country.sign}{text[1:]}" if text.startswith("-") else country.sign + text


def exact(value, country=US, digits=2, blank="n/a"):
    """An amount in full, such as a share price: $1,234.50 or ₹1,23,456.00."""
    return blank if _missing(value) else _signed(grouped(value, digits, country), country)


def money(value, country=US, digits=1, blank="n/a"):
    """A large amount in the words people use: $1.2B, or ₹4,500 crore. Above 100 crore the decimals are left out."""
    if _missing(value):
        return blank
    for size, word in SIZES[country.code]:
        if round(abs(value) / size, digits) >= 1:
            amount = value / size
            places = 0 if country.code == "in" and size == CRORE and abs(amount) >= 100 else digits
            return _signed(grouped(amount, places, country), country) + word
    return _signed(grouped(value, 0, country), country)


def _missing(value):
    return value is None or pd.isna(value) or not math.isfinite(value)


# ---------------------------------------------------------------- when the market is open

def local(moment, country):
    return pd.Timestamp(moment).tz_convert(country.zone)


def trades_on(day, country):
    """Whether the stock market opens on a date. US holidays aren't listed, because Yahoo's state covers them."""
    return day.weekday() < 5 and day not in country.holidays


def in_hours(moment, country):
    now = local(moment, country)
    return trades_on(now.date(), country) and country.opens <= now.time() < country.closes


def last_finished_day(moment, country, settle=pd.Timedelta(minutes=15)):
    """The latest trading day whose closing prices should be known, a little after the close."""
    now = local(moment, country)
    day = now.date()
    if now < pd.Timestamp.combine(day, country.closes).tz_localize(country.zone) + settle:
        day -= datetime.timedelta(days=1)
    while not trades_on(day, country):
        day -= datetime.timedelta(days=1)
    return day

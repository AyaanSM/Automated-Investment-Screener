"""Which country's market the visitor is looking at. countries.py has what differs between them.

resolve() runs once at the start of every page, and everything else asks current(). A link decides first: a stock in the
address belongs to one country, and ?country=in names one. Otherwise it is the last pick, which stays in the visitor's
browser for the next visit.

A country is offered only when its data is there. India's is left out of the public repository until there is permission to
show it, so the published site has no choice to make and looks as it did before.
"""

from pathlib import Path

import streamlit as st

import browser_store
import countries

DATA_DIR = Path(__file__).resolve().parent / "data"
PARAM, KEY, PICKER, SAVED = "country", "country", "country_picker", "country"


# Pages about something that only the USA's data has: filings, named owners, tested strategies, US funds and listings.
US_PAGES = {"New listings", "Funds", "Results and filings", "Owners", "Backtest"}


def has(page):
    """Whether a page, by its name in app.py, has anything to show for the visitor's country."""
    return current() is countries.US or page not in US_PAGES


def available():
    return [country for country in countries.COUNTRIES.values() if country is countries.US or (DATA_DIR / country.folder / "stock_data.csv").exists()]


def current():
    """The visitor's country. Outside a page, such as in a test, it is the USA."""
    return countries.named(st.session_state.get(KEY))


def _from_address():
    """The country a link asks for, or None."""
    if ticker := st.query_params.get("stock"):
        return countries.of(ticker)
    return countries.named(st.query_params[PARAM]) if PARAM in st.query_params else None


def resolve():
    offered = available()
    if len(offered) == 1:
        st.session_state[KEY] = countries.US.code
        return
    saved = browser_store.read(SAVED)
    asked = _from_address()
    if asked is None and KEY not in st.session_state and saved is not None:
        asked = countries.named(saved)
    if asked in offered:
        st.session_state[KEY] = asked.code
    elif browser_store.is_ready(SAVED):  # until the browser has answered, nothing is decided for good
        st.session_state.setdefault(KEY, countries.US.code)


def stored(name):
    """What the browser calls something that is kept for each country apart, such as a watchlist."""
    code = current().code
    return name if code == countries.US.code else f"{name}-{code}"


def pick(code):
    st.session_state[KEY] = code
    st.session_state["country_changed"] = True
    browser_store.write(SAVED, code)


def just_changed():
    """True once after a pick, so that the app can leave a page that belongs to the other country."""
    return st.session_state.pop("country_changed", False)


def draw():
    """The dropdown. Draws nothing while there is only one country."""
    offered = available()
    if len(offered) == 1:
        return
    st.session_state[PICKER] = current().code
    st.selectbox(
        "Country", [country.code for country in offered], format_func=lambda code: countries.COUNTRIES[code].name, key=PICKER,
        on_change=lambda: pick(st.session_state[PICKER]), label_visibility="collapsed", filter_mode=None,
    )

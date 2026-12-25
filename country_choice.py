"""Which country's market the visitor is looking at. countries.py has what differs between them.

resolve() runs once at the start of every page, and everything else asks current(). A link decides first: a stock or an
investor in the address belongs to one country, and ?country=in names one. Otherwise it is the last pick, which stays in the visitor's
browser for the next visit. It is kept in a cookie, because that is known before the page is drawn. What browser_store.py
keeps arrives later, and the page would first be drawn for the wrong country.

A country is offered only when its data is there. Without data/in/, the site has no choice to make
and shows the USA alone.
"""

from pathlib import Path

import streamlit as st

import countries
import investor_list

DATA_DIR = Path(__file__).resolve().parent / "data"
PARAM, KEY, PICKER, COOKIE = "country", "country", "country_picker", "offherd_country"
YEAR = 365 * 24 * 3600  # seconds


# Pages, and tabs of the Screener, about something that only the USA's data has: filings, named owners, tested strategies, US funds and listings.
US_PAGES = {"New listings", "Funds", "Results and filings", "Owners", "Backtest", "Unusual options"}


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
    if code := investor_list.country_of(st.query_params.get("investor")):
        return countries.named(code)
    return countries.named(st.query_params[PARAM]) if PARAM in st.query_params else None


def resolve():
    offered = available()
    if len(offered) == 1:
        st.session_state[KEY] = countries.US.code
        return
    asked = _from_address()
    if asked is None and KEY not in st.session_state:
        asked = countries.named(st.context.cookies.get(COOKIE))
    if asked in offered:
        st.session_state[KEY] = asked.code
    st.session_state.setdefault(KEY, countries.US.code)


def stored(name):
    """What the browser calls something that is kept for each country apart, such as a watchlist."""
    code = current().code
    return name if code == countries.US.code else f"{name}-{code}"


def pick(code):
    st.session_state[KEY] = code
    st.session_state["country_picked"] = code
    # What the address names, such as a stock, belongs to the other country, and it would win over the pick
    st.query_params.clear()
    for name in ("last_stock", "chart_stock", "chart_address"):
        st.session_state.pop(name, None)


def just_picked():
    return "country_picked" in st.session_state


def remember():
    """Tells the browser about a new pick, at the end of the page, so that a change of page can't get in between."""
    code = st.session_state.pop("country_picked", None)
    if code not in countries.COUNTRIES:
        return
    st.html(f'<script>document.cookie = "{COOKIE}={code}; path=/; max-age={YEAR}; samesite=lax"</script>', unsafe_allow_javascript=True)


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

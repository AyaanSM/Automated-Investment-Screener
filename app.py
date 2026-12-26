"""The app's shell: the top bar, the pages and how visitors move between them.

Reads saved files and never calls Yahoo Finance. market_live.py downloads each new market snapshot from GitHub.
Run with:  streamlit run app.py
"""

from pathlib import Path

import pandas as pd
import streamlit as st

import fresh_code

# Before the app's own imports, so a deploy never mixes old and new code, or new code and results cached by the old.
if fresh_code.forget_changed_modules():
    st.cache_data.clear()
    st.cache_resource.clear()
    # This very file may be the old one, kept in memory while another visitor has the app open. The new one runs in
    # its place. st.rerun would do that too, but this early it forgets which page was asked for and opens Home.
    fresh_code.forget_app()
    exec(compile(Path(__file__).read_text(encoding="utf-8"), __file__, "exec"))
    st.stop()

import account
import blocks
import countries
import country_choice
import indian_market_view
import indian_markets
import look
import memory
import moved_view
import screener_engine
import screener_view
import smart_money_view
import stock_view
import technical_engine
import tool_data
import warm_up
from backtest_view import draw_backtest
from calculators_view import draw_calculators
from charts_view import draw_charts
from company_page import draw_company_page
from compare_view import draw_compare
from filings_view import draw_filings_page
from funds_view import draw_funds
from landing_view import draw_landing
from listings_view import draw_listings
from markets_view import draw_markets
from methodology_view import draw_methodology
from owners_view import draw_owners
from portfolio_view import draw_portfolio
from privacy_view import draw_privacy
from returns_view import draw_returns_page
from scans_view import draw_scans, draw_stock_scans
from settings import BRAND, CORRELATION_LIMIT, TAGLINE
from top_bar import draw_top_bar
from usage import GOATCOUNTER_CODE, count_event, send_events
from watchlist_view import draw_watchlist, watch_button

memory.keep_low()
warm_up.start()

STALE_AFTER_DAYS = 14

# The logo from look.py in white and light green on a dark green tile, so that it shows on light and dark browser tabs.
TAB_ICON = Path(__file__).resolve().parent / "tab_icon.png"

st.set_page_config(page_title=f"{BRAND}: {TAGLINE.lower()}", page_icon=TAB_ICON, layout="wide")

COLORS = look.colors(st.context.theme.type == "dark")
CHART_COLORS = COLORS  # the name the tool pages know it by
st.html(look.style(COLORS))


# ---------------------------------------------------------------- data

# The files' modified times are part of the cache key, so refreshed data is picked up at once.
@tool_data.shared(max_entries=len(countries.COUNTRIES))
def load_stocks(modified, code):
    country = countries.named(code)
    stocks = tool_data.load("stocks", country)
    listed = tool_data.load("universe", country).drop_duplicates("ticker").set_index("ticker")["source"]
    # The technical strategies rank by these. A day on which few stocks have a price is a half-loaded one.
    prices = tool_data.load("prices", country)
    measured = technical_engine.measure(prices.dropna(thresh=prices.shape[1] // 2))
    figures = measured[[name for name in measured if name in screener_engine.FIGURES]].rename_axis("ticker").reset_index()
    return stocks.assign(indexes=stocks["ticker"].map(listed)).merge(figures, on="ticker", how="left")


def load_data():
    modified = tuple(tool_data.modified(name) for name in ("stocks", "universe", "prices"))
    try:
        if not (modified[0] and modified[2]):
            raise FileNotFoundError
        stocks, prices = load_stocks(modified, country_choice.current().code), tool_data.load("prices")
    except FileNotFoundError:
        st.info(
            "**No data yet.** Run `python fetch_data.py` once to create the `data/` folder, "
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


def warn_if_stale(prices):
    age = (pd.Timestamp.now().normalize() - prices.index.max()).days
    if age > STALE_AFTER_DAYS:
        st.warning(f"This data is {age} days old. Rerun `fetch_data.py` to refresh it.", icon=":material/schedule:")


# ---------------------------------------------------------------- the visitor's choices

# Streamlit forgets a control once the visitor is on a page without it, so the app keeps a copy.
KEPT_KEYS = (
    "preset", "sectors", "tickers",
    *screener_view.CONTROL_KEYS,
)


def restore_choices():
    for key, value in st.session_state.get("kept", {}).items():
        if key not in st.session_state:
            st.session_state[key] = value


def keep_choices():
    kept = st.session_state.setdefault("kept", {})
    kept.update({key: st.session_state[key] for key in KEPT_KEYS if key in st.session_state})


# ---------------------------------------------------------------- pages

# Views that used to be tabs of Strategies and now have a page. Old links to them still work.
MOVED_TABS = {"Portfolio X-ray": "Portfolio", "Backtest": "Backtest", "Methodology": "How it works"}


def open_view(name=None, preset=None):
    """Go to a page or to a view of Strategies, optionally with a given strategy."""
    if preset:
        screener_view.start_with(preset)
        keep_choices()
    if name in PAGES:
        st.switch_page(PAGES[name])
    if name not in screener_view.VIEWS:
        st.switch_page(PAGES["Strategies"])
    # Streamlit remembers the last open view, which would otherwise win over the one asked for.
    st.session_state["tab"] = name
    st.switch_page(PAGES["Strategies"], query_params={"tab": name})


def landing_page():
    stocks, prices = load_data()
    draw_landing(stocks, prices, COLORS, PAGES, open_view)


def scans_page():
    # Strategies used to live at this address, and its views were named in it.
    tab = st.query_params.get("tab")
    if tab in MOVED_TABS:
        st.switch_page(PAGES[MOVED_TABS[tab]])
    if tab in screener_view.VIEWS or tab == "Shortlist":
        open_view(tab)
    draw_scans(CHART_COLORS)


def strategies_page():
    stocks, prices = load_data()
    warn_if_stale(prices)
    screener_view.draw_screener(stocks, prices, COLORS)


def stock_page():
    stocks, prices = load_data()
    ticker = stock_view.requested_stock()
    if st.session_state.pop("name_stock", False):
        ticker = st.query_params[stock_view.PARAM] = st.session_state["last_stock"]
    # The browser's Back button can land on this page without a ticker. Writing the address again there
    # would undo every press of Back, so the same stock is shown and the address is left alone.
    ticker = ticker or st.session_state.get("last_stock", "")
    if ticker not in set(stocks["ticker"]):
        with blocks.block("intro"):
            tool_data.page_title(
                "Find a stock", f"{ticker} isn't one of the {len(stocks):,} stocks covered here." if ticker
                else "Search for a ticker or company at the top of the page.",
            )
        return
    st.session_state["last_stock"] = ticker
    came_from, params = st.session_state.get("came_from", ("Screener", {}))

    def back():
        if st.button(f"Back to {came_from}", icon=":material/arrow_back:", type="tertiary"):
            st.switch_page(PAGES[came_from], query_params=params)

    draw_company_page(
        ticker, stocks, prices, CORRELATION_LIMIT, COLORS, came_back=back, watch_button=watch_button,
        draw_scans=lambda: draw_stock_scans(ticker, tool_data.scan_matches()),
    )


def portfolio_page():
    stocks, prices = load_data()
    screen = screener_view.run_screen(stocks)
    # The strategy chooses the ideas, and they show the same score as on their own pages.
    scores = tool_data.offherd_scores(stocks).set_index("ticker")["compositeScore"]
    candidates = screen.passing.assign(compositeScore=screen.passing["ticker"].map(scores))
    draw_portfolio(stocks, prices, candidates, CORRELATION_LIMIT, COLORS, lambda: count_event("portfolio"))


def backtest_page():
    draw_backtest(COLORS)


def methodology_page():
    with blocks.block("intro"):
        tool_data.page_title("How it works", "Every formula behind the numbers, and where it falls short.")
    draw_methodology(bool(GOATCOUNTER_CODE))


def markets_page():
    (draw_markets if country_choice.current() is countries.US else indian_market_view.draw_markets)(CHART_COLORS)


def compare_page():
    draw_compare(CHART_COLORS)


def returns_page():
    draw_returns_page(CHART_COLORS)


def charts_page():
    draw_charts(CHART_COLORS)


def listings_page():
    draw_listings()


def funds_page():
    draw_funds(CHART_COLORS)


def watchlist_page():
    draw_watchlist(COLORS)


def owners_page():
    draw_owners()


def filings_page():
    draw_filings_page()


def calculators_page():
    draw_calculators(CHART_COLORS)


def old_scans_page():
    draw_scans(CHART_COLORS)


def old_smart_money_page():
    if not smart_money_view.is_open():
        smart_money_view.open_list()
    draw_scans(CHART_COLORS)


def account_page():
    account.draw_account()


def privacy_page():
    draw_privacy()


OLD_SCREENER, OLD_SMART_MONEY = OLD = ("Old screener", "Old smart money")

# Every page, by the name the menu and the search show. The logo leads Home, and tables lead to a Stock.
PAGES = {
    "Home": st.Page(landing_page, title="Home", default=True),
    "Stock": st.Page(stock_page, title="Stock", url_path="stock"),
    "Market": st.Page(markets_page, title="Market Dashboard", url_path="markets"),
    "Screener": st.Page(scans_page, title="Screener", url_path="screener"),
    "Strategies": st.Page(strategies_page, title="Strategies", url_path="strategies"),
    "Portfolio": st.Page(portfolio_page, title="Portfolio", url_path="portfolio"),
    "New listings": st.Page(listings_page, title="New listings", url_path="listings"),
    "Funds": st.Page(funds_page, title="Funds", url_path="funds"),
    "Watchlist": st.Page(watchlist_page, title="Watchlist", url_path="watchlist"),
    "Charts": st.Page(charts_page, title="Charts", url_path="charts"),
    "Returns": st.Page(returns_page, title="Returns", url_path="returns"),
    "Compare": st.Page(compare_page, title="Compare", url_path="compare"),
    "Owners": st.Page(owners_page, title="Owners", url_path="owners"),
    "Results and filings": st.Page(filings_page, title="Results and filings", url_path="filings"),
    "Calculators": st.Page(calculators_page, title="Calculators", url_path="calculators"),
    "Backtest": st.Page(backtest_page, title="Backtest", url_path="backtest"),
    "How it works": st.Page(methodology_page, title="How it works", url_path="methodology"),
    "Account": st.Page(account_page, title="Account", url_path="account"),
    "Privacy": st.Page(privacy_page, title="Privacy", url_path="privacy"),
    # Addresses that moved to the Screener in December 2026. They show the same page, so that saved links keep working.
    OLD_SCREENER: st.Page(old_scans_page, title="Screener", url_path="scans"),
    OLD_SMART_MONEY: st.Page(old_smart_money_page, title="Smart Investors", url_path="smart-money"),
}


def page_name(page):
    return next(name for name, other in PAGES.items() if other is page)


def draw_us_only(name):
    with blocks.block("intro"):
        tool_data.page_title(name, f"This page covers US stocks only. There is no free source of the same data for {country_choice.current().name}.")
        st.button("Switch to the USA", type="primary", on_click=country_choice.pick, args=(countries.US.code,))


def draw_page(page):
    """The page, or an invitation to create an account if it needs one and the visitor has none."""
    name = page_name(page)
    if not country_choice.has(name):
        draw_us_only(name)
    elif not account.needs_account(name):
        page.run()
    else:
        params = st.query_params.to_dict()
        if name == "Stock" and (ticker := stock_view.requested_stock() or st.session_state.get("last_stock")):
            params[stock_view.PARAM] = ticker
        account.draw_invitation(name, params)
    with st.container(key="footer"):
        st.page_link(PAGES["Privacy"], label="Privacy")


def go_to_stock(page):
    """Open a stock that was clicked, searched for, or named in the address as ?stock=."""
    ticker = st.session_state.pop("open_stock", None)
    if page is PAGES["Stock"]:
        if ticker:
            st.query_params[stock_view.PARAM] = ticker
        return
    ticker = ticker or stock_view.requested_stock()
    if not ticker:
        return
    funds = tool_data.load("fund_list")
    if len(funds) and ticker in set(funds["ticker"]) or ticker in indian_markets.NAMES:  # a fund has no filings to fill a stock page, so its chart opens
        st.session_state["chart_stock"] = st.session_state["chart_address"] = ticker
        st.switch_page(PAGES["Charts"])
    # Remembered so that the page's own Back button returns to the same page, view and scan.
    params = {key: value for key, value in st.query_params.items() if key != stock_view.PARAM}
    name = page_name(page)
    st.session_state["came_from"] = ("Screener" if name in OLD else name, params)
    # The stock page writes the ticker into its address itself. Passing it here would first add it to this
    # page's address, and the browser's Back button would then bounce straight forward again.
    st.session_state["last_stock"], st.session_state["name_stock"] = ticker, True
    st.switch_page(PAGES["Stock"])


restore_choices()
country_choice.resolve()
tool_data.keep_pages(PAGES)
send_events()
page = st.navigation(list(PAGES.values()), position="hidden")  # top_bar.py draws the menu
account.go_back_after_sign_in(PAGES, page)
if country_choice.just_picked() and page is PAGES["Stock"]:  # the stock belongs to the other country
    st.switch_page(PAGES["Screener"])
go_to_stock(page)
draw_top_bar(load_data()[0], PAGES, PAGES["Screener"] if page_name(page) in OLD else page)
moved_view.draw()
if page is not PAGES["Strategies"]:
    st.session_state.pop("view_first", None)  # so that the next link there decides again
draw_page(page)
country_choice.remember()
keep_choices()

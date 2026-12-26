"""Loads the saved files behind the Scans, Markets, Compare, Owners and Filings pages, and shared drawing.

Everything is cached until a file changes. A file that hasn't been created yet gives an empty table, so
each page can say what is missing instead of failing.
"""

import functools
import html
import time
from pathlib import Path

import pandas as pd
import streamlit as st

import background
import blocks
import chart_tool
import company_news
import countries
import country_choice
import forecast_changes
import indian_markets
import memory
import ownership_engine as ownership
import price_bars
import price_signals as signals
import relative_returns as relative
import scan_engine as scans
import scan_library as library
import small_candles
import stock_view
import tables
from forensic_view import FLAGS_FILE, SUMMARY_FILE
import screener_engine as engine
from screener_engine import LISTED, in_core

DATA_DIR = Path(__file__).resolve().parent / "data"
STATEMENTS_FILE = DATA_DIR / "statements.parquet"
INSIDER_DAYS = 90
BARS_EVERY, NEWS_EVERY = 3 * 3600, 30 * 60  # seconds between downloads
MOST_CHARTS = 1200  # in one table: a picture is about a kilobyte, and every visitor gets all of them at once
FILES = 2 * price_bars.PARTS + 5  # that can be downloaded: the bars of the core, of the others and of India, and the statements of the others
SOURCES = {
    "stocks": DATA_DIR / "stock_data.csv",
    "prices": DATA_DIR / "prices.csv",
    "funds": DATA_DIR / "fund_prices.csv",
    "long_term": DATA_DIR / "long_term.csv",
    "flags": SUMMARY_FILE,
    "flag_details": FLAGS_FILE,
    "trades": DATA_DIR / "insider_trades.csv.gz",
    "owners": DATA_DIR / "institutional_owners.csv.gz",
    "holders": DATA_DIR / "holders.csv.gz",
    "ownership": DATA_DIR / "ownership.csv.gz",
    "filings": DATA_DIR / "filings.csv.gz",
    "reports": DATA_DIR / "reports.csv.gz",
    "monthly": DATA_DIR / "monthly_prices.csv.gz",
    "monthly_closes": DATA_DIR / "monthly_closes.csv.gz",
    "breadth": DATA_DIR / "breadth.csv",
    "commodities": DATA_DIR / "commodities.csv",
    "fund_list": DATA_DIR / "funds.csv",
    "fund_holdings": DATA_DIR / "fund_holdings.csv",
    "fund_monthly": DATA_DIR / "fund_monthly.csv",
    "new_listings": DATA_DIR / "new_listings.csv",
    "coming_listings": DATA_DIR / "coming_listings.csv",
    "volume": DATA_DIR / "volume.csv",
    "estimates": DATA_DIR / "estimates.csv",
    "forecast_changes": DATA_DIR / "forecast_changes.csv",
    "about": DATA_DIR / "about.csv",
    "price_returns": DATA_DIR / "price_returns.csv",
    "dividends": DATA_DIR / "dividends.csv",
    "splits": DATA_DIR / "splits.csv",
    "calls": DATA_DIR / "calls.csv",
    "actions": DATA_DIR / "actions.csv",
    "pulse_filings": DATA_DIR / "pulse_filings.csv.gz",
    "pulse_trades": DATA_DIR / "pulse_trades.csv.gz",
    "foreign_flows": DATA_DIR / "foreign_flows.csv",
    "world_events": DATA_DIR / "world_events.csv",
    "universe": DATA_DIR.parent / "tickers.csv",
}
COMMON = ("commodities",)  # the same for every country
DATED = ("prices", "funds", "monthly", "monthly_closes", "breadth", "commodities", "fund_monthly")
EMPTY = {
    "trades": ownership.TRADE_COLUMNS, "owners": ownership.HOLDER_COLUMNS,
    "holders": ["ticker", "group", "holder", "role", "reported", "shares", "share", "change"], "ownership": ["ticker", "quarter", "insiders", "institutions", "institutionCount"],
}


def _place(name, country):
    """Where a country keeps a file. Every country has the same names inside its own folder."""
    path = SOURCES[name]
    return path if country is countries.US or name in COMMON else DATA_DIR / country.folder / path.name


_looked = {}  # when each file was last looked at, and what was found


def modified(name, country=None):
    """When a file last changed, or 0 if there is none. A page asks this hundreds of times, so an answer counts for a second."""
    path, now = _place(name, country or country_choice.current()), time.monotonic()
    looked = _looked.get(path)
    if looked is None or now - looked[0] > 1:
        looked = _looked[path] = now, path.stat().st_mtime_ns if path.exists() else 0
    return looked[1]


def benchmark():
    """The fund that stands for the whole market in the visitor's country."""
    return country_choice.current().benchmark


def shared(max_entries, spinner=False):
    """Caches a table once for every visitor, where st.cache_data would unpack a copy of it for every use.

    With 5,000 stocks those copies took over a hundred megabytes and most of a second per page. Each caller gets a
    shallow copy instead. pandas copies on write, so adding a column or changing a value never reaches the cached table.
    """
    def wrap(build):
        kept = st.cache_resource(show_spinner=spinner, max_entries=max_entries)(build)

        @functools.wraps(build)
        def read(*key):
            return kept(*key).copy(deep=False)
        return read
    return wrap


# The file's modified time is part of the cache key, so refreshed data is picked up at once.
@shared(max_entries=len(SOURCES) * len(countries.COUNTRIES))
def _read(name, modified, code):
    if not modified:
        return pd.DataFrame(columns=EMPTY.get(name, []))
    path = _place(name, countries.named(code))
    if name in DATED:
        # copy() joins the thousands of columns into one block, which makes the math on them many times faster
        return pd.read_csv(path, index_col="date", parse_dates=["date"]).sort_index().copy()
    return pd.read_csv(path, keep_default_na=False, na_values=[""],
                       comment="#" if name == "universe" else None)


def load(name, country=None):
    """A saved table of the visitor's country, or of the given one."""
    country = country or country_choice.current()
    return _read(name, modified(name, country), country.code)


def _with_market_name(monthly, country):
    """relative_returns.py finds the market's column by one name, whichever fund it is."""
    return monthly.rename(columns={country.benchmark: relative.BENCHMARK})


@shared(max_entries=len(countries.COUNTRIES), spinner="Measuring every stock")
def _table(modified, today, code):
    country = countries.named(code)
    read = functools.partial(load, country=country)
    stocks, prices, long_term = read("stocks"), read("prices"), read("long_term")
    funds, monthly, flags = read("funds"), read("monthly"), read("flags")
    monthly = _with_market_name(monthly, country)
    sectors = stocks.set_index("ticker")["sector"]
    market = funds[country.benchmark] if country.benchmark in funds else pd.Series(dtype=float)
    listed = small_companies(country)
    core = [ticker for ticker in prices if ticker not in listed]
    measured = signals.add_sector_gap(signals.measure(prices, market, core), sectors, core)
    against, _ = relative.against_market(prices, monthly, market)
    # Returns up to a year are the same numbers in both tables, so only the new columns are added.
    measured = measured.join(against[[column for column in against if column not in measured]])
    measured = measured.join(relative.steadiness(prices, monthly, market))
    volume, universe = read("volume"), read("universe")
    if len(volume):
        measured = measured.join(volume.set_index("ticker").drop(columns=["date", "daysMeasured"], errors="ignore"))
    if "source" in universe:  # which indexes a stock belongs to, such as "S&P 500; Dow 30"
        measured = measured.join(universe.drop_duplicates("ticker").set_index("ticker")["source"].rename("indexes"))
    if len(monthly):
        measured = measured.join(signals.over_old_high(monthly, prices.ffill().iloc[-1]))
    if len(changes := read("forecast_changes")):
        measured = measured.join(forecast_changes.measure(changes, stocks.set_index("ticker")["price"], today))
    if "lastEarnings" in stocks:
        measured["returnSinceResults"] = signals.return_since(prices, stocks.set_index("ticker")["lastEarnings"])
    trades, owners = read("trades"), read("owners")
    out = scans.build_table(
        stocks, measured,
        long_term.set_index("ticker") if len(long_term) else pd.DataFrame(),
        flags.set_index("ticker") if len(flags) else pd.DataFrame(),
        ownership.insider_summary(trades, today - pd.Timedelta(days=INSIDER_DAYS)) if len(trades) else pd.DataFrame(),
        ownership.institution_changes(owners) if len(owners) else pd.DataFrame(),
        today,
    )
    memory.give_back()  # the averages of 5,000 price histories are no longer needed
    return out


@shared(max_entries=len(countries.COUNTRIES))
def _fund_rows(modified, code):
    """What prices alone say about each fund, in the columns of the scan table."""
    country = countries.named(code)
    prices, monthly, listed = load("funds", country), load("fund_monthly", country), load("fund_list", country)
    names = indian_markets.FUNDS if country is countries.INDIA else dict(zip(listed.get("ticker", []), listed.get("name", [])))
    if country.benchmark not in prices or not names:
        return pd.DataFrame()
    if monthly.empty:  # a country without a fund list keeps its market fund beside the stocks
        monthly = load("monthly", country).reindex(columns=prices.columns)
    market = prices[country.benchmark]
    monthly = monthly.assign(**{relative.BENCHMARK: monthly[country.benchmark]})
    # Strength is a rank among the stocks, so a fund has none.
    measured = signals.measure(prices, market).drop(columns="strength")
    for more in (relative.against_market(prices, monthly, market)[0], relative.steadiness(prices, monthly, market)):
        measured = measured.join(more[[column for column in more if column not in measured]])
    return measured.assign(ticker=measured.index, company=measured.index.map(names), sector="Fund")


def rows_of(tickers):
    """The scan table's rows for these tickers, in their order. A fund has only the figures that come from its prices,
    and a ticker that isn't known here has none."""
    stocks = scan_table()
    funds = _fund_rows(tuple(modified(name) for name in ("funds", "fund_monthly", "fund_list", "monthly")), country_choice.current().code)
    out = stocks.reindex(tickers)
    held = [ticker for ticker in tickers if ticker in funds.index and ticker not in stocks.index]
    for column in funds.columns.intersection(out.columns) if held else []:
        out[column] = out[column].where(~out.index.isin(held), funds[column].reindex(out.index))
    return out.assign(ticker=out.index)


@st.cache_data(show_spinner=False)
def _race(modified, code):
    """The dates and the market fund's return for each period, the fall it went through, and how often leaders led again."""
    country = countries.named(code)
    funds, monthly = load("funds", country), _with_market_name(load("monthly", country), country)
    market = funds[country.benchmark] if country.benchmark in funds else pd.Series(dtype=float)
    _, spans = relative.against_market(load("prices", country), monthly, market)
    repeats = {key: relative.repeat_rate(monthly, period.months) for key, period in relative.PERIODS.items()}
    # Plain tuples, because saved classes stop matching when the code is reloaded after a deploy.
    fall = relative.market_fall(market)
    return ({key: tuple(span) for key, span in spans.items()}, tuple(fall) if fall else None,
            {key: tuple(rate) for key, rate in repeats.items() if rate})


def market_race():
    spans, fall, repeats = _race(tuple(modified(name) for name in ("prices", "funds", "monthly")), country_choice.current().code)
    return (
        {key: relative.Span(*span) for key, span in spans.items()}, relative.Span(*fall) if fall else None,
        {key: relative.Repeat(*rate) for key, rate in repeats.items()},
    )


def _today():
    return pd.Timestamp.now(tz=country_choice.current().zone).tz_localize(None).normalize()


def scan_table():
    """One row per stock with every metric the scans can use."""
    return _table(tuple(modified(name) for name in SOURCES), _today(), country_choice.current().code)


def core_table():
    """The scan table with only the index members and most-traded stocks, for figures about the market as a whole."""
    table = scan_table()
    return table[in_core(table)]


@shared(max_entries=len(countries.COUNTRIES))
def _matches(modified, today, code):
    ready = library.for_country(countries.named(code))
    return scans.match_all(_table(modified, today, code), {key: ready[key] for key in library.LISTED})


@shared(max_entries=len(countries.COUNTRIES))
def _scored(modified, code, _stocks):
    return engine.offherd_score(_stocks)


def offherd_scores(stocks):
    """Every stock of the visitor's country with its BullKnight score, best first. stocks is the table that app.py loads."""
    return _scored(tuple(modified(name) for name in ("stocks", "universe", "prices")), country_choice.current().code, stocks)


@st.cache_data(show_spinner=False)
def _measurable(modified, today, code):
    return scans.measurable(_table(modified, today, code))


def scan_matches():
    """True where a stock is on a screen, with a column for each screen that the pages list."""
    return _matches(tuple(modified(name) for name in SOURCES), _today(), country_choice.current().code)


@st.cache_resource(show_spinner=False, max_entries=FILES)
def _kept_bars(name):
    return background.Kept(lambda: price_bars.download(price_bars.RELEASE + name), every=BARS_EVERY, start=lambda: price_bars.downloaded(name))


def _downloaded_bars(name):
    """One copy serves every visitor. Newer bars arrive in the background, so only the first use of a file waits."""
    path = _kept_bars(name).current()
    if path is None:
        raise ConnectionError(f"Could not download {name}")
    return path


_downloaded_bars.clear = _kept_bars.clear


# Kept only briefly, so that a newer download, or one after a failure, is noticed soon.
@st.cache_resource(show_spinner="Loading price bars", ttl="5m", max_entries=FILES)
def _bars_file(local):
    try:
        downloaded = _downloaded_bars(local.name)
    except ConnectionError:
        downloaded = None
    # The small copy never competes with a full one: a single currency with a newer day would make it win
    return price_bars.newest(local, downloaded) or (price_bars.STARTER if local == price_bars.LOCAL_FILE else None)


@st.cache_data(show_spinner=False, max_entries=80)
def _bars(ticker, path, modified=0, zone=price_bars.NEW_YORK):
    return price_bars.read(path, ticker, zone)


def bars_version():
    """Changes when newer daily bars arrive. Part of the key of whatever is worked out from them and cached."""
    country = country_choice.current()
    return str(_bars_file(price_bars.LOCAL_FILE if country is countries.US else price_bars.of_country(price_bars.LOCAL_FILE, country.folder)))


def load_bars(ticker, within_day=False):
    """Every daily bar on file for one symbol, or 60 days of 15-minute ones. Empty if there are none."""
    local = price_bars.LOCAL_INTRADAY if within_day else price_bars.LOCAL_FILE
    country = countries.INDIA if ticker in indian_markets.NAMES else countries.of(ticker)
    if country is not countries.US:
        local = price_bars.of_country(local, country.folder)
    elif ticker in small_companies(country):
        local = price_bars.part_of(local, ticker)
    path = _file(local)
    return _bars(ticker, str(path), Path(path).stat().st_mtime_ns, country.zone) if path else pd.DataFrame()


@st.cache_data(show_spinner=False)
def _outside_core(modified, code):
    universe = load("universe", countries.named(code))
    return frozenset(universe.loc[universe["source"] == LISTED, "ticker"]) if "source" in universe else frozenset()


def small_companies(country):
    """Tickers outside the core, which have files of their own. India's list has no such part."""
    return _outside_core(modified("universe", country), country.code)


def _file(local):
    """The newest copy of a file that GitHub publishes, or None."""
    path = _bars_file(local)
    if path and not Path(path).exists():  # another copy of the app, or the system, has cleaned up the download
        _downloaded_bars.clear()
        _bars_file.clear()
        path = _bars_file(local)
    return path


@st.cache_data(show_spinner=False, max_entries=300)
def _periods(ticker, path, modified):
    return pd.read_parquet(path, filters=[("ticker", "==", ticker)]).reset_index(drop=True)


def _statements_file(ticker):
    country = countries.of(ticker)
    path = STATEMENTS_FILE.parent / country.folder / STATEMENTS_FILE.name
    if country is countries.US and ticker in small_companies(country):
        path = _file(price_bars.LOCAL_STATEMENTS)
    return path if path and Path(path).exists() else None


def load_periods(ticker):
    """One company's filed statements, a row per year and quarter. Empty for a fund, an index and about 20 stocks."""
    path = _statements_file(ticker)
    return _periods(ticker, str(path), Path(path).stat().st_mtime_ns) if path else pd.DataFrame()


def statements_version(tickers):
    """Changes when newer statements of any of these companies arrive. For the key of what is worked out from them."""
    paths = dict.fromkeys(_statements_file(ticker) for ticker in tickers)
    return tuple((str(path), Path(path).stat().st_mtime_ns) for path in paths if path)


def past_owners(ticker):
    """(institutions by quarter, largest holders by quarter) from the SEC's 13F reports, or (None, None).

    Only this company's rows are read, so the files take no memory."""
    paths = [DATA_DIR / f"ownership_{name}.parquet" for name in ("history", "holders")]
    if countries.of(ticker) is not countries.US or not all(path.exists() for path in paths):
        return None, None
    return tuple(pd.read_parquet(path, filters=[("ticker", "==", ticker)]) for path in paths)


def _row_of(name, ticker):
    """A stock's row in a file with one row per stock, or None."""
    table = load(name)
    found = table[table["ticker"].eq(ticker)] if "ticker" in table else table
    return found.iloc[0] if len(found) else None


def estimates_of(ticker):
    return _row_of("estimates", ticker)


def about_company(ticker):
    """What Wikipedia says about a company, with title, text and url, or None."""
    row = _row_of("about", ticker)
    return None if row is None else row.to_dict()


def price_only(ticker):
    return _row_of("price_returns", ticker)


@st.cache_resource(show_spinner=False)
def _kept_news():
    return background.Kept(
        lambda: company_news.newest(company_news.read_local(), company_news.read_remote()), every=NEWS_EVERY, start=company_news.read_local)


def _news():
    """The saved copy at first, and the newest one as soon as it has arrived in the background."""
    return _kept_news().current() or {"news": {}}


def news_of(ticker):
    """A company's saved headlines, newest first."""
    return _news()["news"].get(ticker, [])


def news_about(tickers, now, count, besides=(), days=3):
    """The newest headlines about any of these stocks, as (ticker, headline) pairs, without the stories in besides."""
    return company_news.across(_news()["news"], tickers, int(now.timestamp()), count, days, besides)


# ---------------------------------------------------------------- moving between pages


def keep_pages(pages):
    """app.py calls this on every run, so that a tool can open another one by name."""
    st.session_state["tool_pages"] = pages


def link_to(name, label, icon=None, **params):
    """A link to another tool with something already filled in. Draws nothing if that page isn't there."""
    page = st.session_state.get("tool_pages", {}).get(name)
    if page:
        st.page_link(page, label=label, icon=icon, query_params=params)


# ---------------------------------------------------------------- shared drawing


def page_tabs(current, tabs):
    """Links between pages that belong together, drawn as tabs. tabs maps a page in app.py to (its label, what goes into its address)."""
    pages = st.session_state.get("tool_pages", {})
    if not pages:
        return
    with st.container(key="page_tabs", horizontal=True):
        for name, (label, params) in tabs.items():
            with st.container(key=f"page_tab_{'open' if name == current else 'other'}", width="content"):
                st.page_link(pages[name], label=label, query_params=params or None)


def page_title(title, lead):
    st.html(f'<h1 class="page-title">{html.escape(title)}</h1><p class="page-lead">{html.escape(lead)}</p>')


def missing(script):
    st.info(f"**This data hasn't been collected yet.** Run `python {script}` to create it.", icon=":material/download:")


def number_format(unit):
    """How a table writes a metric. _styled writes crores instead, because a format can't group digits the Indian way."""
    return {
        scans.PERCENT: "%.1f%%", scans.TIMES: "%.2fx", scans.BILLIONS: "$%,.2fB", "$M": "$%,.1fM",
        scans.DAYS: "%.0f", scans.COUNT: "%.0f", scans.LINK: "%.2f",
    }.get(unit, "%,.1f")


def metric_columns(table, names):
    """Values as people write them, with a column format for each."""
    values = {name: scans.in_units(table, name).to_numpy() for name in names}
    config = {
        name: st.column_config.NumberColumn(format=number_format(scans.FIELDS[name].unit), help=words(scans.FIELDS[name].about))
        for name in names
    }
    if country_choice.current() is countries.US:
        return values, config
    for name in names:
        if scans.FIELDS[name].unit == scans.BILLIONS:
            config[name] = st.column_config.Column(help=config[name]["help"])
    return tuple({words(name): column for name, column in part.items()} for part in (values, config))


def words(text):
    """One of the app's texts, or a metric's name, as it reads in the visitor's country. countries.py has the differences."""
    return countries.words(text, country_choice.current())


def explain(names, title="What these words mean", others=()):
    """blocks.words for metrics, by name. others are pairs of a term and its meaning that come first."""
    blocks.words([*others, *((words(name), words(blocks.explain(name))) for name in names)], title)


def unit_name(unit):
    """A metric's unit as the list of metrics shows it."""
    if unit == scans.BILLIONS and country_choice.current() is not countries.US:
        return "₹ crore"
    return unit or "number"


def metrics():
    """Names of the metrics that at least one stock of the visitor's country has."""
    return list(scans.FIELDS) if country_choice.current() is countries.US else _measurable(
        tuple(modified(name) for name in SOURCES), _today(), country_choice.current().code)


@functools.lru_cache(maxsize=None)
def _needs(key):
    """Names of the metrics that a ready-made screen is made of."""
    scan = scans.SCANS[key]
    return {*scans.metrics_in(scan.query), *scan.columns}


def screens():
    """The ready-made screens that the pages list, by key."""
    known = every_screen()
    return {key: known[key] for key in library.LISTED if key in known}


def every_screen():
    """All ready-made screens for the visitor's country, without those that need a figure nobody has there. Includes the
    retired ones, which only saved screens and old links open."""
    country = country_choice.current()
    if country is countries.US:
        return scans.SCANS
    known = set(metrics())
    return {key: scan for key, scan in library.for_country(country).items() if known.issuperset(_needs(key))}


def _styled(shown, names):
    """The same table with its amounts written the Indian way, as in ₹15,12,345 cr. None if it has none, as in the USA."""
    country = country_choice.current()
    crores = [words(name) for name in names if scans.FIELDS[name].unit == scans.BILLIONS]
    if country is countries.US or not crores:
        return None
    shown = shown.assign(Ticker=shown["Ticker"].map(countries.short))
    return shown.style.format({name: lambda value: "n/a" if pd.isna(value) else f"₹{countries.grouped(value, 0, country)} cr" for name in crores})


def _own_columns(table, columns):
    """Columns that aren't metrics, from a title to (values, format). The format may be a whole column config."""
    values, config = {}, {}
    for title, (column, pattern) in (columns or {}).items():
        values[title] = column.reindex(table.index).to_numpy()
        config[title] = st.column_config.NumberColumn(format=pattern) if isinstance(pattern, str) else pattern
    return values, config


def stock_table(table, names, key, height=None, extra=None, lead=None):
    """A clickable table of stocks with the chosen metrics. extra adds columns at the end and lead right after the
    company's name. Both map a title to (values, format)."""
    values, config = metric_columns(table, names)
    first, first_config = _own_columns(table, lead)
    last, last_config = _own_columns(table, extra)
    shown = pd.DataFrame({
        "Ticker": table["ticker"].to_numpy(), "Company": table["company"].to_numpy(), **first,
        "Sector": table["sector"].to_numpy(), **values, **last,
    })
    config |= {**first_config, **last_config, "Ticker": st.column_config.TextColumn(width=70), "Company": st.column_config.TextColumn(width=190),
               "Sector": st.column_config.TextColumn(width=150)}
    stock_view.draw_clickable(
        shown, key, _styled(shown, names), column_config=config, row_height=36, placeholder="n/a",
        height=height or 36 * (min(len(shown), 15) + 1) + 3,
    )
    return shown


def small_charts(prices, tickers):
    """A year of candles for each ticker, as pictures for an ImageColumn."""
    dark = st.context.theme.type == "dark"
    return small_candles.pictures(prices, tickers, chart_tool.UP[dark], chart_tool.DOWN[dark], small_candles.NARROW_STEP if tables.on_phone() else small_candles.STEP)


def chart_table(table, names, key, prices, lead=None):
    """Like stock_table, with a small chart of the past year for each stock. Returns the rows without the charts."""
    values, config = metric_columns(table, names)
    first, first_config = _own_columns(table, lead)
    charts = small_charts(prices, table.index[:MOST_CHARTS])
    shown = pd.DataFrame({
        "Ticker": table["ticker"].to_numpy(), "Company": table["company"].to_numpy(), **first, **values,
    })
    config |= {**first_config, "Ticker": st.column_config.TextColumn(width=70), "Company": st.column_config.TextColumn(width=190),
               "Past year": st.column_config.ImageColumn(width=230 if tables.on_phone() else 400, help="A candle a week, made of closing prices with dividends included. Each chart has its own scale. Open a stock for its full chart.")}
    order = ["Ticker", "Past year", *shown.columns[1:]] if tables.on_phone() else None  # the charts are what this tab is for
    stock_view.draw_clickable(
        shown.assign(**{"Past year": [charts.get(ticker) for ticker in table.index]}), key, column_config=config, column_order=order, row_height=52, placeholder="n/a",
        height=52 * min(len(shown), 10) + 39,
    )
    if len(table) > MOST_CHARTS:
        st.caption(f"The first {MOST_CHARTS:,} stocks have a chart. Filter the list to see others.")
    return shown


@st.cache_resource(show_spinner=False, max_entries=len(countries.COUNTRIES))
def _labels(modified, code):
    stocks = load("stocks", countries.named(code)).sort_values("ticker")
    return {ticker: f"{countries.short(ticker)}, {company}" for ticker, company in zip(stocks["ticker"], stocks["company"])}


def name_of():
    """For search boxes: what they show for a ticker, such as "NKE, Nike". Every visitor's boxes point to the same few
    thousand texts, because Streamlit keeps the choices of each box for as long as a visit lasts."""
    labels = _labels(modified("stocks"), country_choice.current().code)  # looked up once, since a box asks for thousands
    return lambda ticker: labels.get(ticker, ticker)


def plain_layout(figure, colors, height, top=12):
    figure.update_xaxes(showgrid=False, title=None)
    figure.update_yaxes(gridcolor=colors["line"], zeroline=False, title=None, nticks=5)
    figure.update_layout(
        height=height, hovermode="x unified", margin={"t": top, "b": 10, "l": 10, "r": 10},
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom"},
    )
    return figure

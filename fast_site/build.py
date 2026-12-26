"""Writes every page as finished files that any plain web host can serve. No server has to run for them.

    python fast_site/build.py --out /tmp/site                             Home and every company with full price history
    python fast_site/build.py --out /tmp/site --stocks NKE,AAPL           a few, for a quick look
    python fast_site/build.py --out /tmp/site --base /Automated-Investment-Screener    for an address with a folder in it

It runs the site's own app.py with page_writer.py in place of Streamlit, so both sites show the same words and figures.
Pages that aren't built yet are links to the Streamlit site (LIVE).

What a visitor gets: one HTML file with its styles inside, then site.js, then the chart and the prices behind it.
"""

import argparse
import base64
import html
import json
import os
import multiprocessing
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, NamedTuple
from urllib.parse import quote

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]

import page_writer  # noqa: E402
import writing  # noqa: E402  first, as it puts page_writer in place of Streamlit

import account  # noqa: E402
import browser_python  # noqa: E402
import chart_symbols  # noqa: E402
import chart_tool  # noqa: E402
import countries  # noqa: E402
import country_choice  # noqa: E402
import indian_market_view  # noqa: E402
import company_page  # noqa: E402
import engine  # noqa: E402
import fundamentals  # noqa: E402
import landing_view  # noqa: E402
import look  # noqa: E402
import market_explorer  # noqa: E402
import pages  # noqa: E402
import price_bars  # noqa: E402
import privacy_view  # noqa: E402
import site_chart  # noqa: E402
import tool_data  # noqa: E402
import visits  # noqa: E402
from writing import ASSETS, DARK, LIGHT, LIVE, PAIRS, Site, chart_part, file_name, named_by_content, save, save_part, with_addresses, with_pairs  # noqa: E402

RECENT_YEARS = 3
TITLES = {}  # by the name in a page's address, its name in app.py
WITHOUT_PRICES = ("names", "_labels", "_bars", "_figures", "_follow_prices")  # what writing.charts_without_prices() replaces in site_chart.py
pd.set_option("mode.string_storage", "python")  # the browser has no pyarrow, and it opens the same tables
page_writer.BUTTONS = {
    "portfolio_open": "/portfolio", "strategies_open": "/strategies", "preset_open_": "/strategies", "flags_open": "/strategies?tab=Red flags", "backtest_open": "/backtest",
    "Back to": "/", "peer_": "", "watch_": "#watch",
}


def drawn_apart(draw):
    """What draw() writes, without putting it on the page."""
    place, page = page_writer.Element("div"), page_writer.PAGE
    controls, page.controls = page.controls, {}  # the same ones can be on the page already
    with place:
        draw()
    page.controls = controls
    return place


def first_of(element, kind):
    """The first element of a kind, such as a column."""
    if isinstance(element, str):
        return None
    if element.attributes.get("data-testid") == kind:
        return element
    return next((found for part in element.inside if (found := first_of(part, kind))), None)


# ---------------------------------------------------------------- what a click changes on a stock's page

_ratio_grid, _draw_peers = company_page.ratio_grid, company_page.draw_peers


def ratio_grid(row, extra):
    """The key numbers, and a hidden copy of every other one that a visitor can add."""
    _ratio_grid(row, [])
    usual = page_writer.PAGE.open[-1].inside[-1].html().count("<li>")
    names = [name for name in tool_data.metrics() if name not in company_page.SHOWN]
    lines = re.findall(r"<li>.*?</li>", drawn_apart(lambda: _ratio_grid(row, names)).html(), re.S)[usual:]
    page_writer.add(f'<template id="more-numbers">{"".join(lines)}</template>')


def draw_peers(ticker, table, rivals):
    _draw_peers(ticker, table, rivals)
    state = page_writer.PAGE.state
    if "co_all_peers" in "".join(part.html() for part in page_writer.PAGE.open[-1].inside[-1:]).replace("-", "_"):
        state["co_all_peers"] = True
        everyone = drawn_apart(lambda: _draw_peers(ticker, table, rivals)).html()
        state["co_all_peers"] = False
        save(f"peers/{file_name(ticker)}.html", with_addresses(re.search(r'<div class="co-table co-peers">.*?</table></div>', everyone, re.S)[0]))


company_page.ratio_grid, company_page.draw_peers = ratio_grid, draw_peers


# ---------------------------------------------------------------- the frame around a page

FONTS = """@font-face {{font-family: Inter; font-weight: 400 700; font-display: swap; src: url({inter}) format("woff2");}}
@font-face {{font-family: "Bricolage Grotesque"; font-weight: 500 800; font-display: swap; src: url({bricolage}) format("woff2");}}
@font-face {{font-family: "Material Symbols Rounded"; font-display: block; src: url({icons}) format("woff2");}}"""


def _variables(colors, dark):
    names = {f"--c-{name.replace('_', '-')}": value for name, value in colors.items()}
    names |= {f"--p-{light[1:]}": pair if dark else light for light, pair in PAIRS.items()}
    names |= {"--st-font": 'Inter, sans-serif', "--st-text-color": colors["ink"], "--st-background-color": colors["surface"], "--st-secondary-background-color": colors["hover"],
              "--st-border-color": colors["line"], "--st-primary-color": colors["accent"]}
    return "".join(f"{name}: {value}; " for name, value in names.items())


def _logo_address(colors):
    return "data:image/svg+xml;base64," + base64.b64encode(writing.real_logo(colors).encode()).decode()


def smaller(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.sub(r"\s*([{};])\s*", r"\1", re.sub(r"\s+", " ", css)).strip()


def styles_of(styles):
    """Everything the page's styles say, once."""
    light, dark = ({**writing.real_colors(is_dark), "hover": hover} for is_dark, hover in ((False, "#f4f7f5"), (True, "#212427")))  # hover is secondaryBackgroundColor in config.toml
    start = f":root {{color-scheme: light dark; {_variables(light, False)}}} @media (prefers-color-scheme: dark) {{:root {{{_variables(dark, True)}}} .st-key-logo a::before {{background-image: url('{_logo_address(DARK)}') !important;}}}}"
    return smaller("\n".join([start, FONTS.format(**ASSETS["fonts"]), (HERE / "site.css").read_text(), *map(with_pairs, dict.fromkeys(styles))]))


def framed(body, styles, title, about, scripts=""):
    """A whole file around what stands on the screen."""
    settings = page_writer.as_json({"base": Site.base, "root": Site.root, "countries": Site.countries, "live": LIVE, **ASSETS["parts"]})
    return f"""<!doctype html>
<html lang="en" data-testid="stMain" data-country="{Site.country.code}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(about, quote=True)}"><meta name="robots" content="noindex">
<link rel="icon" href="{ASSETS["icon"]}"><link rel="preload" href="{ASSETS["fonts"]["inter"]}" as="font" type="font/woff2" crossorigin>
<style>{styles_of(styles)}</style>
<script>window.offherdSite = {settings}</script>{scripts}<script src="{ASSETS["site"]}" type="module"></script>
<script type="speculationrules">{{"prefetch": [{{"where": {{"href_matches": "{Site.root}/*"}}, "eagerness": "moderate"}}]}}</script></head>
<body class="stApp"><main class="block-container" data-testid="stMainBlockContainer">{body}</main></body></html>"""


def whole(page, title, about, scripts=""):
    return framed(with_addresses(with_pairs(page.html())), page.styles, title, about, scripts)


def in_country_of_last_pick():
    """Home of the USA is the site's own address, so a visitor who picked India the last time goes on to India's."""
    if Site.country is not countries.US:
        return ""
    return f"<script>{{const last = document.cookie.match(/offherd_country=(\\w+)/)?.[1], asked = new URLSearchParams(location.search).get('country'), to = {page_writer.as_json(Site.countries)}[asked ?? last]; if (to) location.replace(to + '/');}}</script>"


def changing(shown, styles, start):
    """A page whose lower part changes with every press. start is what page.js has to know of it."""
    words = lambda name, usual: html.unescape(re.sub(r"<[^>]+>", "", found[1])).strip() if (found := re.search(rf'class="{name}"[^>]*>(.*?)</', shown.html, re.S)) else usual
    title = words("page-title", shown.title)
    data = page_writer.as_json(start).replace("</", "<\\/")
    path = start["address"].strip("/")
    others = page_writer.as_json([place.removeprefix(f"{path}/") for place in writing.PLACES.values() if place.startswith(f"{path}/")])
    # An address with a question mark, as from an old link, goes to its finished file. Without one, page.js draws what it asks for
    hidden = f"""<script>if (location.search) {{
const params = new URLSearchParams(location.search), other = {page_writer.as_json(Site.countries)}[params.get("country")];
params.delete("country");
if (other !== undefined && other !== "{Site.base}") location.replace(other + "/{path}" + (params.size ? "?" + params : ""));
document.documentElement.toggleAttribute("data-waiting", true);
const word = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""), sorted = (parts) => parts.sort().join("/");
const asked = sorted([...new URLSearchParams(location.search)].map((part) => part.map(word).join("-"))), file = {others}.find((name) => sorted(name.split("/")) === asked);
if (file) location.replace("{Site.base}/{path}/" + file + location.hash);
}}</script>"""
    body = f'<div class="stVerticalBlock" data-testid="stVerticalBlock">{shown.top}<div class="stVerticalBlock" data-testid="stVerticalBlock" id="page">{shown.html}</div></div>'
    return framed(with_addresses(with_pairs(body)), styles, f"{title}: BullKnight", words("page-lead", f"{title} on BullKnight."), f"<script>window.offherdPage = {data}</script>{hidden}")


def draw(path, params=None, **state):
    """Runs the app for one address and gives the finished page."""
    page = page_writer.new_page(path, params)
    page.state.update(came_from=("Home", {}), **state)
    exec(visits.APP, {"__name__": "__main__", "__file__": str(ROOT / "app.py")})
    return page


# ---------------------------------------------------------------- the pages

class Explorer(NamedTuple):
    """The markets on Home: what draws them, and where it keeps the open tab and the market that was picked."""
    draw: Callable
    tabs: dict
    markets: Callable  # the markets of one group
    tab: str
    pick: str


EXPLORERS = {
    "us": Explorer(market_explorer.draw, market_explorer.TABS, market_explorer.market_groups.markets, "home_tab", "home_pick"),
    "in": Explorer(indian_market_view.draw_explorer, indian_market_view.TABS, lambda group: indian_market_view.GROUPS[group].markets, "home_in_tab", "home_in_pick"),
}


def build_home():
    page, explorer = draw(""), EXPLORERS[Site.country.code]
    colors = look.colors(False)
    tabs, picks, choices = {}, {}, None

    def chart_of(tab, pick=None):
        nonlocal choices
        shown = page_writer.new_page("")
        shown.state.update({explorer.tab: tab, explorer.pick: pick})
        explorer.draw("home", colors, height=landing_view.CHART_HEIGHT)
        data = next((data for name, _, data in shown.parts if name == "offherd_chart"), None)
        if data is None:
            return shown, None
        part = chart_part(data)
        choices = part["options"].pop("choices")
        return shown, part

    for tab, about in explorer.tabs.items():
        shown, chart = chart_of(tab)
        tabs[tab] = {"html": with_pairs(first_of(shown.body, "stColumn").inside[0].html()), "chart": chart}
        for group in about.groups:
            for market in explorer.markets(group):
                _, alone = chart_of(tab, market.symbol)
                if alone:
                    picks[market.symbol] = {"tab": tab, "chart": alone}
    save("explorer.json", page_writer.as_json({"tabs": tabs, "picks": picks, "choices": choices}))
    save("index.html", whole(page, "BullKnight: guard your money", f"Prices, screeners and plain explanations for {Site.country.people} stocks.", in_country_of_last_pick()))
    return sorted({*picks, *(symbol for tab in tabs.values() for symbol in [tab["chart"]["symbol"], *tab["chart"]["compare"]])})


def build_stock(ticker):
    page = draw("stock", {"stock": ticker})
    company = tool_data.scan_table().at[ticker, "company"]
    save(f"stock/{ticker}.html", whole(
        page, f"{company} ({ticker}): price, figures and red flags", f"{company}: what looks good, what to watch, analyst estimates, statements, owners and a chart with its full price history.", f'<script src="{ASSETS["company"]}" defer></script>',
    ))


def build_account():
    """The page for a visitor who is signed out, and in a template what one who is signed in sees. account.js picks."""
    out = draw("account")
    page_writer.st.user = {"is_logged_in": True, "name": "-", "email": "+"}
    signed_in = writing.below_the_bar(draw("account"))
    page_writer.st.user = {}
    for name, value in (("name", "-"), ("email", "+")):  # account.js fills these in
        signed_in, count = re.subn(rf'<p class="block-note">(<b>\w+</b><br>){re.escape(value)}</p>', rf'<p class="block-note" data-about="{name}">\1<span></span></p>', signed_in)
        if count != 1:
            raise RuntimeError("The signed-in Account page looks different now")
    body, below = out.html(), writing.below_the_bar(out)
    if below not in body:
        raise RuntimeError("The Account page has no lower part")
    body = body.replace(below, f'<div class="stVerticalBlock" data-testid="stVerticalBlock" id="page">{below}</div><template id="signed-in">{signed_in}</template>')
    hidden = '<script>document.documentElement.toggleAttribute("data-waiting", document.cookie.includes("offherd_signed_in=1"));</script>'
    save("account.html", framed(with_addresses(with_pairs(body)), out.styles, "Account: BullKnight", "Sign in to BullKnight or create an account.", f'{hidden}<script src="{ASSETS["account"]}" type="module"></script>'))


def build_move():
    """Where moved_view.py on the Streamlit site sends visitors with what their browser kept there."""
    out = draw("privacy")
    lower = """<div class="stVerticalBlock st-key-block_move" data-testid="stVerticalBlock"><h1 class="page-title">Bring your lists along</h1>
<p class="page-lead" id="move-text"></p><p><button type="button" class="button" data-testid="stBaseButton-primary" id="move-button">Bring them along</button></p></div>"""
    body = out.html().replace(writing.below_the_bar(out), f'<div class="stVerticalBlock" data-testid="stVerticalBlock" id="page">{lower}</div>')
    save("move.html", framed(with_addresses(with_pairs(body)), out.styles, "Bring your lists along: BullKnight", "Your portfolio and watchlist from the earlier address.", f'<script src="{ASSETS["move"]}" type="module"></script>'))


def build_prices(symbol):
    """One file with a symbol's daily bars, its newest 15-minute ones and, for a company, its results over time."""
    daily, within = tool_data.load_bars(symbol), tool_data.load_bars(symbol, within_day=True)
    if daily.empty:
        return
    figures = site_chart._figures(symbol, daily)
    # A chart opens on a year or less, so the older days come in a file of their own once it is on the screen
    recent = daily[daily.index > daily.index[-1] - pd.DateOffset(years=RECENT_YEARS)]
    older = daily.iloc[:len(daily) - len(recent)]
    save(f"prices/{file_name(symbol)}.json", page_writer.as_json({
        "daily": chart_tool.pack(recent, country=Site.country), "intraday": chart_tool.pack(within, country=Site.country), "figures": figures, "quote": writing.quotes.get(symbol), "older": len(older) > 0,
    }))
    if len(older):
        save(f"prices/{file_name(symbol)}.older.json", page_writer.as_json(chart_tool.pack(older, country=Site.country)))


def build_assets(symbols):
    """The files that pages share. Runs before any page."""
    ASSETS["fonts"] = {name: named_by_content(f"{name}.woff2", (HERE / "fonts" / f"{name}.woff2").read_bytes()) for name in ("inter", "bricolage", "icons")}
    ASSETS["icon"] = named_by_content("icon.png", (ROOT / "tab_icon.png").read_bytes())
    ASSETS["site"] = named_by_content("site.js", (HERE / "site.js").read_text())
    ASSETS["move"] = named_by_content("move.js", (HERE / "move.js").read_text())
    ASSETS["account"] = named_by_content("account.js", (HERE / "account.js").read_text())
    script = re.search(r"<script>(.*)</script>", company_page._SCRIPT, re.S)[1].replace("FINANCIALS", json.dumps(list(company_page.FINANCIALS)))
    # A page that was left and is opened again keeps its place, so only a link to a section moves it
    ASSETS["company"] = named_by_content("company.js", "if (!location.hash) window.offherdStock = document.querySelector('.co-nav a').textContent;\n" + script)
    names = site_chart.names()
    shared = {
        "names": {symbol: names[symbol] for symbol in symbols if symbol in names}, "funds": [*chart_symbols.FUNDS, *chart_symbols.INDEXES], "brand": "BullKnight",
        "light": chart_tool.palette(LIGHT, False), "dark": chart_tool.palette(DARK, True), "lightMany": chart_tool.palette(LIGHT, False, True), "darkMany": chart_tool.palette(DARK, True, True),
        "groups": fundamentals.GROUPS, "measures": {key: measure._asdict() for key, measure in fundamentals.MEASURES.items()},
    }
    code = {name: named_by_content(f"{name}.js", page_writer.COMPONENTS[f"offherd_{name}"]["js"]) for name in ("search", "chart", "market_rows", "ticker_picker")}
    code["picture_reader"] = named_by_content("picture_reader.js", READER_FILES.sub(lambda _: f'const files = () => "{Site.root}/reader/";', page_writer.COMPONENTS["offherd_picture_reader"]["js"]))
    for path in (ROOT / "static" / "picture_reader").rglob("*"):
        if path.is_file():
            save(f"reader/{path.relative_to(ROOT / 'static' / 'picture_reader').as_posix()}", path.read_bytes(), shared=True)
    ASSETS["parts"] = {"code": code, "chartStyles": named_by_content("chart.css", page_writer.COMPONENTS["offherd_chart"]["css"]), "shared": named_by_content("chart.json", page_writer.as_json(shared))}
    ASSETS["parts"] |= {"page": named_by_content("page.js", (HERE / "page.js").read_text()), "runner": named_by_content("runner.js", (HERE / "runner.js").read_text()),
                        "homePortfolio": named_by_content("home_portfolio.js", (HERE / "home_portfolio.js").read_text()), "follow": Site.follows}
    # The search needs every stock's name, and those come with the first page that is drawn
    page_writer.new_page("")
    seen = {}
    page_writer.PART = lambda name, key, data: seen.setdefault(name, data) and None
    page = draw("privacy")
    page_writer.PART = save_part
    TITLES.update({link.url_path: name for name, link in page.state["tool_pages"].items()})
    writing.PAGES.update(TITLES)
    return seen["offherd_search"]


def build_pages(workers, search, only):
    """Every page except Home and the stocks, and what the browser needs to go on with them by itself."""
    buttons, page_writer.BUTTONS = page_writer.BUTTONS, {}  # these pages press their buttons, and don't only link
    first = [f"/{name}" for name in (only or sorted(writing.PAGES - pages.OWN)) if country_choice.has(TITLES[name])]
    for name in tool_data.SOURCES:
        if tool_data.modified(name):
            tool_data.load(name)
    for link in first:  # fills the caches, which the workers then share and which the browser gets as well
        visits.open(link[1:])
    visits.open("portfolio", state={"portfolio_example": True})
    pages.ONLY = only
    before = {name: getattr(site_chart, name) for name in WITHOUT_PRICES}
    writing.charts_without_prices(tool_data._today())
    made = pages.Pages(workers)
    made.find([*first, *(pages.same(f"/charts?symbol={quote(symbol)}") for symbol in sorted(Site.symbols - Site.stocks) if not only)])
    ASSETS["parts"]["search"] = named_by_content("search.json", page_writer.as_json({**search, "built": sorted(Site.stocks), "places": sorted(writing.PLACES.values())}))
    files = browser_python.collect(made.figures)
    folder = f"python/{writing.short_hash(''.join(sorted(files)) + str(sum(map(len, files.values()))))}/"
    for name, data in files.items():
        save(folder + name, data, shared=True)
    ASSETS["parts"] |= {"plotly": named_by_content("plotly.js", browser_python.plotly_js()), "engine": engine.save_all({"folder": f"{Site.root}/{folder}"})}
    count = made.save(changing)
    for link, why in made.failed.items():
        print(f"Not built: {link}, {why}")
    if missing := [link for link in first if link in made.failed]:
        sys.exit(f"Pages without a file: {', '.join(missing)}")
    page_writer.BUTTONS = buttons
    for name, call in before.items():
        setattr(site_chart, name, call)
    print(f"{len(made.found)} addresses with {count} pieces", flush=True)


def _no_download(address):
    raise RuntimeError(f"{address} has to be loaded before the workers start")


def _worker(tickers):
    price_bars.download = _no_download
    failed = []
    for ticker in tickers:
        try:
            build_stock(ticker)
            build_prices(ticker)
        except Exception as error:  # one company with odd figures must not stop the others
            failed.append((ticker, f"{type(error).__name__}: {error}"))
    return failed


READER_FILES = re.compile(r"^const files = .*$", re.M)  # where the reader of screenshots finds its parts on the Streamlit site
OLD_ADDRESS = """<!doctype html><meta charset="utf-8"><title>BullKnight</title><script>
const stock = new URLSearchParams(location.search).get("stock"), places = {countries};
location.replace((/[.]NS$/i.test(stock) && places.in || "{base}") + "/" + (stock ? "stock/" + encodeURIComponent(stock.toUpperCase()) + location.hash : ""));</script>"""


# How long a browser keeps files without asking again, for Cloudflare. A name with a hash in it never holds anything else.
KEEP = """/assets/*
  Cache-Control: public, max-age=31536000, immutable
/python/*
  Cache-Control: public, max-age=31536000, immutable
/pieces/*
  Cache-Control: public, max-age=31536000, immutable
/prices/*
  Cache-Control: public, max-age=600
"""
MOVED = """<!doctype html><meta charset="utf-8"><title>BullKnight</title><script>location.replace("{to}" + (location.search || "{usual}"));</script>"""


def set_host(host, accounts):
    Site.follows, Site.accounts, privacy_view.HOST = host == "cloudflare", accounts, host
    if accounts:
        keys = {"client_id": "-", "client_secret": "-", "server_metadata_url": "-"}  # the real ones are only in the worker
        page_writer.st.secrets = {
            "auth": {"redirect_uri": "-", "cookie_secret": "-", "google": keys, "email": keys},
            "accounts": {"contact": os.environ.get("CONTACT", ""), "delete_client_id": "-", "delete_client_secret": "-"},
        }


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("--out", type=Path, required=True)
    ask.add_argument("--base", default="", help="the folder in the site's address, such as /Automated-Investment-Screener")
    ask.add_argument("--country", default="us", choices=list(countries.COUNTRIES), help="the USA first, as it empties the folder. The others add to it")
    ask.add_argument("--countries", default="us", help="every country that the site will have, such as us,in. The others are links to the Streamlit site")
    ask.add_argument("--stocks", default="", help="tickers with commas between them, or all. Without it, every company in the main price file")
    ask.add_argument("--pages", default="", help="only these of the other pages, such as markets,funds, for a quick look")
    ask.add_argument("--host", default="github", choices=["github", "cloudflare"], help="cloudflare runs worker.js, so pages look for new prices during the day")
    ask.add_argument("--accounts", action="store_true", help="visitors can sign in, which also takes worker.js. CONTACT in the environment is the address that they can write to")
    ask.add_argument("--workers", type=int, default=multiprocessing.cpu_count())
    asked = ask.parse_args()
    started, country = time.time(), countries.named(asked.country)
    top, root = asked.out.resolve(), asked.base.rstrip("/")
    writing.go_to(country, top, root)
    set_host(asked.host, asked.accounts)
    Site.countries = {code: f"{root}/{countries.named(code).folder}".rstrip("/") for code in asked.countries.split(",")}
    if top.exists() and any(top.iterdir()) and not (top / ".nojekyll").exists():
        ask.error(f"{top} holds something else")
    shutil.rmtree(Site.out, ignore_errors=True)
    # Downloads go in a folder of this build's own, as the app tidies up older ones and could remove a file that is still being read
    with tempfile.TemporaryDirectory(prefix="fast-site-") as folder:
        tempfile.tempdir = folder
        build(asked, started)


def price_files():
    """The files of the country's daily bars, 15-minute bars and statements that aren't in the repository."""
    if Site.country is not countries.US:
        return [price_bars.of_country(price_bars.LOCAL_FILE, Site.country.folder)], [price_bars.of_country(price_bars.LOCAL_INTRADAY, Site.country.folder)]
    parts = [[local, *(local.with_name(f"{local.stem}_more_{part}{local.suffix}") for part in range(price_bars.PARTS))] for local in (price_bars.LOCAL_FILE, price_bars.LOCAL_INTRADAY)]
    return parts[0], [*parts[1], price_bars.LOCAL_STATEMENTS]


def build(asked, started):
    if Site.country is countries.US:
        save("_headers", KEEP, shared=True)
        save(".nojekyll", "", shared=True)  # tells GitHub Pages to serve the files as they are, and marks the folder as one of ours
    import pyarrow.parquet as parquet
    listed = set(tool_data.scan_table().index)
    daily, others = price_files()
    # Everything that a page reads has to be here before the workers start, or each of them would download it
    if asked.stocks != "all" and Site.country is countries.US and not tool_data.small_companies(Site.country) & set(asked.stocks.split(",")):
        daily, others = daily[:1], [others[0], others[-1]]
    known = set()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(tool_data._file, others))
        for path in filter(None, pool.map(tool_data._file, daily)):
            known |= set(parquet.read_table(path, columns=["ticker"])["ticker"].unique().to_pylist())
    stocks = [name for name in asked.stocks.split(",") if name and name != "all"] or sorted(listed & known)
    Site.stocks = frozenset(stocks)
    Site.symbols = frozenset((known - listed) | Site.stocks)
    search = build_assets(sorted(Site.symbols))
    build_pages(asked.workers, search, [name for name in asked.pages.split(",") if name])
    for symbol in dict.fromkeys([*build_home(), *sorted(known - listed)]):
        build_prices(symbol)
    save("live/all.json", page_writer.as_json(writing.all_prices()))
    # What live.py has to know to draw pages that fit this build
    save("live.json", page_writer.as_json({
        "built": int(started), "host": privacy_view.HOST, "accounts": Site.accounts, "country": Site.country.code, "root": Site.root, "countries": Site.countries, "assets": ASSETS, "stocks": stocks, "symbols": sorted(Site.symbols), "pages": sorted(writing.PAGES), "places": writing.PLACES,
    }))
    if asked.accounts:
        build_account()
    if Site.country is countries.US:
        build_move()
    build_stock(stocks[0])  # fills the caches that every worker then shares
    save("stock.html", OLD_ADDRESS.replace("{base}", Site.base).replace("{countries}", page_writer.as_json(Site.countries)))
    # Addresses from before December 2026, as in app.py
    save("scans.html", MOVED.replace("{to}", f"{Site.base}/screener").replace("{usual}", ""))
    save("smart-money.html", MOVED.replace("{to}", f"{Site.base}/screener").replace("{usual}", "?kind=smart-investors"))
    save("404.html", shared=True, content=f'<!doctype html><meta charset="utf-8"><title>Not found</title><p style="font: 16px sans-serif; padding: 2rem">This page isn\'t here. <a href="{Site.root}/">Go to Home</a></p>')
    print(f"Home and shared files: {time.time() - started:.0f} s", flush=True)
    parts = [stocks[start::max(asked.workers * 8, 1)] for start in range(asked.workers * 8)]
    with multiprocessing.get_context("fork").Pool(asked.workers) as pool:
        failed = [each for some in pool.imap_unordered(_worker, [part for part in parts if part]) for each in some]
    for ticker, why in failed:
        print(f"Not built: {ticker}, {why}")
    size = sum(path.stat().st_size for path in Site.out.rglob("*") if path.is_file())
    print(f"{len(stocks) - len(failed)} stock pages, {size / 1e6:.0f} MB, {time.time() - started:.0f} s")
    if len(failed) > len(stocks) * 0.02:
        sys.exit("Too many pages failed")


if __name__ == "__main__":
    main()

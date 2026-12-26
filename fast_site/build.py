"""Writes Home and the stock pages as finished files that any plain web host can serve. No server has to run for them.

    python fast_site/build.py --out /tmp/site                             Home and every company with full price history
    python fast_site/build.py --out /tmp/site --stocks NKE,AAPL           a few, for a quick look
    python fast_site/build.py --out /tmp/site --base /Automated-Investment-Screener    for an address with a folder in it

It runs the site's own app.py with page_writer.py in place of Streamlit, so both sites show the same words and figures.
Pages that aren't built yet are links to the Streamlit site (LIVE).

What a visitor gets: one HTML file with its styles inside, then site.js, then the chart and the prices behind it.
"""

import argparse
import base64
import hashlib
import html
import json
import multiprocessing
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]

import page_writer  # noqa: E402

page_writer.install()

import look  # noqa: E402

RECENT_YEARS = 3
LIVE = "https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app"
LIGHT, DARK = dict(look.LIGHT), dict(look.DARK)
_real_colors, _real_logo = look.colors, look.logo
look.colors = lambda dark: page_writer.shades(_real_colors(False))
look.logo = lambda c: _real_logo(LIGHT)

import chart_symbols  # noqa: E402
import chart_tool  # noqa: E402
import company_page  # noqa: E402
import fresh_code  # noqa: E402
import fundamentals  # noqa: E402
import landing_view  # noqa: E402
import market_board  # noqa: E402
import market_explorer  # noqa: E402
import price_bars  # noqa: E402
import site_chart  # noqa: E402
import tables  # noqa: E402
import tool_data  # noqa: E402
import warm_up  # noqa: E402

fresh_code.forget_changed_modules = lambda *_: False
warm_up.start = lambda: None
tables.folded = page_writer.folded

APP = compile((ROOT / "app.py").read_text(encoding="utf-8"), str(ROOT / "app.py"), "exec")
# Colors that the page files write out themselves, each with the one for dark screens
PAIRS = {market_board.FALLING["light"]: market_board.FALLING["dark"], "#b3261e": "#f28b82", **dict(zip(chart_tool.MANY[False], chart_tool.MANY[True]))}
page_writer.BUTTONS = {
    "portfolio_open": "/portfolio", "strategies_open": "/strategies", "preset_open_": "/strategies", "flags_open": "/strategies?tab=Red flags", "backtest_open": "/backtest",
    "Back to": "/", "peer_": "", "watch_": "#watch",
}


# ---------------------------------------------------------------- where things go

class Site:
    out, base, stocks = Path("site"), "", frozenset()


def save(name, content):
    path = Site.out / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())


def named_by_content(name, content):
    """Saves a file under a name that changes with what is in it, so that browsers can keep it for good. Gives its address."""
    data = content if isinstance(content, bytes) else content.encode()
    stem, dot, ending = name.rpartition(".")
    name = f"assets/{stem}.{hashlib.md5(data).hexdigest()[:8]}{dot}{ending}"
    save(name, data)
    return f"{Site.base}/{name}"


def file_name(symbol):
    """^GSPC as _GSPC. site.js does the same."""
    return re.sub(r"[^A-Za-z0-9.-]", "_", symbol)


def _download(name, content):
    save(f"files/{name}", content)
    return f"{Site.base}/files/{name}"


page_writer.FILES = _download


def address(link):
    """Where a link in the page files leads on this site, or on the Streamlit site for a page that isn't built."""
    link = html.unescape(link)
    if link.startswith(("#", "http", "data:", "mailto:", f"{Site.base}/files/")):
        return link
    parts = urlsplit(link)
    path, stock = parts.path.strip("/"), parse_qs(parts.query).get("stock", [""])[0]
    if stock and path in ("", "stock") and stock in Site.stocks:
        return f"{Site.base}/stock/{stock}{'#' + parts.fragment if parts.fragment else ''}"
    if not path and not parts.query:
        return f"{Site.base}/"
    return f"{LIVE}/{'stock' if stock and not path else path}{'?' + parts.query.replace(' ', '%20') if parts.query else ''}"


def with_addresses(text):
    return re.sub(r'(<a\b[^>]*?\bhref=)"([^"]*)"', lambda found: f'{found[1]}"{html.escape(address(found[2]), quote=True)}"', text)


# ---------------------------------------------------------------- parts with code

_quotes = {}


def chart_part(data):
    """What the browser needs to put a chart together: which prices, and how to show them."""
    return {"symbol": data["symbol"], "compare": list(data["compare"]), "options": data["options"]}


def save_part(name, key, data):
    """What stands in the page for a component. None for one that only a server needs."""
    if name == "offherd_search":
        parts = page_writer.COMPONENTS[name]
        inside = parts["html"].replace('<input type="text"', f'<input type="text" placeholder="{html.escape(data["hint"])}" aria-label="{html.escape(data["hint"])}"')
        return [f'<template shadowrootmode="open"><style>{parts["css"]}</style>{inside}</template>']
    if name == "offherd_market_rows":
        return [f'<div class="mb-box" data-chart="{html.escape(data["chart"], quote=True)}">{data["html"]}</div>']
    if name == "offherd_chart":
        return [f'<script type="application/json">{page_writer.as_json(chart_part(data)).replace("</", "<\\/")}</script>']
    if name == "offherd_quote":
        _quotes[data["symbol"]] = data
    return None


page_writer.PART = save_part


def drawn_apart(draw):
    """What draw() writes, without putting it on the page."""
    place = page_writer.Element("div")
    with place:
        draw()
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
    return "data:image/svg+xml;base64," + base64.b64encode(_real_logo(colors).encode()).decode()


def smaller(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.sub(r"\s*([{};])\s*", r"\1", re.sub(r"\s+", " ", css)).strip()


def with_pairs(text):
    for light in PAIRS:
        text = re.sub(rf"{light}(?![0-9a-fA-F])", f"var(--p-{light[1:]})", text)
    return text


def styles_of(page):
    """Everything the page's styles say, once."""
    light, dark = ({**_real_colors(is_dark), "hover": hover} for is_dark, hover in ((False, "#f4f7f5"), (True, "#212427")))  # hover is secondaryBackgroundColor in config.toml
    start = f":root {{color-scheme: light dark; {_variables(light, False)}}} @media (prefers-color-scheme: dark) {{:root {{{_variables(dark, True)}}} .st-key-logo a::before {{background-image: url('{_logo_address(DARK)}') !important;}}}}"
    return smaller("\n".join([start, FONTS.format(**ASSETS["fonts"]), (HERE / "site.css").read_text(), *map(with_pairs, dict.fromkeys(page.styles))]))


ASSETS = {}


def whole(page, title, about, script=""):
    body = with_addresses(with_pairs(page.html()))
    script = f'<script src="{script}" defer></script>' if script else ""
    settings = page_writer.as_json({"base": Site.base, "live": LIVE, **ASSETS["parts"]})
    return f"""<!doctype html>
<html lang="en" data-testid="stMain">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(about, quote=True)}"><meta name="robots" content="noindex">
<link rel="icon" href="{ASSETS["icon"]}"><link rel="preload" href="{ASSETS["fonts"]["inter"]}" as="font" type="font/woff2" crossorigin>
<style>{styles_of(page)}</style>
<script>window.offherdSite = {settings}</script><script src="{ASSETS["site"]}" type="module"></script>{script}
<script type="speculationrules">{{"prefetch": [{{"where": {{"href_matches": "{Site.base}/*"}}, "eagerness": "moderate"}}]}}</script></head>
<body class="stApp"><main class="block-container" data-testid="stMainBlockContainer">{body}</main></body></html>"""


def draw(path, params=None, **state):
    """Runs the app for one address and gives the finished page."""
    page = page_writer.new_page(path, params)
    page.state.update(came_from=("Home", {}), **state)
    exec(APP, {"__name__": "__main__", "__file__": str(ROOT / "app.py")})
    return page


# ---------------------------------------------------------------- the pages

def build_home():
    page = draw("")
    colors = look.colors(False)
    tabs, picks, choices = {}, {}, None

    def chart_of(tab, pick=None):
        nonlocal choices
        shown = page_writer.new_page("")
        shown.state.update(home_tab=tab, home_pick=pick)
        market_explorer.draw("home", colors, height=landing_view.CHART_HEIGHT)
        data = next((data for name, _, data in shown.parts if name == "offherd_chart"), None)
        if data is None:
            return shown, None
        part = chart_part(data)
        choices = part["options"].pop("choices")
        return shown, part

    for tab, about in market_explorer.TABS.items():
        shown, chart = chart_of(tab)
        tabs[tab] = {"html": with_pairs(first_of(shown.body, "stColumn").inside[0].html()), "chart": chart}
        for group in about.groups:
            for market in market_explorer.market_groups.markets(group):
                _, alone = chart_of(tab, market.symbol)
                if alone:
                    picks[market.symbol] = {"tab": tab, "chart": alone}
    save("explorer.json", page_writer.as_json({"tabs": tabs, "picks": picks, "choices": choices}))
    save("index.html", whole(page, "Offherd: find the stocks that stand apart", "Prices, screeners and plain explanations for US stocks."))
    return sorted({*picks, *(symbol for tab in tabs.values() for symbol in [tab["chart"]["symbol"], *tab["chart"]["compare"]])})


def build_stock(ticker):
    page = draw("stock", {"stock": ticker})
    company = tool_data.scan_table().at[ticker, "company"]
    save(f"stock/{ticker}.html", whole(
        page, f"{company} ({ticker}): price, figures and red flags", f"{company}: what looks good, what to watch, analyst estimates, statements, owners and a chart with its full price history.", ASSETS["company"],
    ))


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
        "daily": chart_tool.pack(recent), "intraday": chart_tool.pack(within), "figures": figures, "quote": _quotes.get(symbol), "older": len(older) > 0,
    }))
    if len(older):
        save(f"prices/{file_name(symbol)}.older.json", page_writer.as_json(chart_tool.pack(older)))


def build_assets(symbols):
    """The files that pages share. Runs before any page."""
    ASSETS["fonts"] = {name: named_by_content(f"{name}.woff2", (HERE / "fonts" / f"{name}.woff2").read_bytes()) for name in ("inter", "bricolage", "icons")}
    ASSETS["icon"] = named_by_content("icon.png", (ROOT / "tab_icon.png").read_bytes())
    ASSETS["site"] = named_by_content("site.js", (HERE / "site.js").read_text())
    script = re.search(r"<script>(.*)</script>", company_page._SCRIPT, re.S)[1].replace("FINANCIALS", json.dumps(list(company_page.FINANCIALS)))
    # A page that was left and is opened again keeps its place, so only a link to a section moves it
    ASSETS["company"] = named_by_content("company.js", "if (!location.hash) window.offherdStock = document.querySelector('.co-nav a').textContent;\n" + script)
    names = site_chart.names()
    shared = {
        "names": {symbol: names[symbol] for symbol in symbols if symbol in names}, "funds": [*chart_symbols.FUNDS, *chart_symbols.INDEXES], "brand": "Offherd",
        "light": chart_tool.palette(LIGHT, False), "dark": chart_tool.palette(DARK, True), "lightMany": chart_tool.palette(LIGHT, False, True), "darkMany": chart_tool.palette(DARK, True, True),
        "groups": fundamentals.GROUPS, "measures": {key: measure._asdict() for key, measure in fundamentals.MEASURES.items()},
    }
    code = {name: named_by_content(f"{name}.js", page_writer.COMPONENTS[f"offherd_{name}"]["js"]) for name in ("search", "chart", "market_rows")}
    ASSETS["parts"] = {"code": code, "chartStyles": named_by_content("chart.css", page_writer.COMPONENTS["offherd_chart"]["css"]), "shared": named_by_content("chart.json", page_writer.as_json(shared))}
    # The search needs every stock's name, and those come with the first page that is drawn
    page_writer.new_page("")
    seen = {}
    page_writer.PART = lambda name, key, data: seen.setdefault(name, data) and None
    draw("privacy")
    page_writer.PART = save_part
    ASSETS["parts"]["search"] = named_by_content("search.json", page_writer.as_json({**seen["offherd_search"], "built": sorted(Site.stocks)}))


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


OLD_ADDRESS = """<!doctype html><meta charset="utf-8"><title>Offherd</title><script>
const stock = new URLSearchParams(location.search).get("stock");
location.replace("{base}/" + (stock ? "stock/" + encodeURIComponent(stock.toUpperCase()) + location.hash : ""));</script>"""


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("--out", type=Path, required=True)
    ask.add_argument("--base", default="", help="the folder in the site's address, such as /Automated-Investment-Screener")
    ask.add_argument("--stocks", default="", help="tickers with commas between them. Without it, every company in the main price file")
    ask.add_argument("--workers", type=int, default=multiprocessing.cpu_count())
    asked = ask.parse_args()
    started = time.time()
    Site.out, Site.base = asked.out.resolve(), asked.base.rstrip("/")
    if Site.out.exists() and any(Site.out.iterdir()) and not (Site.out / ".nojekyll").exists():
        ask.error(f"{Site.out} holds something else")
    shutil.rmtree(Site.out, ignore_errors=True)
    # Downloads go in a folder of this build's own, as the app tidies up older ones and could remove a file that is still being read
    with tempfile.TemporaryDirectory(prefix="fast-site-") as folder:
        tempfile.tempdir = folder
        build(asked, started)


def build(asked, started):
    save(".nojekyll", "")  # tells GitHub Pages to serve the files as they are, and marks the folder as one of ours
    import pyarrow.parquet as parquet
    listed = set(tool_data.scan_table().index)
    tool_data._bars_file(price_bars.LOCAL_FILE)
    known = set(parquet.read_table(tool_data._bars_file(price_bars.LOCAL_FILE), columns=["ticker"])["ticker"].unique().to_pylist())
    stocks = [name for name in asked.stocks.split(",") if name] or sorted(listed & known)
    Site.stocks = frozenset(stocks)
    build_assets(sorted((known - listed) | Site.stocks))
    for symbol in dict.fromkeys([*build_home(), *sorted(known - listed)]):
        build_prices(symbol)
    # Everything that a stock page reads has to be here before the workers start, or each of them would download it
    for local in (price_bars.LOCAL_FILE, price_bars.LOCAL_INTRADAY, price_bars.LOCAL_STATEMENTS):
        tool_data._file(local)
    build_stock(stocks[0])  # fills the caches that every worker then shares
    save("stock.html", OLD_ADDRESS.replace("{base}", Site.base))
    save("404.html", f'<!doctype html><meta charset="utf-8"><title>Not found</title><p style="font: 16px sans-serif; padding: 2rem">This page isn\'t here. <a href="{Site.base}/">Go to Home</a></p>')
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

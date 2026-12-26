"""The pages other than Home and the stocks: which addresses they have, and what every common press on them leads to.

    pages = Pages(workers)
    pages.find(["/markets", "/funds"])       opens these, presses everything once, and follows every link to another address
    pages.save(whole)                        one finished file for each address, and a small one for what each press shows

A press that isn't here, because it depends on what a visitor types or on many presses in a row, is run by runner.py.
"""

import json
import multiprocessing
import re
import sys
from html import unescape
from urllib.parse import parse_qsl, quote, urlsplit

import page_writer
import visits
import writing
from writing import Site, save

US_ONLY = {"country"}  # what an address for another country holds. Those stay on the Streamlit site.
OWN = {"stock", "account", "scans", "smart-money", ""}  # pages that aren't made here, or that only lead to another one
ENDLESS = {"returns", "compare", "charts", "watchlist", "owners", "filings", "portfolio"}  # what stands in their addresses is a visitor's own choice of stocks
LIVE_PAGES = {"markets"}  # live.py draws these again as prices change
MOST_PRESSES = 260  # from one address
MOST_ADDRESSES = 600
NOT_PRESSED = {"country_picker"}
SENT = {  # what in a component's data a visitor can press, and the word for it
    "offherd_pulse_rows": ("pick", lambda data: re.findall(r'data-key="([^"]+)"', data["html"])),
    "offherd_market_rows": ("pick", lambda data: re.findall(r'data-symbol="([^"]+)"', data["html"])),
    "offherd_chart": ("symbol", lambda data: [key for group in (data["options"].get("choices") or {}).values() for key in group]),
}


def _sends(name, data):
    if name not in SENT:
        return ()
    word, find = SENT[name]
    return [{word: unescape(one)} for one in dict.fromkeys(find(data))]


page_writer.SENDS = _sends


def split(link):
    parts = urlsplit(unescape(link))
    return parts.path.strip("/"), dict(parse_qsl(parts.query))


ONLY = []  # for a quick look at some pages


def is_ours(link):
    """Whether a link in a page file leads to a page that can be made here."""
    if not link.startswith("/") or link.startswith("//"):
        return False
    path, params = split(link)
    if path == "charts" and params:  # a chart for every fund and index. A stock has one on its own page.
        return params.keys() == {"symbol"} and params["symbol"] in Site.symbols - Site.stocks
    return path in (ONLY or writing.PAGES) and path not in OWN and not US_ONLY & set(params) and "q" not in params and not (params and path in ENDLESS)


OPENING = '<div class="stVerticalBlock" data-testid="stVerticalBlock">'  # how page_writer starts a page


class Shown:
    """What stands on the screen after a press, or at an address."""

    def __init__(self, visit):
        page = visit.page
        self.link, self.address, self.params = visit.link, visit.address, visit.params
        self.html, self.styles = writing.below_the_bar(page), list(dict.fromkeys(page.styles))
        self.top, self.title = page.html()[len(OPENING):].partition(self.html)[0], next(link.title for link in page.state["tool_pages"].values() if link.url_path == visit.address)
        self.name = writing.short_hash(self.html)


def look(link):
    """Opens an address and presses everything on it once. Gives what it shows, what each press shows, and the links on all of them."""
    address, params = split(link)
    visit = visits.open(address, params)
    first = Shown(visit)
    presses, seen = {}, {first.name: first}
    first.personal = sorted(visit.page.reads - {"return_to"})
    controls = [(name, sent) for name, control in visit.page.controls.items() if name not in NOT_PRESSED for sent in control.choices]
    if address == "charts":  # every press leads to another symbol's chart
        presses = {(name, page_writer.as_json(sent)): f"/charts?symbol={quote(sent['symbol'])}" for name, sent in controls if "symbol" in (sent or {})}
        controls = []
    for name, sent in controls[:MOST_PRESSES]:
        after = visits.press(visit, name, sent)
        if after.page is None:
            presses[name, page_writer.as_json(sent)] = after.link
            continue
        shown = Shown(after)
        if not (is_ours(after.link) or after.address == address):
            presses[name, page_writer.as_json(sent)] = after.link
            continue
        seen.setdefault(shown.name, shown)
        presses[name, page_writer.as_json(sent)] = shown.name
    links = {unescape(found) for shown in seen.values() for found in re.findall(r'<a\b[^>]*?\bhref="([^"]*)"', shown.top + shown.html)} | {shown.link for shown in seen.values()}
    figures = {name for name in sys.modules if name.partition(".")[0] in ("plotly", "_plotly_utils")}
    return link, first, presses, seen, sorted(found for found in links if is_ours(found)), figures


def _try(link):
    try:
        return look(link)
    except Exception as error:
        return link, f"{type(error).__name__}: {error}"


class Pages:
    def __init__(self, workers):
        self.workers, self.found, self.failed = workers, {}, {}
        self.figures = set()  # the parts of plotly that the pages needed. The browser gets no others, as all of it is 48 MB.

    def find(self, links, places=True):
        """Goes from link to link until every address has been opened once. places is False on a site that has its addresses already."""
        waiting, seen = [], set()
        with multiprocessing.get_context("fork").Pool(self.workers) as pool:  # they share the tables that are loaded by now
            def add(link):
                if link not in seen and len(seen) < MOST_ADDRESSES:
                    seen.add(link)
                    waiting.append(pool.apply_async(_try, (link,)))

            for link in links:
                add(link)
            while waiting:
                link, *result = waiting.pop(0).get()
                if len(result) == 1:
                    self.failed[link] = result[0]
                    continue
                first, presses, shown, others, figures = result
                self.figures |= figures
                self.found[link] = first, presses, shown
                for other in others:
                    add(same(other))
        if not places:
            self.found = {link: found for link, found in self.found.items() if link in writing.PLACES}
            return
        taken = {}
        for link in self.found:
            taken.setdefault(writing.place(*split(link)), link)
        writing.PLACES.update({link: place for place, link in taken.items()})
        for link in self.found.keys() - writing.PLACES.keys():  # its name is too much like another's, so page.js draws it
            print(f"{link} has no file, as {writing.PLACES[taken[writing.place(*split(link))]]} is taken")
            del self.found[link]

    def save(self, whole):
        pieces = {}
        for first, _, shown in self.found.values():
            pieces |= shown
        styles = {}  # by page, as a press can lead to what another address of the same page shows
        for shown in pieces.values():
            styles.setdefault(shown.address, {}).update(dict.fromkeys(shown.styles))
        starts = {}  # an address that a press leads to has presses of its own
        for link, (first, presses, _) in self.found.items():
            ways = {f"{name} {sent}": writing.address(to) if to.startswith("/") else writing.live_name(link, name, sent) if Site.live else to for (name, sent), to in presses.items()}
            starts[link] = {"address": first.address, "params": split(link)[1], "ways": ways, "personal": first.personal}
            if first.address in LIVE_PAGES:
                starts[link]["own"] = writing.live_name(link)
        files = {name: (name, shown) for name, shown in pieces.items()}
        if Site.live:
            files = {writing.live_name(link): (first.name, first) for link, (first, _, _) in self.found.items()}
            files |= {writing.live_name(link, *press): (to, shown[to]) for link, (_, presses, shown) in self.found.items() for press, to in presses.items() if not to.startswith("/")}
        for file, (name, shown) in files.items():
            start = starts.get(shown.link) if shown.link in self.found and self.found[shown.link][0].name == name else None
            save(f"pieces/{file}.gz", writing.packed(json.dumps({"html": writing.finished(shown.html), "link": writing.address(shown.link), "start": start}, ensure_ascii=False, separators=(",", ":"))))
        for link, (first, _, _) in self.found.items():
            save(f"{writing.place(*split(link))}.html", whole(first, list(styles[first.address]), starts[link]))
        return len(files)


def same(link):
    """The same address written the same way."""
    path, params = split(link)
    return visits.Visit(path, params, {}).link



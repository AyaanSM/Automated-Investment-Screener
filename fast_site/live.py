"""Draws again what changes during the day, for the site to show in place of the files that build.py made in the evening.

    python fast_site/live.py --site https://offherd.example.workers.dev --out /tmp/live --once
    python fast_site/live.py --site /tmp/site --out /tmp/live --publish          until the market closes

Every new market snapshot and every new hour of headlines leads to one new file, live_us.bin. It goes to the "market-data"
release, next to the snapshot that it was made from. worker.js reads it there. It holds:

    index.html, explorer.json, markets/...    Home and the market pages, whole
    pieces/live-*.gz                          what each press on them shows. A press keeps its name, so an open page can ask for it again
    live/N.json                               price, key numbers and today's bar of the companies whose shard() is N
    live/news-N.json                          their headlines
    live/snapshot.gz, live/news.gz            the data itself, for a visitor's own portfolio and watchlist

The other pages stay as they were built: a screen's matches and every score use closing prices, as on the Streamlit site.

A bundle only fits the build that it was made for, as its pages name files of that build. So it carries the build's time, and
worker.js leaves one for another build alone.
"""

import argparse
import gzip
import json
import multiprocessing
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import build  # noqa: E402  first, as it puts page_writer in place of Streamlit

import countries  # noqa: E402
import company_news  # noqa: E402
import company_page  # noqa: E402
import market_feed  # noqa: E402
import market_live  # noqa: E402
import page_writer  # noqa: E402
import pages  # noqa: E402
import today_view  # noqa: E402
import tool_data  # noqa: E402
import writing  # noqa: E402
from writing import Site  # noqa: E402

SHARDS = 256  # site.js counts the same way
LOOK_EVERY = 15  # seconds between looks at GitHub for a newer snapshot
KEEP = 15 * 60  # seconds that a part of a page, such as the rest of a long table, stays after a newer page has replaced it
SOON = pd.Timedelta(hours=2)
LIMIT = 5.5 * 3600  # GitHub stops a job after six hours


def shard(ticker):
    number = 0
    for letter in ticker:
        number = (number * 31 + ord(letter)) % 65521
    return number % SHARDS


# ---------------------------------------------------------------- one file with many in it

def bundle(files, about):
    """Many files as one: the length of the list, the list, and then the files. The same content is only stored once.

    Everything is compressed on its own, so that worker.js can cut a file out and pass it on without unpacking it."""
    places, parts, at, known = {}, [], 0, {}
    for name, data in sorted(files.items()):
        data = data if data[:2] == b"\x1f\x8b" else gzip.compress(data, 6, mtime=0)
        if data not in known:
            known[data] = [at, len(data), f"{zlib.crc32(data):08x}"]
            parts.append(data)
            at += len(data)
        places[name] = known[data]
    head = json.dumps({**about, "files": places}, separators=(",", ":")).encode()
    return b"".join([struct.pack("<I", len(head)), head, *parts])


def unbundle(data):
    size = struct.unpack("<I", data[:4])[0]
    about = json.loads(data[4:4 + size])
    return about, {name: gzip.decompress(data[4 + size + at:4 + size + at + length]) for name, (at, length, _) in about["files"].items()}


# ---------------------------------------------------------------- companies

_NUMBER = re.compile(r"<b>(.*?)</b>", re.S)


def _numbers(html):
    return _NUMBER.findall(html)


def company(ticker, table):
    """What the newest price changes on a company's page. Funds and indexes only have a chart."""
    found = today_view.price_now(ticker)
    if found is None:
        return None
    bar = build.site_chart._today(ticker, pd.Timestamp(0))
    out = {"text": found[2], "bar": bar}
    if ticker in table.index:
        page_writer.new_page("stock", {"stock": ticker})
        out["price"] = company_page._price_line(ticker)
        build._ratio_grid(company_page.at_live_price(table.loc[[ticker]], ticker).loc[ticker], [])
        out["numbers"] = _numbers(page_writer.PAGE.html())
    return out


def _by_shard(name, values):
    shards = {}
    for ticker, value in values.items():
        if value is not None:
            shards.setdefault(shard(ticker), {})[ticker] = value
    return {f"live/{name}{number}.json": page_writer.as_json(found).encode() for number, found in shards.items()}


def quotes(snapshot):
    """Every price, as {file: content}."""
    rows = {row["ticker"]: row for name in ("more", "funds", "stocks") for row in snapshot.get(name, [])} | dict(snapshot.get("board", {}))
    rows = {ticker: row for ticker, row in rows.items() if row["price"] is not None and row["change"] is not None}
    today_view.quote = company_page.quote = rows.get
    table = tool_data.scan_table()
    return {"live/all.json": page_writer.as_json(writing.all_prices()).encode()} | _by_shard("", {ticker: company(ticker, table) for ticker in rows})


def headlines():
    """The list of headlines on each company's page."""
    now, found = int(time.time()), {}
    for ticker in tool_data._news()["news"]:
        page_writer.new_page("stock", {"stock": ticker})
        company_page.draw_news(ticker, now)
        found[ticker] = writing.finished(page_writer.PAGE.html())
    return _by_shard("news-", found)


# ---------------------------------------------------------------- pages

def draw_pages(workers):
    """Home and the market pages, into Site.out."""
    build.build_home()
    buttons, page_writer.BUTTONS = page_writer.BUTTONS, {}
    before = {name: getattr(build.site_chart, name) for name in build.WITHOUT_PRICES}
    pages.ONLY[:] = pages.LIVE_PAGES
    writing.charts_without_prices(tool_data._today())
    try:
        made = pages.Pages(workers)
        made.find([f"/{name}" for name in sorted(pages.LIVE_PAGES)], places=False)
        made.save(build.changing)
    finally:
        page_writer.BUTTONS = buttons
        for name, call in before.items():
            setattr(build.site_chart, name, call)
    for link, why in made.failed.items():
        print(f"Not drawn: {link}, {why}", flush=True)
    if len(made.failed) > len(made.found) / 4:
        raise RuntimeError("Too many pages failed")


# ---------------------------------------------------------------- the round

class Live:
    def __init__(self, site, workers, country=countries.US):
        self.country = country
        self.site, self.workers = site.rstrip("/"), workers
        self.settings = None
        self.news_made, self.news_files = None, {}
        self.rest = {}  # name -> (when it was last made, content)

    def _read(self, name):
        if self.site.startswith("http"):
            ask = urllib.request.Request(f"{self.site}/{name}", headers={"Cache-Control": "no-cache", "User-Agent": "Mozilla/5.0"})  # Cloudflare turns Python's own name away
            with urllib.request.urlopen(ask, timeout=30) as answer:
                return answer.read()
        return (Path(self.site) / name).read_bytes()

    def follow_build(self):
        """What the build that is online has: its files' names and its companies."""
        settings = json.loads(self._read(f"{self.country.folder}/live.json".strip("/")))
        if self.settings and settings["built"] == self.settings["built"]:
            return
        self.settings, self.news_made, self.rest = settings, None, {}
        writing.ASSETS.clear()
        writing.ASSETS.update(settings["assets"])
        writing.go_to(self.country, "", settings["root"])
        Site.stocks, Site.symbols, Site.countries = frozenset(settings["stocks"]), frozenset(settings["symbols"]), settings["countries"]
        writing.PAGES.clear()
        writing.PAGES.update(settings["pages"])
        writing.PLACES.clear()
        writing.PLACES.update(settings["places"])
        Site.live = True
        build.set_host(settings["host"], settings["accounts"])

    def round(self, snapshot, news):
        """One bundle, as bytes."""
        started = time.time()
        self.follow_build()
        today_view._live = lambda _: type("Kept", (), {"current": staticmethod(lambda: snapshot)})
        tool_data._news = lambda: news or {"news": {}}
        with tempfile.TemporaryDirectory(prefix="fast-live-") as folder:
            Site.out = Path(folder)
            draw_pages(self.workers)
            files = {path.relative_to(folder).as_posix(): path.read_bytes() for path in Path(folder).rglob("*") if path.is_file()}
        drawn = time.time()
        real = today_view.quote, company_page.quote
        try:
            files |= quotes(snapshot)
        finally:
            today_view.quote, company_page.quote = real
        if news and news["until"] != self.news_made:
            self.news_files, self.news_made = headlines(), news["until"]
        files |= self.news_files
        files["live/snapshot.gz"] = market_feed.pack(snapshot)
        files["live/news.gz"] = gzip.compress(json.dumps(news or {"news": {}}).encode(), 6, mtime=0)
        now = time.time()
        self.rest |= {name: (now, data) for name, data in files.items() if name.startswith(("live/assets/", "live/files/"))}
        self.rest = {name: (made, data) for name, (made, data) in self.rest.items() if now - made < KEEP}
        files = {name: data for name, (_, data) in self.rest.items()} | files
        out = bundle(files, {"built": self.settings["built"], "made": int(now), "taken": snapshot["taken"]})
        print(f"{len(files)} files, {len(out) / 1e6:.1f} MB, pages {drawn - started:.0f} s, all {time.time() - started:.0f} s, prices of {snapshot['taken']}", flush=True)
        return out


def phase(now, country):
    """"open", "soon" in the hours before that, when a job waits for it, or "closed"."""
    if market_live.pace(now, country) == market_live.EVERY:
        return "open"
    now = countries.local(now, country)
    to_open = pd.Timedelta(hours=country.opens.hour - now.hour, minutes=country.opens.minute - now.minute)
    return "soon" if now.day_of_week < 5 and pd.Timedelta(0) < to_open < SOON else "closed"


def publish(path):
    done = subprocess.run(["gh", "release", "upload", "market-data", str(path), "--clobber"], capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[:300])


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("--site", required=True, help="the address of the site, or the folder that build.py wrote")
    ask.add_argument("--out", type=Path, required=True)
    ask.add_argument("--country", default="us", choices=list(countries.COUNTRIES))
    ask.add_argument("--publish", action="store_true")
    ask.add_argument("--once", action="store_true", help="one round, such as after new headlines. None while the market is open, when another job does it")
    ask.add_argument("--workers", type=int, default=multiprocessing.cpu_count())
    asked = ask.parse_args()
    asked.out.mkdir(parents=True, exist_ok=True)
    country = countries.named(asked.country)
    live, path, shown, failures, started = Live(asked.site, asked.workers, country), asked.out / f"live_{country.code}.bin", None, 0, time.time()
    if asked.once and asked.publish and phase(pd.Timestamp.now(tz="UTC"), country) == "open":
        print("The market is open, so the job that follows it takes the headlines too")
        return
    while True:
        if country is countries.US:
            snapshot, news = market_feed.newest(market_feed.read_local(), market_feed.read_remote()), company_news.newest(company_news.read_local(), company_news.read_remote())
        else:  # nobody collects headlines there
            local = market_feed.LOCAL_FILE.parent / country.folder / market_feed.LOCAL_FILE.name
            snapshot, news = market_feed.newest(market_feed.read_local(local), market_feed.read_remote(market_feed.REMOTE_INDIA)), None
        mark = snapshot["taken"], news and news["until"]
        if mark != shown:
            try:
                path.write_bytes(live.round(snapshot, news))
                if asked.publish:
                    publish(path)
                shown, failures = mark, 0
            except Exception as error:  # the next round can work, and until then the site keeps the last one
                failures += 1
                print(f"Round failed: {type(error).__name__}: {error}", flush=True)
                if asked.once or failures > 5:
                    raise
        if asked.once or phase(pd.Timestamp.now(tz="UTC"), country) == "closed" or time.time() - started > LIMIT:
            return
        time.sleep(LOOK_EVERY)


if __name__ == "__main__":
    main()

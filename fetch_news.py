"""Collects headlines about the companies from the GDELT Project's public list of news articles.

Usage:  python fetch_news.py [--days 30]

Reads   data/stock_data.csv, and the newest saved headlines from the market-data release or data/
Writes  data/company_news.json.gz    until (the last file read) and each company's newest headlines

GDELT publishes a file every 15 minutes, about 5 MB each. GitHub runs this every hour (company-news.yml) and reads
only the files since the last run. Which headlines count is decided in company_news.py.
"""

import argparse
import html
import io
import re
import sys
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

import company_news as news
from fetch_data import DATA_DIR, core_of

FILES = "https://storage.googleapis.com/data.gdeltproject.org/gdeltv2/{:%Y%m%d%H%M%S}.gkg.csv.zip"
STEP = pd.Timedelta(minutes=15)
LATE = pd.Timedelta(minutes=30)  # a file can appear this long after its time
FIRST_DAYS, MOST_DAYS = 7, 30
AT_ONCE = 8
MIN_READ = 0.7  # share of the files that must be read, or the old headlines stay
TITLE = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>")
DATE, DOMAIN, LINK, EXTRAS = 1, 3, 4, 26  # columns


def parse(raw):
    """The articles in one file that come from a publisher we use."""
    with zipfile.ZipFile(io.BytesIO(raw)) as folder:
        text = folder.read(folder.namelist()[0]).decode("utf-8", "replace")
    out = []
    for line in text.split("\n"):
        cells = line.split("\t")
        if len(cells) <= EXTRAS or cells[DOMAIN] not in news.OUTLETS or not cells[LINK].startswith(("https://", "http://")):
            continue
        title = TITLE.search(cells[EXTRAS])
        if title:
            when = pd.Timestamp(cells[DATE], tz="UTC")
            # Titles can be escaped twice
            out.append({"title": html.unescape(html.unescape(title[1])), "domain": cells[DOMAIN], "link": cells[LINK], "time": int(when.timestamp())})
    return out


def read_file(when):
    """The articles of one quarter of an hour, an empty list if GDELT skipped it, or None if it couldn't be read."""
    for _ in range(2):
        try:
            answer = requests.get(FILES.format(when), timeout=60)
            if answer.status_code == 404:
                return []
            if answer.ok:
                return parse(answer.content)
        except (requests.RequestException, zipfile.BadZipFile, IndexError):
            continue
    return None


def collect(times):
    """(articles, share of the files that could be read)"""
    with ThreadPoolExecutor(AT_ONCE) as pool:
        found = list(pool.map(read_file, times))
    read = [items for items in found if items is not None]
    return [item for items in read for item in items], len(read) / max(len(found), 1)


def main():
    options = argparse.ArgumentParser(description="Collect headlines about the companies.")
    options.add_argument("--days", type=float, help="start this many days back, instead of where the last run ended")
    days = options.parse_args().days
    companies = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False).set_index("ticker")["company"].to_dict()
    now = pd.Timestamp.now(tz="UTC")
    saved = None if days else news.newest(news.read_remote(), news.read_local())
    since = now - pd.Timedelta(days=min(days or FIRST_DAYS, MOST_DAYS))
    if saved:
        since = max(pd.Timestamp(saved["until"], unit="s", tz="UTC") + STEP, now - pd.Timedelta(days=MOST_DAYS))
    times = list(pd.date_range(since.ceil("15min"), (now - LATE).floor("15min"), freq=STEP))
    if not times:
        print("Nothing new yet")
        return 0
    items, share = collect(times)
    if share < MIN_READ:
        print(f"NOT SAVED: only {share:.0%} of {len(times)} files could be read. The old headlines were left untouched.")
        return 1
    kept = {ticker: listed for ticker, listed in (saved or {"news": {}})["news"].items() if ticker in companies}
    found = news.add(kept, items, news.Finder(companies, set(companies) - set(core_of(companies))), int(now.timestamp()))
    news.LOCAL_FILE.write_bytes(news.pack({"until": int(times[-1].timestamp()), "news": found}))
    publishers = Counter(item["publisher"] for listed in found.values() for item in listed)
    print(f"Read {len(times)} files with {len(items)} articles. {len(found)} of {len(companies)} companies have headlines, "
          f"mostly from {', '.join(name for name, _ in publishers.most_common(5))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

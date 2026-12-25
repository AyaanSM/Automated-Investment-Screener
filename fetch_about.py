"""What each company does, from Wikipedia. Which article fits, and what is kept of it, is decided in company_text.py.

Usage:  python fetch_about.py

Reads   data/stock_data.csv, data/company_ciks.csv
Writes  data/about.csv    ticker, title of the article, text and url

Wikidata links most companies to their article by the number the SEC gives them or by their ticker. For the
rest, an article with exactly the company's name is used. Wikipedia answers slowly when asked a lot, so this can
take half an hour. Companies it doesn't get to keep their old text.
"""

import re
import sys
import time
from urllib.parse import quote, unquote

import pandas as pd
import requests

import company_text
from fetch_data import DATA_DIR, enough

ABOUT_FILE = DATA_DIR / "about.csv"
WIKIDATA, WIKIPEDIA = "https://query.wikidata.org/sparql", "https://en.wikipedia.org/w/api.php"
HEADERS = {"User-Agent": "StockResearch/1.0 (reads company descriptions once a week)"}
EXCHANGES = "wd:Q13677 wd:Q82059 wd:Q846626 wd:Q1019992"  # the New York exchanges and Nasdaq
ARTICLE = "?article schema:about ?item; schema:isPartOf <https://en.wikipedia.org/>."
BY_NUMBER = "SELECT ?key ?article WHERE { VALUES ?key { %s } ?item wdt:P5531 ?key. " + ARTICLE + " }"
BY_TICKER = (
    "SELECT ?key ?article WHERE { VALUES ?ex { " + EXCHANGES + " } ?item p:P414 ?s. ?s ps:P414 ?ex; pq:P249 ?key. "
    "FILTER NOT EXISTS { ?s pq:P582 ?ended } " + ARTICLE + " }"
)
PER_REQUEST = 20  # the most openings Wikipedia gives at once
PAUSE = 1.5
WAITS = (15, 30, 60, 60)
MIN_COVERAGE = 0.6


def ask(method, url, **options):
    for wait in (*WAITS, None):
        try:
            answer = requests.request(method, url, headers={**HEADERS, "Accept": "application/json"}, timeout=90, **options)
            if answer.ok:
                return answer.json()
            problem = f"HTTP {answer.status_code}"
            wait = max(wait or 0, int(answer.headers.get("Retry-After") or 0)) if wait else wait
        except (requests.RequestException, ValueError) as error:
            problem = type(error).__name__
        if wait is None:
            raise RuntimeError(f"{url}: {problem}")
        time.sleep(wait)


def linked(query):
    """{SEC number or ticker: titles of its articles} from Wikidata."""
    out = {}
    for row in ask("POST", WIKIDATA, data={"query": query})["results"]["bindings"]:
        title = unquote(row["article"]["value"].rsplit("/wiki/", 1)[-1]).replace("_", " ")
        out.setdefault(row["key"]["value"], set()).add(title)
    return out


def openings(titles):
    """{title asked for: (title of the article, its opening)}, for as many as Wikipedia answers. Redirects are followed."""
    out = {}
    for start in range(0, len(titles), PER_REQUEST):
        batch = titles[start:start + PER_REQUEST]
        try:
            found = ask("GET", WIKIPEDIA, params={
                "action": "query", "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": PER_REQUEST, "redirects": 1,
                "titles": "|".join(batch), "format": "json", "formatversion": 2,
            })["query"]
        except (RuntimeError, KeyError) as error:
            print(f"Stopped after {start} of {len(titles)} articles: {error}")
            break
        pages = {page["title"]: page.get("extract", "") for page in found.get("pages", []) if not page.get("missing")}
        moved = {step["from"]: step["to"] for name in ("normalized", "redirects") for step in found.get(name, [])}
        for title in batch:
            end = title
            for _ in range(3):
                end = moved.get(end, end)
            if end in pages:
                out[title] = end, pages[end]
        print(f"  {start + len(batch)} of {len(titles)}", flush=True)
        time.sleep(PAUSE)
    return out


def describe(company, links, guesses, pages):
    """The best article for a company, as a row of the file, or None. pages holds what openings() found."""
    choices = [(company_text.fits(company, *pages[title], known=title in links), *pages[title]) for title in sorted(links | guesses) if title in pages]
    score, title, extract = max(choices, default=(0, "", ""))
    text = company_text.shorten(extract) if score else ""
    return {"title": title, "text": text, "url": f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"} if text else None


def main():
    companies = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False).set_index("ticker")["company"]
    numbers = pd.read_csv(DATA_DIR / "company_ciks.csv", dtype=str, keep_default_na=False).set_index("ticker")["cik"].str.zfill(10)
    rows = {}
    if ABOUT_FILE.exists():
        rows = pd.read_csv(ABOUT_FILE, keep_default_na=False).set_index("ticker").to_dict("index")
    try:
        known = sorted({numbers[ticker] for ticker in companies.index if numbers.get(ticker, "").strip("0")})
        by_number = {}
        for start in range(0, len(known), 300):
            by_number |= linked(BY_NUMBER % " ".join(f'"{number}"' for number in known[start:start + 300]))
        by_ticker = linked(BY_TICKER)
    except (RuntimeError, KeyError) as error:
        print(f"NOT SAVED: {error}. The existing file was left untouched.")
        return 0
    links = {t: by_number.get(numbers.get(t), set()) | by_ticker.get(t.replace("-", "."), set()) for t in companies.index}
    found = {}
    # Names are only looked up for companies whose linked article is missing or doesn't fit.
    for guessing in (False, True):
        wanted = [t for t in companies.index if t not in found]
        guesses = {t: {companies[t], re.sub(r"^The ", "", companies[t]), f"{companies[t]} (company)"} if guessing else set() for t in wanted}
        titles = sorted(set().union(*(guesses[t] if guessing else links[t] for t in wanted)))
        print(f"Asking Wikipedia for {len(titles)} articles", flush=True)
        pages = openings(titles)
        found |= {t: row for t in wanted if (row := describe(companies[t], links[t], guesses[t], pages))}
    rows = {t: found.get(t) or rows.get(t) for t in companies.index}
    rows = {t: row for t, row in rows.items() if row}
    if not enough(rows, companies.index, MIN_COVERAGE):
        print(f"NOT SAVED: only {len(rows)} companies had an article. The existing file was left untouched.")
        return 0
    pd.DataFrame.from_dict(rows, orient="index").rename_axis("ticker").to_csv(ABOUT_FILE)
    print(f"Saved {len(rows)} of {len(companies)} companies, {len(found)} of them new")
    return 0


if __name__ == "__main__":
    sys.exit(main())

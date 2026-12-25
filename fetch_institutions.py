"""Collects what large investors owned at the end of the past quarters, from the SEC's Form 13F data sets.

Usage:  SEC_USER_AGENT="..." python fetch_institutions.py
Output: data/ownership_history.csv.gz    the share of each company that institutions held, and how many, by quarter
        data/ownership_holders.parquet   the largest holders of each company, with their share by quarter

Everything comes from the SEC, whose data is free to use:
    Form 13F data sets          every holding, in files of three months of reports, about 110 MB each
    fails-to-deliver lists      which symbol a CUSIP number belongs to
    XBRL frames                 how many shares each company had, one request per quarter
www.sec.gov answers only programs that give a real contact, so this runs where SEC_USER_AGENT is set (the repository's
secret). The value is never printed. The math is in institution_history.py. It takes about ten minutes.
"""

import io
import re
import sys
import time
import zipfile

import numpy as np
import pandas as pd
import requests

import institution_history as history
import sec_filings

DATA_DIR = sec_filings.BASE_DIR / "data"
HISTORY_FILE, HOLDERS_FILE = DATA_DIR / "ownership_history.csv.gz", DATA_DIR / "ownership_holders.parquet"
SITE = "https://www.sec.gov"
HOLDINGS_PAGE = SITE + "/data-research/sec-markets-data/form-13f-data-sets"
FAILS_PAGE = SITE + "/data-research/sec-markets-data/fails-deliver-data"
FRAMES_URL = "https://data.sec.gov/api/xbrl/frames/{}/shares/CY{}Q{}I.json"
COUNTS = ("us-gaap/CommonStockSharesOutstanding", "dei/EntityCommonStockSharesOutstanding")
QUARTERS = 8
REPORTING_DAYS = 46  # a quarter counts as known this long after its end
FAILS_FILES = 2 * 3 * (QUARTERS + 1)  # two a month
LINES = 1_000_000


def download(url):
    for wait in sec_filings.RETRY_WAITS:
        time.sleep(wait)
        try:
            answer = requests.get(url, headers=sec_filings.SEC_HEADERS, timeout=300)
            if answer.ok:
                time.sleep(0.2)
                return answer.content
            problem = f"HTTP {answer.status_code}"
        except requests.RequestException as error:
            problem = type(error).__name__
    raise ConnectionError(f"{url.rsplit('/', 1)[-1]}: {problem}")


def links(page):
    """The zip files a page offers, newest first, as it lists them."""
    return [SITE + link if link.startswith("/") else link for link in dict.fromkeys(re.findall(r'href="([^"]+\.zip)"', download(page).decode("utf8", "replace")))]


def past_quarters(today):
    """The ends of the last QUARTERS quarters whose reports are due, oldest first."""
    return pd.date_range(end=today - pd.Timedelta(days=REPORTING_DAYS), periods=QUARTERS, freq="QE").normalize()


def read_fails(files):
    found = []
    for url in files:
        with zipfile.ZipFile(io.BytesIO(download(url))) as pack, pack.open(pack.namelist()[0]) as file:
            table = pd.read_csv(file, sep="|", usecols=[0, 1, 2], names=["date", "cusip", "symbol"], header=0, dtype=str, encoding="latin1", keep_default_na=False, on_bad_lines="skip")
        found.append(table[table["cusip"].str.len().eq(9)].drop_duplicates(["cusip", "symbol"], keep="last"))
    return pd.concat(found, ignore_index=True)


def read_holdings(url, quarters, tickers):
    """(the reports in one data set, their lines for our stocks): whole shares only, no options and no bonds. None if
    the set has no report on these quarters."""
    with zipfile.ZipFile(io.BytesIO(download(url))) as pack:
        def table(name, columns, **more):
            path = next(item for item in pack.namelist() if item.upper().endswith(name))
            return pd.read_csv(pack.open(path), sep="\t", usecols=columns, dtype=str, keep_default_na=False, quoting=3, on_bad_lines="skip", **more)

        sent = table("SUBMISSION.TSV", ["ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"])
        cover = table("COVERPAGE.TSV", ["ACCESSION_NUMBER", "AMENDMENTTYPE", "FILINGMANAGER_NAME"])
        sent = sent.merge(cover, on="ACCESSION_NUMBER", how="left")
        sent.columns = ["accession", "filed", "kind", "cik", "period", "amendment", "manager"]
        sent["filed"], sent["period"] = (pd.to_datetime(sent[name], format="%d-%b-%Y", errors="coerce") for name in ("filed", "period"))
        sent = sent[sent["kind"].isin((history.REPORT, history.AMENDED)) & sent["period"].isin(quarters)]
        if sent.empty:  # an older set than these quarters need
            return None
        sent["amendment"] = sent["amendment"].fillna("").str.upper().str.strip()
        period, lines = sent.set_index("accession")["period"], []
        for part in table("INFOTABLE.TSV", ["ACCESSION_NUMBER", "CUSIP", "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL"], chunksize=LINES):
            part.columns = ["accession", "cusip", "value", "shares", "type", "option"]
            part["cusip"] = part["cusip"].str.upper().str.strip().str.zfill(9)
            part = part[part["cusip"].isin(tickers) & part["type"].str.strip().ne("PRN") & part["option"].str.strip().eq("") & part["accession"].isin(period.index)]
            part = part[["accession", "cusip"]].assign(value=pd.to_numeric(part["value"], errors="coerce"), shares=pd.to_numeric(part["shares"], errors="coerce"))
            lines.append(part[part["shares"] > 0])
    lines = pd.concat(lines, ignore_index=True)
    return sent, lines.assign(period=lines["accession"].map(period))


def shares_outstanding(quarters):
    """{(company number, quarter): shares}, as the company reported them for the end of that quarter."""
    found = {}
    for name in reversed(COUNTS):  # the balance sheet's count wins over the one on the cover, which is from weeks later
        for quarter in quarters:
            answer = sec_filings.get_json(FRAMES_URL.format(name, quarter.year, quarter.quarter)) or {}
            found |= {(item["cik"], quarter): float(item["val"]) for item in answer.get("data", []) if item["val"] > 0}
    return found


def combine(sent, lines, tickers, closes, now, counted, ciks, quarters):
    """(the history table, the holders table)"""
    sent = sent.drop_duplicates("accession")
    lines = lines[lines["accession"].isin(set(history.reports_that_count(sent)))]
    before = len(lines)
    usual = history.usual_prices(lines)
    lines = history.without_mistakes(lines, usual)
    print(f"{before:,} lines, {before - len(lines):,} left out for an impossible price", flush=True)

    splits = {}
    for (cusip, quarter), price in usual.items():
        column = tickers[cusip]
        close = closes[column].get(quarter, np.nan) if column in closes else np.nan
        splits[cusip, quarter] = history.split_since(price, close) if price > 0 and close > 0 else 1.0
    refused = [key for key, split in splits.items() if split is None]
    print(f"{len(refused):,} of {len(splits):,} prices don't belong to the stock, such as", [(tickers[c], f"{q:%Y-%m}", round(usual[c, q], 2)) for c, q in refused[:12]], flush=True)
    lines = lines.assign(ticker=lines["cusip"].map(tickers), split=[splits[key] for key in zip(lines["cusip"], lines["period"])]).dropna(subset=["split"])
    lines["shares"] *= lines["split"]
    split_of = lines.groupby(["ticker", "period"])["split"].median()
    who = sent.set_index("accession")["cik"]
    lines["cik"] = lines["accession"].map(who)
    held = lines.groupby(["ticker", "cik", "period"])["shares"].sum().reset_index()

    issued, last = {}, quarters[-1]
    for ticker in held["ticker"].unique():
        cik, today = ciks.get(ticker), now.get(ticker, np.nan)
        for quarter in quarters:
            issued[ticker, quarter] = history.shares_then(
                counted.get((cik, quarter), np.nan), split_of.get((ticker, quarter), 1.0), today,
                counted.get((cik, last), np.nan), split_of.get((ticker, last), 1.0))
    held["share"] = held["shares"] / [issued[key] for key in zip(held["ticker"], held["period"])]
    held = held[held["share"].notna() & (held["share"] <= 1)]

    total = held.groupby(["ticker", "period"])["share"].agg(["sum", "size"]).reset_index()
    total.columns = ["ticker", "quarter", "institutions", "institutionCount"]
    possible = total["institutions"] <= history.MOST_OWNED
    print(f"{len(total):,} quarters of {total['ticker'].nunique():,} stocks, {(~possible).sum():,} left out for more than {history.MOST_OWNED:.0%}", flush=True)
    total = total[possible]
    held = held.merge(total[["ticker", "quarter"]], left_on=["ticker", "period"], right_on=["ticker", "quarter"])

    names = sent.sort_values("filed").drop_duplicates("cik", keep="last").set_index("cik")["manager"].map(history.tidy)
    columns, rows = [f"{quarter:%Y-%m-%d}" for quarter in quarters], []
    for ticker, group in held.groupby("ticker"):
        table = group.pivot(index="cik", columns="period", values="share").reindex(columns=quarters)
        table.columns = columns
        kept = table.loc[history.largest(table, columns)]
        rows.append(kept.assign(ticker=ticker, holder=kept.index.map(names)))
    holders = pd.concat(rows, ignore_index=True)[["ticker", "holder", *columns]]
    return total.assign(quarter=total["quarter"].dt.strftime("%Y-%m-%d"), institutions=total["institutions"].round(5)), holders.astype(dict.fromkeys(columns, "float32"))


def main():
    quarters = past_quarters(pd.Timestamp.now().normalize())
    stocks = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False, na_values=[""]).set_index("ticker")
    closes = pd.read_csv(DATA_DIR / "monthly_closes.csv.gz", index_col="date", parse_dates=["date"])
    tickers = history.symbols_of(read_fails(links(FAILS_PAGE)[:FAILS_FILES]), stocks.index)
    print(f"{len(set(tickers.values())):,} of {len(stocks):,} stocks have a CUSIP number", flush=True)
    counted = shares_outstanding(quarters)
    sets = [found for url in links(HOLDINGS_PAGE)[:QUARTERS + 1] if (found := read_holdings(url, quarters, tickers))]
    sent, lines = (pd.concat(parts, ignore_index=True) for parts in zip(*sets))
    total, holders = combine(sent, lines, tickers, closes, stocks["sharesOutstanding"], counted, sec_filings.load_ciks(), quarters)
    if total["ticker"].nunique() < len(stocks) / 2:
        sys.exit("Too few stocks were matched, so the old files stay.")
    total.to_csv(HISTORY_FILE, index=False, compression={"method": "gzip", "mtime": 0})
    holders.to_parquet(HOLDERS_FILE, index=False)
    print(f"Saved {len(total):,} quarters and {len(holders):,} holders", flush=True)


if __name__ == "__main__":
    main()

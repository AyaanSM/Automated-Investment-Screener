"""Collects what large investors owned at the end of the past quarters, from the SEC's Form 13F data sets.

Usage:  SEC_USER_AGENT="..." python fetch_institutions.py [--again]
Output: data/ownership_history.parquet   the share of each company that institutions held, and how many, by quarter
        data/ownership_holders.parquet   the largest holders of each company, with their share by quarter

Everything comes from the SEC, whose data is free to use:
    Form 13F data sets          every holding, in files of three months of reports, about 110 MB each
    fails-to-deliver lists      which symbol a CUSIP number belongs to
    XBRL frames                 how many shares each company had, one request per quarter
www.sec.gov answers only programs that give a real contact, so this runs where SEC_USER_AGENT is set (the repository's
secret). The value is never printed. The math is in institution_history.py. It takes about
ten minutes, and only when a new quarter is out: every three months, two weeks after the reports were due.
"""

import io
import re
import sys
import time
import zipfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import requests

import institution_history as history
import sec_filings
from statements import QUARTER

DATA_DIR = sec_filings.BASE_DIR / "data"
HISTORY_FILE, HOLDERS_FILE = DATA_DIR / "ownership_history.parquet", DATA_DIR / "ownership_holders.parquet"
SITE = "https://www.sec.gov"
HOLDINGS_PAGE = SITE + "/data-research/sec-markets-data/form-13f-data-sets"
FAILS_PAGE = SITE + "/data-research/sec-markets-data/fails-deliver-data"
FRAMES_URL = "https://data.sec.gov/api/xbrl/frames/{}/shares/CY{}Q{}I.json"
COUNTS = ("us-gaap/CommonStockSharesOutstanding", "dei/EntityCommonStockSharesOutstanding")
QUARTERS = 8
NEAR_DAYS = 46  # between the end of a fiscal quarter and of a calendar one
REPORTING_DAYS = 46  # investors have 45 days to report
FAILS_FILES = 2 * 3 * (QUARTERS + 1)  # two a month
LINES = 1_000_000
PART = 5000  # rows the app has to read to find one company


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


def past_quarters(newest):
    """The ends of the last QUARTERS quarters covered by the newest data set, oldest first.

    A set is named after the days its reports came in, as in 01sep2026-30nov2026_form13f.zip. It appears some days later."""
    until = pd.to_datetime(re.search(r"-(\d{2}[a-z]{3}\d{4})_form13f", newest).group(1), format="%d%b%Y")
    return pd.date_range(end=until - pd.Timedelta(days=REPORTING_DAYS), periods=QUARTERS, freq="QE")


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
    """Two times {(ticker, quarter): shares}: from the balance sheet, and from the cover, which is some weeks newer."""
    ciks, out = {}, []
    for ticker, cik in sec_filings.load_ciks().items():
        ciks.setdefault(cik, []).append(ticker)
    for name in COUNTS:
        found = {}
        for quarter in quarters:
            answer = sec_filings.get_json(FRAMES_URL.format(name, quarter.year, quarter.quarter)) or {}
            found |= {(ticker, quarter): float(item["val"]) for item in answer.get("data", []) if item["val"] > 0 for ticker in ciks.get(item["cik"], [])}
        out.append(found)
    return out


def average_shares(statements, quarters):
    """{(ticker, quarter): shares} behind the earnings per share, already in today's shares, for the nearest quarter."""
    rows, found = statements[statements["kind"].eq(QUARTER) & (statements["shares"] > 0)], {}
    ends = pd.to_datetime(rows["periodEnd"])
    for quarter in quarters:
        away = (ends - quarter).abs()
        near = rows[away <= pd.Timedelta(days=NEAR_DAYS)].assign(away=away).sort_values("away").drop_duplicates("ticker")
        found |= {(ticker, quarter): shares * 1e6 for ticker, shares in zip(near["ticker"], near["shares"])}
    return found


def combine(sent, lines, tickers, closes, now, counts, quarters):
    """(the history table, the holders table). counts holds the balance sheets', the covers' and the average shares."""
    sent = sent.drop_duplicates("accession")
    kept = history.reports_that_count(sent)
    lines = lines[lines["accession"].isin(kept)].groupby(["accession", "cusip", "period"], sort=False)[["value", "shares"]].sum().reset_index()
    lines = lines.assign(cik=lines["accession"].map(sent.set_index("accession")["cik"]), added=lines["accession"].map(kept))
    lines = history.without_repeats(lines)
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
    sent = sent.assign(manager=sent["manager"].fillna("").map(history.one_family))
    sent["cik"] = sent["cik"].where(sent["manager"].ne("Vanguard"), "Vanguard")
    lines["cik"] = lines["accession"].map(sent.set_index("accession")["cik"])
    held = lines.groupby(["ticker", "cik", "period"])["shares"].sum().reset_index()

    issued, last = {}, quarters[-1]
    for ticker in held["ticker"].unique():
        today, line = now.get(ticker, np.nan), []
        for quarter in quarters:
            splits_then = split_of.get((ticker, quarter), 1.0), split_of.get((ticker, last), 1.0)
            sheet, cover = (history.shares_then(count.get((ticker, quarter), np.nan), splits_then[0], today, count.get((ticker, last), np.nan), splits_then[1]) for count in counts[:2])
            average = counts[2]
            line.append(history.best_count(sheet, cover, today * average.get((ticker, quarter), np.nan) / average.get((ticker, last), np.nan)))
        line = pd.Series(line, index=quarters, dtype=float).interpolate(limit_area="inside")  # NVIDIA's quarters end a month later, so one is missing
        issued |= {(ticker, quarter): shares for quarter, shares in line.items()}
    held["share"] = held["shares"] / [issued[key] for key in zip(held["ticker"], held["period"])]
    held = held[held["share"].notna() & (held["share"] <= 1)]

    total = held.groupby(["ticker", "period"])["share"].agg(["sum", "size"]).reset_index()
    total.columns = ["ticker", "quarter", "institutions", "institutionCount"]
    possible = history.possible(total)
    print(f"{len(total):,} quarters of {total['ticker'].nunique():,} stocks, {(~possible).sum():,} left out as impossible", flush=True)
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
    offered = links(HOLDINGS_PAGE)
    quarters = past_quarters(offered[0])
    if HOLDERS_FILE.exists() and "--again" not in sys.argv and f"{quarters[-1]:%Y-%m-%d}" in pq.read_schema(HOLDERS_FILE).names:
        print(f"The quarter to {quarters[-1]:%B %Y} is already saved. --again reads it once more.")
        return
    stocks = pd.read_csv(DATA_DIR / "stock_data.csv", keep_default_na=False, na_values=[""]).set_index("ticker")
    closes = pd.read_csv(DATA_DIR / "monthly_closes.csv.gz", index_col="date", parse_dates=["date"])
    tickers = history.symbols_of(read_fails(links(FAILS_PAGE)[:FAILS_FILES]), stocks.index)
    print(f"{len(set(tickers.values())):,} of {len(stocks):,} stocks have a CUSIP number", flush=True)
    more = DATA_DIR / "statements_more.parquet"  # the smaller companies, published with the market data
    statements = pd.concat(pd.read_parquet(path, columns=["ticker", "kind", "periodEnd", "shares"]) for path in (DATA_DIR / "statements.parquet", more) if path.exists()).reset_index(drop=True)
    counts = [*shares_outstanding(quarters), average_shares(statements, quarters)]
    sets = [found for url in offered[:QUARTERS + 1] if (found := read_holdings(url, quarters, tickers))]
    sent, lines = (pd.concat(parts, ignore_index=True) for parts in zip(*sets))
    total, holders = combine(sent, lines, tickers, closes, stocks["sharesOutstanding"], counts, quarters)
    if total["ticker"].nunique() < len(stocks) / 2:
        sys.exit("Too few stocks were matched, so the old files stay.")
    # The app reads one company at a time, straight from the file, so the rows of a company stand together.
    total.sort_values(["ticker", "quarter"]).to_parquet(HISTORY_FILE, index=False, row_group_size=PART)
    holders.to_parquet(HOLDERS_FILE, index=False, row_group_size=PART)
    print(f"Saved {len(total):,} quarters and {len(holders):,} holders", flush=True)


if __name__ == "__main__":
    main()

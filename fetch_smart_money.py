"""Collects what the investors in investor_list.py own, from their Form 13F reports to the SEC.

Usage:  SEC_USER_AGENT="..." python fetch_smart_money.py
Output: data/smart_money.parquet          each investor's latest holdings beside those of the quarter before
        data/smart_money_moves.parquet    what each investor bought and sold in each quarter of the past year
        data/smart_money_quarters.csv     how much each investor reported in the past quarters, and when

www.sec.gov answers only programs that give a real contact, so this runs where SEC_USER_AGENT is set (the repository's
secret). The value is never printed. The math is in smart_money.py. It takes about five minutes.
"""

import re
import sys
import xml.etree.ElementTree as ElementTree
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import fetch_institutions as institutions
import institution_history as history
import sec_filings
import smart_money
from investor_list import INVESTORS

DATA_DIR = sec_filings.BASE_DIR / "data"
HOLDINGS_FILE, MOVES_FILE, QUARTERS_FILE = (DATA_DIR / name for name in ("smart_money.parquet", "smart_money_moves.parquet", "smart_money_quarters.csv"))
FILINGS_URL = "https://data.sec.gov/submissions/CIK{:010d}.json"
REPORT_URL = institutions.SITE + "/Archives/edgar/data/{}/{}/{}.txt"  # everything that was sent, in one file
QUARTERS = 5  # one more than a year of changes needs
AT_ONCE = 3  # investors. The SEC allows 10 requests a second
FAILS_FILES = 24  # a year of lists, two a month, which name nearly every security


def reports(cik):
    """The investor's 13F reports of the last QUARTERS quarters, with the columns history.reports_that_count needs."""
    recent = pd.DataFrame(sec_filings.get_json(FILINGS_URL.format(cik))["filings"]["recent"])
    found = recent[recent["form"].isin((history.REPORT, history.AMENDED))]
    found = pd.DataFrame({"accession": found["accessionNumber"], "cik": cik, "period": found["reportDate"], "filed": found["filingDate"], "kind": found["form"]})
    found = found[found["period"].isin(sorted(found["period"].unique())[-QUARTERS:])]
    return found.assign(amendment=[amendment_type(cik, row.accession) if row.kind == history.AMENDED else "" for row in found.itertuples()])


def parts(cik, accession):
    """The XML documents in one report: the cover page and the information table."""
    text = institutions.download(REPORT_URL.format(cik, accession.replace("-", ""), accession)).decode("utf8", "replace")
    return [part.strip() for part in re.findall(r"<XML>(.*?)</XML>", text, re.DOTALL | re.IGNORECASE)]


def _plain(xml):
    """The XML without namespaces, which differ from one sender to the next."""
    root = ElementTree.fromstring(xml)
    for item in root.iter():
        item.tag = item.tag.rsplit("}", 1)[-1]
    return root


def amendment_type(cik, accession):
    """What an amendment does, as its cover page says."""
    return next((kind.strip().upper() for part in parts(cik, accession) if (kind := _plain(part).findtext(".//amendmentType"))), "")


def read_lines(xml):
    """The holdings in one information table. Bonds, which are counted by face value, are left out."""
    rows = []
    for item in _plain(xml).iter("infoTable"):
        if (item.findtext(".//sshPrnamtType") or "").strip().upper() == "PRN":
            continue
        rows.append(((item.findtext("cusip") or "").strip().upper().zfill(9), (item.findtext("nameOfIssuer") or "").strip(),
                     (item.findtext("putCall") or "").strip().lower(), float(item.findtext(".//sshPrnamt") or 0), float(item.findtext("value") or 0)))
    lines = pd.DataFrame(rows, columns=["cusip", "name", "kind", "shares", "value"])
    return lines[lines["shares"] > 0]


def holdings(cik, accession):
    tables = [read_lines(part) for part in parts(cik, accession) if "infoTable" in part]
    if not tables:
        raise ValueError(f"no information table in {accession}")
    return pd.concat(tables, ignore_index=True)


def once(lines):
    """One line per security, without what an added report only repeats."""
    lines = lines.groupby(["cusip", "kind", "added"], as_index=False).agg({"name": "first", "shares": "sum", "value": "sum"})
    kept = history.without_repeats(lines.assign(cik=0, period=0, cusip=lines["cusip"] + lines["kind"])).index
    return lines.loc[kept].drop(columns="added")


def together(companies):
    """The lines of an investor who reports through more than one company. The same number of shares in two of them is one stake."""
    lines = pd.concat(companies, ignore_index=True).drop_duplicates(["cusip", "kind", "shares"])
    return lines.groupby(["cusip", "kind"], as_index=False).agg({"name": "first", "shares": "sum", "value": "sum"})


def collect(investor):
    """{quarter: (date filed, lines)} for one investor, across the companies it reported under."""
    sent = pd.concat([reports(cik) for cik in investor.ciks], ignore_index=True)
    sent = sent[sent["period"].isin(sorted(sent["period"].unique())[-QUARTERS:])]
    sent = sent.assign(added=sent["accession"].map(history.reports_that_count(sent))).dropna(subset=["added"])
    out = {}
    for period, group in sent.groupby("period"):
        companies = [once(pd.concat([holdings(row.cik, row.accession).assign(added=bool(row.added)) for row in own.itertuples()], ignore_index=True))
                     for _, own in group.groupby("cik")]
        out[period] = (group["filed"].max(), together(companies))
    return out


def label(lines, ours, symbols):
    """Adds our ticker, or the symbol in the name for a security that the app has no page for."""
    names = lines["name"].map(history.tidy).str.replace("S&p", "S&P")
    names = names.groupby(lines["cusip"]).transform(lambda same: same.mode()[0])  # one spelling for everybody
    symbol = lines["cusip"].map(symbols)
    ticker = lines["cusip"].map(ours).fillna("")
    return lines.assign(ticker=ticker.replace(smart_money.SAME_COMPANY), name=names.where(symbol.isna(), names + " (" + symbol.fillna("") + ")"))


def main():
    known = pd.concat(pd.read_csv(DATA_DIR / name, keep_default_na=False, na_values=[""], usecols=["ticker"])["ticker"] for name in ("stock_data.csv", "funds.csv"))
    closes = pd.read_csv(DATA_DIR / "monthly_closes.csv.gz", index_col="date", parse_dates=["date"])
    fails = institutions.read_fails(institutions.links(institutions.FAILS_PAGE)[:FAILS_FILES])
    ours = history.symbols_of(fails, [*known, *smart_money.SAME_COMPANY])
    symbols = fails.sort_values("date").drop_duplicates("cusip", keep="last").set_index("cusip")["symbol"].to_dict()

    def read(key):
        """One investor's reports, or None if they can't be read."""
        try:
            return collect(INVESTORS[key])
        except Exception as error:  # one investor's odd report must not cost all the others
            print(f"{INVESTORS[key].name}: {type(error).__name__} {str(error)[:120]}", flush=True)
            return None

    with ThreadPoolExecutor(AT_ONCE) as pool:
        found = dict(zip(INVESTORS, pool.map(read, INVESTORS)))
    failed = [key for key, reports_of in found.items() if reports_of is None]
    if len(failed) > len(INVESTORS) / 5:
        sys.exit("Too many reports failed, so the old files stay.")
    filed = {(key, period): day for key, reports_of in found.items() if reports_of for period, (day, _) in reports_of.items()}
    lines = pd.concat([lines.assign(investor=key, period=period) for key, reports_of in found.items() if reports_of for period, (_, lines) in reports_of.items()], ignore_index=True)
    lines = smart_money.settle(label(lines, ours, symbols), {period: closes[:period].iloc[-1].dropna().to_dict() for period in lines["period"].unique()})

    tables, moves, quarters = [], [], []
    for key, own in lines.groupby("investor", sort=False):
        ready = dict(list(own.groupby("period")))
        before = {period: ready.get(f"{pd.Timestamp(period) - pd.offsets.QuarterEnd():%Y-%m-%d}") for period in ready}
        for period, part in ready.items():
            stock, counts = part[part["kind"].eq(smart_money.STOCK)], {}
            if before[period] is not None:
                moved, counts = smart_money.moves(part, before[period])
                moves.append(moved.assign(investor=key, quarter=period))
            quarters.append((key, period, filed[key, period], round(stock["value"].sum()), stock["cusip"].nunique(), *(counts.get(name) for name in smart_money.COUNTS)))
        last = max(ready)
        tables.append(smart_money.compare(ready[last], before[last]).assign(investor=key))
        print(f"{INVESTORS[key].name}: {last}, ${quarters[-1][3] / 1e9:,.2f}B in {quarters[-1][4]:,} stocks", flush=True)
    table = pd.concat(tables, ignore_index=True)[smart_money.HOLDING_COLUMNS]
    moved = pd.concat(moves, ignore_index=True)[smart_money.MOVE_COLUMNS]
    totals = pd.DataFrame(quarters, columns=smart_money.QUARTER_COLUMNS).astype(dict.fromkeys(smart_money.COUNTS, "Int64"))
    if failed and MOVES_FILE.exists():  # they keep what was collected last time
        table, moved, totals = (pd.concat([new, old[old["investor"].isin(failed)]], ignore_index=True) for new, old in (
            (table, pd.read_parquet(HOLDINGS_FILE)), (moved, pd.read_parquet(MOVES_FILE)), (totals, pd.read_csv(QUARTERS_FILE))))
    table.to_parquet(HOLDINGS_FILE, index=False)
    moved.to_parquet(MOVES_FILE, index=False)
    totals.to_csv(QUARTERS_FILE, index=False)
    print(f"Saved {len(table):,} holdings and {len(moved):,} changes of {table['investor'].nunique()} investors. Failed: {failed}", flush=True)


if __name__ == "__main__":
    main()

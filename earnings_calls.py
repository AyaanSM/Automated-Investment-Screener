"""Which earnings calls a company held, and what can be opened for each of them.

Pure logic: no Streamlit, no network and no file access. calls_view.py draws it.

A US company reports each quarter's results to the SEC in a notice, and nearly always holds its call within a day of it, so
the calls are dated by those notices. Nobody offers a free list of links to each call's transcript that may be shown on
another site: Screener.in and StockAnalysis forbid copying theirs. So source() links to a company's page there instead.
"""

import re
from typing import NamedTuple

import pandas as pd

from countries import INDIA

BEFORE, AFTER = pd.Timedelta(days=7), pd.Timedelta(days=75)  # when a quarter's report can come, counted from its notice


class Call(NamedTuple):
    day: pd.Timestamp  # when the results came out
    release: str  # address of the announcement and its attachments
    report: str  # address of the quarterly or annual report, empty while it isn't out


def with_attachments(url):
    """The SEC's page with everything in a filing: the press release, and the slides if the company filed them."""
    found = re.fullmatch(r"(https://www\.sec\.gov/Archives/edgar/data/\d+/)(\d{10})(\d{2})(\d{6})/[^/]*", url)
    return f"{found[1]}{found[2]}{found[3]}{found[4]}/{found[2]}-{found[3]}-{found[4]}-index.htm" if found else url


def history(reports):
    """A company's calls, newest first. reports holds its reports and results announcements at the SEC.

    A company can send more than one notice before a report, such as an early warning. The one closest to the report has
    the results.
    """
    reports = reports.assign(filed=pd.to_datetime(reports["filed"]), period=pd.to_datetime(reports["period"]))
    releases = reports[reports["kind"].eq("release")]
    filings = reports[reports["kind"].isin(["annual", "quarterly"])].sort_values("filed")
    calls, taken = [], set()
    for report in filings.itertuples():
        wait = report.filed - releases["filed"]
        near = releases[wait.between(-BEFORE, AFTER) & ~releases.index.isin(taken)]
        if near.empty:
            continue
        best = (report.filed - near["filed"]).abs().idxmin()
        taken |= set(near.index[near["filed"] <= near.at[best, "filed"]])
        calls.append(Call(near.at[best, "period"], with_attachments(near.at[best, "url"]), report.url))
    # Results whose full report isn't out yet
    waiting = releases[~releases.index.isin(taken)]
    if len(filings):
        waiting = waiting[waiting["filed"] > filings["filed"].iloc[-1] + BEFORE]
    if len(waiting):
        last = waiting.loc[waiting["filed"].idxmax()]
        calls.append(Call(last["period"], with_attachments(last["url"]), ""))
    return sorted(calls, key=lambda call: call.day, reverse=True)


def source(ticker, country):
    """(site, address of the company's list of calls, what is there). Only linked to, never copied."""
    if country is INDIA:
        return "Screener.in", f"https://www.screener.in/company/{ticker.removesuffix(INDIA.suffix).replace('&', '%26')}/#documents", "Transcripts, slides, recordings"
    return "StockAnalysis", f"https://stockanalysis.com/stocks/{ticker.lower().replace('-', '.')}/transcripts/", "Transcripts, recordings"

"""Checks how reports that the SEC's data service leaves out are found and read. No network needed."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import point_in_time as pit
import sec_filings
import sec_reports

TODAY = "2026-12-24"
RECORD = {"cik": "0000092122", "filings": {"recent": {
    "accessionNumber": ["0000092122-26-000090", "0000092122-26-000080", "0000092122-26-000070", "0000092122-26-000060", "0000092122-24-000010"],
    "form": ["10-Q", "8-K", "10-Q", "10-Q", "10-Q"],
    "filingDate": ["2026-11-05", "2026-10-29", "2026-07-30", "2026-04-30", "2024-11-01"],
    "primaryDocument": ["so-20260930.htm", "so-8k.htm", "so-20260630.htm", "so-20260331.htm", "so-20240930.htm"],
    "isXBRL": [1, 1, 1, 1, 1],
}}}
REPORT = sec_reports.Report(92122, "0000092122-26-000090", "10-Q", "2026-11-05", "")


def companyfacts():
    entry = {"start": "2026-01-01", "end": "2026-03-31", "val": 7e9, "accn": "0000092122-26-000060", "form": "10-Q", "filed": "2026-04-30"}
    return {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [entry]}}}}}


def context(name, period, cik="0000092122", inside=""):
    return f'<context id="{name}"><entity><identifier scheme="http://www.sec.gov/CIK">{cik}</identifier>{inside}</entity><period>{period}</period></context>'


QUARTER = "<startDate>2026-07-01</startDate><endDate>2026-09-30</endDate>"
INSTANCE = f"""<?xml version="1.0" encoding="utf-8"?>
<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:us-gaap="http://fasb.org/us-gaap/2026" xmlns:so="http://southerncompany.com/20260930"
      xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
{context("q3", QUARTER)}
{context("day", "<instant>2026-09-30</instant>")}
{context("part", QUARTER, inside='<segment><explicitMember xmlns="http://xbrl.org/2006/xbrldi">so:GeorgiaPowerMember</explicitMember></segment>')}
{context("other", QUARTER, cik="0000041091")}
<unit id="usd"><measure>iso4217:USD</measure></unit>
<unit id="each"><divide><unitNumerator><measure>iso4217:USD</measure></unitNumerator><unitDenominator><measure>shares</measure></unitDenominator></divide></unit>
<us-gaap:Revenues contextRef="q3" unitRef="usd" decimals="-8">7800000000</us-gaap:Revenues>
<us-gaap:Revenues contextRef="q3" unitRef="usd" decimals="-6">7823000000</us-gaap:Revenues>
<us-gaap:Revenues contextRef="part" unitRef="usd" decimals="-6">3000000000</us-gaap:Revenues>
<us-gaap:NetIncomeLoss contextRef="other" unitRef="usd" decimals="-6">900000000</us-gaap:NetIncomeLoss>
<us-gaap:Assets contextRef="day" unitRef="usd" decimals="-6">150000000000</us-gaap:Assets>
<us-gaap:Goodwill contextRef="day" unitRef="usd" xsi:nil="true"/>
<us-gaap:EarningsPerShareDiluted contextRef="q3" unitRef="each" decimals="2">1.55</us-gaap:EarningsPerShareDiluted>
<so:OwnFigure contextRef="q3" unitRef="usd" decimals="-6">5</so:OwnFigure>
</xbrl>""".encode()


def test_finds_the_recent_reports_without_any_figure():
    found = sec_reports.missing(companyfacts(), RECORD, TODAY)
    assert [report.filed for report in found] == ["2026-07-30", "2026-11-05"]
    assert found[1].url == "https://www.sec.gov/Archives/edgar/data/92122/000009212226000090/so-20260930_htm.xml"
    assert sec_reports.missing(companyfacts(), None, TODAY) == []


def test_reads_only_exact_totals_of_the_company_itself():
    facts = companyfacts()
    assert sec_reports.add(facts, INSTANCE, REPORT) == 3
    tags = facts["facts"]["us-gaap"]
    assert set(tags) == {"Revenues", "Assets", "EarningsPerShareDiluted"}
    assert tags["Revenues"]["units"]["USD"][-1] == {
        "start": "2026-07-01", "end": "2026-09-30", "val": 7823e6, "accn": REPORT.number, "form": "10-Q", "filed": "2026-11-05",
    }
    assert tags["Assets"]["units"]["USD"] == [{"end": "2026-09-30", "val": 150e9, "accn": REPORT.number, "form": "10-Q", "filed": "2026-11-05"}]
    assert set(tags["EarningsPerShareDiluted"]["units"]) == {"USD/shares"}
    assert sec_reports.missing(facts, RECORD, TODAY)[-1].filed == "2026-07-30"
    assert pit.tidy_facts(facts)["end"].max() == pd.Timestamp("2026-09-30")


@pytest.mark.parametrize("agent, newest", [("someone", "2026-09-30"), ("", "2026-03-31")])
def test_added_once_a_day_and_only_with_contact_details(tmp_path, monkeypatch, agent, newest):
    asked = []

    class Answer:
        content = INSTANCE

        def __init__(self, url):
            self.url = url

        def json(self):
            return RECORD if "submissions" in self.url else companyfacts()

    def get(url, headers=None):
        asked.append(url)
        if "20260630" in url:
            raise RuntimeError("HTTP 503")
        return Answer(url)

    monkeypatch.setenv("SEC_USER_AGENT", agent)
    monkeypatch.setattr(sec_filings, "CACHE_DIR", tmp_path / "facts")
    monkeypatch.setattr(sec_filings, "RECORD_DIR", tmp_path / "records")
    monkeypatch.setattr(sec_filings, "_failures", [])
    monkeypatch.setattr(sec_filings, "_get", get)
    monkeypatch.setattr(sec_reports, "LOOK_BACK", 10_000)  # so that the test doesn't depend on today's date
    first = sec_filings.load_facts(92122)
    count = len(asked)
    assert first["end"].max() == pd.Timestamp(newest)
    assert sec_filings.load_facts(92122).equals(first) and len(asked) == count

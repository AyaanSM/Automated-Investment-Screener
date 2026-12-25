"""Checks the earnings calls among the documents on a stock's page. No network needed."""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import calls_view
import earnings_calls as calls

FOLDER = "https://www.sec.gov/Archives/edgar/data/320187/"


def reports(*rows):
    return pd.DataFrame(rows, columns=["kind", "filed", "period", "url"])


NIKE = reports(
    ("release", "2026-12-17", "2026-12-17", "a"), ("quarterly", "2026-10-02", "2026-08-31", "b"), ("release", "2026-10-01", "2026-10-01", "c"),
    ("annual", "2026-07-15", "2026-05-31", "d"), ("release", "2026-06-30", "2026-06-30", "e"), ("release", "2026-06-23", "2026-06-16", "early warning"),
)


def test_filing_page():
    assert calls.with_attachments(FOLDER + "000032018726000222/nke-20261217.htm") == FOLDER + "000032018726000222/0000320187-26-000222-index.htm"
    assert calls.with_attachments("https://example.com/a.htm") == "https://example.com/a.htm"


def test_each_call_has_its_announcement_and_report():
    assert [(f"{c.day:%b %Y}", c.release, c.report) for c in calls.history(NIKE)] == [("Dec 2026", "a", ""), ("Oct 2026", "c", "b"), ("Jun 2026", "e", "d")]


def test_a_report_on_the_day_of_its_announcement_or_before_it():
    found = calls.history(reports(("quarterly", "2026-10-30", "2026-09-30", "r"), ("release", "2026-10-31", "2026-10-31", "a")))
    assert [(c.release, c.report) for c in found] == [("a", "r")]


def test_an_announcement_counts_once():
    found = calls.history(reports(("quarterly", "2026-05-01", "2026-03-31", "q1"), ("quarterly", "2026-07-01", "2026-05-31", "q2"), ("release", "2026-04-28", "2026-04-28", "a")))
    assert [(c.release, c.report) for c in found] == [("a", "q1")]


def test_nothing_filed():
    assert calls.history(reports()) == []


def test_box():
    nike = calls_view.box(NIKE)
    assert nike.count("<li>") == 3 and nike.count("Not out yet") == 1
    assert "None on record" in calls_view.box(reports())


def test_no_links_to_competing_sites():
    """Samir's rule: visitors are never sent to another stock research site."""
    root = Path(__file__).resolve().parent.parent
    code = "".join(path.read_text() for path in root.glob("*.py")).lower()
    for site in ("screener.in/", "stockanalysis.com", "simplywall.st", "finviz.com", "tipranks.com", "gurufocus.com", "macrotrends.net", "koyfin.com", "trendlyne.com", "tickertape.in"):
        assert site not in code, site

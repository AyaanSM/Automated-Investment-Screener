"""Checks the earnings calls on a stock's page. No network needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import earnings_calls as calls
import fetch_calls
from countries import INDIA, US

FOLDER = "https://www.sec.gov/Archives/edgar/data/320187/"


def stamp(text, zone="America/New_York"):
    return int(pd.Timestamp(text, tz=zone).timestamp())


def results(*rows):
    columns = ["periodEnd", "reported", "eps", "forecast", "currency", "revenue", "profit"]
    return pd.DataFrame([(end, stamp(when), *rest) for end, when, *rest in rows], columns=columns)


def periods(*rows):
    return pd.DataFrame([("quarter", *row) for row in rows], columns=["kind", "periodEnd", "revenue", "netIncome", "eps"])


def reports(*rows):
    return pd.DataFrame(rows, columns=["kind", "filed", "period", "url"])


NONE_RELEASED = reports()
CLOSES = pd.Series([100.0, 101.0, 110.0, 90.0], index=pd.to_datetime(["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]))


def call(**changes):
    empty = dict.fromkeys(("eps", "forecast", "sales_growth", "margin", "margin_before", "move"), np.nan)
    day = pd.Timestamp("2026-12-17")
    return calls.Call(**{"day": day, "end": day, "verdict": "", "currency": "USD", "results": "", "report": "", **empty, **changes})


def test_verdict():
    assert calls.verdict(0.72, 0.13) == calls.BEAT
    assert calls.verdict(-0.50, -0.40) == calls.MISSED
    assert calls.verdict(0.37, 0.37319) == calls.MET  # the same in whole cents
    assert calls.verdict(1.0, np.nan) == ""


def test_reaction_covers_the_day_before_to_the_day_after():
    assert calls.reaction(CLOSES, pd.Timestamp("2026-12-17")) == pytest.approx(0.10)
    assert calls.reaction(CLOSES, pd.Timestamp("2026-12-19")) == pytest.approx(90 / 110 - 1)  # a Saturday
    assert np.isnan(calls.reaction(CLOSES, pd.Timestamp("2026-12-21")))  # the day after hasn't come
    assert np.isnan(calls.reaction(CLOSES.iloc[:0], pd.Timestamp("2026-12-17")))


def test_filing_page():
    assert calls.with_attachments(FOLDER + "000032018726000222/nke-20261217.htm") == FOLDER + "000032018726000222/0000320187-26-000222-index.htm"
    assert calls.with_attachments("https://example.com/a.htm") == "https://example.com/a.htm"


def test_history_joins_yahoo_the_statements_and_the_filings():
    filed = reports(
        ("release", "2026-12-17", "2026-12-17", "a"), ("quarterly", "2026-10-02", "2026-08-31", "b"), ("release", "2026-10-01", "2026-10-01", "c"),
        ("annual", "2026-07-15", "2026-05-31", "d"), ("release", "2026-06-30", "2026-06-30", "e"), ("release", "2026-06-23", "2026-06-16", "early warning"),
    )
    yahoo = results(("2026-11-30", "2026-12-17 16:15", 0.37, 0.50, "USD", 90e6, 9e6), ("2026-08-31", "2026-10-01 16:15", 0.48, 0.44, "USD", 80e6, 8e6))
    own = periods(("2025-11-30", 100.0, 20.0, 0.5), ("2026-05-31", 70.0, 7.0, 0.7), ("2026-08-31", 80.0, 8.0, 0.48))
    found = calls.history(yahoo, own, filed, CLOSES, US)
    assert [(c.results, c.report) for c in found] == [("a", ""), ("c", "b"), ("e", "d")]
    assert found[0].sales_growth == pytest.approx(-0.10) and found[0].margin == pytest.approx(0.10) and found[0].margin_before == pytest.approx(0.20)
    assert found[0].move == pytest.approx(0.10) and found[0].verdict == calls.MISSED
    assert found[2].day == pd.Timestamp("2026-06-30") and found[2].eps == 0.7 and found[2].verdict == ""


def test_one_announcement_counts_for_one_quarter():
    own = periods(("2025-09-30", 100.0, 10.0, 1.0), ("2025-12-31", 100.0, 10.0, 1.0))
    found = calls.history(results(), own, reports(("release", "2026-01-14", "2026-01-14", "a")), CLOSES, US)
    assert [c.end for c in found] == [pd.Timestamp("2025-12-31")]


def test_quarters_that_end_weeks_apart_in_two_sources_are_one():
    yahoo = results(("2026-05-31", "2026-05-28 16:15", 4.9, 4.8, "USD", 100e6, 10e6))
    found = calls.history(yahoo, periods(("2026-05-10", 100.0, 10.0, 4.9)), NONE_RELEASED, CLOSES, US)
    assert [(c.day, c.end) for c in found] == [(pd.Timestamp("2026-05-28"), pd.Timestamp("2026-05-10"))]


def test_yahoos_sales_are_left_out_when_they_are_counted_another_way():
    yahoo = results(("2026-11-30", "2026-12-17 16:15", 0.37, 0.50, "USD", 90e6, 9e6), ("2026-08-31", "2026-10-01 16:15", 0.48, 0.44, "USD", 95e6, 8e6))
    own = periods(("2025-11-30", 100.0, 20.0, 0.5), ("2026-08-31", 80.0, 8.0, 0.48))
    assert np.isnan(calls.history(yahoo, own, NONE_RELEASED, CLOSES, US)[0].sales_growth)


def test_indian_results_use_the_day_in_india():
    yahoo = results(("2026-09-30", "2026-11-04 20:00", 27.0, 17.0, "INR", 2e11, 1e10))  # already the 5th in India
    found = calls.history(yahoo, pd.DataFrame(), NONE_RELEASED, CLOSES, INDIA)
    assert found[0].day == pd.Timestamp("2026-11-05") and found[0].margin == pytest.approx(0.05)


def test_quarters_without_a_date_are_shown_only_when_there_is_nothing_better():
    own = periods(*((f"{year}-{month}", 100.0, 10.0, 1.0) for year in (2025, 2026) for month in ("03-31", "06-30", "09-30")))
    found = calls.history(results(), own, NONE_RELEASED, CLOSES, INDIA)
    assert [c.end.month for c in found] == [9, 6, 3, 9] and all(pd.isna(c.day) and np.isnan(c.move) for c in found)
    dated = calls.history(results(("2026-09-30", "2026-11-04 10:00", 1.0, 1.0, "INR", None, None)), own, NONE_RELEASED, CLOSES, INDIA)
    assert len(dated) == 1


def test_nothing_known():
    assert calls.history(results(), pd.DataFrame(), NONE_RELEASED, CLOSES.iloc[:0], US) == []
    assert calls.questions([]) == [] and calls.record([]) == (0, 0) and calls.usual_move([]) is None


def test_questions_follow_the_figures():
    asked = calls.questions([call(sales_growth=-0.11, margin=0.05, margin_before=0.09, move=-0.08, verdict=calls.BEAT)])
    assert [fact for fact, _ in asked] == [
        "Sales fell 11% from a year earlier.", "Net profit was 5.0% of sales, down from 9.0% a year earlier.",
        "The stock fell 8% around the results although profit beat the forecast.",
    ]
    assert calls.questions([call()]) == []
    assert calls.questions([call(sales_growth=0.73), call(sales_growth=3.81)]) == []
    assert "slowed to 10%, from 30%" in calls.questions([call(sales_growth=0.10), call(sales_growth=0.30)])[0][0]


def test_summary_figures():
    found = [call(verdict=calls.BEAT, move=0.02), call(verdict=calls.MISSED, move=-0.06), call(move=0.04)]
    assert calls.record(found) == (1, 2) and calls.usual_move(found) == pytest.approx(0.04)


def test_source_addresses():
    assert calls.source("BRK-B", US)[1] == "https://stockanalysis.com/stocks/brk.b/transcripts/"
    assert calls.source("M&M.NS", INDIA)[1] == "https://www.screener.in/company/M%26M/#documents"


ANSWER = {
    "earnings": {
        "earningsChart": {"quarterly": [
            {"fiscalQuarter": "2Q2027", "actual": 0.37, "estimate": 0.373, "periodEndDate": 1795996800, "reportedDate": 1797542100},
            {"fiscalQuarter": "3Q2027", "estimate": 0.2, "periodEndDate": 1803772800},
        ]},
        "financialsChart": {"quarterly": [{"fiscalQuarter": "2Q2027", "revenue": 11023000000, "earnings": 543000000}]}, "financialCurrency": "USD",
    },
    "earningsHistory": {"history": [{"quarter": {"raw": 1795996800}, "currency": "USD"}]},
    "calendarEvents": {"earnings": {"earningsDate": [1806436800], "earningsCallDate": [], "isEarningsDateEstimate": True}},
}


def test_parse_yahoo():
    rows, company = fetch_calls.parse("NKE", ANSWER)
    assert len(rows) == 1  # the quarter that hasn't been reported is left out
    assert rows[0]["periodEnd"] == "2026-11-30" and rows[0]["revenue"] == 11023000000 and rows[0]["currency"] == "USD"
    assert company["callTime"] is None and company["nextResults"] == 1806436800
    assert fetch_calls.parse("X", {}) == ([], {"ticker": "X", "callTime": None, "nextResults": None, "nextIsEstimate": True})


def test_saved_quarters_are_kept_and_corrected():
    old = pd.DataFrame({"ticker": ["A", "A"], "periodEnd": ["2025-12-31", "2026-03-31"], "eps": [1.0, 2.0]})
    new = pd.DataFrame({"ticker": ["A", "A"], "periodEnd": ["2026-03-31", "2026-06-30"], "eps": [2.5, 3.0]})
    assert list(fetch_calls.merged(old, new)["eps"]) == [1.0, 2.5, 3.0]

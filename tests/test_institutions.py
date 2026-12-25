"""Checks the ownership history from the SEC's 13F reports. No network needed."""

import numpy as np
import pandas as pd
import pytest

import fetch_institutions as source
import institution_history as history

BEFORE, LAST = pd.Timestamp("2026-06-30"), pd.Timestamp("2026-09-30")


def test_the_last_full_report_counts_with_what_was_added_after_it():
    rows = [("a", "1", "2026-08-01", "13F-HR", ""), ("b", "1", "2026-08-05", "13F-HR/A", "NEW HOLDINGS"), ("c", "1", "2026-08-09", "13F-HR/A", "RESTATEMENT"),
            ("d", "1", "2026-08-12", "13F-HR/A", "NEW HOLDINGS"), ("e", "2", "2026-08-01", "13F-HR", "")]
    reports = pd.DataFrame(rows, columns=["accession", "cik", "filed", "kind", "amendment"]).assign(period=LAST)
    assert history.reports_that_count(reports) == {"c": False, "d": True, "e": False}


def test_symbols_are_matched_in_every_spelling():
    fails = pd.DataFrame({"cusip": ["1", "1", "2", "3"], "symbol": ["BRK.B", "GONE", "META", "ZZZ"], "date": ["20260101", "20260901", "20260901", "20260901"]})
    assert history.symbols_of(fails, ["BRK-B", "META"]) == {"1": "BRK-B", "2": "META"}


def test_splits_are_read_from_the_price():
    assert history.split_since(1200, 120) == 10 and history.split_since(50.2, 100) == 0.5 and history.split_since(300, 200) == 1.5
    assert history.split_since(107, 100) == 1  # a spin-off lowers old prices without a split
    assert history.split_since(100, 0) is None and history.split_since(1, 5.37) is None


def test_the_number_of_shares_at_the_time():
    assert history.shares_then(1050, 1, 1000, 1010) == 1050
    assert history.shares_then(105, 10, 1000, 1000) == 1050  # counted before a split of ten for one
    assert history.shares_then(1050, 10, 1000, 1000) == 1050  # a later report had already restated it
    assert history.shares_then(2100, 1, 1000, 2000) == 1050  # the report counts two classes, and the ticker is one
    assert np.isnan(history.shares_then(np.nan, 1, 1000, 1000))


def test_names_are_readable():
    assert history.tidy("VANGUARD GROUP INC") == "Vanguard Group Inc" and history.tidy("GQG LLC") == "GQG LLC"
    assert history.tidy("BlackRock, Inc.") == "BlackRock, Inc." and history.tidy("BANK OF AMERICA CORP") == "Bank of America Corp"


def test_holdings_become_shares_of_the_company():
    quarters = pd.DatetimeIndex([BEFORE, LAST])
    managers = {"1": "BIG FUND LLC", "2": "Second Capital", "3": "Third Capital", "4": "Wrong Capital"}
    sent = pd.DataFrame([(f"{cik}-{quarter:%m}", quarter + pd.Timedelta(days=30), "13F-HR", cik, quarter, "", name) for cik, name in managers.items() for quarter in quarters],
                        columns=["accession", "filed", "kind", "cik", "period", "amendment", "manager"])
    held = {"1": (10, 200), "2": (20, 100), "3": (5, 0), "4": (30, 90)}  # a split of ten for one came in between
    lines = []
    for cik, (old, new) in held.items():
        for quarter, shares, price in ((BEFORE, old, 500.0), (LAST, new, 50.0)):
            wrong = 77 if cik == "4" else 0.001 if cik == "2" else 1  # one reports nonsense, and one in thousands
            if shares:
                lines.append((f"{cik}-{quarter:%m}", "C", shares * price * wrong, float(shares), quarter))
    lines = pd.DataFrame(lines, columns=["accession", "cusip", "value", "shares", "period"])
    lines = pd.concat([lines, lines[lines["accession"].str.startswith("1")].assign(shares=0.0001, value=0.0001 * 500)])  # a second line of the same investor
    lines.loc[lines["period"].eq(LAST) & lines["shares"].eq(0.0001), "value"] = 0.0001 * 50
    closes = pd.DataFrame({"T": [50.0, 50.0]}, index=quarters)
    total, holders = source.combine(sent, lines, {"C": "T"}, closes, pd.Series({"T": 1000.0}), [{("T", BEFORE): 100.0, ("T", LAST): 1000.0}, {}, {}], quarters)
    assert total["institutions"].tolist() == pytest.approx([0.35, 0.30], abs=1e-4) and total["institutionCount"].tolist() == [3, 2]
    named = holders.set_index("holder")
    assert named.index.tolist() == ["Big Fund LLC", "Second Capital", "Third Capital"]  # the third sold out, but was large
    assert named.loc["Big Fund LLC"].tolist()[1:] == pytest.approx([0.10, 0.20], abs=1e-4) and np.isnan(named.at["Third Capital", "2026-09-30"])


def test_an_addition_that_repeats_the_report_counts_once():
    lines = pd.DataFrame({"cik": "1", "period": LAST, "cusip": ["A", "A", "B"], "shares": [100.0, 100.0, 5.0], "added": [False, True, True]})
    assert history.without_repeats(lines)[["cusip", "added"]].to_numpy().tolist() == [["A", False], ["B", True]]


def test_a_wrong_share_count_is_outvoted():
    assert history.best_count(100, 102, 99) == 100 and history.best_count(200, 101, 99) == 101
    assert history.best_count(200, np.nan, 99) == 99 and history.best_count(100, np.nan, np.nan) == 100


def test_a_quarter_with_the_wrong_number_of_shares_is_left_out():
    total = pd.DataFrame({"ticker": "T", "institutions": [0.8, 1.55, 0.8, 0.78, 0.8], "institutionCount": [90, 90, 91, 92, 9]})
    assert history.possible(total).tolist() == [True, False, True, True, False]


def test_the_quarters_follow_from_the_newest_file():
    quarters = source.past_quarters("/files/01sep2026-30nov2026_form13f.zip")
    assert f"{quarters[-1]:%Y-%m-%d}" == "2026-09-30" and f"{quarters[0]:%Y-%m-%d}" == "2024-12-31"

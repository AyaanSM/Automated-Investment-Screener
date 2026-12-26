import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fetch_estimates
import forecast_changes
import market_pulse as pulse
import portfolio_book as book
import portfolio_news as news

DAYS = pd.bdate_range("2026-01-01", "2026-12-24")
TODAY = pd.Timestamp("2026-12-26")


def path(end):
    """Closes that rise in a straight line from 100."""
    return pd.Series(np.linspace(100, end, len(DAYS)), index=DAYS)


def lot(ticker, shares=1, cost=None, date=None):
    return {"ticker": ticker, "shares": shares, "cost": cost, "date": date}


# ---------------------------------------------------------------- against an index


def test_effects_add_up_to_the_gap_with_the_index():
    closes, index = {"UP": path(150), "DOWN": path(80)}, path(110)
    table = book.against_index([lot("UP", 3), lot("DOWN", 1), lot("NONE")], closes, index, DAYS[0])
    assert list(table.index) == ["UP", "DOWN"]
    # 300 becomes 450 and 100 becomes 80, where the index would have made 440 of the 400
    assert table["effect"].sum() == pytest.approx(530 / 400 - 1.1)
    assert table.loc["UP", "effect"] == pytest.approx(0.75 * 0.4) and table.loc["DOWN", "effect"] == pytest.approx(0.25 * -0.3)


def test_a_holding_counts_from_its_purchase():
    bought = DAYS[100]
    closes, index = {"UP": path(150)}, path(110)
    table = book.against_index([lot("UP", date=f"{bought:%Y-%m-%d}")], closes, index, DAYS[0])
    assert table.loc["UP", "change"] == pytest.approx(150 / closes["UP"][bought] - 1)
    assert table.loc["UP", "indexChange"] == pytest.approx(110 / index[bought] - 1)
    earlier = book.against_index([lot("UP", date="2025-06-02")], closes, index, DAYS[0])
    assert earlier.loc["UP", "change"] == pytest.approx(0.5) and not earlier.loc["UP", "late"]


def test_a_young_stock_is_compared_over_its_own_days():
    young, index = path(150)[DAYS[100]:], path(110)
    table = book.against_index([lot("NEW")], {"NEW": young}, index, DAYS[0])
    assert table.loc["NEW", "late"] and table.loc["NEW", "indexChange"] == pytest.approx(110 / index[DAYS[100]] - 1)


def test_since_bought_needs_a_date_and_a_cost_and_agrees_with_the_summary():
    closes, index = {"UP": path(150), "DOWN": path(80)}, path(110)
    lots = [lot("UP", 2, 90, "2026-03-02"), lot("DOWN", 1, 100, "2026-05-01"), lot("UP", 5), lot("DOWN", 1, 50), lot("UP", 1, 9, "2020-01-02")]
    table = book.against_index(lots, closes, index)
    yours, theirs, counted = book.against_market(lots, closes, index)
    assert table["lots"].sum() == counted == 2 and table["money"].sum() == 280
    assert table["effect"].sum() == pytest.approx(yours - theirs)
    assert book.against_market([lot("UP")], closes, index) is None


# ---------------------------------------------------------------- what is new and coming up


def events(rows):
    return pd.DataFrame(rows, columns=pulse.COLUMNS).assign(day=lambda table: pd.to_datetime(table["day"]))


def test_news_covers_only_your_companies():
    found = {
        "announcements": events([["2026-12-20", "X", "Merger", "", "", "u", "", 0.0], ["2026-12-20", "Y", "Merger", "", "", "u", "", 0.0], ["2026-10-01", "X", "Old", "", "", "u", "", 0.0]]),
        "insiders": events([["2026-12-22", "X", "Ann, CEO", "", "down", "", "", 5.0], ["2026-12-10", "X", "Bob", "", "down", "", "", 7.0], ["2026-12-11", "X", "Bob", "", "up", "", "", 1.0]]),
        "calls": events([["2026-12-21", "X", "", "", "", "u", "", 0.0]]),
    }
    table = news.past(found, ["X"], TODAY, lambda value: f"${value:.0f}")
    assert list(table["text"]) == ["2 insiders sold shares in the past month", "Reported its results", "Merger", "Bob, bought shares"]
    assert table["amount"][0] == "Sold $12" and table["button"][1] == "Press release"
    assert news.past({}, ["X"], TODAY, str).empty


def test_coming_up_is_in_order_of_date():
    found = {
        "results": events([["2027-02-20", "X", "Expected", "", "", "", "", 0.0], ["2027-01-20", "Y", "Confirmed", "", "", "", "", 0.0], ["2028-01-20", "Y", "Confirmed", "", "", "", "", 0.0]]),
        "coming-calls": events([["2027-01-20", "Y", "", "8:30 AM", "", "", "", 0.0], ["2027-02-22", "X", "", "9:00 AM", "", "", "", 0.0]]),
        "dividends": events([["2026-12-29", "X", "2% a year", "$1 a year", "", "", "", 0.0]]),
    }
    table = news.coming(found, ["X", "Y"], TODAY)
    assert list(table["text"]) == ["Pays its dividend", "Results, call at 8:30 AM", "Expected results", "Call about its results"]
    assert news.coming({}, ["X"], TODAY).empty


def test_yearly_dividends():
    positions = pd.DataFrame({"shares": [10.0, 5.0, 1.0], "price": [50.0, 20.0, 9.0], "cost": [25.0, np.nan, 1.0]}, index=["A", "B", "C"])
    paid = news.income(positions, pd.Series({"A": 1.0, "B": 4.0, "C": 0.0}))
    assert list(paid.index) == ["B", "A"] and list(paid["income"]) == [20, 10]
    assert paid.loc["A", "share"] == pytest.approx(0.02) and paid.loc["A", "onCost"] == pytest.approx(0.04) and np.isnan(paid.loc["B", "onCost"])


# ---------------------------------------------------------------- forecasts


def forecast(ticker, end="2026-12-31", **values):
    return {"ticker": ticker, "thisEnd": end, "thisAnalysts": 9, "thisRaised": 1, "thisCut": 2, "nextAnalysts": 8, "nextRaised": 6, "nextCut": 0, **values}


def test_forecast_change_looks_twelve_months_ahead():
    table = pd.DataFrame([
        forecast("NEXT", this90=1.0, thisNow=5.0, next90=2.0, nextNow=2.2),  # five days of this year are left
        forecast("BOTH", "2027-06-30", this90=1.0, thisNow=1.0, next90=1.0, nextNow=2.0),
        forecast("LOSS", this90=1.0, thisNow=1.0, next90=1.0, nextNow=-3.0),
        forecast("WAS_LOSS", this90=-1.0, thisNow=1.0, next90=-1.0, nextNow=1.0),
        forecast("TINY", this90=0.01, thisNow=0.03, next90=0.01, nextNow=0.03),
        forecast("OLD", "2025-12-31", this90=1.0, thisNow=2.0, next90=1.0, nextNow=2.0),
        forecast("GAP", this90=1.0, thisNow=2.0, next90=1.0),
    ], columns=forecast_changes.COLUMNS)
    out = forecast_changes.measure(table, pd.Series(20.0, index=table["ticker"]), TODAY)
    change = out["forecastChange"]
    assert change["NEXT"] == pytest.approx(0.1, abs=0.06) and 0.4 < change["BOTH"] < 0.6 and change["LOSS"] == -1
    assert change[["WAS_LOSS", "TINY", "GAP"]].isna().all() and "OLD" not in out.index
    assert out.loc["NEXT", ["forecastAnalysts", "analystsRaising", "analystsCutting"]].tolist() == [8, 6, 0]
    assert out.loc["BOTH", "forecastAnalysts"] == 9
    assert forecast_changes.measure(table.head(0), pd.Series(dtype=float), TODAY).empty


def test_reading_forecast_changes():
    def answer(**trend):
        return {"earningsTrend": {"trend": [{"period": "0y", "endDate": "2026-12-31", "epsTrend": {"current": {"raw": 2}, "90daysAgo": {"raw": 1.5}, **trend}, "epsRevisions": {"upLast30days": 3, "downLast30days": 0}}]}}
    row = fetch_estimates.parse_changes("X", answer())
    assert (row["thisNow"], row["this90"], row["thisRaised"], row["thisCut"]) == (2, 1.5, 3, 0)
    assert fetch_estimates.parse_changes("X", answer(**{"90daysAgo": 0.0})) is None  # Yahoo's way of saying that there was none
    assert fetch_estimates.parse_changes("X", answer(epsTrendCurrency="EUR")) is None and fetch_estimates.parse_changes("X", {}) is None

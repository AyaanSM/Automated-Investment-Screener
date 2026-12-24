"""Checks the Today page's sums, wording and reading of snapshots. No network needed."""

import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fetch_market
import market_feed as feed
import market_live
import market_today as market

CLOSE = "2026-12-23T21:00:00+00:00"  # Wednesday, 4 PM in New York
OPEN_TIME = "2026-12-23T16:00:00+00:00"  # Wednesday, 11 AM


def stock(ticker, change, **more):
    return {
        "ticker": ticker, "company": f"{ticker} Co", "sector": "Energy", "price": 110.0, "change": change, "volume": 100.0,
        "averageVolume": 50.0, "marketCap": 1e9, "dayHigh": 111.0, "dayLow": 100.0, "yearHigh": 200.0, "yearLow": 50.0,
        "daysListed": 4000, "time": pd.Timestamp(CLOSE).timestamp(), "nextEarnings": None, "nextEarningsIsEstimate": False,
    } | more


@pytest.fixture
def snapshot():
    return {
        "taken": CLOSE, "marketTime": CLOSE, "state": "POST",
        "indexes": [{"symbol": "^GSPC", "name": "S&P 500", "price": 7000.0, "change": 0.01, "line": []}],
        "others": [], "headlines": [], "stockHeadlines": {},
        "sectors": [{"name": "Energy", "change": -0.02}, {"name": "Financials", "change": 0.03}, {"name": "Utilities", "change": None}],
        "stocks": [stock("AAA", 0.10), stock("BBB", -0.05, volume=500.0), stock("CCC", 0.02, dayHigh=200.0), stock("DDD", 0.0, averageVolume=0.0)],
        "events": [{"name": "Old", "time": "2026-12-20T13:30:00Z", "period": ""}, {"name": "New", "time": "2026-12-30T13:30:00Z", "period": ""}],
    }


def test_lists_rank_the_right_way(snapshot):
    table = market.stock_table(snapshot)
    assert list(market.movers(table, "Gainers").index) == ["AAA", "CCC"]
    assert list(market.movers(table, "Losers").index) == ["BBB"]
    assert market.movers(table, "Most traded", 1).index[0] == "BBB"
    assert list(market.movers(table, "Unusual volume").index) == ["BBB", "AAA", "CCC"]  # DDD has no normal volume
    assert list(market.movers(table, "Yearly highs").index) == ["CCC"]
    assert market.movers(table, "Yearly lows").empty


def test_a_recent_listing_has_no_yearly_record(snapshot):
    snapshot["stocks"][2]["daysListed"] = 90
    assert market.movers(market.stock_table(snapshot), "Yearly highs").empty


def test_a_stock_that_did_not_trade_is_left_out(snapshot):
    snapshot["stocks"][0]["time"] -= 86400 * 3
    assert "AAA" not in market.stock_table(snapshot).index


@pytest.mark.parametrize("move, words", [
    (0.01, "The market rose, but stocks were split."), (-0.01, "The market fell, but most stocks didn't."), (0.0004, "The market barely moved."),
])
def test_summary_matches_the_numbers(snapshot, move, words):
    snapshot["indexes"][0]["change"] = move
    title, detail = market.summarize(snapshot, market.stock_table(snapshot), CLOSE)
    assert title == words
    assert detail == "2 of 4 stocks rose and 1 fell. Financials led at +3.0%, and Energy was weakest at -2.0%."


def test_freshness(snapshot):
    closed = market.freshness(snapshot, "2026-12-24T02:00:00Z")
    assert closed == {"label": "Market closed", "detail": "Closing prices from Wednesday, December 23.", "late": False, "open": False}
    # A holiday Thursday and Friday looks like one missed weekday by Friday morning, which is no reason to worry.
    assert not market.freshness(snapshot, "2026-12-24T22:00:00Z")["late"]
    assert market.freshness(snapshot, "2026-12-29T22:00:00Z")["late"]


def test_freshness_while_open(snapshot):
    snapshot |= {"taken": OPEN_TIME, "marketTime": OPEN_TIME, "state": "REGULAR"}
    soon = market.freshness(snapshot, "2026-12-23T16:10:00Z")
    assert soon["open"] and not soon["late"] and soon["detail"] == "Prices from 11:00 AM New York time, 10 minutes ago."
    assert market.freshness(snapshot, "2026-12-23T17:00:00Z")["late"]
    after = market.freshness(snapshot, "2026-12-23T22:00:00Z")
    assert not after["open"] and "before the close" in after["detail"]


def closes(last_day, last=100.0):
    """A year of flat prices at 50, ending at `last`."""
    days = pd.bdate_range(end=last_day, periods=252)
    return pd.DataFrame({"AAA": [50.0] * 251 + [last]}, index=days)


def test_longer_returns_add_today_once(snapshot):
    table, day = market.stock_table(snapshot), market.session_date(snapshot)
    expected = pytest.approx(1.2)  # 50 to 110
    # Saved through the day before, and saved through the same day: both give the full return once.
    for saved in (closes("2026-12-22"), pd.concat([closes("2026-12-22"), pd.DataFrame({"AAA": [110.0]}, index=[pd.Timestamp("2026-12-23")])])):
        returns, through = market.past_returns(table, saved, "1 week", day)
        assert returns["AAA"] == expected and through == day


def test_a_week_is_five_trading_days(snapshot):
    saved = pd.DataFrame({"AAA": [10.0, 20, 40, 50, 80, 100]}, index=pd.bdate_range(end="2026-12-22", periods=6))
    returns, _ = market.past_returns(market.stock_table(snapshot), saved, "1 week", market.session_date(snapshot))
    assert returns["AAA"] == pytest.approx(110 / 20 - 1)


def test_a_gap_in_closes_is_reported_not_bridged(snapshot):
    table, day = market.stock_table(snapshot), market.session_date(snapshot)
    returns, through = market.past_returns(table, closes("2026-12-18", last=75.0), "1 week", day)
    assert str(through) == "2026-12-18" and returns["AAA"] == pytest.approx(0.5)


def test_results_and_events_ahead(snapshot):
    snapshot["stocks"][0]["nextEarnings"] = pd.Timestamp("2026-12-28T21:30:00Z").timestamp()
    snapshot["stocks"][1]["nextEarnings"] = pd.Timestamp("2027-02-01T21:30:00Z").timestamp()
    coming = market.coming_results(market.stock_table(snapshot), CLOSE)
    assert list(coming.index) == ["AAA"] and coming["session"].iloc[0] == "After the close"
    assert [event["name"] for event in market.coming_events(snapshot, CLOSE)] == ["New"]


@pytest.mark.parametrize("title, ticker, company, expected", [
    ("Micron takes a stake in Wolfspeed", "MU", "Micron Technology", True),
    ("Five nearly blank tax returns later", "FIVE", "Five Below", False),
    ("Five Below cuts its outlook", "FIVE", "Five Below", True),
    ("Best GEO Agency of the Year", "GEO", "The GEO Group", False),
    ("Geo Group (GEO) rallies", "GEO", "The GEO Group", True),
    ("LITE, AXTI and AAOI also fall", "AXTI", "AXT", True),
    ("What IT teams want", "IT", "Gartner", False),
])
def test_headlines_name_the_company(title, ticker, company, expected):
    assert market.mentions(title, ticker, company) is expected


def test_snapshots_survive_saving_and_bad_files(snapshot, tmp_path):
    path = tmp_path / "market.json.gz"
    path.write_bytes(feed.pack(snapshot))
    assert feed.read_local(path) == snapshot
    path.write_bytes(b"not a snapshot")
    assert feed.read_local(path) is None and feed.read_local(tmp_path / "missing") is None
    older = snapshot | {"taken": "2026-12-22T21:00:00+00:00"}
    assert feed.newest(None, older, snapshot) is snapshot and feed.newest(None, None) is None


def test_other_countries_are_left_out_of_the_news():
    assert not market.about_us_market("Canadian Stock Market Today: TSX futures edge higher")
    assert market.about_us_market("Stock market today: Dow gains as Canadian oil talks end")


def draw_page():
    import streamlit as st

    import today_view

    st.cache_data.clear()
    st.cache_resource.clear()
    colors = {name: "#0b6b4f" for name in ("accent", "ink", "muted", "line", "faded", "surface")}
    today_view.draw_today(colors)
    today_view.draw_market_strip(colors)


@pytest.mark.parametrize("state", ["none", "bare", "falling"])
def test_the_page_draws_whatever_arrives(snapshot, monkeypatch, state):
    if state == "falling":  # nothing rose, and no sector answered
        snapshot |= {"sectors": [], "stocks": [stock("AAA", -0.1), stock("BBB", -0.2)]}
    monkeypatch.setattr(feed, "read_remote", lambda: None if state == "none" else snapshot)
    monkeypatch.setattr(feed, "read_local", lambda: None)
    monkeypatch.setattr(fetch_market, "live_quotes", lambda: None)
    page = AppTest.from_function(draw_page, default_timeout=30).run()
    assert not page.exception
    assert ("hasn't been collected" in page.info[0].value) if state == "none" else len(page.metric) == 2


# ---------------------------------------------------------------- live prices

class Clock:
    def __init__(self, start):
        self.now = pd.Timestamp(start).timestamp()

    def __call__(self):
        return self.now


def live_market(snapshot, answers, start=OPEN_TIME):
    """A live market whose Yahoo gives the listed answers in turn. calls counts the requests."""
    clock, calls = Clock(start), []

    def fetch():
        calls.append(clock.now)
        change = answers.pop(0)
        if change is None:
            return None
        when = pd.Timestamp(clock.now, unit="s", tz="UTC").isoformat()
        return {
            "taken": when, "marketTime": when, "state": "REGULAR", "live": True, "sectors": [], "others": [],
            "stocks": [stock("AAA", change, time=clock.now)],
            "indexes": [{"symbol": "^GSPC", "name": "S&P 500", "price": 7000 + change, "change": change, "line": []}],
        }

    live = market_live.LiveMarket(fetch, lambda: {"^GSPC": [1.0, 2.0]}, lambda: snapshot, lambda: None, clock)
    return live, clock, calls


def test_live_prices_come_once_a_minute_and_keep_the_headlines(snapshot):
    snapshot |= {"taken": "2026-12-23T15:50:00+00:00", "headlines": ["kept"]}
    live, clock, calls = live_market(snapshot, [0.01, 0.02])
    for _ in range(5):  # five looks within the same minute
        live.update()
        clock.now += 10
    shown = live._shown
    assert len(calls) == 1 and shown["headlines"] == ["kept"] and shown["indexes"][0]["change"] == 0.01
    assert shown["indexes"][0]["line"] == [1.0, 2.0, 7000.01]
    clock.now += 15
    live.update()
    assert len(calls) == 2 and live._shown["indexes"][0]["change"] == 0.02


def test_refusals_leave_yahoo_alone_and_keep_the_snapshot(snapshot):
    live, clock, calls = live_market(snapshot | {"taken": "2026-12-23T15:50:00+00:00"}, [None, None, 0.03])
    for _ in range(4 * 25):  # 25 minutes, looking every 15 seconds
        live.update()
        clock.now += 15
    gaps = [round((after - before) / 60) for before, after in zip(calls, calls[1:])]
    assert gaps[:2] == [5, 15]
    assert live._shown["indexes"][0]["change"] == 0.03


def test_the_shared_copy_starts_one_update_for_many_visitors(snapshot):
    from concurrent.futures import ThreadPoolExecutor

    live, _, calls = live_market(snapshot | {"taken": "2026-12-23T15:50:00+00:00"}, [0.01])
    with ThreadPoolExecutor(20) as visitors:
        assert all(visitors.map(lambda _: live.current(), range(100)))
    with live._busy:  # wait for the update in the background
        pass
    assert len(calls) == 1


@pytest.mark.parametrize("now, state, seconds", [
    ("2026-12-23T16:00:00Z", "REGULAR", 60), ("2026-12-23T14:31:00Z", "PRE", 60), ("2026-12-23T18:00:00Z", "POST", 600),
    ("2026-12-23T23:00:00Z", "POST", 1800), ("2026-12-26T16:00:00Z", "CLOSED", 1800),
])
def test_pace_follows_the_market(snapshot, now, state, seconds):
    snapshot |= {"state": state, "marketTime": now if state == "REGULAR" else CLOSE}
    assert market_live.pace(snapshot, now) == seconds


def test_yesterdays_small_chart_is_not_joined_to_todays_price(snapshot):
    snapshot["indexes"][0]["line"] = [6900.0, 6950.0]
    quotes = snapshot | {"taken": "2026-12-24T15:00:00+00:00", "marketTime": "2026-12-24T15:00:00+00:00"}
    assert market_live.merge(snapshot, quotes, None)["indexes"][0]["line"] == []


def test_a_refused_access_code_is_asked_for_again(monkeypatch):
    class Answer:
        def __init__(self, status):
            self.status_code = status

        def json(self):
            return {"fine": True}

    answers, forgotten = [Answer(401), Answer(200)], []
    monkeypatch.setattr(fetch_market, "forget_login", lambda: forgotten.append(True))
    assert fetch_market.ask(lambda: answers.pop(0), waits=(0,)) == {"fine": True} and forgotten


def test_late_prices_are_named(snapshot):
    table = market.stock_table(snapshot)
    assert market.delayed_note(table) == ""  # an older snapshot doesn't say
    assert market.delayed_note(table.assign(delayed=[True, False, False, False])) == "Yahoo gives 1 of these 4 prices about 15 minutes late."

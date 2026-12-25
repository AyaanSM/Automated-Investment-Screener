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
    soon = market.freshness(snapshot, "2026-12-23T16:03:00Z")
    assert soon["open"] and not soon["late"] and soon["detail"] == "Prices from 11:00 AM New York time, 3 minutes ago."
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

    import look
    import markets_view
    import today_view

    st.cache_data.clear()
    st.cache_resource.clear()
    colors = look.colors(False)
    markets_view.draw_markets(colors)
    today_view.draw_market_strip(colors)


@pytest.mark.parametrize("view", ["Dashboard", "Big movers", "News and dates"])
@pytest.mark.parametrize("state", ["none", "bare", "falling"])
def test_the_page_draws_whatever_arrives(snapshot, monkeypatch, state, view):
    if state == "falling":  # nothing rose, and no sector answered
        snapshot |= {"sectors": [], "stocks": [stock("AAA", -0.1), stock("BBB", -0.2)]}
    monkeypatch.setattr(feed, "read_remote", lambda: None if state == "none" else snapshot)
    monkeypatch.setattr(feed, "read_local", lambda: None)
    page = AppTest.from_function(draw_page, default_timeout=30)
    page.session_state["view"] = view
    page.run()
    assert not page.exception
    assert ("hasn't been collected" in page.info[0].value) if state == "none" else len(page.metric) == 1  # the strip


@pytest.mark.parametrize("address, view", [
    ({"view": "Today"}, ("Dashboard", None)), ({"view": "Other markets"}, ("US stocks", "Past returns")),
    ({"movers": "Losers"}, ("Big movers", None)),
])
def test_old_links_open_the_right_view(monkeypatch, address, view):
    monkeypatch.setattr(feed, "read_remote", lambda: None)
    page = AppTest.from_function(draw_page, default_timeout=30)
    for name, value in address.items():
        page.query_params[name] = value
    page.run()
    view, part = view
    assert not page.exception and page.session_state["view"] == view
    assert part is None or page.session_state["part"] == part


# ---------------------------------------------------------------- live prices

class Clock:
    def __init__(self, start):
        self.now = pd.Timestamp(start).timestamp()

    def __call__(self):
        return self.now


def test_many_visitors_cause_one_download(snapshot):
    from concurrent.futures import ThreadPoolExecutor

    clock, downloads = Clock(OPEN_TIME), []

    def download():
        downloads.append(clock.now)
        return snapshot | {"taken": pd.Timestamp(clock.now, unit="s", tz="UTC").isoformat()}

    live = market_live.LiveMarket(lambda: None, download, clock)
    for looks in (1, 2):
        with ThreadPoolExecutor(20) as visitors:
            assert all(visitors.map(lambda _: live.current(), range(100)))
        with live._busy:  # wait for the download in the background
            pass
        assert len(downloads) == looks
        assert live.current()["taken"] == pd.Timestamp(clock.now, unit="s", tz="UTC").isoformat()
        clock.now += market_live.EVERY


def test_a_failed_download_keeps_the_last_prices(snapshot):
    clock, answers = Clock(OPEN_TIME), [snapshot, None]
    live = market_live.LiveMarket(lambda: None, lambda: answers.pop(0), clock)
    live.update()
    live.update()
    assert live.current() is snapshot


@pytest.mark.parametrize("now, seconds", [
    ("2026-12-23T16:00:00Z", market_live.EVERY), ("2026-12-23T23:00:00Z", market_live.EVERY_CLOSED), ("2026-12-26T16:00:00Z", market_live.EVERY_CLOSED),
])
def test_looks_follow_trading_hours(now, seconds):
    assert market_live.pace(now) == seconds


@pytest.mark.parametrize("now, state, step", [
    ("2026-12-23T13:15:00Z", None, "wait"), ("2026-12-23T14:30:00Z", None, "go"), ("2026-12-23T14:40:00Z", "PRE", "go"),
    ("2026-12-23T14:50:00Z", "PRE", "stop"),  # a holiday
    ("2026-12-23T18:30:00Z", "POST", "stop"),  # an early close
    ("2026-12-23T21:02:00Z", "REGULAR", "go"), ("2026-12-23T21:05:00Z", "REGULAR", "stop"), ("2026-12-26T16:00:00Z", None, "stop"),
    ("2026-07-01T13:30:00Z", None, "go"),  # summer time
])
def test_the_watch_knows_when_to_run(now, state, step):
    assert fetch_market.next_step(state and {"state": state, "marketTime": now}, now) == step


def test_the_watch_survives_a_bad_minute_and_gives_up_in_the_end(monkeypatch):
    rounds, naps = [], []

    def one_round(self):
        rounds.append(1)
        if len(rounds) != 3:
            raise RuntimeError("refused")
        return {"state": "REGULAR", "marketTime": "2026-12-24T15:00:00+00:00"}

    monkeypatch.setattr(fetch_market.Watch, "round", one_round)
    monkeypatch.setattr(fetch_market.time, "sleep", naps.append)
    assert fetch_market.watch(minutes=10) is False
    assert len(rounds) == 3 + fetch_market.MOST_FAILURES
    assert [round(nap / 60) for nap in naps[:4]] == [2, 3, 1, 2] and max(naps) <= 11 * 60


def test_a_refused_access_code_is_asked_for_again(monkeypatch):
    class Answer:
        def __init__(self, status):
            self.status_code = status

        def json(self):
            return {"fine": True}

    answers, forgotten = [Answer(401), Answer(200)], []
    monkeypatch.setattr(fetch_market, "forget_login", lambda: forgotten.append(True))
    assert fetch_market.ask(lambda: answers.pop(0), waits=(0,)) == {"fine": True} and forgotten


def test_old_prices_are_named(snapshot):
    snapshot["stocks"][0]["time"] -= 15 * 60
    table = market.stock_table(snapshot)
    assert market.delayed_note(table, CLOSE) == "1 of these 4 prices was already over 10 minutes old at Yahoo."
    assert market.delayed_note(table[1:], CLOSE) == ""
    assert market.delayed_note(table[:1], CLOSE) == "These prices were already over 10 minutes old at Yahoo."


def test_small_companies_have_prices_but_never_rank(snapshot):
    old = pd.Timestamp(CLOSE).timestamp() - 86400 * 3
    snapshot["more"] = [
        {"ticker": "TINY", "price": 2.0, "change": 0.9, "time": pd.Timestamp(CLOSE).timestamp()},
        {"ticker": "IDLE", "price": 3.0, "change": 0.5, "time": old},
    ]
    assert "TINY" not in market.movers(market.stock_table(snapshot), "Gainers").index
    prices = market.all_prices(snapshot)
    assert prices.at["TINY", "change"] == 0.9 and prices.at["AAA", "price"] == 110
    assert prices.at["IDLE", "price"] == 3 and pd.isna(prices.at["IDLE", "change"])  # it hasn't traded today

"""Checks the stock list rules and how the fetch behaves when Yahoo blocks it. No network needed."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build_universe
import fetch_data


def make_inputs():
    columns = ["longName", "quoteType", "financialCurrency", "dollarVolume"]
    traded = pd.DataFrame.from_dict({
        "GOOGL": ["Alphabet Inc.", "EQUITY", "USD", 900],
        "GOOG": ["Alphabet Inc.", "EQUITY", "USD", 600],
        "ASML": ["ASML Holding N.V.", "EQUITY", "EUR", 500],
        "SNOW": ["Snowflake Inc.", "EQUITY", "USD", 400],
        "ETSY": ["Etsy, Inc.", "EQUITY", "USD", 100],
        "TSM": ["Taiwan Semiconductor", "EQUITY", "TWD", 800],
        "JPM-PC": ["JPMorgan Chase & Co.", "EQUITY", "USD", 50],
    }, orient="index", columns=columns)
    listings = pd.DataFrame({
        "name": {"JPM-PC": "JPMorgan Chase Depositary Shares", "SNOW": "Snowflake Common Stock"},
        "country": dict.fromkeys(traded.index, "United States") | {"TSM": "Taiwan", "ASML": "Netherlands"},
    })
    members = {"GOOGL": ["S&P 500"], "GOOG": ["S&P 500"], "ASML": ["Nasdaq-100"], "NVR": ["S&P 500"]}
    return members, traded, listings


def test_members_are_kept_and_topped_up_by_dollar_volume():
    chosen = build_universe.choose_universe(*make_inputs(), size=4).set_index("ticker")
    # NVR isn't in Yahoo's screen and ASML is foreign, but both are index members.
    assert set(chosen.index) == {"GOOGL", "ASML", "NVR", "SNOW"}
    assert chosen.at["SNOW", "source"] == "Most traded"
    assert chosen.at["SNOW", "company"] == "Snowflake"


def test_foreign_and_preferred_shares_never_top_up():
    chosen = build_universe.choose_universe(*make_inputs(), size=100)
    assert set(chosen["ticker"]) == {"GOOGL", "ASML", "NVR", "SNOW", "ETSY"}


def test_a_broken_index_list_is_rejected(monkeypatch):
    monkeypatch.setattr(build_universe, "download", lambda url: "Symbol,symbol\nA,A\nB,B\n")
    with pytest.raises(ValueError, match="S&P 500"):
        build_universe.read_index_members()


def make_universe(count):
    return pd.DataFrame({"ticker": [f"T{n}" for n in range(count)], "company": "", "sector": ""})


@pytest.fixture
def no_waiting(monkeypatch):
    monkeypatch.setattr(fetch_data.time, "sleep", lambda seconds: None)


def test_stocks_lost_to_a_block_are_fetched_afterwards(monkeypatch, no_waiting):
    blocked = {"now": True}

    def answer(ticker):
        return None if blocked["now"] else {"marketCap": 1.0}

    def unblock():
        blocked["now"] = False
        return True

    monkeypatch.setattr(fetch_data, "fetch_info", answer)
    monkeypatch.setattr(fetch_data, "wait_for_yahoo", unblock)
    rows = fetch_data.fetch_fundamentals(make_universe(30))
    assert rows["ticker"].tolist() == [f"T{n}" for n in range(30)]


def test_a_lasting_block_stops_the_run(monkeypatch, no_waiting):
    asked = []
    monkeypatch.setattr(fetch_data, "fetch_info", asked.append)
    monkeypatch.setattr(fetch_data, "wait_for_yahoo", lambda: False)
    assert fetch_data.fetch_fundamentals(make_universe(500)).empty
    assert len(asked) == fetch_data.MAX_FAILURES_IN_A_ROW


def test_foreign_currency_metrics_are_blank():
    info = {"marketCap": 1.0, "priceToBook": 9.0, "freeCashflow": 5.0}
    assert fetch_data.parse_info("X", {**info, "financialCurrency": "EUR"})["freeCashflow"] is None
    assert fetch_data.parse_info("X", {**info, "financialCurrency": "EUR"})["priceToBook"] is None
    assert fetch_data.parse_info("X", {**info, "financialCurrency": "USD"})["freeCashflow"] == 5.0


def test_a_cut_short_price_history_is_fetched_again(monkeypatch, no_waiting):
    dates = pd.date_range("2026-01-01", periods=10)

    def download(tickers, **span):
        frame = pd.DataFrame({ticker: range(1, 11) for ticker in tickers}, index=dates, dtype=float)
        if len(tickers) > 1:
            frame.loc[dates[2]:, "CUT"] = None
        return frame

    monkeypatch.setattr(fetch_data, "download_closes", download)
    prices = fetch_data.fetch_prices(["CUT", "FINE"])
    assert prices.columns.tolist() == ["CUT", "FINE"]
    assert prices["CUT"].count() == 10

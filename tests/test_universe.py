"""Checks the stock list rules and how the fetch behaves when Yahoo blocks it. No network needed."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build_universe
import fetch_data
import screener_engine as engine
import settings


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
        "industry": "", "country": dict.fromkeys(traded.index, "United States") | {"TSM": "Taiwan", "ASML": "Netherlands"},
    })
    members = {"GOOGL": ["S&P 500"], "GOOG": ["S&P 500"], "ASML": ["Nasdaq-100"], "NVR": ["S&P 500"]}
    return members, traded, listings


def test_members_are_kept_and_topped_up_by_dollar_volume():
    chosen = build_universe.choose_core(*make_inputs(), size=4).set_index("ticker")
    # NVR isn't in Yahoo's screen and ASML is foreign, but both are index members.
    assert set(chosen.index) == {"GOOGL", "ASML", "NVR", "SNOW"}
    assert chosen.at["SNOW", "source"] == "Most traded"
    assert chosen.at["SNOW", "company"] == "Snowflake"


def test_foreign_and_preferred_shares_never_top_up():
    chosen = build_universe.choose_core(*make_inputs(), size=100)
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


def test_every_other_company_joins_as_listed():
    names = {
        "GOOG": "Alphabet Inc. Class C Capital Stock", "TSM": "Taiwan Semiconductor American Depositary Shares", "TINY": "Tiny Corp. Common Stock",
        "TINYW": "Tiny Corp. Warrant", "SPAC": "Big Idea Acquisition Corp. Class A Ordinary Shares", "BLNK": "Some Vehicle Ltd. Ordinary Shares",
        "FUND": "Quiet Municipal Income Fund Common Shares", "JPM-PC": "JPMorgan 5.75% Preferred Stock", "PIPE": "Pipes L.P. Common Units", "GONE": "Gone Inc. Common Stock",
    }
    listings = pd.DataFrame({"name": names, "country": "", "industry": {"BLNK": "Blank Checks"}})
    quote = {"quoteType": "EQUITY", "currency": "USD", "regularMarketPrice": 5.0, "marketCap": 1e7, "averageDailyVolume3Month": 1000}
    quotes = {t: quote | {"longName": n} for t, n in {
        "GOOGL": "Alphabet Inc.", "GOOG": "Alphabet Inc.", "TSM": "Taiwan Semiconductor", "TINY": "Tiny Corp.", "PIPE": "Pipes L.P.",
        "TINYW": "Tiny Warrants", "SPAC": "Big Idea", "BLNK": "Some Vehicle", "FUND": "Quiet", "JPM-PC": "JPMorgan",
    }.items()}
    core = pd.DataFrame({"ticker": ["GOOGL"], "company": ["Alphabet"], "source": ["S&P 500"]})
    out = build_universe.add_listed(core, quotes, listings).set_index("ticker")
    assert set(out.index) == {"GOOGL", "TSM", "TINY", "PIPE"}  # GOOG is a second class, and GONE has no price
    assert out.at["GOOGL", "source"] == "S&P 500" and out.at["TINY", "source"] == build_universe.LISTED


def test_only_the_core_decides_whether_a_download_is_complete(monkeypatch):
    universe = pd.DataFrame({"ticker": ["A", "B", "TINY", "MINI"], "source": ["S&P 500", "Most traded", "Listed", "Listed"]})
    monkeypatch.setattr(fetch_data, "load_universe", lambda: universe)
    assert fetch_data.enough(["A", "B"], universe["ticker"])
    assert not fetch_data.enough(["A", "TINY", "MINI"], universe["ticker"])


def test_shell_companies_outside_the_core_are_left_out(monkeypatch):
    monkeypatch.setattr(fetch_data, "core_of", lambda tickers: ["OLD"])
    stocks = pd.DataFrame({"ticker": ["OLD", "SPAC", "SHOP"], "industry": ["Shell Companies", "Shell Companies", None]})
    assert fetch_data.without_shells(stocks)["ticker"].tolist() == ["OLD", "SHOP"]


def test_impossible_ratios_of_tiny_companies_are_left_blank():
    info = {"marketCap": 1e6, "currentPrice": 0.5, "trailingPE": 0.01, "forwardPE": 12.0, "dividendRate": 90.0}
    row = fetch_data.parse_info("X", info)
    assert row["trailingPE"] is None and row["forwardPE"] == 12 and row["dividendYield"] is None
    assert fetch_data.parse_info("X", info | {"trailingPE": -3.0})["trailingPE"] == -3  # a loss is real


def test_a_strategy_picks_the_same_whether_smaller_companies_are_scored_or_not():
    stocks = pd.read_csv(fetch_data.DATA_DIR / "stock_data.csv", keep_default_na=False, na_values=[""])
    universe = pd.read_csv(fetch_data.DATA_DIR.parent / "tickers.csv", comment="#", keep_default_na=False).set_index("ticker")["source"]
    stocks = stocks.assign(indexes=stocks["ticker"].map(universe))
    rules = settings.preset_rules()["Balanced GARP"]
    everyone = engine.compute_composite_score(stocks, *rules["weights"])
    expected = engine.apply_hard_filters(everyone, **rules["filters"])
    assert engine.run_strategy(stocks, **rules)[["ticker", "compositeScore"]].values.tolist() == expected[["ticker", "compositeScore"]].values.tolist()

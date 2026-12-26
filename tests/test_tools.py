"""Checks for the Charts, Returns, New listings, Funds and Watchlist pages, on small made-up data."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chart_engine as charts
import fetch_bars
import fetch_data
import fetch_funds
import fetch_listings
import funds_engine as funds
import listings_engine as listings
import portfolio_engine
import portfolio_store
import price_bars
import price_signals as signals
import returns_view as returns
import tool_data
import watchlist_view as watchlist


def bars(count=300):
    days = pd.bdate_range("2025-01-01", periods=count, name="date")
    close = pd.Series(np.linspace(50, 100, count), index=days)
    return pd.DataFrame({"open": close - 1, "high": close + 2, "low": close - 2, "close": close, "volume": 10.0})




def test_chart_facts():
    facts = charts.describe(bars()["close"])
    assert facts["belowHigh"] == 0 and facts["over50"] > 0 and facts["fullYear"]
    assert charts.describe(bars(30)["close"])["over50"] is None



def test_impossible_bars_are_dropped():
    days = pd.DatetimeIndex(["2026-01-02", "2026-01-05"], name="Date")
    columns = pd.MultiIndex.from_product([["Open", "High", "Low", "Close", "Volume"], ["A"]], names=["Price", "Ticker"])
    raw = pd.DataFrame([[10, 11, 9, 10, 5], [10, 8, 9, 10, 5]], index=days, columns=columns)
    tidy = fetch_bars.tidy(raw)
    assert list(tidy["date"]) == [days[0]] and list(tidy["ticker"]) == ["A"]


def test_addresses_with_weights():
    known = {"NVDA", "AMD", "SPY"}
    assert returns.read_holdings("nvda:40,AMD,XXXX:3,SPY:-2,NVDA:9", known) == {"NVDA": 40.0, "AMD": None, "SPY": None}
    assert returns.read_holdings("NVDA:nan,AMD:inf", known) == {"NVDA": None, "AMD": None}
    assert returns.write_holdings(["NVDA", "AMD"], {"NVDA": 40.0, "AMD": 12.5}) == "NVDA:40,AMD:12.5"


def test_calendar_year_returns():
    ends = pd.date_range("2023-12-31", periods=25, freq="ME")
    monthly = pd.DataFrame({"A": np.linspace(100, 220, 25), "B": [np.nan] * 14 + [10.0] * 11}, index=ends)
    years = signals.yearly_table(monthly)
    assert years.at[2024, "A"] == pytest.approx(0.6)
    assert np.isnan(years.at[2025, "B"])  # no price at the end of 2024


def listing_table():
    return pd.DataFrame({
        "ticker": ["A", "B", "C"], "company": ["A", "B", "C"], "industry": "Software", "listed": ["2026-01-05", "2026-01-05", "2026-01-09"],
        "firstClose": [10.0, 10.0, 10.0], "lastClose": [15.0, 5.0, 11.0], "highestClose": [15.0, 12.0, 20.0],
        "marketCap": [20e9, 1e9, np.nan], "days": [100, 100, 5],
    })


def test_new_listings_against_the_market():
    market = pd.Series([100.0, 110.0, 120.0], index=pd.to_datetime(["2026-01-05", "2026-01-08", "2026-06-01"]))
    table = listings.measure(listing_table(), market).set_index("ticker", drop=False)
    assert table.at["A", "vsMarket"] == pytest.approx(0.5 - 0.2)
    assert table.at["C", "market"] == pytest.approx(120 / 110 - 1)  # the last close before its first day
    assert listings.pick(table, "Fell hard").index.tolist() == ["B"]
    assert listings.pick(table, "Near their high").index.tolist() == ["A"]
    facts = listings.summary(table)
    assert facts["count"] == 2 and facts["ahead"] == 1  # C has traded for only a week


def test_only_first_ever_prices_count_as_new():
    days = pd.bdate_range("2026-01-01", periods=50)
    prices = pd.DataFrame({"NEW": 1.0, "MOVED": 1.0}, index=days)
    prices.loc[days[:30], "NEW"] = np.nan
    dates = pd.Series([days[31], days[31]], index=["NEW", "MOVED"])
    assert fetch_listings.newly_traded(prices, dates) == ["NEW"]


def test_calendar_names_are_cleaned():
    names = ["Quantinuum Inc. Class A Common Stock", "Some Buffer ETF", "Alpha Acquisition Corp", "Tidal Trust II", "SK Hynix Inc. American Depositary Shares"]
    kept = fetch_listings.keep_companies(pd.DataFrame({"company": names}))
    assert kept["company"].tolist() == ["Quantinuum Inc.", "SK Hynix Inc."]


def fund_inputs():
    ends = pd.date_range("2016-11-30", periods=121, freq="ME")
    steady = 100 * 1.005 ** np.arange(121)
    wild = 100 * 1.008 ** np.arange(121) * np.where(np.arange(121) % 2, 0.9, 1.0)
    monthly = pd.DataFrame({"SPY": steady, "HOT": wild, "NEW": [np.nan] * 100 + [50.0] * 21}, index=ends)
    daily = pd.DataFrame({"SPY": [100.0, 110.0], "HOT": [100.0, 90.0], "NEW": [np.nan, 1.0]}, index=pd.bdate_range("2026-01-01", periods=2))
    table = pd.DataFrame({
        "ticker": ["SPY", "HOT", "NEW"], "stockShare": 1.0, "expenseRatio": [0.0009, 0.0075, 0.0003],
        "yield": [0.01, 0.0, 0.05], "assets": [3.0, 2.0, 1.0],
    })
    holdings = pd.DataFrame({"fund": ["SPY", "HOT"], "ticker": ["NVDA", "NVDA"], "weight": [0.08, 0.2]})
    return funds.measure(table, daily, monthly, holdings), holdings


def test_fund_returns_and_searches():
    table, holdings = fund_inputs()
    assert table.at["SPY", "return5y"] == pytest.approx(1.005 ** 12 - 1)
    assert np.isnan(table.at["NEW", "return3y"]) and np.isnan(table.at["NEW", "worstFall"])
    assert funds.pick(table, "Beat SPY for 5 years").index.tolist() == ["HOT"]
    assert funds.pick(table, "Earned their higher cost").index.tolist() == ["HOT"]
    assert funds.pick(table, "Cheapest").index.tolist() == ["NEW"]
    assert funds.pick(table, "Highest income").index.tolist() == ["NEW"]
    assert funds.holders(table, holdings, "NVDA").index.tolist() == ["HOT", "SPY"]
    for name in funds.SCANS:
        funds.pick(table, name)


def test_every_mutual_fund_is_marked():
    assert fetch_funds.MUTUAL_FUNDS.keys() <= fetch_funds.FUNDS.keys()


def test_a_saved_list_is_checked_before_use():
    known = {"AAPL", "MSFT"}
    assert watchlist.clean(["AAPL", 3, None, "AAPL", "<script>", "MSFT"], known) == ["AAPL", "MSFT"]
    assert watchlist.clean({"AAPL": 1}, known) == [] and watchlist.clean("AAPL", known) == []


def test_bars_survive_being_packed(tmp_path):
    one = bars(5).reset_index().assign(ticker="A", volume=1234567.0)
    two = one.assign(ticker="B", close=one["close"] * 2)
    price_bars.save(pd.concat([one, two], ignore_index=True), tmp_path / "bars.parquet")
    back = price_bars.read(tmp_path / "bars.parquet", "B")
    assert back["close"].to_numpy() == pytest.approx(two["close"].to_numpy(), abs=0.006)
    assert back["high"].to_numpy() == pytest.approx(two["high"].to_numpy(), abs=0.006)
    assert back["volume"].iloc[0] == 1230000 and back.index[0] == two["date"].iloc[0]


def test_bars_within_the_day_keep_their_time(tmp_path):
    times = pd.date_range("2026-12-24 14:30", periods=3, freq="15min", tz="UTC")
    price_bars.save(bars(3).reset_index(drop=True).assign(ticker="A", date=times), tmp_path / "bars.parquet")
    back = price_bars.read(tmp_path / "bars.parquet", "A")
    assert list(back.index) == list(times) and f"{back.index[0]:%H:%M}" == "09:30"


def test_the_file_that_goes_back_further_wins(tmp_path):
    local, remote = tmp_path / "local.parquet", tmp_path / "remote.parquet"
    price_bars.save(bars(300).reset_index().assign(ticker="A"), local)
    price_bars.save(bars(300).iloc[-50:].reset_index().assign(ticker="A"), remote)
    assert price_bars.newest(local, remote) == local
    price_bars.save(bars(301).iloc[-50:].reset_index().assign(ticker="A"), remote)
    assert price_bars.newest(local, remote) == remote


def test_a_failed_download_is_tried_again_soon(tmp_path, monkeypatch):
    local, remote = tmp_path / "local.parquet", tmp_path / "remote.parquet"
    price_bars.save(bars(300).reset_index().assign(ticker="A"), local)
    price_bars.save(bars(301).reset_index().assign(ticker="A"), remote)
    answers = [None, remote]
    monkeypatch.setattr(price_bars, "download", lambda url: answers.pop(0))
    tool_data._downloaded_bars.clear()
    tool_data._bars_file.clear()
    assert tool_data._bars_file(local) == local
    tool_data._bars_file.clear()  # what happens after five minutes
    assert tool_data._bars_file(local) == remote
    tool_data._bars_file.clear()
    assert tool_data._bars_file(local) == remote  # the good copy is kept, not downloaded again
    tool_data._downloaded_bars.clear()
    tool_data._bars_file.clear()


def test_a_broken_download_is_ignored(tmp_path):
    (tmp_path / "bad.parquet").write_text("not a parquet file")
    assert price_bars.download((tmp_path / "bad.parquet").as_uri()) is None
    assert price_bars.download((tmp_path / "missing.parquet").as_uri()) is None


def test_an_unrecorded_fund_payout_is_left_out():
    days = pd.bdate_range("2026-12-01", periods=20).strftime("%Y-%m-%d")
    prices = pd.DataFrame({f"S{n}": 100.0 for n in range(24)} | {"VDIGX": 50.0, "FCNTX": 20.0, "STOCK": 9.0}, index=days)
    prices.loc[days[-2:], ["VDIGX", "STOCK"]] *= 0.82
    out = fetch_data.hide_unrecorded_payouts(prices)
    assert out["VDIGX"].iloc[-2:].isna().all() and out["VDIGX"].iloc[-3] == 50
    assert out[["FCNTX", "STOCK"]].notna().all().all()  # a stock really can fall that much


def test_the_portfolio_reads_only_sectors_from_the_fund_file():
    inside, _, _ = portfolio_store.load_funds.__wrapped__(None)
    shares = portfolio_engine.sector_exposure(pd.Series({"VFIAX": 1.0}), pd.Series(dtype=object), inside)
    assert shares.sum() == pytest.approx(1, abs=0.02)


def test_returns_cover_the_chosen_stretch():
    days = pd.bdate_range("2006-01-02", "2026-12-24", name="date")
    long, short = pd.DataFrame({"close": 1.0}, index=days), pd.DataFrame({"close": 2.0}, index=days[-30:])
    files = {"A": long, "B": short, "C": pd.DataFrame()}
    table = returns.price_window(["A", "B", "C", "A"], "20 years", files.get)
    assert list(table) == ["A", "B"] and table.index[0] == pd.Timestamp("2006-12-25") and table["B"].notna().sum() == 30
    assert len(returns.price_window(["B"], "1 year", files.get)) == 30 and returns.price_window(["C"], "1 year", files.get).empty


def test_a_price_file_that_disappeared_is_fetched_again(monkeypatch, tmp_path):
    import tool_data

    found = iter([tmp_path / "gone.parquet", None])

    def look(local):
        return next(found)

    look.clear = lambda: None
    monkeypatch.setattr(tool_data, "_bars_file", look)
    assert tool_data.load_bars("AAPL").empty and next(found, "used") == "used"


def test_a_list_can_mix_stocks_funds_and_unknown_names():
    rows = tool_data.rows_of(["VOO", "MSFT", "MYFUND"])
    assert list(rows.index) == list(rows["ticker"]) == ["VOO", "MSFT", "MYFUND"]
    assert rows["sector"].tolist()[:2] == ["Fund", "Information Technology"] and pd.isna(rows.at["MYFUND", "sector"])
    # A fund has returns but no company figures, and no rank among the stocks
    assert abs(rows.at["VOO", "vsMarket1y"]) < 0.01 and pd.notna(rows.at["VOO", "volatility"])
    assert rows.loc["VOO", ["marketCap", "forwardPE", "strength"]].isna().all()
    known = tool_data.scan_table()
    assert rows.at["MSFT", "forwardPE"] == known.at["MSFT", "forwardPE"] and list(rows.columns) == list(known.columns)


def test_own_list_tabs_leave_out_only_what_has_no_figures():
    from streamlit.testing.v1 import AppTest

    def page():
        import streamlit as st

        import scans_view
        import tool_data as data

        rows = data.rows_of(["VOO", "MSFT", "JPM", "MYFUND"])
        scans_view.draw_own(rows, "mine", lambda left: st.write("overview " + " ".join(left)), data.load("prices").join(data.load("funds"), suffixes=("", "_fund")))

    app = AppTest.from_function(page, default_timeout=60).run()
    assert not app.exception and app.markdown[0].value == "overview VOO MSFT JPM MYFUND"
    for name, shown in (("Valuation", ["MSFT", "JPM"]), ("Returns", ["VOO", "MSFT", "JPM"]), ("Charts", ["VOO", "MSFT", "JPM"])):
        app.session_state["sc_columns_mine"] = name
        app.run()
        assert not app.exception and app.dataframe[0].value["Ticker"].tolist() == shown
    app.session_state["sc_columns_mine"], app.session_state["sc_sector_mine"] = "Overview", ["Financials", "Not a sector"]
    app.run()
    assert not app.exception and app.markdown[0].value == "overview JPM"


def test_the_small_price_copy_never_beats_a_full_one(tmp_path, monkeypatch):
    """The small copy once held a newer day for four currencies, and every chart lost its history."""
    import price_bars
    import tool_data

    full, small = tmp_path / "full.parquet", tmp_path / "small.parquet"
    for path, day in ((full, "2026-12-24"), (small, "2026-12-25")):
        price_bars.save(pd.DataFrame({"ticker": "A", "date": pd.to_datetime([day]), "volume": 1.0} | {name: 9.0 for name in ("open", "high", "low", "close")}), path)
    monkeypatch.setattr(price_bars, "LOCAL_FILE", tmp_path / "none.parquet")
    monkeypatch.setattr(price_bars, "STARTER", small)
    find = tool_data._bars_file.__wrapped__
    monkeypatch.setattr(tool_data, "_downloaded_bars", lambda name: full)
    assert find(price_bars.LOCAL_FILE) == full

    def fail(name):
        raise ConnectionError
    monkeypatch.setattr(tool_data, "_downloaded_bars", fail)
    assert find(price_bars.LOCAL_FILE) == small


def test_the_funds_page_opens():
    from streamlit.testing.v1 import AppTest

    def page():
        import funds_view
        import look
        funds_view.draw_funds(look.colors(False))

    app = AppTest.from_function(page, default_timeout=60).run()
    assert not app.exception and app.selectbox


def test_changing_a_shared_table_never_reaches_the_next_visitor():
    first = tool_data.load("stocks")
    first["price"], first["mine"] = 0.0, 1
    first.loc[0, "company"] = "Changed"
    second = tool_data.load("stocks")
    assert "mine" not in second and second["price"].max() > 0 and second.at[0, "company"] != "Changed"


def test_small_companies_have_their_own_price_files(tmp_path, monkeypatch):
    core, more = tmp_path / "price_history.parquet", price_bars.part_of(tmp_path / "price_history.parquet", "TINY")
    assert more.name.startswith("price_history_more_") and price_bars.part_of(core, "TINY") == more
    price_bars.save(bars(300).reset_index().assign(ticker="AAPL"), core)
    price_bars.save(bars(200).reset_index().assign(ticker="TINY"), more)
    monkeypatch.setattr(price_bars, "LOCAL_FILE", core)
    monkeypatch.setattr(price_bars, "download", lambda url: None)
    monkeypatch.setattr(price_bars, "downloaded", lambda name: None)
    tool_data._downloaded_bars.clear()
    monkeypatch.setattr(tool_data, "_outside_core", lambda modified, code: {"TINY"})
    tool_data._bars_file.clear()
    assert len(tool_data.load_bars("AAPL")) == 300 and len(tool_data.load_bars("TINY")) == 200
    tool_data._bars_file.clear()

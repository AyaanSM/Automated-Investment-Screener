"""Checks India's lists of markets and movers. No network needed."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fetch_india
import indian_market_view as view
import indian_markets
import market_today as market
import price_bars

TABLE = pd.DataFrame({
    "ticker": ["A.NS", "B.NS", "C.NS", "D.NS"], "marketCap": [1e12] * 4, "price": [10.0, 20.0, 30.0, 40.0], "averageVolume": [100.0, 5.0, 50.0, None],
    "return1d": [0.02, -0.03, 0.05, 0.0], "return1y": [-0.1, 0.4, 0.2, None],
}).set_index("ticker", drop=False)


def test_every_market_has_prices_collected_and_a_place():
    assert set(view.NAMES) <= set(indian_markets.NAMES)
    assert all(symbol in view.NAMES for tab in view.TABS.values() for symbol in tab.compared)
    assert view.tab_of("^CNXIT") == "sectors" and view.tab_of("GOLDBEES.NS") == "market" and view.tab_of("TITAN.NS") is None


def test_last_move():
    move = view.last_move(pd.Series([100.0, 110.0, 99.0, None]))
    assert move["price"] == 99 and move["points"] == -11 and move["change"] == pytest.approx(-0.1)
    assert view.last_move(pd.Series([100.0])) is None


def test_lists():
    assert list(view.ranked(TABLE, "Gainers").index) == ["C.NS", "A.NS"]
    assert list(view.ranked(TABLE, "Losers").index) == ["B.NS"]
    assert list(view.ranked(TABLE, "Gainers", "return1y").index) == ["B.NS", "C.NS"]
    assert list(view.ranked(TABLE, "Most traded", rows=2).index) == ["C.NS", "A.NS"]


def test_headline():
    day = pd.Timestamp("2026-12-24")
    assert view.headline(TABLE, {"^NSEI": {"change": -0.01}}, day) == "The market went down on Thursday"
    assert view.headline(TABLE, {"^NSEI": {"change": 0.0001}}, day) == "The market barely moved on Thursday"
    assert view.headline(TABLE, {}, day) == "The market went up on Thursday"


# ---------------------------------------------------------------- prices during the day

def taken(at, state="REGULAR"):
    """A snapshot whose prices are from `at`, in Indian time."""
    moment = pd.Timestamp(at, tz="Asia/Kolkata")
    return {
        "country": "in", "taken": (moment + pd.Timedelta(minutes=15)).isoformat(), "marketTime": moment.isoformat(), "state": state,
        "indexes": [{"symbol": "^NSEI", "name": "Nifty 50", "price": 24000.0, "change": -0.01, "line": []}],
        "stocks": [{"ticker": "A.NS", "price": 10.0, "change": 0.02, "volume": 5.0, "averageVolume": 5.0, "time": moment.timestamp()}],
    }


def test_late_prices_say_so():
    snapshot, now = taken("2026-12-24 11:00"), pd.Timestamp("2026-12-24 11:17", tz="Asia/Kolkata")
    fresh = market.freshness(snapshot, now)
    assert fresh == {"label": "Market open", "detail": "Prices from 11:00 AM India time, 17 minutes ago.", "late": False, "open": True}
    assert market.freshness(snapshot, now + pd.Timedelta(minutes=20))["late"]
    assert market.plain_title(snapshot, market.stock_table(snapshot), now) == "The market is down today"
    assert list(market.stock_table(snapshot).index) == ["A.NS"]


def test_after_the_close():
    now = pd.Timestamp("2026-12-24 18:00", tz="Asia/Kolkata")
    assert market.freshness(taken("2026-12-24 15:30", "CLOSED"), now)["detail"] == "Closing prices from Thursday, December 24."
    assert "before the close" in market.freshness(taken("2026-12-24 15:10"), now)["detail"]


def test_yahoo_says_closed_before_its_last_prices_arrive():
    at = lambda clock: pd.Timestamp(f"2026-12-24 {clock}", tz="Asia/Kolkata")  # noqa: E731
    assert fetch_india.state_of("CLOSED", at("15:40")) == "REGULAR"
    assert fetch_india.state_of("CLOSED", at("15:46")) == "CLOSED"
    assert fetch_india.state_of("PREPRE", at("08:00")) == "PREPRE"
    assert fetch_india.state_of("CLOSED", pd.Timestamp("2026-12-25 12:00", tz="Asia/Kolkata")) == "CLOSED"  # Christmas


def test_the_busiest_stocks_tell_when_prices_are_from():
    busy = [{"price": 100.0, "volume": 1e6, "time": 2000}] * fetch_india.BUSIEST
    assert fetch_india.time_of([{"price": 5.0, "volume": 10, "time": 1000}] * 500 + busy).timestamp() == 2000


def test_an_impossible_change_for_the_day_is_left_blank():
    assert [fetch_india.believable({"change": change})["change"] for change in (-0.669298, 0.15, None)] == [None, 0.15, None]


def test_a_past_starts_after_an_impossible_jump():
    days = pd.date_range("2026-04-15", periods=4)
    bars = pd.concat([
        pd.DataFrame({"ticker": "SPLIT.NS", "date": days, "close": [39.0, 40.0, 908.0, 900.0]}),
        pd.DataFrame({"ticker": "CRASH.NS", "date": days, "close": [100.0, 45.0, 50.0, 60.0]}),  # as Yes Bank in March 2020
    ])
    kept = fetch_india.drop_other_levels(bars)
    assert kept.groupby("ticker")["close"].apply(list).to_dict() == {"CRASH.NS": [100.0, 45.0, 50.0, 60.0], "SPLIT.NS": [908.0, 900.0]}


def test_a_split_that_yahoo_carried_only_part_of_the_way_is_finished():
    bars = pd.DataFrame({
        "ticker": "TRENT.NS", "date": pd.to_datetime(["2025-12-30", "2025-12-31", "2026-01-01", "2026-06-04"]), "close": [4200.0, 4279.0, 2865.0, 2900.0],
        "volume": [100.0, 100.0, 150.0, 150.0], "stock splits": [0.0, 0.0, 0.0, 1.5],
    })
    bars = bars.assign(**{name: bars["close"] for name in ("open", "high", "low", "adj close")})
    mended = fetch_india.finish_splits(bars)
    assert mended["close"].round(1).tolist() == [2800.0, 2852.7, 2865.0, 2900.0] and mended["volume"].tolist() == [150.0] * 4
    assert fetch_india.finish_splits(bars.assign(**{"stock splits": 0.0}))["close"].tolist() == bars["close"].tolist()


def test_only_companies_that_people_trade_are_picked():
    share = {"longName": None, "marketCap": 1e9, "financialCurrency": "INR", "regularMarketPrice": 100.0, "averageDailyVolume3Month": 1e5}
    shares = pd.DataFrame([
        share | {"symbol": "GOOD-B.NS", "shortName": "GOOD LTD"}, share | {"symbol": "TINY-SM.NS", "shortName": "TINY"},
        share | {"symbol": "QUIET.NS", "shortName": "QUIET", "averageDailyVolume3Month": 10}, share | {"symbol": "DVR.NS", "shortName": "GOOD LTD", "averageDailyVolume3Month": 6e4},
        share | {"symbol": "ETF.NS", "shortName": "GOLD ETF", "marketCap": None, "financialCurrency": None}, share | {"symbol": "BIG.NS", "shortName": "BIG", "marketCap": None},
    ])
    assert fetch_india.pick_shares(shares)["ticker"].tolist() == ["BIG.NS", "GOOD-B.NS"]


def test_a_company_is_asked_again_when_a_part_is_missing(monkeypatch):
    full, asked = pd.DataFrame({"x": [1]}), []

    class Stock:
        def __init__(self, ticker):
            asked.append(ticker)
            self.info = {"marketCap": 1, "currency": "INR", "sector": "Energy"}
            self.splits = pd.Series(dtype=float)
            for name in fetch_india.TABLES:
                setattr(self, name, full if len(asked) > 1 else full.iloc[:0])

    monkeypatch.setattr(fetch_india.yf, "Ticker", Stock)
    monkeypatch.setattr(fetch_india.time, "sleep", lambda seconds: None)
    assert fetch_india.is_complete(fetch_india.fetch_company("A.NS")) and len(asked) == 2


def test_a_refusal_makes_everyone_wait(monkeypatch):
    pause = fetch_india.Pause(60)
    waits = []
    monkeypatch.setattr(fetch_india.time, "sleep", waits.append)
    pause.wait()
    pause.start()
    pause.wait()
    assert waits[0] == 0 and 55 < waits[1] <= 60


# ---------------------------------------------------------------- past prices

def history(ticker, days, close=10.0):
    return pd.DataFrame({"ticker": ticker, "date": pd.to_datetime(days), "open": close, "high": close, "low": close, "close": close, "adj close": close, "volume": 5.0})


def test_a_day_missing_from_yahoos_past_prices_comes_from_its_quotes():
    bars = pd.concat([history("A.NS", ["2026-12-22", "2026-12-23"]), history("B.NS", ["2026-12-23", "2026-12-24"])], ignore_index=True)
    snapshot = taken("2026-12-24 15:30", "CLOSED")
    row = snapshot["stocks"][0] | {"open": 9.0, "dayHigh": 11.0, "dayLow": 8.0, "price": 9.5}
    snapshot |= {"stocks": [row, row | {"ticker": "B.NS"}, row | {"ticker": "UNKNOWN.NS"}], "funds": []}
    added = fetch_india.add_last_day(bars, snapshot).iloc[len(bars):]
    assert added["ticker"].tolist() == ["A.NS"] and added["date"].iloc[0] == pd.Timestamp("2026-12-24")
    assert added[["open", "high", "low", "close", "adj close"]].iloc[0].tolist() == [9.0, 11.0, 8.0, 9.5, 9.5]
    assert len(fetch_india.add_last_day(bars, snapshot | {"state": "REGULAR"})) == len(fetch_india.add_last_day(bars, None)) == len(bars)


def test_every_price_file_comes_from_one_download(tmp_path, monkeypatch):
    days = pd.bdate_range(end="2026-12-24", periods=700)
    bars = pd.concat([history(ticker, days) for ticker in ("A.NS", "NIFTYBEES.NS", "GOLDBEES.NS")], ignore_index=True)
    bars.loc[bars["ticker"].eq("A.NS") & bars["date"].lt("2026-06-01"), "adj close"] = 5.0  # it has paid a dividend since
    folder = tmp_path / "in"
    folder.mkdir()
    monkeypatch.setattr(fetch_india, "FOLDER", folder)
    assert fetch_india.write_prices(bars, ["A.NS", "FAILED.NS"]) is None
    read = lambda name, index="date": pd.read_csv(folder / name, index_col=index)  # noqa: E731
    assert list(read("prices.csv")) == ["A.NS"] and read("prices.csv")["A.NS"].iloc[[0, -1]].tolist() == [5, 10]
    assert read("monthly_prices.csv.gz")["A.NS"].iloc[0] == 5 and read("monthly_closes.csv.gz")["A.NS"].iloc[0] == 10
    assert read("price_returns.csv", "ticker").loc["A.NS", "price1y"] == 0 and list(read("volume.csv", "ticker").index) == ["A.NS"]
    chart = price_bars.read(str(tmp_path / "price_history_in.parquet"), "A.NS", "Asia/Kolkata")
    assert len(chart) == 700 and chart["open"].iloc[0] == pytest.approx(5)


# ---------------------------------------------------------------- publishing

def test_the_published_snapshot_has_a_name_of_its_own(tmp_path, monkeypatch):
    sent = []
    (tmp_path / "market_today.json.gz").write_bytes(b"prices")
    monkeypatch.setattr(fetch_india, "FOLDER", tmp_path)
    monkeypatch.setattr(fetch_india.fetch_market, "publish", lambda file: sent.append((Path(file).name, Path(file).read_bytes())))
    monkeypatch.setattr(fetch_india, "save_live", lambda waits, timeout: None)
    assert fetch_india.publish_live() is None and sent == [("market_today_in.json.gz", b"prices")]
    monkeypatch.setattr(fetch_india, "publish", lambda: 1 / 0)
    assert "ZeroDivisionError" in fetch_india.publish_live()  # one bad minute doesn't end the day


def test_the_watch_ends_without_an_error_on_a_holiday(monkeypatch):
    monkeypatch.setattr(fetch_india.countries, "trades_on", lambda day, country: False)
    monkeypatch.setattr(fetch_india, "publish_live", lambda: pytest.fail("nothing trades today"))
    assert fetch_india.watch() is None


def test_indian_price_bars_come_from_their_own_published_file():
    import tool_data
    looked = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool_data, "_bars_file", lambda local: looked.append(local.name))
        tool_data.load_bars("TCS.NS")
        tool_data.load_bars("^NSEI", within_day=True)
    assert looked == ["price_history_in.parquet", "intraday_history_in.parquet"]

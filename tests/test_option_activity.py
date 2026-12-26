import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fetch_options
import option_activity as activity
import rebuild_options

DAY = "2026-12-24"
TRADED = pd.Timestamp("2026-12-24 12:30", tz="America/New_York").timestamp()
SHARES = {"ABC": {"name": "Abc", "type": "EQUITY", "price": 100.0, "change": 0.01}, "FND": {"name": "Fund", "type": "ETF", "price": 50.0, "change": 0.0},
          "^SPX": {"name": "S&P 500", "type": "INDEX", "price": 7000.0, "change": 0.0}}


def contract(symbol="A", **changes):
    return {"symbol": symbol, "ticker": "ABC", "kind": "Call", "strike": 110.0, "ends": "2027-01-15", "volume": 2000.0, "open": 100.0,
            "price": 2.0, "time": TRADED} | changes


def found(*rows):
    return activity.unusual(pd.DataFrame(rows), SHARES, DAY)["symbol"].tolist()


def session(*rows, day=DAY):
    table = activity.unusual(pd.DataFrame(rows), SHARES, DAY).assign(later=None)
    return {"day": day, "shares": SHARES, "rows": table[activity.COLUMNS].astype(object).values.tolist()}


def test_more_trades_than_open_contracts_is_unusual():
    assert found(contract()) == ["A"]
    assert found(contract(open=2000.0)) == []
    assert found(contract(open=0.0)) == ["A"]
    assert found(contract(open=float("nan"))) == []  # not known isn't none


@pytest.mark.parametrize("changes", [
    {"time": TRADED - 86400}, {"ends": DAY}, {"volume": 499.0, "price": 50.0}, {"price": 0.1}, {"ticker": "^SPX"}, {"ticker": "I:SPX"}, {"ticker": "NOPE"},
    {"strike": 90.0}, {"kind": "Put", "strike": 110.0},
])
def test_what_is_left_out(changes):
    assert found(contract(**changes)) == []


def test_near_the_money_stays_and_largest_comes_first():
    assert found(contract("small"), contract("near", strike=96.0, price=6.0), contract("put", kind="Put", strike=104.0, price=5.0)) == ["near", "put", "small"]


def test_measures():
    table = activity.measure(session(contract(), contract("B", kind="Put", strike=90.0, open=0.0, price=1.0)))
    first, second = table.iloc[0], table.iloc[1]
    assert (first["money"], first["times"], first["days"]) == (400_000, 20, 22)
    assert first["away"] == pytest.approx(0.10)
    assert pd.isna(second["times"])
    total = activity.by_ticker(table).loc["ABC"]
    assert (total["Call"], total["Put"], total["money"], total["contracts"]) == (400_000, 200_000, 600_000, 2)


def test_only_calls_still_has_a_put_column():
    assert activity.by_ticker(activity.measure(session(contract()))).loc["ABC", "Put"] == 0


@pytest.mark.parametrize("later, said", [(None, ""), (1500, activity.KEPT), (600, activity.PARTLY), (120, activity.CLOSED), (0, activity.CLOSED)])
def test_the_next_morning(later, said):
    assert activity.after(2000, 100, later) == said


def test_later_waits_until_yahoo_has_counted():
    day = session(contract("A"), contract("B"), contract("C"))
    assert activity.add_later(day, {"A": 100.0, "B": 100.0, "C": 900.0}) is day
    renewed = activity.measure(activity.add_later(day, {"A": 1900.0, "B": 100.0}))
    assert renewed.set_index("symbol")["after"].to_dict() == {"A": activity.KEPT, "B": activity.CLOSED, "C": ""}


def test_ten_days_are_kept_newest_first():
    sessions = []
    for number in range(1, 13):
        sessions = activity.add_day(sessions, session(contract(), day=f"2027-01-{number:02}"))
    assert [day["day"] for day in sessions] == [f"2027-01-{number:02}" for number in range(12, 2, -1)]
    book = {"taken": "2027-01-12T21:00:00+00:00", "sessions": sessions}
    assert activity.unpack(activity.pack(book)) == book
    assert activity.unpack_held(activity.pack(sessions[0])) == sessions[0]


def test_a_long_list_continues_below_the_lowest_volume(monkeypatch):
    volumes = list(range(12_000, 0, -1))
    asked = []

    def page(offset, most):
        asked.append((offset, most))
        left = [volume for volume in volumes if most is None or volume <= most]
        return [{"symbol": f"S{v}", "underlyingSymbol": "ABC", "regularMarketVolume": v} for v in left[min(offset, 9900):][:250]]

    monkeypatch.setattr(fetch_options, "ask_page", page)
    monkeypatch.setattr(fetch_options.source, "REQUEST_DELAY", 0)
    assert len(fetch_options.fetch_contracts()) == 12_000
    assert max(offset for offset, _ in asked) <= fetch_options.DEEPEST


@pytest.fixture
def opened(monkeypatch):
    monkeypatch.setattr(fetch_options, "fetch_open", lambda symbols: {symbol: 1900.0 for symbol in symbols})


def test_a_day_is_held_until_the_next_one_opens(opened):
    held = session(contract())
    assert fetch_options.release(None, held, DAY) is None
    book = fetch_options.release(None, held, "2026-12-28")
    assert [day["day"] for day in book["sessions"]] == [DAY] and activity.has_later(book["sessions"][0])
    assert fetch_options.release(book, held, "2026-12-28") is book  # nothing new


def test_open_contracts_are_not_compared_after_a_missed_day(opened):
    book = fetch_options.release(None, session(contract()), "2026-12-30")
    assert not activity.has_later(book["sessions"][0])


@pytest.mark.parametrize("complete, holds", [(False, None), (True, "2026-12-28")])
def test_only_a_complete_day_is_held(monkeypatch, tmp_path, opened, complete, holds):
    shown, kept = tmp_path / "shown.gz", tmp_path / "held.gz"
    monkeypatch.setattr(fetch_options.feed, "LOCAL_OPTIONS", shown)
    monkeypatch.setattr(fetch_options.feed, "read_remote", lambda *_: None)
    monkeypatch.setattr(fetch_options, "HELD_FILE", kept)
    monkeypatch.setattr(fetch_options, "read_market", lambda: ("2026-12-28", complete))
    monkeypatch.setattr(fetch_options, "read_session", lambda day: session(contract(), day=day))
    monkeypatch.setattr(sys, "argv", ["fetch_options.py"])
    fetch_options.main()
    assert not shown.exists()  # the day that just ended is never in the file the app reads
    assert (activity.unpack_held(kept.read_bytes())["day"] if kept.exists() else None) == holds


def test_a_rebuilt_day_needs_more_trades_than_all_days_before(monkeypatch):
    past = pd.DataFrame({"volume": [100.0, 600.0, 650.0, 2000.0], "price": [1.0, 2.0, 3.0, 4.0]}, index=["2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"])
    monkeypatch.setattr(rebuild_options, "history", lambda symbol: past)
    found = rebuild_options.found_days({"symbol": "A"}, ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"])
    assert [(day, row["volume"], row["open"], row["price"]) for day, row in found] == [("2026-12-21", 600, 100, 2), ("2026-12-23", 2000, 1350, 4)]


def test_a_rebuilt_day_uses_that_days_share_price():
    prices = pd.DataFrame({"ABC": [100.0, 110.0]}, index=["2026-12-22", "2026-12-23"])
    names = pd.DataFrame({"company": ["Abc"], "type": ["EQUITY"]}, index=["ABC"])
    row = contract(time=pd.Timestamp("2026-12-23 16:00", tz="America/New_York").timestamp())
    day = rebuild_options.rebuild([row], "2026-12-23", prices, names)
    assert day["rebuilt"] and day["shares"]["ABC"] == {"name": "Abc", "type": "EQUITY", "price": 110.0, "change": 0.1}
    assert activity.measure(day)["away"].tolist() == [0]


def test_open_contracts_of_a_rebuilt_day_are_never_compared(opened):
    day = session(contract()) | {"rebuilt": True}
    assert fetch_options.release({"taken": "", "sessions": [day]}, None, "2026-12-28")["sessions"] == [day]


def _opening_page(monkeypatch, sessions):
    from streamlit.testing.v1 import AppTest

    import option_activity_view as view

    monkeypatch.setattr(view, "_days", lambda: ({day["day"]: day for day in sessions}, "test"))

    def page():
        import option_activity_view

        option_activity_view.draw_part(4, lambda: None)

    return AppTest.from_function(page, default_timeout=60).run()


def test_opening_page_names_the_newest_day(monkeypatch):
    page = _opening_page(monkeypatch, [session(contract()), session(contract(), day="2026-12-23")])
    assert not page.exception
    assert [button.key for button in page.button] == ["oa_all_days", "oa_open_ABC"]


def test_opening_page_has_no_section_without_a_day(monkeypatch):
    page = _opening_page(monkeypatch, [])
    assert not page.exception and not page.button and not page.caption

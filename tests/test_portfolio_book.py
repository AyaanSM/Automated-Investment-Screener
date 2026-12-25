import datetime
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import portfolio_book as book
import portfolio_engine as xray

KNOWN = {"AAPL", "MSFT", "BRK-B", "GOOGL", "VOO"}
FIDELITY = b"""\xef\xbb\xbfAccount Number,Account Name,Symbol,Description,Quantity,Last Price,Current Value,Cost Basis Total,Average Cost Basis,Type
Z1,Individual,SPAXX**,HELD IN MONEY MARKET,,,$100.00,,,Cash
Z1,Individual,AAPL,APPLE INC,10,$190.00,$1900,"$1,500.00",$150.00,Margin
Z1,Individual,ZZZ,UNKNOWN INC,3,$100.00,$300,$150.00,$50.00,Margin
Z1,Individual, -AAPL250117C200,CALL,1,$1.00,$300,,,Margin

"The data and information in this spreadsheet is provided to you solely for your use"
"""
SCHWAB = b""""Positions for account XX as of 08:07 PM ET, 2026/12/24"

"Symbol","Description","Qty (Quantity)","Price","Cost Basis"
"BRK/B","BERKSHIRE","2","450","$600.00"
"GOOG","ALPHABET","1,000","450","--"
"MSFT","MICROSOFT","-5","450","$1"
"Account Total","--","--","--","--"
"""


def test_reads_a_fidelity_file():
    lots, problems, notes = book.read_csv(FIDELITY, KNOWN)
    assert lots[0] == {"ticker": "AAPL", "shares": 10, "cost": 150, "date": None}
    assert lots[1] == {"ticker": "ZZZ", "shares": 3, "cost": 50, "date": None, "price": 100, "name": "UNKNOWN INC", "kind": "Other"}
    assert [what for what, _ in problems] == ["SPAXX**", "-AAPL250117C200"]
    assert "ZZZ" in notes[0]


def test_reads_a_schwab_file():
    lots, problems, notes = book.read_csv(SCHWAB, KNOWN)
    assert [(lot["ticker"], lot["shares"], lot["cost"]) for lot in lots] == [("BRK-B", 2, 300), ("GOOGL", 1000, None)]
    assert problems[0] == ("MSFT", "a short position, which isn't supported")
    assert "GOOG as GOOGL" in notes[0]


@pytest.mark.parametrize("raw", [
    b"AAPL,10,150,3/4/2024", b"Ticker;Shares;Cost/Share;Date\nAAPL;10;150;2024-03-04",
    "Symbol\tQuantity\tPurchase Price\tTrade Date\nAAPL\t10\t$150.00\t20240304".encode("utf-16"),
])
def test_reads_other_shapes(raw):
    assert book.read_csv(raw, KNOWN)[0] == [{"ticker": "AAPL", "shares": 10, "cost": 150, "date": "2024-03-04"}]


@pytest.mark.parametrize("raw", [
    b"", b"hello world", b"\x00\x01\x02", b"PK\x03\x04rest", b"%PDF-1.7", b"a,b\n" * 6000, b"x" * 1_000_001, b"Ticker,Name\nAAPL,Apple", b"Ticker,Shares\n",
    b'Ticker,Shares\n"' + b"a" * 200_000,
])
def test_files_that_are_not_holdings_get_a_sentence(raw):
    with pytest.raises(book.UnreadableFile):
        book.read_csv(raw, KNOWN)


@pytest.mark.parametrize("quantity", ["0", "1e400", "nan", "inf", "ten", "1,50", "9" * 30])
def test_bad_quantities_are_reported(quantity):
    lots, problems, _ = book.read_csv(f'Ticker,Shares\nAAPL,"{quantity}"'.encode(), KNOWN)
    assert lots == [] and problems[0][0] == "AAPL"


def test_dates():
    assert book.read_date("03/04/2024") == book.read_date("Mar 04, 2024") == book.read_date("2024-03-04T10:00:00") == "2024-03-04"
    tomorrow = datetime.date.today() + datetime.timedelta(days=1)
    assert book.read_date(tomorrow.isoformat()) is None and book.read_date("31/31/2024") is None
    lots, _, notes = book.read_csv(b"Ticker,Shares,Date\nAAPL,1,soon", KNOWN)
    assert lots[0]["date"] is None and "AAPL" in notes[0]


def test_too_many_lines_are_said_to_be_left_out():
    raw = b"Ticker,Shares\n" + b"AAPL,1\n" * (book.MOST_LOTS + 5)
    lots, _, notes = book.read_csv(raw, KNOWN)
    assert len(lots) == book.MOST_LOTS and "5 more" in notes[0]


def test_a_downloaded_file_opens_the_same_portfolio():
    lots = book.clean_lots([
        {"ticker": "AAPL", "shares": 1.5, "cost": 150.25, "date": "2024-03-04"}, {"ticker": "VOO", "shares": 2, "cost": None, "date": None},
        {"ticker": "CASH", "shares": 500, "cost": None, "date": None, "price": 1, "name": "Savings", "kind": "Cash"},
    ])
    raw = book.write_csv(lots, {"AAPL": "Apple Inc."}, {"AAPL": 200.0})
    assert book.read_csv(raw, KNOWN)[0] == lots


def test_downloads_hold_no_formulas():
    lots = book.clean_lots([{"ticker": "X", "shares": 1, "price": 1, "name": '=HYPERLINK("http://a")', "kind": "Other"}])
    assert b"'=HYPER" in book.write_csv(lots, {}, {})


@pytest.mark.parametrize("value", [
    None, "x", {}, [None, 5, "AAPL"], [{"ticker": 5, "shares": 1}], [{"ticker": "<b>", "shares": 1}], [{"ticker": "AAPL", "shares": -1}],
    [{"ticker": "AAPL", "shares": float("nan")}], [{"ticker": "AAPL", "shares": True}], [{"ticker": "X", "shares": 1, "price": "free"}],
])
def test_nothing_odd_from_the_browser_gets_in(value):
    assert book.clean_lots(value) == []


def test_old_portfolios_become_lots():
    names = {"AAPL": "Apple", "VOO": "Vanguard"}
    prices = {"AAPL": 200.0, "VOO": 500.0}
    convert = lambda text, unit: book.lots_from_rows(xray.parse_holdings(text, names, unit)[0], prices, 10_000)[0]
    assert [(lot["ticker"], lot["shares"], lot["cost"]) for lot in convert("AAPL 10 @ 150\nVOO $1,000", "shares")] == [("AAPL", 10, 150), ("VOO", 2, None)]
    assert [lot["shares"] for lot in convert("AAPL 30%\nVOO 30%", "percent")] == [25, 10]
    assert [lot["shares"] for lot in convert("AAPL VOO", "shares")] == [25, 10]


def test_positions():
    lots = book.clean_lots([
        {"ticker": "AAPL", "shares": 10, "cost": 100}, {"ticker": "AAPL", "shares": 10, "cost": 200}, {"ticker": "VOO", "shares": 1}, {"ticker": "VOO", "shares": 1, "cost": 400},
        {"ticker": "CASH", "shares": 1000, "price": 1, "name": "Cash", "kind": "Cash"}, {"ticker": "GONE", "shares": 1},
    ])
    quotes, names = book.with_custom(lots, pd.DataFrame({"price": [250.0, 500.0], "change": [0.25, 0.0]}, index=["AAPL", "VOO"]), {})
    table = book.positions(lots, quotes)
    assert list(table.index) == ["AAPL", "VOO", "CASH"] and names["CASH"] == "Cash"
    apple, fund = table.loc["AAPL"], table.loc["VOO"]
    assert (apple["shares"], apple["cost"], apple["value"], apple["dayGain"], apple["gain"]) == (20, 150, 5000, 1000, 2000)
    assert (fund["cost"], fund["gain"], fund["gainShare"], fund["partlyPaid"]) == (400, 100, 0.25, True)
    assert table["weight"].sum() == pytest.approx(1) and pd.isna(table.loc["CASH", "gain"])


def test_against_market_weighs_by_money_and_skips_what_it_cannot_date():
    days = pd.bdate_range("2024-01-01", periods=10)
    closes = {"AAPL": pd.Series([10.0] * 5 + [20.0] * 5, index=days), "MSFT": pd.Series([10.0] * 10, index=days)}
    market = pd.Series([100.0] * 9 + [110.0], index=days)
    lots = book.clean_lots([
        {"ticker": "AAPL", "shares": 1, "cost": 300, "date": "2024-01-01"}, {"ticker": "MSFT", "shares": 1, "cost": 100, "date": "2024-01-02"},
        {"ticker": "MSFT", "shares": 9, "cost": 100}, {"ticker": "MSFT", "shares": 9, "cost": 100, "date": "2020-01-02"},
    ])
    yours, theirs, counted = book.against_market(lots, closes, market)
    assert (yours, theirs, counted) == (pytest.approx(0.75), pytest.approx(0.1), 2)
    assert book.against_market(lots[2:], closes, market) is None


def test_value_over_time_starts_when_everything_has_a_price():
    days = pd.bdate_range("2024-01-01", periods=4)
    closes = {"AAPL": pd.Series([1.0, 2, 3, 4], index=days), "VOO": pd.Series([10.0, 20], index=days[2:])}
    lots = book.clean_lots([{"ticker": "AAPL", "shares": 2}, {"ticker": "VOO", "shares": 1}])
    assert book.value_over_time(lots, closes).to_dict() == {days[2]: 16, days[3]: 28}

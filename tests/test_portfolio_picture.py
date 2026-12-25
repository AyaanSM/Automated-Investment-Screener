import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import picture_reader
import portfolio_picture as picture

NAMES = {
    "AAPL": "Apple Inc.", "MSFT": "Microsoft", "NVDA": "Nvidia", "VOO": "Vanguard S&P 500", "KO": "Coca-Cola Company (The)", "BRK-B": "Berkshire Hathaway",
    "F": "Ford Motor Company", "SCHD": "Schwab US Dividend Equity ETF", "A": "Agilent Technologies", "UGI": "UGI", "OXY": "Occidental Petroleum",
}
PRICES = {"AAPL": 345.67, "MSFT": 466.63, "NVDA": 141.83, "VOO": 680.68, "KO": 94.07, "BRK-B": 587.84, "F": 12.75, "SCHD": 34.82, "A": 140, "UGI": 29, "OXY": 45}
SHARES = {"AAPL": 12, "MSFT": 8.5, "NVDA": 60, "VOO": 22.731, "KO": 150, "BRK-B": 3, "F": 1200, "SCHD": 310.442}
COSTS = {"AAPL": 150.25, "MSFT": 310, "NVDA": 48.12, "VOO": 410.55, "KO": 58.4, "BRK-B": 402.1, "F": 11.32, "SCHD": 26.91}
# What the reader found in pictures of made-up broker pages, mistakes included
FOUND = json.loads((Path(__file__).parent / "pictures.json").read_text())


def words(*rows, step=60, size=24):
    """Words as the reader gives them. A row is a list of (text, left), and each letter is 14 wide."""
    return [(text, left, at * step, left + 14 * len(text), at * step + size, 95) for at, row in enumerate(rows) for text, left in row]


def read(*pictures):
    return picture.read_pictures(pictures, NAMES, PRICES)


@pytest.mark.parametrize("name", FOUND)
def test_reads_every_layout(name):
    lots, problems, notes = read([tuple(word) for word in FOUND[name]])
    assert {lot["ticker"]: lot["shares"] for lot in lots} == SHARES
    assert not problems
    if name in ("desk_table", "desk_table2", "desk_dark", "phone_stack", "phone_names"):
        assert {lot["ticker"]: lot["cost"] for lot in lots} == COSTS
        assert not notes
    assert bool(notes) == (name == "phone_onlyvalue")  # it shows no quantities, so they are worked out, and that is said


def test_overlapping_pictures_count_a_holding_once():
    one = words([("AAPL", 0), ("10", 300), ("shares", 340)], [("MSFT", 0), ("5", 300), ("shares", 340)], [("KO", 0)])
    two = words([("MSFT", 0), ("5", 300), ("shares", 340)], [("KO", 0), ("7", 300), ("shares", 340)])
    assert [(lot["ticker"], lot["shares"]) for lot in read(one, two)[0]] == [("AAPL", 10), ("MSFT", 5), ("KO", 7)]


def test_two_purchases_in_one_picture_both_count():
    lots, _, _ = read(words([("AAPL", 0), ("10", 300), ("shares", 340)], [("AAPL", 0), ("10", 300), ("shares", 340)], [("KO", 0), ("7", 300), ("shares", 340)]))
    assert [lot["ticker"] for lot in lots] == ["AAPL", "AAPL", "KO"]


HEAD = [("Symbol", 0), ("Quantity", 300), ("Price", 500), ("Value", 700)]


def test_says_what_it_left_out():
    lots, problems, notes = read(words(
        HEAD, [("AAPL", 0), ("10", 300), ("$345.00", 500), ("$3,450.00", 700)], [("ZZZQ", 0), ("4", 300), ("$10.00", 500), ("$40.00", 700)],
        [("MSFT", 0), ("-5", 300), ("$466.00", 500), ("-$2,330.00", 700)], [("KO", 0), ("7", 300), ("$94.00", 500), ("$658.00", 700)],
        [("Total", 0), ("$4,108.00", 700)],
    ))
    assert [lot["ticker"] for lot in lots] == ["AAPL", "ZZZQ", "KO"]
    assert lots[1] == {"ticker": "ZZZQ", "shares": 4, "cost": None, "date": None, "price": 10, "name": "ZZZQ", "kind": "Stock"}
    assert "no prices for ZZZQ" in notes[0]
    assert [what for what, _ in problems] == ["MSFT"]


def indian(name, shares, cost, latest):
    """A holding as an Indian broker's app shows it, on three lines, with a day's change glued to the price."""
    return [
        [("INVESTED", 0), (f"{shares * cost // 100000}," + f"{shares * cost % 100000:05}"[:2] + "," + f"{shares * cost % 1000:03}", 160), ("-1,00,000", 600)],
        [(name, 0), ("(-5.00%)", 600)], [(f"{shares}", 40), ("•", 110), ("AVG", 140), (f"{cost}.00", 200), ("LTP", 500), (f"{latest}.00(-1.00%)", 560)],
    ]


def test_reads_an_indian_app():
    names = {"TCS.NS": "Tata Consultancy Services", "ITC.NS": "ITC", "TITAN.NS": "Titan Company"}
    rows = [("TCS", 300, 3000, 3300), ("ITC", 4000, 400, 420), ("MADEUPCO", 700, 900, 950), ("TITAN", 100, 3500, 3600)]

    def screen(chosen):
        out = [("NIFTY", 0, 0, 80, 24, 95), ("20000.00", 0, 34, 110, 58, 95)]
        for at, row in enumerate(chosen):
            out += [(text, left, top // 60 * 36 + 200 + at * 170, right, top // 60 * 36 + 224 + at * 170, sure) for text, left, top, right, _, sure in words(*indian(*row))]
        return out

    pictures = [screen(rows[:3]) + [("INVESTED", 0, 710, 112, 734, 95), ("3,50,000", 160, 710, 272, 734, 95)], screen(rows[1:])]
    lots, problems, notes = picture.read_pictures(pictures, names, {"TCS.NS": 3300, "ITC.NS": 420, "TITAN.NS": 3600}, ".NS")
    assert [(lot["ticker"], lot["shares"], lot["cost"]) for lot in lots] == [
        ("TCS.NS", 300, 3000), ("ITC.NS", 4000, 400), ("MADEUPCO", 700, 900), ("TITAN.NS", 100, 3500),
    ]
    assert lots[2]["price"] == 950 and not problems and "MADEUPCO" in notes[0]
    with pytest.raises(picture.NothingFound, match="Indian"):  # the US side must not take rupees for dollars
        picture.read_pictures(pictures, {"ITC": "Another company"}, {"ITC": 5})


def test_options_are_not_shares():
    _, problems, _ = read(words([("AAPL", 0), ("$200", 100), ("Call", 200), ("2", 300)], [("KO", 0), ("7", 300), ("shares", 340)]))
    assert problems == [("AAPL", "an option, which isn't supported")]


def test_numbers_that_do_not_add_up_are_pointed_out():
    rows = [HEAD, [("AAPL", 0), ("70", 300), ("$345.00", 500), ("$3,450.00", 700)], [("KO", 0), ("7", 300), ("$94.00", 500), ("$658.00", 700)]]
    lots, _, notes = read(words(*rows))
    assert lots[0]["shares"] == 70 and "Check the quantity of AAPL" in notes[0]
    rows[1][1] = ("105", 300)  # 10.5 without its point
    rows[1][3] = ("$3,622.50", 700)
    lots, _, notes = read(words(*rows))
    assert lots[0]["shares"] == 10.5 and "Check the quantity of AAPL" in notes[0]


def test_a_missing_quantity_stays_empty():
    lots, _, notes = read(words([("AAPL", 0), ("$345.00", 500)], [("KO", 0), ("7", 300), ("shares", 340)]))
    assert [lot["shares"] for lot in lots] == [None, 7]
    assert "AAPL" in notes[0]


def test_misread_tickers():
    find = picture._Names(NAMES)
    assert [find.ticker(text) for text in ("vVOO", "UGl", "BRK.B", "5", "Ford", "")] == ["VOO", "UGI", "BRK-B", None, None, None]
    assert find.company("FORD MOTOR CO") == "F"
    assert find.company_like("OCCIDENTAL") == "OXY"


@pytest.mark.parametrize("found", [[], words([("Banana", 0), ("bread", 100)], [("350", 0), ("degrees", 100)]), [("AAPL", 5, 5, 5, 5, 90)]])
def test_other_pictures_get_a_sentence(found):
    with pytest.raises(picture.NothingFound):
        read(found)


def test_what_the_browser_sends_is_checked():
    good = ["AAPL", 0, 0, 50, 20, 95]
    assert picture_reader.clean([{"words": [good, ["x"], None, ["y", 0, 0, float("nan"), 1, 1], [5, 0, 0, 1, 1, 1]]}]) == [[tuple(good)]]
    assert picture_reader.clean("no") == [] and picture_reader.clean([{"words": 3}, None]) == [[], []]
    assert len(picture_reader.clean([{"words": [good] * 5000}] * 9)) == picture_reader.MOST_PICTURES


def test_the_reader_sits_on_our_own_server():
    folder = Path(picture_reader.__file__).parent
    code = (folder / "picture_reader" / "reader.js").read_text()
    for name in ("tesseract.min.js", "worker.min.js", "tesseract-core-simd-lstm.wasm.js"):
        assert name in code and (folder / "static" / "picture_reader" / name).exists()
    assert (folder / "static" / "picture_reader" / "eng.traineddata.gz").exists()
    assert "http" not in code  # nothing is fetched from, or sent to, anywhere else
    assert "enableStaticServing = true" in (folder / ".streamlit" / "config.toml").read_text()

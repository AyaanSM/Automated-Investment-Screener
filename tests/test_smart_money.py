"""What investors own, the search that forgives spelling, and the option examples."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fetch_smart_money as fetch
import investor_list
import option_strategies as options
import smart_money as smart

DAY = {"AAPL": 200.0, "NVDA": 100.0}


def lines(*rows):
    return pd.DataFrame(rows, columns=["cusip", "ticker", "name", "kind", "shares", "value"])


def test_reads_a_report():
    def item(name, cusip, kind, option=""):
        return (f"<n:infoTable><n:nameOfIssuer>{name}</n:nameOfIssuer><n:cusip>{cusip}</n:cusip><n:value>2000</n:value><n:shrsOrPrnAmt><n:sshPrnamt>10</n:sshPrnamt>"
                f"<n:sshPrnamtType>{kind}</n:sshPrnamtType></n:shrsOrPrnAmt>{option}</n:infoTable>")

    xml = f'<n:informationTable xmlns:n="x">{item("APPLE INC", "37833100", "SH")}{item("A BOND", "123456789", "PRN")}{item("TESLA", "88160R101", "SH", "<n:putCall>Put</n:putCall>")}</n:informationTable>'
    found = fetch.read_lines(xml)
    assert found["cusip"].tolist() == ["037833100", "88160R101"]  # with its leading zero, and without the bond
    assert found["kind"].tolist() == ["", "put"]


def test_values_in_thousands_become_dollars():
    table = lines(("1", "AAPL", "Apple", "", 10, 2.0), ("2", "NVDA", "Nvidia", "", 50, 5.1))
    assert smart.in_dollars(table, DAY)["value"].tolist() == [2000, 5100]
    right = lines(("1", "AAPL", "Apple", "", 10, 2000.0))
    assert smart.in_dollars(right, DAY)["value"].tolist() == [2000]


def test_an_addition_that_repeats_the_list_counts_once():
    table = pd.DataFrame([("1", "", False, "Apple", 6, 6.0), ("1", "", False, "Apple", 4, 4.0), ("1", "", True, "Apple", 10, 10.0), ("1", "put", True, "Apple", 3, 3.0), ("2", "", True, "Nvidia", 5, 5.0)],
                         columns=["cusip", "kind", "added", "name", "shares", "value"])
    assert sorted(fetch.once(table)["shares"]) == [3, 5, 10]


def test_two_companies_of_one_investor_add_up():
    old, new = (pd.DataFrame(rows, columns=["cusip", "kind", "name", "shares", "value"]) for rows in (
        [("1", "", "Uber", 30, 3.0), ("2", "", "Hughes", 19, 19.0)], [("1", "", "Uber", 30, 3.0), ("2", "", "Hughes", 9, 9.0)]))
    assert fetch.together([old, new])["shares"].tolist() == [30, 28]


def settled(*reports):
    """reports are (investor, period, lines)."""
    table = pd.concat([part.assign(investor=who, period=period) for who, period, part in reports], ignore_index=True)
    return smart.settle(table, {"then": DAY, "now": DAY})


def test_a_report_without_known_stocks_is_left_alone():
    table = lines(("1", "", "Something", "", 10, 2000.0)).astype({"ticker": "str"})
    assert settled(("a", "now", table))["shares"].tolist() == [10]


def test_a_split_is_not_a_purchase():
    out = settled(("a", "then", lines(("2", "NVDA", "Nvidia", "", 10, 10_000.0))), ("a", "now", lines(("2", "NVDA", "Nvidia", "", 100, 10_000.0))))  # 10 for 1
    then, now = (out[out["period"].eq(period)] for period in ("then", "now"))
    assert smart.action(smart.compare(now, then)).tolist() == [smart.HELD]


def test_a_slip_in_one_report_is_corrected():
    right = lines(("2", "NVDA", "Nvidia", "", 10, 1000.0))
    out = settled(*((who, "now", right) for who in "abc"), ("d", "now", lines(("2", "NVDA", "Nvidia", "", 300, 3000.0))))
    assert out["shares"].tolist() == [10, 10, 10, 30]


def test_a_symbol_that_moved_to_another_company_is_dropped():
    old = lines(("9", "NVDA", "Old company", "", 10, 74.0))  # $7.40 a share against $100
    assert settled(*((who, "now", old) for who in "abc"))["ticker"].tolist() == ["", "", ""]


def test_what_happened_to_each_holding():
    before = lines(("1", "AAPL", "Apple", "", 100, 1.0), ("2", "NVDA", "Nvidia", "", 100, 1.0), ("3", "", "Old", "", 5, 9.0), ("5", "TSLA", "Tesla", "", 7, 1.0))
    now = lines(("1", "AAPL", "Apple", "", 150, 30.0), ("2", "NVDA", "Nvidia", "", 40, 10.0), ("4", "KO", "Coke", "", 5, 60.0), ("5", "TSLA", "Tesla", "", 7, 0.0),
                ("1", "AAPL", "Apple", "put", 900, 999.0))
    out = smart.compare(now, before)
    did = dict(zip(out["name"] + out["kind"], smart.action(out)))
    assert did == {"Apple": smart.ADDED, "Nvidia": smart.TRIMMED, "Coke": smart.NEW, "Tesla": smart.HELD, "Old": smart.SOLD, "Appleput": smart.NEW}
    weights = dict(zip(out["name"] + out["kind"], out["weight"]))
    assert weights["Coke"] == pytest.approx(0.6) and np.isnan(weights["Appleput"])  # options don't count toward the portfolio
    assert smart.action(smart.compare(now, None)).eq("").all()  # nothing to compare with


def test_changes_say_how_much():
    before = lines(("1", "AAPL", "Apple", "", 100, 1000.0), ("2", "NVDA", "Nvidia", "", 10, 50.0), ("5", "TSLA", "Tesla", "", 7, 1.0))
    now = lines(("1", "AAPL", "Apple", "", 150, 3000.0), ("4", "KO", "Coke", "", 5, 60.0), ("5", "TSLA", "Tesla", "", 7, 2.0), ("1", "AAPL", "Apple", "put", 900, 9.0))
    found, counts = smart.moves(now, before)
    assert list(zip(found["name"], found["amount"])) == [("Apple", 1000), ("Coke", 60), ("Nvidia", 50)]  # largest first, without options or Tesla
    assert counts == {"new": 1, "added": 1, "trimmed": 0, "out": 1}


def test_shared_lists():
    rows = [(who, ticker, ticker, "", now, now * 1.0, before, before * 1.0, weight) for who, ticker, now, before, weight in (
        ("a", "AAPL", 10, 0, 0.5), ("b", "AAPL", 10, 5, 0.06), ("c", "AAPL", 0, 5, 0), ("a", "KO", 0, 5, 0), ("b", "KO", 1, 5, 0.01), ("giant", "KO", 9, 1, 0.9))]
    holdings = pd.DataFrame(rows, columns=smart.HOLDING_COLUMNS)
    quarters = pd.DataFrame([(who, "2026-09-30", "", 1, count, 0, 0, 0, 0) for who, count in (("a", 2), ("b", 2), ("c", 2), ("giant", 5000))] + [("late", "2025-09-30", "", 1, 3, 0, 0, 0, 0)], columns=smart.QUARTER_COLUMNS)
    picked = smart.comparable(quarters)
    assert set(picked) == {"a", "b", "c"}
    table = smart.shared(holdings, picked)
    assert table.loc["AAPL", ["owners", "new", "bought", "sold", "out", "bets"]].tolist() == [2, 1, 2, 1, 1, 2]
    assert smart.screen(table, "owned").index.tolist() == ["AAPL"] and smart.screen(table, "sold").index.tolist() == ["KO"]
    assert smart.owners_of(holdings, "AAPL")["investor"].tolist() == ["a", "b"]


def test_investors_are_listed_once():
    everyone = {**investor_list.INVESTORS, **investor_list.INDIAN_INVESTORS}
    assert len(everyone) == len(investor_list.INVESTORS) + len(investor_list.INDIAN_INVESTORS) == len(investor_list._ROWS) + len(investor_list._INDIAN_ROWS)
    numbers = [cik for item in everyone.values() for cik in item.ciks]
    assert len(numbers) == len(set(numbers))
    assert set(investor_list.FAMOUS) <= set(investor_list.INVESTORS)


def test_indian_stakes_name_their_source():
    table = pd.read_csv(ROOT / "data" / "in" / "smart_money.csv", keep_default_na=False)
    known = set(pd.read_csv(ROOT / "data" / "in" / "stock_data.csv", usecols=["ticker"])["ticker"])
    assert set(table["investor"]) == set(investor_list.INDIAN_INVESTORS)
    assert set(table["ticker"]) - {""} <= known
    assert table["source"].ne("").all() and pd.to_datetime(table["quarter"]).notna().all()
    assert not table.duplicated(["investor", "company"]).any()


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_search_forgives_spelling(tmp_path):
    names = [["investor", key, label, investor_list.other_names()[key]] for key, label in investor_list.labels("us").items()]
    names += [["stock", "AAPL", "AAPL, Apple Inc.", ""], ["stock", "COHN", "COHN, Cohen & Company", ""]]
    script = (ROOT / "search_box" / "search.js").read_text().split("export default")[0]
    asked = {"Drukenmiler": "druckenmiller", "akman": "ackman", "Warren Bufet": "buffett", "tiger globl": "coleman", "Dalyo": "dalio", "loeb dan": "loeb",
             "pershing sqare": "ackman", "mandell": "mandel", "Jhunjunwala": "jhunjhunwala", "kasholia": "kacholia", "francois": "rochon", "aapl": "AAPL", "tepper": "tepper"}
    (tmp_path / "try.mjs").write_text(f"{script}\nconst names = {json.dumps(names)};\nconst first = (text) => (find(names, text).found[0] ?? [])[1] ?? null;\n"
                                      f"console.log(JSON.stringify([{json.dumps(list(asked))}.map(first), first('qqzzxx'), find(names, 'cohn').found.map((one) => one[1])]));")
    found, nothing, cohn = json.loads(subprocess.run(["node", tmp_path / "try.mjs"], capture_output=True, text=True, check=True).stdout)
    assert dict(zip(asked, found)) == asked
    assert nothing is None
    assert cohn[:2] == ["COHN", "cohen"]


# ---------------------------------------------------------------- option strategies


def test_known_results():
    def of(key):
        return options.outcome(options.STRATEGIES[key])

    call = options.cost(options.Leg(options.BUY, options.CALL, 100))
    assert of("long-call") == (options.UNLIMITED, call, (round(100 + call, 1),))
    spread = of("bull-call-spread")
    assert spread.gain + spread.loss == pytest.approx(10)  # the distance between the strikes
    condor = of("iron-condor")
    assert condor.gain + condor.loss == pytest.approx(5) and len(condor.even) == 2
    covered = options.STRATEGIES["covered-call"]
    assert of("covered-call").gain == pytest.approx(5 + options.premium(covered))
    assert {key for key in options.STRATEGIES if of(key).loss == options.UNLIMITED} == {"naked-call", "short-strangle", "short-straddle"}


def test_option_prices_agree_with_each_other():
    """A call and a put with the same strike have to differ by the share price less the strike's value today."""
    for strike in (80, 100, 120):
        call, put = (float(options.option_value(kind, 100, strike, 45)) for kind in (options.CALL, options.PUT))
        assert call - put == pytest.approx(100 - strike * np.exp(-options.RATE * 45 / 365))
    assert float(options.option_value(options.CALL, 100, 100, 365)) == pytest.approx(13.75, abs=0.05)


def test_every_strategy_is_short_and_complete():
    for item in options.STRATEGIES.values():
        assert item.view in options.VIEWS and item.level in (options.EASY, options.MEDIUM, options.HARD)
        assert all(0 < len(text.split()) <= 26 for text in (item.what, item.when, item.watch))
    assert sorted(options.STRATEGIES) == sorted(key for view in options.VIEWS for key in options.by_view(view))

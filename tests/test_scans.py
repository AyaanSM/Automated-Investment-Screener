"""Checks the scans, market measures, filings, owners and calculators. No network needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import filings_engine as filings
import long_term
import ownership_engine as ownership
import price_signals as signals
import scan_engine as scans
import valuation


@pytest.fixture
def table():
    empty = pd.DataFrame()
    stocks = pd.DataFrame({
        "ticker": ["A", "B", "C", "NA"], "company": ["A Co", "B Co", "C Co", "N Co"],
        "sector": ["Energy", "Energy", "Financials", "Energy"], "price": [10.0, 20, 30, 40],
        "marketCap": [1e9, 2e9, 3e9, 4e9], "forwardPE": [10, 20, np.nan, 40],
        "returnOnEquity": [0.10, 0.20, 0.30, 0.40], "freeCashflow": [1e8, -1e8, np.nan, 4e8],
        "totalDebt": [1e9, 0, 5e8, 1e9], "ebitda": [1e9, 1e9, 1e9, 1e9],
        "averageVolume": [100.0] * 4, "averageVolume10d": [100.0, 200, 100, 100],
        "totalCash": [0.0] * 4, "totalRevenue": [1e9] * 4, "enterpriseValue": [2e9] * 4,
        "nextEarnings": ["2027-01-03", None, "2026-12-01", None], "lastEarnings": ["2026-12-14"] * 4,
        "listedSince": ["2020-01-01"] * 4,
    })
    long = pd.DataFrame({"operatingIncome": [2e8, 4e8, 9e8, 1e8], "returnOnCapital": [0.1, 0.5, 0.9, 0.2]},
                        index=stocks["ticker"])
    flags = pd.DataFrame({"status": ["checked", "unavailable"], "flags": [2, 0]}, index=["A", "B"])
    buyers = pd.DataFrame({"insiderBuyers": [2.0], "insiderBought": [5e6], "insiderSellers": [0.0], "insiderSold": [0.0]},
                          index=["B"])
    return scans.build_table(stocks, empty, long, flags, buyers, empty, "2026-12-24")


def found(table, text):
    return list(scans.run_query(table, text)[0].index)


def test_queries(table):
    assert found(table, "Return on equity > 15") == ["B", "C", "NA"]
    assert found(table, "roe >= 20% and Market cap < 3") == ["B"]
    assert found(table, "Forward P/E < 15 OR Market cap >= 4") == ["A", "NA"]
    # AND binds tighter than OR, and brackets change that.
    assert found(table, "Price = 10 OR Price = 20 AND ROE > 30") == ["A"]
    assert found(table, "(Price = 10 OR Price = 20) AND ROE > 15") == ["B"]
    assert found(table, "Total debt < 0.8 * EBITDA") == ["B", "C"]
    assert found(table, "(Total debt + 1) / EBITDA > 1.9 AND ROE < 15") == ["A"]
    assert found(table, "ROE > -5 AND ROE - 5 < 10") == ["A"]


def test_blank_numbers_never_pass(table):
    assert found(table, "Forward P/E < 1000") == ["A", "B", "NA"]
    assert found(table, "NOT Forward P/E > 15") == ["A"]
    assert found(table, "Free cash flow != 5") == ["A", "B", "NA"]
    assert scans.run_query(table, "Forward P/E < 1000")[2] == 1
    assert scans.run_query(table, "ROE / (Price - 10) > 0")[0].index.tolist() == ["B", "C", "NA"]


@pytest.mark.parametrize("text", [
    "", "ROE", "ROE > ", "ROE > 5 Price < 3", "Nonsense > 5", "ROE > 5 AND", "(ROE > 5", "__import__('os') > 1",
    "(" * 200 + "ROE", "ROE > 5 " * 500, "5 > ; ROE", "ROE > 1 > 2",
])
def test_bad_queries_get_a_message(table, text):
    with pytest.raises(scans.QueryError) as error:
        scans.run_query(table, text)
    assert len(str(error.value)) > 10


def test_custom_ratio(table):
    assert scans.compute_ratio(table, "Free cash flow / Market cap")["A"] == pytest.approx(0.1)
    for text in ("5 + 5", "ROE > 5", "", "ROE +"):
        with pytest.raises(scans.QueryError):
            scans.compute_ratio(table, text)


def test_derived_columns(table):
    assert table.loc["B", "volumeSurge"] == 2
    assert table.loc["A", "daysToResults"] == 10 and np.isnan(table.loc["C", "daysToResults"])
    assert table.loc["A", "daysSinceResults"] == 10
    assert table.loc["A", "redFlags"] == 2 and np.isnan(table.loc["B", "redFlags"])
    assert table.loc["B", "insiderBoughtM"] == 5 and table.loc["A", "insiderBuyers"] == 0
    # B leads on both parts, and the financial company C is left out.
    assert table.loc["B", "magicRank"] == 1 and np.isnan(table.loc["C", "magicRank"])


def test_every_ready_made_scan_is_valid(table):
    matches = scans.match_all(table)
    assert list(matches) == list(scans.SCANS)
    for key, scan in scans.SCANS.items():
        assert scan.sort in scans.FIELDS and set(scan.columns) <= set(scans.FIELDS), key
    ranked = scans.best_matches(matches)
    assert ranked["scans"].is_monotonic_decreasing


def test_signals_on_known_prices():
    days = pd.bdate_range("2025-01-01", periods=300)
    up = pd.Series(np.linspace(100, 200, 300), index=days)
    prices = pd.DataFrame({"UP": up, "DOWN": up[::-1].to_numpy(), "FLAT": 50.0, "NEW": up.where(up.index > days[200])})
    out = signals.measure(prices, up)
    assert out.loc["UP", "sinceHigh"] == 0 and out.loc["UP", "belowHigh"] == 0
    assert out.loc["DOWN", "sinceLow"] == 0 and out.loc["DOWN", "belowHigh"] > 0.4
    assert out.loc["UP", "rsi"] == 100 and out.loc["DOWN", "rsi"] == 0 and np.isnan(out.loc["FLAT", "rsi"])
    assert out.loc["UP", "vsMarket1y"] == pytest.approx(0)
    assert out.loc["UP", "return1w"] == pytest.approx(200 / up.iloc[-6] - 1)
    assert np.isnan(out.loc["NEW", "return1y"]) and np.isnan(out.loc["NEW", "belowHigh"])
    assert out.loc["UP", "overAverage200"] > 0 > out.loc["DOWN", "overAverage200"]


def test_a_shorter_market_history_still_compares():
    days = pd.bdate_range("2025-01-01", periods=252)
    prices = pd.DataFrame({"X": np.linspace(100, 200, 252)}, index=days)
    out = signals.measure(prices, prices["X"].iloc[2:])
    assert out.loc["X", "vsMarket1y"] == pytest.approx(0)


def test_golden_cross_is_dated():
    days = pd.bdate_range("2025-01-01", periods=400)
    closes = np.r_[np.linspace(200, 100, 300), np.linspace(100, 260, 100)]
    out = signals.measure(pd.DataFrame({"X": closes}, index=days), pd.Series(1.0, index=days))
    averages = pd.Series(closes).rolling(50).mean() - pd.Series(closes).rolling(200).mean()
    crossed = 399 - next(i for i in range(300, 400) if averages[i] > 0)
    assert out.loc["X", "sinceGoldenCross"] == crossed and np.isnan(out.loc["X", "sinceDeathCross"])


def test_breadth_counts():
    days = pd.bdate_range("2025-01-01", periods=260)
    up = np.linspace(100, 200, 260)
    prices = pd.DataFrame({"UP": up, "DOWN": up[::-1], "JUMP": np.r_[np.full(259, 100.0), 105]}, index=days)
    last = signals.breadth(prices).iloc[-1]
    assert last["above200"] == pytest.approx(2 / 3)
    assert last["up4"] == 1 and last["down4"] == 0
    assert last["highs"] == 2 and last["lows"] == 1


def test_return_since_uses_the_close_before():
    days = pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"])
    prices = pd.DataFrame({"A": [100.0, 110, 121]}, index=days)
    out = signals.return_since(prices, pd.Series({"A": "2026-12-02", "B": "2026-12-02"}))
    assert out["A"] == pytest.approx(0.21) and "B" not in out


def test_custom_index_and_performance():
    days = pd.bdate_range("2026-01-01", periods=3)
    prices = pd.DataFrame({"A": [10.0, 20, 20], "B": [100.0, 100, 50], "C": [np.nan, 1, 2]}, index=days)
    index = signals.build_index(prices, pd.Series({"A": 1, "B": 3}))
    assert index.tolist() == [100, 125, 87.5]
    assert signals.performance(index.to_frame("I")).loc["I", "worstFall"] == pytest.approx(-0.3)
    assert len(signals.growth_of_100(prices)) == 2


GOOD = {"income": 12, "cash": 15, "assets": 100, "longDebt": 10, "currentAssets": 30, "currentLiabilities": 10,
        "grossProfit": 50, "sales": 110}
WORSE = {"income": 8, "cash": 9, "assets": 100, "longDebt": 20, "currentAssets": 20, "currentLiabilities": 10,
         "grossProfit": 40, "sales": 100}


def test_piotroski():
    assert long_term.piotroski_score(GOOD, WORSE, -0.01) == 9
    # The other way around only profit, cash and cash above profit still count.
    assert long_term.piotroski_score(WORSE, GOOD, 0.05) == 3
    assert np.isnan(long_term.piotroski_score({**GOOD, "grossProfit": np.nan}, WORSE, 0))


def yearly_facts(revenue, income):
    rows = []
    for year, (sale, profit) in enumerate(zip(revenue, income), 2016):
        start, end, filed = f"{year}-01-01", f"{year}-12-31", f"{year + 1}-02-15"
        rows += [("Revenues", start, end, filed, sale), ("NetIncomeLoss", start, end, filed, profit),
                 ("StockholdersEquity", None, end, filed, 100.0)]
    facts = pd.DataFrame(rows, columns=["tag", "start", "end", "filed", "val"])
    for column in ("start", "end", "filed"):
        facts[column] = pd.to_datetime(facts[column])
    return facts


def test_long_term_growth():
    out = long_term.summarize(yearly_facts([100 * 1.1 ** n for n in range(8)], [20.0] * 8), "2024-03-01", "Energy")
    assert out["revenueGrowth5y"] == pytest.approx(0.1) and np.isnan(out["revenueGrowth10y"])
    assert out["yearsMeasured"] == 7 and out["weakestSalesGrowth"] == pytest.approx(0.1)
    assert out["weakestRoe"] == pytest.approx(0.2)
    assert np.isnan(out["averageIncome10y"])  # eight years aren't ten
    ten = long_term.summarize(yearly_facts([100.0] * 10, [20.0] * 9 + [-80.0]), "2026-03-01", "Energy")
    assert ten["averageIncome10y"] == pytest.approx(10)  # a loss counts
    # A gap ends the streak instead of hiding what happened in it.
    sales = [100.0, 50, np.nan, 110, 120, 130, 140, 150]
    facts = yearly_facts(sales, [20.0] * 8).dropna(subset="val")
    out = long_term.summarize(facts, "2024-03-01", "Energy")
    assert out["yearsMeasured"] == 4 and np.isnan(out["weakestSalesGrowth"])


def test_filing_topics():
    assert filings.classify("8-K", "5.02,4.02,9.01") == ("Past accounts can't be relied on", ["Leadership change"])
    assert filings.classify("8-K", "9.01") == ("Other news", [])
    assert filings.classify("4", "") == (None, [])
    record = {"filings": {"recent": {
        "filingDate": ["2026-12-20", "2026-12-01", "2026-05-01", "2026-02-01", "2025-02-01"],
        "form": ["8-K", "4", "8-K", "10-K", "10-K"], "items": ["2.02,9.01", "", "8.01", "", ""],
        "accessionNumber": ["0001-26-1"] * 5, "primaryDocument": ["a.htm"] * 5,
    }}}
    rows = filings.tidy_filings("X", 7, record, "2026-12-24")
    assert [(row["form"], row["filed"]) for row in rows] == [("8-K", "2026-12-20"), ("10-K", "2026-02-01")]
    assert rows[0]["url"] == "https://www.sec.gov/Archives/edgar/data/7/0001261/a.htm"


def test_insider_trades():
    raw = pd.DataFrame({
        "Text": ["Sale at price 345.04 per share.", "Purchase at price 1,010.50 per share.", "", "Purchase at price 5 per share."],
        "Insider": ["DOE JANE A", "ROE RICHARD", "X", "OLD ONE"], "Position": ["CEO", None, "", ""],
        "Start Date": pd.to_datetime(["2026-12-20", "2026-12-01", "2026-12-01", "2020-01-01"]),
        "Shares": [10, 20, 5, 5], "Value": [3450.0, 20210.0, np.nan, 25.0],
    })
    rows = ownership.tidy_trades("X", raw, "2026-12-24")
    assert [(row["insider"], row["kind"], row["price"]) for row in rows] == [("Doe Jane A", "Sale", 345.04), ("Roe Richard", "Buy", 1010.5)]
    out = ownership.insider_summary(pd.DataFrame(rows), "2026-11-01")
    assert out.loc["X"].to_dict() == {"insiderBuyers": 1, "insiderBought": 20210, "insiderSellers": 1, "insiderSold": 3450}
    assert ownership.tidy_trades("X", None, "2026-12-24") == []


def test_owner_search():
    holders = pd.DataFrame({"holder": ["Berkshire Hathaway, Inc", "Blackrock Inc."], "value": [1.0, 2.0]})
    assert len(ownership.find_owner(holders, "hathaway berkshire")) == 1
    assert ownership.find_owner(holders, "inc")["value"].tolist() == [2, 1]


def test_reverse_dcf_undoes_the_dcf():
    value = valuation.present_value(100, 0.12, 10, 0.09, 0.03)
    assert valuation.implied_growth(value, 100, 10, 0.09, 0.03) == pytest.approx(0.12)
    # Without growth, a payment forever is worth cash / rate.
    assert valuation.present_value(100, 0, 10, 0.1, 0) == pytest.approx(1000)
    assert valuation.implied_growth(1e12, 1, 5, 0.1, 0.02) is None
    with pytest.raises(ValueError):
        valuation.present_value(100, 0.1, 10, 0.03, 0.03)


def test_outlooks():
    assert valuation.earnings_outlook(100, 5, 0, 5, 20, 0.02) == {"price": 100, "yearlyReturn": 0.02}
    out = valuation.margin_outlook(100, 100, 0, 5, 0.1, 10, 0.0)
    assert out["profit"] == 10 and out["yearlyReturn"] == pytest.approx(0)
    assert valuation.margin_outlook(100, 100, 0, 5, 0.1, 10, 0.05)["yearlyReturn"] == pytest.approx(1 / 1.05 - 1)


def test_money_weighted_return():
    dates = pd.to_datetime(["2024-01-01", "2025-01-01", "2026-01-01"])
    flows = pd.Series([-100.0, -110, 242], index=dates)
    assert valuation.money_weighted_return(flows) == pytest.approx(0.10, abs=1e-3)
    market = pd.Series([1.0, 2, 4], index=dates)
    assert valuation.grown_like(flows, market) == pytest.approx(100 * 4 + 110 * 2)
    assert valuation.grown_like(flows, market.iloc[1:]) is None
    with pytest.raises(ValueError):
        valuation.money_weighted_return(pd.Series([-1.0], index=dates[:1]))


def test_strength_and_sector_gaps_are_measured_against_the_core():
    days = pd.bdate_range("2025-01-01", periods=300)
    growth = {"A": 1.0, "B": 1.001, "C": 1.002, "TINY": 1.01}
    prices = pd.DataFrame({t: 100 * np.power(rate, np.arange(300)) for t, rate in growth.items()}, index=days)
    core = ["A", "B", "C"]
    alone, joined = (signals.measure(prices[names], prices["A"], core) for names in (core, list(growth)))
    assert joined["strength"].drop("TINY").equals(alone["strength"]) and joined.at["TINY", "strength"] == 100
    gaps = signals.add_sector_gap(joined, pd.Series("Energy", index=growth), core)["vsSector1y"]
    assert gaps["B"] == pytest.approx(0) and gaps["TINY"] > 1

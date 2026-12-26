import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import portfolio_engine as pf

NAMES = {
    "AAPL": "Apple Inc.", "MSFT": "Microsoft", "GOOGL": "Alphabet Inc.", "BRK-B": "Berkshire Hathaway",
    "MMM": "3M", "LLY": "Eli Lilly and Company", "F": "Ford Motor Company", "V": "Visa Inc.",
    "UAL": "United Airlines", "UPS": "United Parcel Service", "VOO": "Vanguard S&P 500",
}


def read(text, unit="shares"):
    rows, problems = pf.parse_holdings(text, NAMES, unit)
    return [tuple(row) for row in rows[["ticker", "amount", "unit"]].itertuples(index=False)], problems


@pytest.mark.parametrize("text, expected", [
    ("AAPL 10", [("AAPL", 10, "shares")]),
    ("aapl, 1,500", [("AAPL", 1500, "shares")]),
    ("AAPL,1500", [("AAPL", 1500, "shares")]),
    ("AAPL,150", [("AAPL", 150, "shares")]),
    ("AAPL\t$2,500.50", [("AAPL", 2500.5, "dollars")]),
    ("AAPL $ 300\nMSFT 40 %", [("AAPL", 300, "dollars"), ("MSFT", 40, "percent")]),
    ("AAPL 40%, MSFT 30%", [("AAPL", 40, "percent"), ("MSFT", 30, "percent")]),
    ("10 shares of AAPL", [("AAPL", 10, "shares")]),
    ("BRK.B 3\nbrk/b 2", [("BRK-B", 3, "shares"), ("BRK-B", 2, "shares")]),
    ("GOOG 5", [("GOOGL", 5, "shares")]),
    ("Eli Lilly 2\nvisa: 4\n3M 7", [("LLY", 2, "shares"), ("V", 4, "shares"), ("MMM", 7, "shares")]),
    ("AAPL Apple Inc 10", [("AAPL", 10, "shares")]),
    ("AAPL 10 $1,900.00", [("AAPL", 1900, "dollars")]),
    ("F .5", [("F", 0.5, "shares")]),
])
def test_reads_common_formats(text, expected):
    rows, problems = read(text)
    assert rows == expected
    assert problems == []


def test_plain_list_and_names_without_amounts():
    rows, problems = read("AAPL, MSFT VOO\nEli Lilly")
    assert [row[0] for row in rows] == ["AAPL", "MSFT", "VOO", "LLY"]
    assert all(np.isnan(row[1]) for row in rows)
    assert problems == []


@pytest.mark.parametrize("text, reason", [
    ("FORD 10", None), ("VISA 10", "not in our data"), ("ZZZZ 10", "not in our data"),
    ("United 10", "not in our data"), ("AAPL 0", "the amount is zero"),
    ("AAPL 10 20", "more than one number"),
    ("AAPL,10,150.25", "more than one number"), ("500", "no ticker"),
])
def test_nothing_unreadable_disappears(text, reason):
    rows, problems = read(text)
    assert rows == [] and len(problems) == 1
    if reason:
        assert problems[0][1] == reason


QUOTES = pd.DataFrame({"price": [200.0, 400.0, 50.0], "change": [0.25, -0.2, np.nan]}, index=["AAPL", "MSFT", "VOO"])


def value(text, unit="shares"):
    return pf.measure_value(pf.parse_holdings(text, NAMES, unit)[0], QUOTES)


def test_value_and_gain():
    holdings, totals = value("AAPL 10 @ 150\nMSFT 5\nVOO $1,000")
    assert totals["value"] == pytest.approx(2000 + 2000 + 1000)
    # AAPL was worth 1,600 yesterday and MSFT 2,500. VOO has no change today, so it stays out of the gain.
    assert totals["gain"] == pytest.approx(400 - 500) and totals["change"] == pytest.approx(-100 / 4100)
    assert (totals["paid_gain"], totals["paid_count"]) == (pytest.approx(500), 1)
    assert totals["paid_change"] == pytest.approx(1 / 3)
    gainers, losers = pf.rank_moves(holdings)
    assert (list(gainers.index), list(losers.index)) == (["AAPL"], ["MSFT"])


def test_value_adds_lots_of_one_stock():
    holdings, totals = value("AAPL 10 at $100\nAAPL 10 @ 300")
    assert holdings.loc["AAPL", "value"] == pytest.approx(4000)
    assert totals["paid_gain"] == pytest.approx(0) and totals["paid_count"] == 1


def test_percentages_have_no_dollar_value():
    holdings, totals = value("AAPL 50%\nMSFT 50%")
    assert totals["value"] is None and totals["gain"] is None and holdings["gain"].isna().all()
    assert totals["change"] == pytest.approx(100 / (50 / 1.25 + 50 / 0.8) - 1)
    assert value("AAPL\nMSFT")[1]["value"] is None
    assert value("LLY 5") == (None, None)


@pytest.mark.parametrize("text, cost", [
    ("AAPL 10 @ 150.25", 150.25), ("AAPL 10 at $1,150", 1150), ("AAPL 10", None), ("AAPL $500 @ 20", None),
])
def test_reads_the_price_paid(text, cost):
    rows, problems = pf.parse_holdings(text, NAMES)
    assert problems == [] and (rows.loc[0, "cost"] == cost if cost else np.isnan(rows.loc[0, "cost"]))


def weigh(text, unit="shares"):
    rows, _ = pf.parse_holdings(text, NAMES, unit)
    return pf.compute_weights(rows, pd.Series({"AAPL": 200.0, "MSFT": 400.0}))


def test_weights():
    weights, _, _ = weigh("AAPL 10\nMSFT 5\nMSFT $4000")
    assert weights.to_dict() == pytest.approx({"MSFT": 0.75, "AAPL": 0.25})
    assert weigh("AAPL\nMSFT")[0].tolist() == [0.5, 0.5]
    weights, _, total = weigh("AAPL 20\nMSFT 60", "percent")
    assert weights.to_dict() == pytest.approx({"MSFT": 0.75, "AAPL": 0.25}) and total == pytest.approx(0.8)
    weights, problems, _ = weigh("AAPL 1\nMSFT\nVOO 3")
    assert weights.to_dict() == {"AAPL": 1.0}
    assert problems == [("MSFT", "no amount given"), ("VOO", "no price")]
    with pytest.raises(ValueError):
        weigh("AAPL 20%\nMSFT 5")
    assert weigh("")[0].empty


def independent(count, days=250):
    """Returns that are exactly uncorrelated with the same volatility."""
    raw = np.random.default_rng(0).normal(size=(days, count))
    raw -= raw.mean(axis=0)
    return pd.DataFrame(np.linalg.qr(raw)[0] * 0.2, columns=[f"S{i}" for i in range(count)])


def test_bets_counts_independent_holdings():
    returns = independent(4)
    risk = pf.measure_risk(pd.Series(0.25, index=returns.columns), returns)
    assert risk["bets"] == pytest.approx(4)
    assert risk["share"].tolist() == pytest.approx([0.25] * 4)
    same = pd.DataFrame({"A": returns["S0"], "B": returns["S0"] * 2})
    risk = pf.measure_risk(pd.Series({"A": 0.5, "B": 0.5}), same)
    assert risk["bets"] == pytest.approx(1)
    assert risk["share"].to_dict() == pytest.approx({"A": 1 / 3, "B": 2 / 3})
    assert risk["volatility"] == pytest.approx(risk["daily"].std() * np.sqrt(252))


def test_short_history_is_left_out_of_risk():
    prices = (1 + independent(2) / 10).cumprod()
    prices.loc[:200, "S1"] = np.nan
    assert list(pf.aligned_returns(prices, ["S0", "S1", "NOPE"])) == ["S0"]


def test_groups_join_through_a_shared_member():
    matrix = pd.DataFrame(
        [[1, .8, .5, 0], [.8, 1, .9, 0], [.5, .9, 1, 0], [0, 0, 0, 1]], index=list("ABCD"), columns=list("ABCD")
    )
    assert pf.find_groups(matrix, 0.75) == [["A", "B", "C"]]
    assert pf.find_groups(matrix, 0.95) == []


FUNDS = pd.DataFrame({
    "name": ["Fund", "Gold"], "stockShare": [0.9, 0.0], "Energy": [0.5, 0.0], "Materials": [0.5, 0.0],
}, index=["FND", "GLD"])


def test_exposure_looks_inside_funds():
    weights = pd.Series({"FND": 0.5, "GLD": 0.2, "GOOGL": 0.3})
    exposure = pf.sector_exposure(weights, {"GOOGL": "Energy"}, FUNDS)
    assert exposure.to_dict() == pytest.approx({"Energy": 0.525, "Materials": 0.225, pf.OTHER: 0.25})
    assert list(pf.crowded_sectors(exposure, pd.Series({"Energy": 0.1, "Materials": 0.2}))) == [pytest.approx(0.425)]

    holdings = pd.DataFrame({"fund": ["FND", "FND", "X"], "ticker": ["GOOG", "GOOGL", "GOOGL"], "weight": [.1, .1, .9]})
    companies = pf.company_exposure(weights, holdings, FUNDS)
    assert "GLD" not in companies.index  # a fund without listed holdings is still not a company
    assert companies.loc["GOOGL", ["direct", "throughFunds", "total"]].tolist() == pytest.approx([0.3, 0.1, 0.4])


def test_company_exposure_without_any_fund():
    holdings = pd.DataFrame({"fund": ["FND"], "ticker": ["AAPL"], "weight": [0.1]})
    companies = pf.company_exposure(pd.Series({"KO": 1.0}), holdings, FUNDS)
    assert companies["total"].to_dict() == {"KO": 1.0}


def test_balancers_skip_pinned_crowded_and_repeated_sectors():
    returns = independent(6) + 0.0
    returns.columns = ["HELD", "GOOD", "SAMESECTOR", "PINNED", "CROWDED", "RISKY"]
    returns["PINNED"] *= 0.01
    returns["SAMESECTOR"] *= 1.2
    returns["RISKY"] *= 20
    prices = (1 + returns).cumprod()
    risk = pf.measure_risk(pd.Series({"HELD": 1.0}), pf.aligned_returns(prices, ["HELD"]))
    candidates = pd.DataFrame({
        "ticker": returns.columns[1:], "company": "x", "compositeScore": 50.0,
        "sector": ["Energy", "Energy", "Utilities", "Technology", "Materials"],
    })
    ideas = pf.find_balancers(risk, prices, candidates, ["Technology"])
    assert ideas["ticker"].tolist() == ["GOOD"]
    assert ideas["volatility"].iloc[0] < risk["volatility"]


def test_sector_amounts_add_up_to_the_portfolio():
    funds = pd.DataFrame(
        {"name": ["Stocks", "Mixed"], "stockShare": [1.0, 0.6], "Energy": [0.25, 0.5], "Financials": [0.75, 0.5]}, index=["ALL", "MIX"],
    )
    values = pd.Series({"JPM": 100.0, "ALL": 400.0, "MIX": 1000.0, "ODD": 7.0, "HOUSE": 5000.0, "CASH": 50.0, "ART": 3.0, "OWN": 2.0})
    kinds = {"HOUSE": "Real estate", "CASH": "Cash", "ART": "Other", "OWN": "Stock"}
    amounts = pf.sector_amounts(values, {"JPM": "Financials", "ODD": "Unknown"}, funds, kinds)
    total = amounts.sum()
    assert total.to_dict() == pytest.approx({
        "Financials": 100 + 300 + 300, "Energy": 100 + 300, "Property": 5000, pf.OTHER: 400 + 3, "Cash": 50, pf.NO_SECTOR: 7 + 2,
    })
    assert list(total.index[:3]) == ["Financials", "Energy", "Property"], "sectors first, however large the rest is"
    assert amounts.sum(axis=1).to_dict() == pytest.approx(values.to_dict())


def test_a_custom_holding_counts_by_its_kind_even_under_a_known_ticker():
    funds = pd.DataFrame({"name": ["Stocks"], "stockShare": [1.0], "Energy": [1.0]}, index=["ALL"])
    assert pf.sector_amounts(pd.Series({"ALL": 5.0}), {}, funds, {"ALL": "Cash"}).sum().to_dict() == {"Cash": 5.0}

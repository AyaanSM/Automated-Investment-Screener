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
    return [tuple(row) for row in rows.itertuples(index=False)], problems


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


def test_correlation_map_puts_lookalikes_close():
    names = ["A", "B", "C"]
    corr = pd.DataFrame([[1, 0.9, 0], [0.9, 1, 0], [0, 0, 1]], index=names, columns=names)
    spots = pf.correlation_map(corr)

    def distance(a, b):
        return np.hypot(*(spots.loc[a] - spots.loc[b]))

    # Three points always fit on a flat map, so the distances are exact here.
    assert distance("A", "B") == pytest.approx(np.sqrt(2 * 0.1))
    assert distance("A", "C") == pytest.approx(np.sqrt(2))

"""Checks the stock page math and the yearly figures behind its charts. No network needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import company_history
import point_in_time as pit
import screener_engine as engine
import stock_detail as detail

WEIGHTS = (35, 35, 20, 10)


@pytest.fixture
def stocks():
    random = np.random.default_rng(0)
    frame = pd.DataFrame(
        random.uniform(0.1, 3, (40, 9)),
        columns=["marketCap", "forwardPE", "pegRatio", "priceToBook", "debtToEquity", "returnOnEquity",
                 "operatingMargins", "revenueGrowth", "beta"],
    )
    frame["freeCashflow"] = random.uniform(-1, 1, 40)
    frame["ticker"] = [f"T{n}" for n in range(40)]
    frame["sector"] = ["Energy", "Financials"] * 20
    frame.loc[0, ["pegRatio", "beta"]] = np.nan
    frame.loc[1, ["forwardPE", "debtToEquity"]] = -5
    return frame


@pytest.mark.parametrize("ticker", ["T0", "T1", "T2"])
def test_points_add_up_to_the_leaderboard_score(stocks, ticker):
    ranked = engine.compute_composite_score(stocks, *WEIGHTS).set_index("ticker")
    pillars, _ = detail.explain_score(stocks, ticker, WEIGHTS)
    assert pillars["points"].sum() == pytest.approx(ranked.at[ticker, "compositeScore"], abs=0.051)
    for row in pillars.itertuples():
        assert row.score == pytest.approx(ranked.at[ticker, row.pillar], abs=0.051)


def test_missing_metric_has_no_percentile(stocks):
    _, metrics = detail.explain_score(stocks, "T0", WEIGHTS)
    metrics = metrics.set_index("metric")
    assert np.isnan(metrics.at["pegRatio", "percentile"])
    assert np.isfinite(metrics.at["forwardPE", "percentile"])


def test_filter_checks_agree_with_the_filter(stocks):
    rules = {"max_pe": 2, "max_de": 2, "min_roe": 0.5, "min_rev_growth": None, "require_positive_fcf": True}
    checks = engine.check_hard_filters(stocks, **rules)
    assert "min_rev_growth" not in checks
    kept = engine.apply_hard_filters(stocks, **rules)
    assert list(kept.index) == list(checks.index[checks.all(axis=1)])
    everything_off = dict.fromkeys(engine.FILTERS)
    assert len(engine.apply_hard_filters(stocks, **everything_off)) == len(stocks)


def test_correlations_are_sorted_and_skip_short_histories():
    random = np.random.default_rng(1)
    moves = random.normal(0, 0.01, (200, 2))
    returns = pd.DataFrame({
        "A": moves[:, 0], "TWIN": moves[:, 0] * 2, "OTHER": moves[:, 1], "NEW": moves[:, 0],
    })
    prices = (1 + returns).cumprod()
    prices.loc[:170, "NEW"] = np.nan
    found = detail.correlations_with(prices, "A")
    assert list(found.index) == ["TWIN", "OTHER"]
    assert found["TWIN"] == pytest.approx(1)
    assert detail.correlations_with(prices, "NEW").empty
    assert detail.correlations_with(prices, "GONE").empty


def test_growth_needs_positive_ends():
    history = pd.DataFrame({
        "fiscalYearEnd": ["2022-12-31", "2023-12-31", "2024-12-31"],
        "revenue": [100.0, 90.0, 121.0], "netIncome": [-5.0, 1.0, 2.0],
    })
    growth, years = detail.yearly_growth(history, "revenue")
    assert (growth, years) == (pytest.approx(0.1), 2)
    assert np.isnan(detail.yearly_growth(history, "netIncome")[0])
    assert np.isnan(detail.yearly_growth(history.head(2), "revenue")[0])


def filed(*rows):
    out = pd.DataFrame(rows, columns=pit.COLUMNS)
    for col in ("start", "end", "filed"):
        out[col] = pd.to_datetime(out[col])
    return out


def test_history_uses_fiscal_years_not_rolling_twelve_months():
    facts = filed(
        ("Revenues", "2023-01-01", "2023-12-31", "2024-02-10", 100.0),
        ("Revenues", "2024-01-01", "2024-12-31", "2025-02-10", 110.0),
        ("Revenues", "2024-01-01", "2024-12-31", "2026-02-10", 108.0),  # restated a year later
        ("Revenues", "2025-01-01", "2025-12-31", "2026-02-10", 120.0),
        ("Revenues", "2023-01-01", "2023-09-30", "2023-11-01", 70.0),
        ("Revenues", "2024-01-01", "2024-09-30", "2024-11-01", 80.0),
        ("Revenues", "2025-01-01", "2025-09-30", "2025-11-01", 90.0),
        ("Revenues", "2025-07-01", "2026-06-30", "2026-08-01", 125.0),  # a utility's rolling year
        ("SalesRevenueNet", "2025-01-01", "2025-12-31", "2026-02-10", 30.0),  # one business line
    )
    history = company_history.yearly_history(facts, "2026-12-24")
    assert history["fiscalYearEnd"].tolist() == ["2023-12-31", "2024-12-31", "2025-12-31"]
    assert history["revenue"].tolist() == [100, 108, 120]
    assert history["netIncome"].isna().all()


def test_history_is_empty_for_a_company_that_stopped_filing():
    facts = filed(("Revenues", "2020-01-01", "2020-12-31", "2021-02-10", 100.0))
    assert company_history.yearly_history(facts, "2026-12-24").empty


def test_price_change_says_when_a_stock_listed_late():
    days = pd.date_range("2026-01-01", periods=200)
    prices = pd.DataFrame({"OLD": np.linspace(100, 150, 200), "NEW": np.linspace(100, 150, 200)}, index=days)
    prices.loc[days[:50], "NEW"] = np.nan
    assert detail.price_change(prices, "OLD") == (pytest.approx(0.5), None)
    assert detail.price_change(prices, "NEW")[1] == days[50]
    assert np.isnan(detail.price_change(prices.tail(20), "OLD")[0])


def years_of(tag, values, first=2022):
    return [
        (tag, f"{first + n}-01-01", f"{first + n}-12-31", f"{first + n + 1}-02-10", value)
        for n, value in enumerate(values) if value is not None
    ]


def test_quarter_labeled_as_a_full_year_is_ignored():
    facts = filed(
        *years_of("Revenues", [100.0, 110.0, 120.0, 130.0]),
        ("Revenues", "2025-01-01", "2025-12-31", "2026-04-23", 30.0),
    )
    assert company_history.yearly_history(facts, "2026-12-24")["revenue"].tolist() == [100, 110, 120, 130]


CONTRACTS = "RevenueFromContractWithCustomerExcludingAssessedTax"


def revenue_of(*rows):
    history = company_history.yearly_history(
        filed(*rows, *years_of("NetIncomeLoss", [1.0] * 4)), "2026-12-24"
    )
    return history["revenue"].tolist()


def test_revenue_never_switches_to_a_partial_tag():
    total, partial = years_of("Revenues", [100.0, 110.0]), years_of(CONTRACTS, [20.0, 22.0, 24.0, 26.0])
    assert revenue_of(*total, *partial) == pytest.approx([100, 110, np.nan, np.nan], nan_ok=True)


def test_revenue_ignores_one_odd_figure_under_another_tag():
    units_mistake = years_of("Revenues", [9000.0], first=2023)
    assert revenue_of(*years_of(CONTRACTS, [1.0, 2.0, 3.0, 4.0]), *units_mistake) == [1, 2, 3, 4]


def test_revenue_does_not_mix_sales_before_and_after_taxes():
    with_tax = years_of("RevenueFromContractWithCustomerIncludingAssessedTax", [250.0, 260.0])
    assert revenue_of(*with_tax, *years_of(CONTRACTS, [100.0, 110.0, 120.0, 130.0])) == [100, 110, 120, 130]


def test_revenue_gaps_are_filled_by_a_tag_that_agrees():
    old, new = years_of("SalesRevenueNet", [100.0, 110.0]), years_of(CONTRACTS, [111.0, 120.0, 130.0], first=2023)
    assert revenue_of(*old, *new) == [100, 111, 120, 130]


def test_bank_revenue_is_the_sum_of_its_two_parts():
    facts = filed(
        *years_of("InterestIncomeExpenseNet", [70.0, 75.0, 80.0, 85.0]),
        *years_of("NoninterestIncome", [30.0, 30.0, 30.0, 30.0]),
        *years_of("Revenues", [150.0, 160.0]),
    )
    assert company_history.yearly_history(facts, "2026-12-24")["revenue"].tolist() == [100, 105, 110, 115]


def test_revenue_is_blank_when_rent_is_larger_than_the_total():
    rent = years_of("OperatingLeaseLeaseIncome", [90.0, 95.0, 100.0, 105.0])
    assert np.isnan(revenue_of(*years_of(CONTRACTS, [5.0, 5.0, 5.0, 5.0]), *rent)).all()


def test_revenue_ignores_a_stated_total_of_zero():
    assert revenue_of(
        *years_of("Revenues", [0.0] * 4), *years_of(CONTRACTS, [40.0, 41.0, 42.0, 43.0])
    ) == [40, 41, 42, 43]

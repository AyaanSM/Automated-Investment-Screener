import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backtest_engine as bt
import point_in_time as pit


def facts(*rows):
    out = pd.DataFrame(rows, columns=pit.COLUMNS)
    for col in ("start", "end", "filed"):
        out[col] = pd.to_datetime(out[col])
    return out


NI = "NetIncomeLoss"
YEARS = facts(
    (NI, "2021-01-01", "2021-12-31", "2022-02-15", 100.0),
    (NI, "2021-01-01", "2021-03-31", "2021-05-01", 20.0),
    (NI, "2022-01-01", "2022-03-31", "2022-05-01", 35.0),
    (NI, "2021-01-01", "2021-12-31", "2023-02-15", 60.0),  # restated a year later
)


@pytest.mark.parametrize("date, expected", [
    ("2022-02-15", np.nan),  # filed that day, so not usable yet
    ("2022-02-16", 100.0),
    ("2022-05-02", 115.0),  # 100 + 35 - 20
])
def test_only_filed_numbers_are_used(date, expected):
    income, _ = pit.trailing_year(pit.known_on(YEARS, date), [NI], date)
    assert income == pytest.approx(expected, nan_ok=True)


def test_restatement_is_invisible_until_filed():
    def year_2021(date):
        known = pit.known_on(YEARS, date)
        return pit.twelve_months_to(known[NI], pit.day("2021-12-31"))
    assert year_2021("2023-02-15") == 100
    assert year_2021("2023-02-16") == 60


def test_old_statements_expire():
    income, _ = pit.trailing_year(pit.known_on(YEARS, "2023-01-15"), [NI], "2023-01-15")
    assert np.isnan(income)


def test_market_cap_across_a_split_and_a_spin_off():
    splits = pd.Series([4.0, 1.281], index=pd.to_datetime(["2022-06-10", "2023-01-04"]))
    # Quoted at $400 before a 4:1 split; Yahoo shows it divided by 4 and by the spin-off ratio.
    before = pit.market_cap(400 / 4 / 1.281, "2022-06-01", 10, pit.day("2022-05-01"), splits)
    after = pit.market_cap(100 / 1.281, "2022-06-30", 10, pit.day("2022-05-01"), splits)
    assert before == pytest.approx(4000)
    assert after == pytest.approx(4000)
    # The spin-off lowers the price but creates no new shares.
    later = pit.market_cap(80, "2023-02-01", 40, pit.day("2022-11-01"), splits)
    assert later == pytest.approx(3200)


def test_debt_is_not_counted_twice():
    def debt(**tags):
        rows = [(t, None, "2022-03-31", "2022-05-01", v) for t, v in tags.items()]
        return pit.total_debt(pit.known_on(facts(*rows), "2022-06-30"), "2022-06-30")
    assert debt(LongTermDebtNoncurrent=80.0, LongTermDebtCurrent=10.0, CommercialPaper=5.0) == 95
    assert debt(LongTermDebtNoncurrent=80.0, DebtCurrent=15.0, LongTermDebtCurrent=10.0) == 95
    assert debt(LongTermDebt=90.0, LongTermDebtNoncurrent=80.0, LongTermDebtCurrent=10.0) == 90
    assert debt(DebtLongtermAndShorttermCombinedAmount=99.0, LongTermNotesPayable=80.0) == 99


def test_unreadable_debt_is_blank_and_no_debt_is_zero():
    def debt(**tags):
        rows = [(t, "2021-04-01", "2022-03-31", "2022-05-01", v) for t, v in tags.items()]
        return pit.total_debt(pit.known_on(facts(*rows), "2022-06-30"), "2022-06-30", equity=100.0)
    assert debt(NetIncomeLoss=5.0) == 0
    assert debt(InterestExpense=0.5) == 0
    assert np.isnan(debt(InterestExpense=5.0))
    assert np.isnan(debt(RepaymentsOfDebt=1.0))
    assert np.isnan(debt(ShortTermBorrowings=6.0))  # the long-term part is unknown


def test_revenue_uses_the_total_not_one_business_line():
    line, total = "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"
    known = pit.known_on(facts(
        (total, "2020-01-01", "2020-12-31", "2021-02-15", 100.0),
        (total, "2021-01-01", "2021-12-31", "2022-02-15", 110.0),
        (line, "2021-01-01", "2021-12-31", "2022-02-15", 5.0),
    ), "2022-06-30")
    assert pit.total_revenue(known, "2022-06-30") == (110, 100)


def test_capital_spending_survives_a_tag_change():
    known = pit.known_on(facts(
        ("PaymentsToAcquireProductiveAssets", "2021-01-01", "2021-12-31", "2022-02-15", 100.0),
        ("PaymentsToAcquirePropertyPlantAndEquipment", "2021-01-01", "2021-03-31", "2021-05-01", 20.0),
        ("PaymentsToAcquirePropertyPlantAndEquipment", "2022-01-01", "2022-03-31", "2022-05-01", 30.0),
    ), "2022-06-30")
    assert pit.capital_spending(known, "2022-06-30") == 110


def test_share_count_falls_back_when_cover_page_covers_one_class():
    known = pit.known_on(facts(
        (pit.COVER_SHARES, None, "2022-04-20", "2022-05-01", 10.0),
        (pit.DILUTED_SHARES[0], "2022-01-01", "2022-03-31", "2022-05-01", 100.0),
    ), "2022-06-30")
    assert pit.share_count(known, "2022-06-30") == (100.0, pit.day("2022-05-01"))


DAYS = pd.bdate_range("2022-01-03", periods=6)
NO_CASH = pd.Series(0.0, index=DAYS)


def test_trades_happen_the_day_after_the_signal():
    prices = pd.DataFrame({"A": [1, 10, 20, 20, 20, 20.0]}, index=DAYS)
    values, _ = bt.simulate({DAYS[0]: ["A"]}, prices, NO_CASH, cost_bps=0, max_weight=1)
    assert values.index[0] == DAYS[1]
    assert values.iloc[-1] == 2  # the jump from 1 to 10 is not earned


def test_rebalance_costs_and_drift():
    prices = pd.DataFrame({"A": [1, 1, 2, 2, 2, 2.0], "B": [1.0] * 6}, index=DAYS)
    values, traded = bt.simulate(
        {DAYS[0]: ["A", "B"], DAYS[2]: ["A", "B"]}, prices, NO_CASH, cost_bps=100, max_weight=1
    )
    assert traded.tolist() == pytest.approx([1.0, 1 / 3])  # drifted to 2/3 and 1/3
    assert values.iloc[-1] == pytest.approx(0.99 * 1.5 * (1 - 0.01 / 3))
    assert values.index.is_unique


def test_too_few_picks_leaves_cash():
    prices = pd.DataFrame({"A": [1, 1, 2, 2, 2, 2.0]}, index=DAYS)
    values, _ = bt.simulate({DAYS[0]: ["A"]}, prices, NO_CASH, cost_bps=0)
    assert values.iloc[-1] == pytest.approx(1.1)
    empty, _ = bt.simulate({DAYS[0]: []}, prices, NO_CASH, cost_bps=0)
    assert empty.iloc[-1] == 1


def test_a_price_series_that_ends_keeps_its_last_value():
    prices = pd.DataFrame({"A": [1, 1, 2, np.nan, np.nan, np.nan]}, index=DAYS)
    values, _ = bt.simulate({DAYS[0]: ["A"]}, prices, NO_CASH, cost_bps=0, max_weight=1)
    assert values.iloc[-1] == 2


def test_performance_numbers():
    days = pd.bdate_range("2021-01-01", "2022-12-30")
    values = pd.Series(np.linspace(1, 1.21, len(days)), index=days)
    values.iloc[100] = values.iloc[99] / 2
    result = bt.performance(values, pd.Series(0.0, index=days))
    assert result["maxDrawdown"] == pytest.approx(-0.5)
    assert result["cagr"] == pytest.approx(0.1, abs=0.001)


def test_t_stat_agrees_with_the_compound_return():
    days = pd.bdate_range("2022-01-03", "2024-12-31")
    noise = np.random.default_rng(0).normal(0, 0.01, (2, len(days)))
    a, b = (pd.Series(np.exp(row.cumsum()), index=days) for row in noise)
    a, b = a / a.iloc[0], b / b.iloc[0]
    assert np.sign(bt.active_t_stat(a, b)) == np.sign(a.iloc[-1] - b.iloc[-1])

"""Checks how Yahoo's tables become the app's statements. No network needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import countries
import fetch_india
import forensic_checks as forensic
import long_term
import statements
import yahoo_statements as yahoo

YEARS = ["2023-03-31", "2024-03-31", "2025-03-31", "2026-03-31"]
QUARTERS = ["2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def table(dates, **lines):
    return pd.DataFrame({pd.Timestamp(day): [values[n] for values in lines.values()] for n, day in enumerate(dates)},
                        index=[name.replace("_", " ") for name in lines], dtype=float)


def company(**changes):
    parts = {
        "income": table(YEARS, Total_Revenue=[100e6, 200e6, 300e6, 400e6], Net_Income=[10e6, 20e6, 30e6, 40e6], Operating_Income=[15e6, 30e6, 45e6, 60e6],
                        Pretax_Income=[13e6, 27e6, 40e6, 53e6], Cost_Of_Revenue=[60e6, 118e6, 170e6, 220e6], Diluted_Average_Shares=[5e6, 5e6, 10e6, 10e6]),
        "quarterly_income": table(QUARTERS, Total_Revenue=[90e6, 95e6, 105e6, 110e6, 115e6, 125e6], Net_Income=[9e6, np.nan, 10e6, 12e6, 12e6, 14e6],
                                  Operating_Income=[14e6, 14e6, 16e6, 16e6, 17e6, 20e6], Diluted_Average_Shares=[10e6] * 6),
        "sheet": table(YEARS, Total_Assets=[500e6] * 4, Stockholders_Equity=[200e6] * 4, Total_Debt=[50e6, 60e6, 70e6, 80e6], Capital_Lease_Obligations=[10e6] * 4,
                       Accounts_Receivable=[20e6, 20e6, 20e6, 60e6]),
        "quarterly_sheet": table(["2026-03-31", "2026-09-30"], Total_Assets=[500e6, 550e6], Stockholders_Equity=[200e6, 230e6]),
        "cash": table(YEARS, Operating_Cash_Flow=[12e6, 22e6, 33e6, 5e6], Capital_Expenditure=[-4e6] * 4),
        "splits": pd.Series([2.0], index=[pd.Timestamp("2024-08-01", tz="Asia/Kolkata")]),
    }
    return yahoo.build(**(parts | changes))


def rows(periods, kind):
    return periods[periods["kind"].eq(kind)].reset_index(drop=True)


def test_the_columns_are_those_of_the_us_side():
    assert list(company().columns) == [*statements.COLUMNS, "longDebt"]
    assert set(yahoo.measures(company(), False)) == set(long_term.COLUMNS)
    assert set(yahoo.red_flags(company(), "Industrials")) == set(forensic.CHECKS)


def test_amounts_are_in_millions_and_costs_positive():
    years = rows(company(), "year")
    assert years["revenue"].tolist() == [100, 200, 300, 400]
    assert years["capitalSpending"].tolist() == [4, 4, 4, 4]
    assert years["debt"].tolist() == [40, 50, 60, 70]  # without leases


def test_older_shares_follow_a_split():
    years = rows(company(), "year")
    assert years["shares"].tolist() == [10, 10, 10, 10]
    assert years["eps"].tolist() == [1, 2, 3, 4]


def test_a_split_after_the_last_report():
    assert rows(company(quoted_shares=20e6), "year")["eps"].tolist() == [0.5, 1, 1.5, 2]


def test_one_missing_quarter_is_the_rest_of_the_year():
    quarters = rows(company(), "quarter")
    assert quarters["periodEnd"].tolist() == QUARTERS
    assert quarters["netIncome"].tolist() == [9, 9, 10, 12, 12, 14]


def test_a_gap_keeps_its_place():
    income = table(QUARTERS, Total_Revenue=[90e6, 95e6, 105e6, 110e6, np.nan, 125e6], Net_Income=[9e6, 9e6, 10e6, 12e6, np.nan, 14e6])
    periods = company(quarterly_income=income)
    assert rows(periods, "quarter")["periodEnd"].tolist() == QUARTERS
    assert rows(periods, "ttm")["revenue"].isna().all()


def test_old_quarters_are_dropped():
    income = table(QUARTERS[:2], Total_Revenue=[90e6, 95e6], Net_Income=[9e6, 9e6])
    periods = company(quarterly_income=income)
    assert rows(periods, "quarter").empty and rows(periods, "ttm").empty
    assert np.isnan(yahoo.measures(periods, False)["quarterSales"])


def test_the_latest_twelve_months():
    latest = rows(company(), "ttm").iloc[0]
    assert latest["revenue"] == 455 and latest["netIncome"] == 48 and latest["periodEnd"] == "2026-09-30"
    assert rows(company(), "quarter")["assets"].iloc[-1] == 550


def test_another_currency_is_converted():
    days = pd.date_range("2022-01-01", "2026-12-24")
    rates = pd.Series(np.where(days < "2025-04-01", 80.0, 90.0), index=days)
    years = rows(company(rates=rates), "year")
    assert years["revenue"].tolist() == [8000, 16000, 24000, 36000]
    assert years["assets"].tolist() == [40000, 40000, 40000, 45000]


def test_measures_and_flags():
    found = yahoo.measures(company(), False)
    assert found["quarterSalesGrowth"] == 125 / 95 - 1 and round(found["revenueGrowth3y"], 4) == round(4 ** (1 / 3) - 1, 4)
    assert np.isnan(found["revenueGrowth5y"])
    flags = yahoo.red_flags(company(), "Industrials", lambda amount: countries.money(abs(amount), countries.INDIA))
    assert flags["cash_gap"].outcome == forensic.HIGH or flags["cash_gap"].raised
    assert "₹4.0 crore" in flags["cash_gap"].detail and "$" not in flags["cash_gap"].detail
    assert flags["receivables"].raised
    assert yahoo.red_flags(company(), "Financials")["cash_gap"].outcome == forensic.NOT_APPLICABLE


def test_a_company_without_quarterly_balances():
    assert rows(company(quarterly_sheet=pd.DataFrame()), "quarter")["assets"].isna().all()


def test_nothing_from_an_empty_answer():
    empty = pd.DataFrame()
    assert yahoo.build(empty, empty, empty, empty, empty).empty


def yearly_sales(value):
    return {"info": {"totalRevenue": 14.8e9}, "income_stmt": table(["2026-03-31", "2025-03-31"], Total_Revenue=[value, value * .9])}


def test_statements_marked_as_dollars_that_came_in_rupees():
    assert fetch_india.already_in_rupees(yearly_sales(1301e9))
    assert not fetch_india.already_in_rupees(yearly_sales(14.2e9))
    assert not fetch_india.already_in_rupees({"info": {}, "income_stmt": pd.DataFrame()})


def test_figures_for_each_share_after_a_split():
    periods = pd.DataFrame({"kind": ["year", "ttm"], "eps": [40.0, 45.0]})
    row = {"price": 2900.0, "trailingEps": 900.0, "trailingPE": 3.2, "forwardPE": 2.6, "forwardEps": 1100.0, "priceToBook": None}
    mended = fetch_india.mend_per_share(row, periods)
    assert mended["trailingPE"] == 2900 / 45 and mended["forwardPE"] == 2.6 * 20 and mended["forwardEps"] == 55 and mended["priceToBook"] is None
    close = row | {"trailingEps": 60.0}
    assert fetch_india.mend_per_share(close, periods) == close  # another way of counting, not a mistake
    assert fetch_india.mend_per_share(row, periods.iloc[:0]) == row


def test_days_with_a_wrong_price_are_left_out():
    closes = [100, 101, 102, 10.2, 10.3, 103, 104, 105, 104, 105, 106, 40, 41, 40, 39, 42]  # two wrong days, then a real crash
    bars = pd.DataFrame({"ticker": "A.NS", "date": pd.date_range("2026-01-01", periods=len(closes)), "close": closes})
    assert fetch_india.drop_wrong_days(bars)["close"].tolist() == [close for close in closes if close not in (10.2, 10.3)]

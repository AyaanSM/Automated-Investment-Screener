"""Checks for the ratios by year on a company's page."""

import numpy as np
import pandas as pd
import pytest
from test_fundamentals import closes, company

import company_ratios
import fundamentals


def with_newer_quarter(periods):
    """The same company one quarter later: twelve months of results without a balance sheet, and the quarter that has it."""
    last = periods.iloc[-1]
    latest = last.copy()
    latest["kind"], latest["periodEnd"] = "ttm", "2026-03-31"
    latest[company_ratios.SHEET] = np.nan
    quarter = last.copy()
    quarter["kind"], quarter["periodEnd"], quarter["receivables"], quarter["equity"] = "quarter", "2026-03-31", 100.0, 600.0
    return pd.concat([periods, pd.DataFrame([quarter, latest])], ignore_index=True)


def found(table):
    return {row.label: row for row in table.rows}


def test_ratios_match_the_chart():
    periods = company()
    rows, chart = found(company_ratios.ratio_table(periods, closes())), fundamentals.trends(periods, closes())
    for key in ("grossMargin", "roe", "debtToEquity", "interestCover", "payout"):
        measure = fundamentals.MEASURES[key]
        label = "ROE %" if key == "roe" else f"{measure.name} %" if measure.unit == fundamentals.PERCENT else measure.name
        assert rows[label].values == pytest.approx(chart["yearly"]["values"][key], rel=1e-4)
        assert rows[label].group == fundamentals.GROUPS[measure.group]
    assert rows["Sales growth %"].values[1:] == pytest.approx([0.1] * 7) and np.isnan(rows["Sales growth %"].values[0])
    # The price at the first month-end after the results were out, here 40 a share
    assert rows["P/E"].values[0] == pytest.approx(20) and rows["P/E"].values[1] == pytest.approx(20 / 1.1)


def test_last_twelve_months():
    table = company_ratios.ratio_table(with_newer_quarter(company()), closes(), now={"pe": 33.0, "marketCap": 2.4e9})
    rows = found(table)
    assert table.columns[-1] == "TTM" and rows["P/E"].values[-1] == 33
    assert np.isnan(rows["Sales growth %"].values[-1])  # overlaps the last full year
    profit = 100 * 1.1**7
    assert rows["ROE %"].values[-1] == pytest.approx(profit / 600)  # this quarter's equity
    assert rows["Price to free cash"].values[-1] == pytest.approx(2400 / (1.2 * profit))
    assert np.isnan(rows["Price to sales"].values[-1])  # not known today


def test_banks_and_empty_statements():
    rows = found(company_ratios.ratio_table(company(bank=True), closes(), "Financials"))
    assert {"ROE %", "Equity to assets %"} <= set(rows)
    assert not {"Debt to equity", "Current ratio", "Debtor Days", "Interest cover", "Free cash flow margin %"} & set(rows)
    assert not company_ratios.ratio_table(company().head(0)).rows


def test_no_row_of_zeros_without_dividends():
    periods = company()
    periods["dividends"] = np.nan
    rows = found(company_ratios.ratio_table(periods, closes()))
    assert not {"Dividends per share", "Dividend yield %", "Dividend payout %"} & set(rows)

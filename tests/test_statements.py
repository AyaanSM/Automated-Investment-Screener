import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import company_page
import filings_engine
import statement_tables as tables
import statements

TODAY = "2026-12-24"
QUARTER_ENDS = (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"))
PRETAX = statements.FLOWS["pretax"][0]


def filed(*rows):
    facts = pd.DataFrame(rows, columns=["tag", "start", "end", "filed", "val"])
    for column in ("start", "end", "filed"):
        facts[column] = pd.to_datetime(facts[column])
    return facts


def year(tag, y, value, filed_on=None):
    return (tag, f"{y}-01-01", f"{y}-12-31", filed_on or f"{y + 1}-02-10", value)


def quarters(tag, y, values):
    return [(tag, f"{y}-{a}", f"{y}-{b}", f"{y}-{int(b[:2]) + 1:02d}-05", v) for (a, b), v in zip(QUARTER_ENDS, values)]


def nine_months(tag, y, value):
    return (tag, f"{y}-01-01", f"{y}-09-30", f"{y}-10-05", value)


def day(tag, date, value, filed_on):
    return (tag, None, date, filed_on, value)


def company(*more):
    """Two fiscal years with quarters, in millions."""
    rows = []
    for y, size in ((2024, 1.0), (2025, 1.1)):
        for tag, full, parts in (
            ("Revenues", 1000, (200, 240, 260)), ("OperatingIncomeLoss", 200, (40, 50, 50)), ("NetIncomeLoss", 120, (20, 30, 30)),
            ("DepreciationDepletionAndAmortization", 50, (10, 12, 13)), ("InterestExpense", 20, (5, 5, 5)), (PRETAX, 190, (38, 48, 48)),
            ("IncomeTaxExpenseBenefit", 70, (18, 18, 18)),
        ):
            rows += [year(tag, y, full * size * 1e6), nine_months(tag, y, sum(parts) * size * 1e6)]
            rows += quarters(tag, y, [part * size * 1e6 for part in parts])
        for tag, value in (("Assets", 2000), ("StockholdersEquity", 800), ("LongTermDebtNoncurrent", 500), ("PropertyPlantAndEquipmentNet", 600),
                           ("CashAndCashEquivalentsAtCarryingValue", 300)):
            rows.append(day(tag, f"{y}-12-31", value * size * 1e6, f"{y + 1}-02-10"))
    return filed(*rows, *more)


def values(table, label):
    return next(row.values for row in table.rows if row.label == label)


def test_fourth_quarter_is_the_year_less_nine_months():
    periods = statements.build(company(), TODAY)
    quarter = tables.pick(periods, statements.QUARTER)
    assert quarter["periodEnd"].iloc[-1] == "2025-12-31"
    assert quarter["revenue"].tail(4).tolist() == pytest.approx([220, 264, 286, 330])
    assert quarter["revenue"].tail(4).sum() == pytest.approx(tables.pick(periods, statements.YEAR)["revenue"].iloc[-1])


def test_year_labeled_as_a_fourth_quarter_is_read_as_the_year():
    mislabeled = ("Revenues", "2025-10-01", "2025-12-31", "2026-02-10", 1100e6)
    quarter = tables.pick(statements.build(company(mislabeled), TODAY), statements.QUARTER)
    assert quarter["revenue"].iloc[-1] == pytest.approx(330)


def test_income_statement_adds_up():
    table = tables.income_table(tables.pick(statements.build(company(), TODAY), statements.YEAR))
    sales, costs, operating = (np.array(values(table, name)) for name in ("Sales", "Expenses", "Operating Profit"))
    other, interest, wear, pretax = (np.array(values(table, name)) for name in ("Other Income", "Interest", "Depreciation", "Profit before tax"))
    assert operating[0] == pytest.approx(250)
    assert sales - costs == pytest.approx(operating)
    assert operating + other - interest - wear == pytest.approx(pretax)
    parts = next(row for row in table.rows if row.label == "Sales").parts
    assert parts[0].values[1] == pytest.approx(0.1)


def test_balance_sheet_adds_up():
    table = tables.balance_table(statements.build(company(), TODAY))
    owed = sum(np.array(values(table, name)) for name in ("Equity", "Borrowings", "Other Liabilities"))
    owned = sum(np.array(values(table, name)) for name in ("Fixed Assets", "Other Assets"))
    assert owed == pytest.approx(values(table, "Total Liabilities"))
    assert owned == pytest.approx(values(table, "Total Assets"))


SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"


def test_shares_are_put_on_todays_split_basis():
    rows = [year(SHARES, y, n * 1e6) for y, n in ((2022, 100), (2023, 100), (2024, 100))]
    rows += [year(SHARES, y, 400e6, "2026-02-10") for y in (2023, 2024, 2025)]  # 4:1 split, two older years restated
    facts = filed(*rows)
    assert [ratio for _, ratio in statements.find_splits(facts)] == [4]
    income = [year("NetIncomeLoss", y, 800e6) for y in range(2022, 2026)]
    periods = tables.pick(statements.build(filed(*rows, *income), TODAY), statements.YEAR)
    assert periods["shares"].tolist() == [400] * 4
    assert periods["eps"].tolist() == [2] * 4


def test_two_splits_between_filings_are_not_counted_twice():
    facts = filed(
        year(SHARES, 2020, 100e6), year(SHARES, 2021, 100e6), year(SHARES, 2022, 100e6),
        year(SHARES, 2021, 200e6, "2023-02-10"), year(SHARES, 2022, 200e6, "2023-02-11"), year(SHARES, 2020, 400e6, "2024-02-10"),
        year(SHARES, 2021, 400e6, "2024-02-10"), year(SHARES, 2022, 400e6, "2024-02-10"),
    )
    assert np.prod([ratio for _, ratio in statements.find_splits(facts)]) == 4


def test_split_after_the_annual_report_shows_in_restated_quarters():
    basic = "WeightedAverageNumberOfSharesOutstandingBasic"
    facts = filed(
        year(basic, 2025, 138e6), (basic, "2025-01-01", "2025-06-30", "2026-07-29", 674e6), (basic, "2025-01-01", "2025-09-30", "2026-10-28", 681e6),
    )
    assert [ratio for _, ratio in statements.find_splits(facts)] == [5]


def test_one_restated_count_is_not_a_split():
    assert statements.find_splits(filed(year(SHARES, 2024, 100e6), year(SHARES, 2024, 200e6, "2026-02-10"))) == []


def test_share_counts_in_the_wrong_units_are_scaled():
    counts = pd.Series([700.0, 710e6, 0.72e6])
    assert statements._right_units(counts, 700e6).tolist() == pytest.approx([700e6, 710e6, 720e6])


def test_growth_needs_positive_ends_and_enough_years():
    assert tables.compound(pd.Series([100.0, 0, 0, 133.1]), 3) == pytest.approx(0.1)
    assert np.isnan(tables.compound(pd.Series([-5.0, 0, 0, 133.1]), 3))
    assert np.isnan(tables.compound(pd.Series([100.0, 133.1]), 3))


def test_multiples_wait_until_results_are_out():
    periods = statements.build(company(year(SHARES, 2024, 10e6), year(SHARES, 2025, 10e6)), TODAY)
    closes = pd.Series(120.0, index=pd.to_datetime(["2025-12-31", "2026-01-31", "2026-02-28"]))
    earnings = tables.valuation_history(periods, closes)["pe"]
    assert earnings.iloc[2] == pytest.approx(120 / 13.2)
    assert earnings.iloc[1] > earnings.iloc[2]  # January still uses the lower profit known by then


def test_pros_and_cons_name_the_numbers():
    periods = statements.build(company(), TODAY)
    row = pd.Series({"sector": "Industrials", "dividendYield": 0.0, "priceToBook": 12.0})
    _, bad = tables.pros_and_cons(periods, row)
    assert "The stock trades at 12.0 times book value." in bad


def test_table_html_escapes_names_and_keeps_every_period():
    table = tables.Table(["2025-12-31", "TTM"], [tables.Row("A <b>", [1.0, np.nan], parts=(tables.Row("Part", [1.0, 2.0]),))], [])
    page = company_page.table_html(table, [None, "https://www.sec.gov/x"])
    assert "A &lt;b&gt;" in page and "Dec 2025" in page and "TTM" in page
    assert page.count('type="checkbox"') == 1 and page.count("https://www.sec.gov/x") == 1


def test_reports_are_sorted_into_kinds():
    recent = {
        "filingDate": ["2026-11-01", "2026-10-20", "2026-10-19", "2026-02-01"], "reportDate": ["2026-09-30", "2026-10-20", "2026-10-19", "2025-12-31"],
        "form": ["10-Q", "8-K", "8-K", "10-K"], "items": ["", "2.02,9.01", "5.02", ""], "accessionNumber": ["1-1", "1-2", "1-3", "1-4"],
        "primaryDocument": ["q.htm", "r.htm", "n.htm", "k.htm"],
    }
    rows = filings_engine.tidy_reports("X", 7, {"filings": {"recent": recent}})
    assert [row["kind"] for row in rows] == ["quarterly", "release", "annual"]
    assert rows[0]["url"] == "https://www.sec.gov/Archives/edgar/data/7/11/q.htm"


def test_quarters_of_twelve_and_sixteen_weeks():
    """PepsiCo's year: 12, 12, 12 and 16 weeks, so its third quarter ends in early September."""
    rows = []
    for y, begins, ends in (
        (2024, "2023-12-31", ("2024-03-23", "2024-06-15", "2024-09-07", "2024-12-28")),
        (2025, "2024-12-29", ("2025-03-22", "2025-06-14", "2025-09-06", "2025-12-27")),
        (2026, "2025-12-28", ("2026-03-21", "2026-06-13", "2026-09-05")),
    ):
        for tag, parts in (("Revenues", (18, 22, 23, 28)), ("NetIncomeLoss", (2, 3, 3, 4))):
            start = begins
            for number, (end, value) in enumerate(zip(ends, parts), 1):
                out = str((pd.Timestamp(end) + pd.Timedelta(days=30)).date())
                rows.append((tag, begins, end, out, sum(parts[:number]) * 1e9))
                if number < 4:
                    rows.append((tag, start, end, out, value * 1e9))
                start = str((pd.Timestamp(end) + pd.Timedelta(days=1)).date())
    periods = statements.build(filed(*rows), TODAY)
    quarter = tables.pick(periods, statements.QUARTER)
    assert quarter["periodEnd"].tail(4).tolist() == ["2025-12-27", "2026-03-21", "2026-06-13", "2026-09-05"]
    assert len(quarter) == 11
    assert quarter["revenue"].tail(4).tolist() == pytest.approx([28000, 18000, 22000, 23000])
    assert tables.pick(periods, statements.LATEST)["revenue"].tolist() == pytest.approx([91000])


def test_free_cash_flow_uses_the_newest_twelve_months_with_both_parts():
    periods = pd.DataFrame({
        "ticker": ["A", "A", "A", "B"], "kind": ["year", "ttm", "quarter", "year"], "periodEnd": ["2025-12-31", "2026-09-30", "2026-09-30", "2025-12-31"],
        "operatingCash": [100.0, 120.0, 30.0, 50.0], "capitalSpending": [40.0, 45.0, 10.0, np.nan],
    })
    assert statements.free_cash_flow(periods).to_dict() == {"A": 75e6}


@pytest.mark.parametrize("end, month", [("2026-09-05", "Sep 2026"), ("2025-09-06", "Sep 2025"), ("2026-09-02", "Aug 2026"), ("2026-07-05", "Jun 2026"), ("2026-01-03", "Dec 2025")])
def test_the_month_a_period_belongs_to(end, month):
    assert company_page._month(end) == month


def test_the_quarter_note_says_when_a_newer_report_is_out():
    reports = pd.DataFrame({"kind": ["quarterly", "release"], "period": ["2026-09-30", "2026-12-20"]})
    assert "newest report" in company_page._quarter_note(pd.Timestamp("2026-09-30"), reports)
    assert "aren't here yet" in company_page._quarter_note(pd.Timestamp("2026-06-30"), reports)

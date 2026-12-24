"""Checks the red flag rules on made-up companies. No network needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import forensic_checks as forensic
import point_in_time as pit

TODAY = pd.Timestamp("2026-04-01")
HEALTHY = {
    "Revenues": (1000, 1000, 1000, 1000),
    "NetIncomeLoss": (100, 100, 100, 100),
    "OperatingIncomeLoss": (120, 120, 120, 120),
    forensic.PRETAX_INCOME[0]: (125, 125, 125, 125),
    "NetCashProvidedByUsedInOperatingActivities": (130, 130, 130, 130),
    "PaymentsToAcquirePropertyPlantAndEquipment": (30, 30, 30, 30),
    "WeightedAverageNumberOfSharesOutstandingBasic": (50, 50, 50, 50),
    "Assets": (900, 900, 900, 900),
    "AccountsReceivableNetCurrent": (100, 100, 100, 100),
    "InventoryNet": (100, 100, 100, 100),
}
BALANCES = {"Assets", "AccountsReceivableNetCurrent", "InventoryNet"}


def filings(**changes):
    """Annual reports for 2022 to 2025, each filed the next February and repeating the year before."""
    rows = []
    for tag, values in (HEALTHY | changes).items():
        if values is None:
            continue
        for i, year in enumerate(range(2022, 2026)):
            for shown in (i - 1, i):
                if shown < 0:
                    continue
                y = year - (i - shown)
                start = pd.NaT if tag in BALANCES else pd.Timestamp(f"{y}-01-01")
                rows.append((tag, start, pd.Timestamp(f"{y}-12-31"), pd.Timestamp(f"{year + 1}-02-15"),
                             float(values[shown])))
    return pd.DataFrame(rows, columns=pit.COLUMNS)


def outcomes(facts, sector="Industrials", date=TODAY):
    return {name: r.outcome for name, r in forensic.run_checks(facts, date, sector).items()}


def test_healthy_company_raises_nothing():
    assert set(outcomes(filings()).values()) == {forensic.CLEAR}


@pytest.mark.parametrize("cash, expected", [
    ((130, 130, 130, 60), "clear"),  # exactly at the limit
    ((130, 130, 130, 50), "watch"),
    ((130, 130, 50, 50), "high"),
    ((130, 130, 130, -10), "high"),
])
def test_cash_gap(cash, expected):
    facts = filings(NetCashProvidedByUsedInOperatingActivities=cash)
    assert outcomes(facts)["cash_gap"] == expected


def test_proxy_statement_numbers_are_ignored():
    """Kymera's 2026 proxy statement listed its loss as a profit."""
    entry = {"start": "2025-01-01", "end": "2025-12-31", "val": -311}
    entries = [entry | {"filed": "2026-02-26", "form": "10-K"},
               entry | {"filed": "2026-04-29", "form": "DEF 14A", "val": 311}]
    facts = pit.tidy_facts({"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": entries}}}}})
    assert facts["val"].tolist() == [-311]


def test_negative_fcf_needs_two_years_and_skips_utilities():
    capex = "PaymentsToAcquirePropertyPlantAndEquipment"
    assert outcomes(filings(**{capex: (30, 30, 30, 200)}))["negative_fcf"] == "clear"
    twice = filings(**{capex: (30, 30, 200, 200)})
    assert outcomes(twice)["negative_fcf"] == "watch"
    assert outcomes(twice, "Utilities")["negative_fcf"] == forensic.NOT_APPLICABLE
    no_cash = twice.copy()
    no_cash.loc[no_cash["tag"].eq("NetCashProvidedByUsedInOperatingActivities"), "val"] = -10
    assert outcomes(no_cash)["cash_gap"] == "high" and outcomes(no_cash)["negative_fcf"] == "clear"


@pytest.mark.parametrize("name, tag", [
    ("receivables", "AccountsReceivableNetCurrent"), ("inventory", "InventoryNet"),
])
def test_buildup_is_measured_against_sales(name, tag):
    assert outcomes(filings(**{tag: (100, 100, 100, 125)}))[name] == "watch"
    assert outcomes(filings(**{tag: (100, 100, 100, 160)}))[name] == "high"
    # Money owed can grow 452% against sales of 378% without being out of line.
    fast = filings(**{tag: (100, 100, 100, 552)}, Revenues=(1000, 1000, 1000, 4780))
    assert outcomes(fast)[name] == "clear"
    # The same rise is fine when sales kept up, or when the balance is tiny next to sales.
    assert outcomes(filings(**{tag: (100, 100, 100, 160)}, Revenues=(1000, 1000, 1000, 1600)))[name] == "clear"
    assert outcomes(filings(**{tag: (5, 5, 5, 10)}))[name] == "clear"
    assert outcomes(filings(**{tag: None}))[name] == forensic.NOT_APPLICABLE


def test_speeding_up_sales_are_not_a_receivables_flag():
    """Twelve-month sales lag a company that is accelerating, so the latest quarter counts too."""
    def rows(tag, periods):
        return [(tag, pd.Timestamp(s), pd.Timestamp(e), pd.Timestamp(f), float(v)) for s, e, f, v in periods]

    revenue = rows("Revenues", [
        ("2024-01-01", "2024-12-31", "2025-02-15", 1000), ("2024-01-01", "2024-09-30", "2024-11-01", 700),
        ("2025-01-01", "2025-09-30", "2025-11-01", 800), ("2025-01-01", "2025-12-31", "2026-02-15", 1250),
    ])
    known = pit.known_on(pd.DataFrame(revenue, columns=pit.COLUMNS), TODAY)
    # The fourth quarters are the year minus nine months: 450 against 300.
    assert forensic.sales_growth(known, TODAY) == pytest.approx(0.5)


def test_dilution():
    tag = "WeightedAverageNumberOfSharesOutstandingBasic"
    assert outcomes(filings(**{tag: (50, 50, 50, 52)}))["dilution"] == "clear"
    assert outcomes(filings(**{tag: (50, 50, 50, 55)}))["dilution"] == "watch"
    assert outcomes(filings(**{tag: (50, 50, 55, 60)}))["dilution"] == "high"


def test_split_is_not_dilution():
    facts = filings()
    shares = facts["tag"].eq("WeightedAverageNumberOfSharesOutstandingBasic")
    # A 4:1 split: only the newest report restates the year before.
    facts.loc[shares & facts["filed"].eq(pd.Timestamp("2026-02-15")), "val"] *= 4
    assert outcomes(facts)["dilution"] == "clear"


def test_recent_listing_is_skipped_for_dilution():
    facts = filings(WeightedAverageNumberOfSharesOutstandingBasic=(50, 50, 50, 100))
    assert outcomes(facts[facts["filed"] > "2025-06-01"])["dilution"] == forensic.SKIPPED


def test_other_income():
    assert outcomes(filings(OperatingIncomeLoss=(120, 120, 120, 90)))["other_income"] == "watch"
    assert outcomes(filings(OperatingIncomeLoss=(120, 120, 120, 50)))["other_income"] == "high"
    assert outcomes(filings(OperatingIncomeLoss=(120, 120, 120, -50)))["other_income"] == "high"


def test_financials_only_get_the_dilution_check():
    ran = {k for k, v in outcomes(filings(), "Financials").items() if v != forensic.NOT_APPLICABLE}
    assert ran == {"dilution"}


def test_missing_numbers_are_skipped_not_passed():
    row, flags = forensic.examine("X", filings(OperatingIncomeLoss=None), TODAY, "Industrials")
    assert row["status"] == "partial" and row["checksSkipped"] == "other_income" and not flags
    assert forensic.examine("X", None, TODAY, "Industrials")[0]["status"] == "unavailable"
    # A company that stopped reporting has nothing current to check.
    old = forensic.examine("X", filings(), TODAY + pd.Timedelta(days=400), "Industrials")
    assert old[0]["status"] == "unavailable"


def test_since_is_the_filing_that_started_the_run():
    facts = filings(NetCashProvidedByUsedInOperatingActivities=(130, 130, 50, 50))
    row, flags = forensic.examine("X", facts, TODAY, "Industrials")
    assert row["flags"] == row["high"] == 1
    assert flags[0]["flag"] == "cash_gap"
    assert flags[0]["since"] == "2025-02-15" and flags[0]["filed"] == "2026-02-15"
    assert set(flags[0]) == set(forensic.FLAG_COLUMNS)


def test_later_filings_are_invisible():
    facts = filings(NetCashProvidedByUsedInOperatingActivities=(130, 130, -10, 130))
    assert outcomes(facts, date=pd.Timestamp("2025-02-16"))["cash_gap"] == "high"
    assert forensic.run_checks(facts, pd.Timestamp("2025-02-15"), "Industrials") is None


def test_money():
    assert [forensic.money(v) for v in (1.24e9, -999.9e6, 340e6, 5.2e5)] == ["$1.2B", "$1.0B", "$340M", "$0.5M"]
    assert np.isnan(forensic.Result("clear").value)

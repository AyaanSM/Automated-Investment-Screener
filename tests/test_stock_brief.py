"""Checks the summary, the comparisons, the latest quarter and the shareholding pattern. No network needed."""

import numpy as np
import pandas as pd
import pytest
from test_fundamentals import closes
from test_fundamentals import company as reports

import fetch_estimates
import stock_brief as brief
import statement_tables as tables
import stock_facts as facts
from compare_view import closest_peers


def filed(kind, ends, **columns):
    """Statements of one kind with only the given lines filled in."""
    return pd.DataFrame({"kind": kind, "periodEnd": ends, "isBank": False, **columns}).reindex(columns=reports().columns)


def line(key="pe", now=20.0, usual=30.0, rivals=20.0, percent=False, better=brief.LOWER):
    return brief.Compared(key, key, percent, now, usual, rivals, better)


def test_which_side_a_ratio_is_on():
    assert brief.side(20, 30) == -1 and brief.side(31, 30) == 0 and brief.side(40, 30) == 1
    assert brief.side(0.12, 0.125, percent=True) == 0 and brief.side(0.10, 0.125, percent=True) == -1  # one point is about the same
    assert brief.side(np.nan, 30) == 0


def test_the_price_verdict_uses_earnings_first():
    assert brief.price_verdict([line("ps", 9, 3), line()])[0] == "cheap"
    assert brief.price_verdict([line(usual=np.nan), line("ps", 9, 3)])[0] == "expensive"  # no usual P/E after losses
    assert brief.price_verdict([line(now=31)])[0] == "usual"
    assert brief.price_verdict([line("roe", 0.1, 0.3)]) is None


def test_a_stock_against_its_past_and_its_competitors():
    row = pd.Series({"sector": "Industrials", "price": 60.0, "trailingPE": 30.0, "marketCap": 3e9, "totalRevenue": 2e9, "priceToBook": 6.0})
    rival = pd.Series({**row, "trailingPE": 10.0})
    compared, years = brief.compare(row, reports(), closes(), [(rival, reports())] * 3)
    found = {one.key: one for one in compared}
    assert years == 5 and found["pe"].now == 30 and found["pe"].usual < 20 and found["pe"].rivals == 10
    assert found["roe"].now == found["roe"].usual == pytest.approx(0.2, abs=0.01)
    assert brief.price_verdict(compared)[0] == "expensive"
    compared, years = brief.compare(row, reports(2), closes(), [(rival, reports())] * 2)
    assert not compared and years == 0  # two years and two competitors are too few to call anything usual


def test_large_owners_and_insiders():
    owners = pd.DataFrame({"change": [0.05, 0.02, -0.3, 0.001, np.nan]})
    assert brief.large_owners(owners) == (2, 1, 4)
    assert brief.large_owners(owners.head(2)) is None
    trades = pd.DataFrame({"kind": ["Buy", "Sale", "Sale"], "value": [10.0, 5.0, 7.0]})
    assert brief.insider_balance(trades) == (10.0, 12.0)


def company(name="X", **more):
    return pd.Series({"sharesOutstanding": 1000.0, "marketCap": 5000.0, "insiderShare": 0.1, "institutionShare": 0.7} | more, name=name)


HOLDERS = pd.DataFrame([
    ["X", "Fund", "Index Fund", None, "2026-09-30", 50.0, 0.05, 0.01], ["X", "Insider", "Doe Jane", "Director", "2026-09-30", 20.0, np.nan, np.nan],
], columns=fetch_estimates.HOLDER_COLUMNS)
OWNERS = pd.DataFrame({"holder": ["Big Bank"], "share": [0.2], "change": [0.1]})


def test_who_owns_it():
    quarters = pd.DataFrame([["X", "2026-06-30", 0.1, 0.6, 90], ["X", "2026-09-30", 0.1, 1.05, 100]], columns=fetch_estimates.OWNERSHIP_COLUMNS)
    institutions, insiders, public = brief.owner_groups(company(), quarters, OWNERS, HOLDERS)
    assert institutions["shares"] == {"2026-06-30": 0.6, "2026-09-30": 1.0} and institutions["count"] == 100  # lent shares count twice
    assert public["shares"]["2026-06-30"] == pytest.approx(0.3) and public["shares"]["2026-09-30"] == 0
    assert insiders["people"][0]["share"] == pytest.approx(0.02) and [one["name"] for one in institutions["funds"]] == ["Index Fund"]
    # Berkshire's insiders report A shares, so their part of the B shares can't be worked out.
    assert np.isnan(brief.owner_groups(company("BRK-B"), quarters, OWNERS, HOLDERS)[1]["people"][0]["share"])
    # Without a saved quarter, the figures of the scan table stand in.
    assert brief.owner_groups(company(), quarters.iloc[:0], OWNERS, HOLDERS)[0]["shares"] == {"": 0.7}
    assert brief.owner_groups(company(institutionShare=np.nan), quarters.iloc[:0], OWNERS, HOLDERS) == []


def test_owners_in_india():
    holders = pd.DataFrame([
        ["X.NS", "Insider", "Life Insurance", brief.CORPORATION, "2026-01-13", 50.0, np.nan, np.nan],
        *(["X.NS", "Insider", name, "Promoter", "2025-03-19", 3.0, np.nan, np.nan] for name in ("Kush", "Kyra")),
    ], columns=fetch_estimates.HOLDER_COLUMNS)
    quarter = pd.DataFrame([["X.NS", "2026-09-30", 0.5, 0.3, 9]], columns=fetch_estimates.OWNERSHIP_COLUMNS)
    institutions, promoters, _ = brief.owner_groups(company("X.NS"), quarter, OWNERS.iloc[:0], holders, india=True)
    assert [(one["name"], one["note"]) for one in institutions["people"]] == [("Life Insurance", "Jan 2026")]
    assert [one["note"] for one in promoters["people"]] == ["Promoter, Mar 2025"] * 2  # a family that split its shares


def test_ownership_belongs_to_the_last_reported_quarter():
    assert f"{fetch_estimates.quarter_of('2026-12-25'):%Y-%m-%d}" == "2026-09-30"
    assert f"{fetch_estimates.quarter_of('2026-11-13'):%Y-%m-%d}" == "2026-06-30"


def test_saving_keeps_earlier_quarters(tmp_path):
    def answer(share):
        return {"X": {"majorHoldersBreakdown": {"insidersPercentHeld": 0.1, "institutionsPercentHeld": share, "institutionsCount": 9}}}
    for day, share in (("2026-12-25", 0.5), ("2026-12-26", 0.6), ("2027-02-20", 0.7)):
        fetch_estimates.save(answer(share), tmp_path, day)
    saved = pd.read_csv(tmp_path / "ownership.csv.gz")
    assert saved["quarter"].tolist() == ["2026-09-30", "2026-12-31"] and saved["institutions"].tolist() == [0.6, 0.7]


def test_reading_holders():
    rows = fetch_estimates.parse_holders("X", {
        "fundOwnership": {"ownershipList": [{"organization": "VANGUARD INDEX FUNDS-Vanguard 500 Index Fund", "pctHeld": {"raw": 0.03}}, {"organization": "AMERICAN BALANCED FUND"}]},
        "insiderHolders": {"holders": [{"name": "DOE JANE", "relation": "Director", "positionDirect": {"raw": 5}}, {"name": "ROE RICHARD", "relation": "UNREPORTED", "positionDirect": {"raw": 9}}, {"name": "Nilekani (Nandan M)", "positionDirect": {"raw": 1}}, {"name": "NONE"}]},
    })
    assert [row["holder"] for row in rows] == ["Vanguard 500 Index Fund", "American Balanced Fund", "Roe Richard", "Doe Jane", "Nandan M Nilekani"]
    assert rows[2]["role"] == ""


def test_forecasts_for_the_coming_quarters():
    today = pd.Timestamp("2026-12-25")
    expected = pd.Series({"soonEnd": "2026-12-31", "soonSales": 110.0, "soonSalesAgo": 100.0, "soonEps": 1.0, "soonEpsAgo": -1.0, "soonAnalysts": 4,
                          "soonSalesLow": 90.0, "soonSalesHigh": 120.0, "laterEnd": "2025-03-31", "laterSales": 5.0, "thisEps": 1.8, "thisEps90": 2.0})
    [quarter] = facts.coming_quarters(expected, today)  # the other one is long past
    assert quarter.name == "Dec 2026" and quarter.sales_growth == pytest.approx(0.1) and np.isnan(quarter.eps_growth)
    assert quarter.sales_range == (90.0, 120.0) and quarter.analysts == 4
    assert facts.revised(expected) == pytest.approx(-0.1)
    assert facts.coming_quarters(None, today) == []


def test_the_latest_quarter():
    quarters = filed("quarter", ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"], revenue=[100, 1, 1, 1, 120], netIncome=[-5, 1, 1, 1, 12], debt=[np.nan] * 4 + [50])
    years = filed("year", ["2026-03-31"], debt=[40])
    end, moved = brief.latest_quarter(pd.concat([years, quarters], ignore_index=True), "Industrials")
    found = {change.name: change for change in moved}
    assert f"{end:%Y-%m-%d}" == "2026-09-30" and found["Sales"].change == pytest.approx(0.2)
    assert np.isnan(found["Net profit"].change) and found["Net profit"].before == -5e6  # a percentage after a loss means nothing
    assert found["Debt"].ago == "half a year ago" and found["Debt"].change == pytest.approx(0.25)
    assert "Debt" not in {change.name for change in brief.latest_quarter(quarters, "Financials")[1]}


def test_the_page_gives_one_return_on_equity():
    row = pd.Series({"sector": "Industrials", "price": 60.0, "trailingPE": 30.0, "marketCap": 3e9, "totalRevenue": 2e9, "priceToBook": 6.0, "returnOnEquity": 0.33, "roce": 0.21})
    found = {one.key: one.now for one in brief.compare(row, reports(), closes(), [])[0]}
    assert found["roe"] == 0.33 and found["roce"] == 0.21


def test_a_foreign_competitor_counts_where_its_figures_are_known():
    row = pd.Series({"sector": "Industrials", "price": 60.0, "trailingPE": 30.0, "marketCap": 3e9, "totalRevenue": 2e9, "priceToBook": 6.0})
    foreign = pd.Series({"sector": "Industrials", "trailingPE": 10.0, "marketCap": 3e9})
    found = {one.key: one for one in brief.compare(row, reports(), closes(), [(foreign, reports().iloc[:0])] * 3)[0]}
    assert found["pe"].rivals == 10 and np.isnan(found["operatingMargin"].rivals)


def test_return_on_equity_uses_the_average_of_the_year():
    years = pd.DataFrame({"periodEnd": ["2023-09-30", "2024-09-28", "2025-09-27"], "netIncome": [10.0, 30.0, 30.0], "equity": [100.0, 200.0, -5.0]})
    earned = tables.return_on_equity(years)
    assert earned[0] == pytest.approx(0.1) and earned[1] == pytest.approx(0.2)  # the first year has no start, so its end stands alone
    assert np.isnan(earned[2])  # the company owes more than it owns


def test_the_closest_peers_are_alike_in_business_and_size():
    names = ["GIANT", "TWIN", "SMALL", "BIG", "BANK", "GIANT-B"]
    table = pd.DataFrame({
        "company": ["Giant", "Twin", "Small", "Big", "Bank", "Giant"], "sector": ["Tech"] * 4 + ["Banks", "Tech"],
        "industry": ["Phones", "Phones", "Phones", "Chips", "Lending", "Phones"], "marketCap": [1e12, 1e11, 1e8, 8e11, 1e12, 1e12],
    }, index=names)
    assert closest_peers(table, "GIANT", 6) == ["TWIN", "BIG", "SMALL"]  # not its own second share class, nor another sector
    assert closest_peers(table, "SMALL", 1) == ["TWIN"]


def test_past_quarters_of_ownership():
    latest = pd.DataFrame({"quarter": ["2026-09-30"], "insiders": [0.1], "institutions": [0.7], "institutionCount": [50]})
    past = pd.DataFrame({"quarter": ["2026-06-30", "2026-09-30"], "institutions": [0.6, 0.66], "institutionCount": [40, 48]})
    named = pd.DataFrame({"holder": ["Big Fund", "Gone Fund"], "2026-06-30": [0.1, 0.05], "2026-09-30": [0.12, np.nan]})
    institutions, insiders, public = brief.owner_groups(company(), latest, OWNERS, HOLDERS, past=past, named=named)
    assert institutions["shares"] == {"2026-06-30": 0.6, "2026-09-30": 0.66} and institutions["count"] == 48
    assert np.isnan(insiders["shares"]["2026-06-30"]) and public["shares"]["2026-09-30"] == pytest.approx(0.24)
    assert [one["name"] for one in institutions["people"]] == ["Big Fund", "Gone Fund"] and institutions["people"][0]["change"] == pytest.approx(0.2)
    far = past.assign(institutions=[0.2, 0.3])  # counts something else, so only Yahoo's figure stays
    assert brief.owner_groups(company(), latest, OWNERS, HOLDERS, past=far, named=named)[0]["shares"] == {"2026-09-30": 0.7}


def test_the_summary_holds_every_good_and_risky_point(monkeypatch):
    """There is no other list of them on the page, so none may be dropped."""
    good, bad = ["a", "b", "c"], ["Trades at 9 times book value.", "d", "e", "f"]
    monkeypatch.setattr(brief.tables, "pros_and_cons", lambda periods, row: (good, bad))
    (first_good, more_good), (first_bad, more_bad) = brief.highlights(reports(), None)
    assert first_good + more_good == good and sorted(first_bad + more_bad) == sorted(bad)
    assert first_bad == ["d", "e"] and more_bad[-1] == bad[0]  # the price has a box of its own
    monkeypatch.setattr(brief.tables, "pros_and_cons", lambda periods, row: ([], bad[:1]))
    assert brief.highlights(reports(), None) == (([], []), ([], bad[:1]))

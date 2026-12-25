import io

import pandas as pd

import calendar_view
import fetch_calendar
import fetch_macro
import macro_engine as macro

FEED = b"""<feed xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices" xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">
<entry><content><m:properties><d:NEW_DATE>2026-12-24T00:00:00</d:NEW_DATE><d:BC_3MONTH>4.46</d:BC_3MONTH><d:BC_10YEAR>5.04</d:BC_10YEAR></m:properties></content></entry>
<entry><content><m:properties><d:NEW_DATE>2026-12-23T00:00:00</d:NEW_DATE><d:BC_3MONTH>4.45</d:BC_3MONTH></m:properties></content></entry></feed>"""


def rates(days, **columns):
    return pd.DataFrame(columns, index=pd.DatetimeIndex(days, name="date"), dtype=float)


def test_the_treasurys_feed_becomes_one_row_per_day():
    table = fetch_macro.read_treasury(FEED, {"BC_3MONTH": "m3", "BC_10YEAR": "y10"})
    assert list(table.index.strftime("%m-%d")) == ["12-23", "12-24"]
    assert table["m3"].tolist() == [4.45, 4.46] and pd.isna(table["y10"].iloc[0])


def test_oecd_figures_keep_a_countrys_own_way_of_counting():
    raw = "REF_AREA,METHODOLOGY,TIME_PERIOD,OBS_VALUE\nFRA,N,2026-11,2.8\nFRA,HICP,2026-11,3.1\nXYZ,N,2026-11,9\nDEU,HICP,2026-11,2.7\n"
    table = fetch_macro.read_oecd(raw.encode(), "inflation").set_index("country")
    assert table["value"].to_dict() == {"FRA": 2.8, "DEU": 2.7}
    quarter = fetch_macro.read_oecd(b"REF_AREA,TIME_PERIOD,OBS_VALUE\nUSA,2026-Q3,2.28\n", "growth")
    assert quarter["month"].iloc[0] == pd.Timestamp("2026-07-01")


def test_old_rates_are_kept_once_a_week():
    days = pd.bdate_range("2020-01-01", "2026-12-24")
    thin = macro.thin_out(rates(days, y10=range(len(days))))
    assert (thin.index >= "2024-01-01").sum() == len(days[days >= "2024-01-01"])
    old = thin[thin.index < "2023-06-01"]
    assert set(old.index.dayofweek) == {4} and thin.index[-1] == days[-1]
    assert macro.thin_out(thin).equals(thin)  # tomorrow's run must not thin it further


def test_the_words_follow_the_shape_of_the_curve():
    words = lambda short, long: macro.curve_words({"m3": short, "y10": long})[0]
    assert words(4, 5) == "Longer loans pay more" and words(5, 4).startswith("Short loans pay more") and words(4, 4.1).endswith("about the same")


def test_companies_are_compared_with_the_same_months_average():
    days = pd.to_datetime(["2026-10-01", "2026-10-30", "2026-11-02", "2026-11-30"])
    ours = rates(days, y2=[4, 4, 4, 4], y5=[4, 4, 4, 4], y10=[4, 5, 6, 7], y30=[5, 5, 5, 5], m3=[4, 4, 4, 4], r10=[2, 2, 2, 2])
    theirs = rates(["2026-10-01", "2026-11-01"], c2=[5, 5], c5=[5, 5], c10=[5.5, 7.5], c30=[6, 6])
    gaps = macro.gaps(ours, theirs)
    assert gaps["company10"].tolist() == [1.0, 1.0] and gaps["10y3m"].tolist() == [0, 1, 2, 3]
    assert "company10" not in macro.gaps(ours, pd.DataFrame())


def test_figures_that_are_too_old_are_left_out():
    table = pd.DataFrame({"country": ["USA", "USA", "CHN"], "measure": "inflation", "month": pd.to_datetime(["2026-10-01", "2026-11-01", "2025-06-01"]), "value": [3.5, 3.7, 0.1]})
    assert macro.latest(table, pd.Timestamp("2026-12-25", tz="UTC")) == {("USA", "inflation"): (3.7, pd.Timestamp("2026-11-01"))}


def test_a_change_counts_from_the_last_figure_before():
    series = pd.Series([1.0, 2.0, 2.5], index=pd.to_datetime(["2025-12-20", "2026-11-20", "2026-12-24"]))
    assert macro.change_since(series, 1) == 0.5 and macro.change_since(series, 12) == 1.5 and macro.change_since(series, 24) is None


def test_the_saved_files_are_complete():
    saved, now = macro.read_rates(), macro.latest(macro.read_economy(), macro.read_economy()["month"].max().tz_localize("UTC"))
    assert set(macro.MATURITIES) | set(macro.REAL) <= set(saved) and len(saved) > 2000
    assert set(macro.gaps(saved, macro.read_rates(macro.COMPANY_RATES))) == set(macro.GAPS)
    assert all(sum(name == measure for _, name in now) >= 20 for measure in macro.MEASURES)


def test_only_known_reports_get_a_plain_name():
    assert fetch_calendar.plain_report("CPI Inflation YY*") == "Consumer inflation"
    assert fetch_calendar.plain_report("Unemployment Rate SA") == "Unemployment"
    assert fetch_calendar.plain_report("Currency Swaps*") is None


def test_a_report_listed_on_several_days_counts_once():
    world = pd.read_csv(io.StringIO("time,country,name,period\n2027-01-15T00:00:00.000Z,China,Retail sales,Dec\n2027-01-16T00:00:00.000Z,China,Retail sales,Dec\n2026-12-01T00:00:00.000Z,Japan,Unemployment,\n"))
    snapshot = {"events": [{"time": "2027-01-05T15:00:00.000Z", "name": "Consumer confidence", "period": "Dec"}]}
    table = calendar_view.coming_reports(snapshot, world, pd.Timestamp("2026-12-25", tz="UTC"))
    assert table["country"].tolist() == ["United States", "China"]

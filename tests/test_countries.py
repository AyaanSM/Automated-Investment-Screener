"""Checks money, tickers and market hours for each country. No network needed."""

import datetime
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import countries
from countries import INDIA, US


@pytest.mark.parametrize("value, shown", [
    (16628784824320, "₹16.6 lakh crore"), (182105718784, "₹18,211 crore"), (45e7, "₹45.0 crore"), (250000, "₹2.5 lakh"),
    (99_999, "₹1.0 lakh"), (94_000, "₹94,000"), (-107911249920, "-₹10,791 crore"), (0, "₹0"), (float("nan"), "n/a"), (None, "n/a"),
    (9_999_999, "₹1.0 crore"), (999_999_999_999, "₹1.00 lakh crore"), (1_042_000_000_000, "₹1.04 lakh crore"),
])
def test_rupees(value, shown):
    assert countries.money(value, INDIA) == shown


@pytest.mark.parametrize("value, shown", [(4.94e10, "$49.4B"), (1.2e12, "$1.2T"), (-3.4e8, "-$340.0M"), (950, "$950"), (999_990_000, "$1.0B")])
def test_dollars(value, shown):
    assert countries.money(value, US) == shown


def test_prices_have_each_countrys_commas():
    assert countries.exact(143250.5, INDIA) == "₹1,43,250.50"
    assert countries.exact(12345678, INDIA, 0) == "₹1,23,45,678"
    assert countries.exact(143250.5, US) == "$143,250.50"
    assert countries.exact(999, INDIA, 0) == "₹999"
    assert countries.exact(-1500, INDIA) == "-₹1,500.00"
    assert countries.exact(-0.001, INDIA) == "₹0.00"


def test_a_ticker_names_its_country():
    assert countries.of("TITAN.NS") is INDIA and countries.short("TITAN.NS") == "TITAN"
    assert countries.of("BRK-B") is US and countries.short("BRK-B") == "BRK-B"
    assert countries.short("M&M.NS") == "M&M"


def test_unknown_countries_are_the_usa():
    assert countries.named("IN ") is INDIA
    assert all(countries.named(code) is US for code in ("us", "fr", "", None, ["in"]))


def at(text, zone="Asia/Kolkata"):
    return pd.Timestamp(text, tz=zone)


def test_indian_hours_and_holidays():
    assert countries.in_hours(at("2026-12-24 09:15"), INDIA) and not countries.in_hours(at("2026-12-24 15:30"), INDIA)
    assert not countries.in_hours(at("2026-12-25 11:00"), INDIA)  # Christmas
    assert not countries.in_hours(at("2026-12-26 11:00"), INDIA)  # a Saturday
    assert countries.in_hours(at("2026-12-28 04:00", "UTC"), INDIA)  # 9:30 in India
    assert all(day.weekday() < 5 for day in INDIA.holidays)


def test_last_finished_day_skips_holidays_and_weekends():
    day = lambda text: countries.last_finished_day(at(text), INDIA)
    assert day("2026-12-24 15:50") == datetime.date(2026, 12, 24)
    assert day("2026-12-24 15:40") == datetime.date(2026, 12, 23)
    assert day("2026-12-28 09:00") == datetime.date(2026, 12, 24)


@pytest.mark.parametrize("text, shown", [
    ("Compared with SPY", "Compared with the Nifty 50"),
    ("SEC filings", "Yearly reports"),
])
def test_texts_read_for_india(text, shown):
    assert countries.words(text, INDIA) == shown
    assert countries.words(text, US) == text


def test_no_screen_for_india_speaks_of_american_things():
    import scan_library

    for scan in scan_library.for_country(INDIA).values():
        assert not [word for word in ("SPY", "S&P", "SEC ", "$") if word in f"{scan.name} {scan.about} {scan.query}"], scan.name


def test_screens_for_india_have_their_own_size_limits():
    import scan_library

    ours, theirs = scan_library.for_country(US), scan_library.for_country(INDIA)
    assert ours is scan_library.SCANS and set(ours) == set(theirs)
    limit = re.compile(r"Market cap [<>]=? ([\d.]+)")
    pairs = [(limit.search(ours[key].query), limit.search(theirs[key].query)) for key in ours]
    pairs = [(float(a[1]), float(b[1])) for a, b in pairs if a]
    assert "2500" in theirs["classic-value"].query and "Market cap" not in ours["classic-value"].query  # stricter rules for India
    assert pairs and all(b == pytest.approx(5000 * a) for a, b in pairs)  # $1 billion marks about the same place as 5,000 crore


def test_long_tickers_get_a_wider_column():
    assert countries.ticker_width([]) == countries.ticker_width(["AAPL", "TCS.NS"]) == 70
    assert countries.ticker_width(["TCS.NS", "BAJAJ-AUTO.NS"]) > 100

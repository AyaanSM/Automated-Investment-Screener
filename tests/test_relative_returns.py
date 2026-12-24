"""Checks the comparison with SPY and the ready-made screens. No network needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import price_signals as signals
import relative_returns as relative
import scan_engine as scans
import scan_library as library

DAYS = pd.bdate_range(end="2026-12-23", periods=262)


def growing(rate, days=DAYS):
    return pd.Series(100 * (1 + rate) ** np.arange(len(days)), index=days)


@pytest.fixture
def history():
    prices = pd.DataFrame({"FAST": growing(0.002), "SLOW": growing(0.0001), "NEW": growing(0.002).where(DAYS >= "2026-10-01")})
    market = growing(0.001)
    ends = pd.date_range("2016-12-31", "2026-11-30", freq="ME")
    monthly = pd.DataFrame({"FAST": 1.02 ** np.arange(len(ends)), "SLOW": 1.001 ** np.arange(len(ends)),
                            "NEW": np.nan, "SPY": 1.01 ** np.arange(len(ends))}, index=ends)
    return prices, monthly, market


def test_same_dates_for_stock_and_market(history):
    prices, monthly, market = history
    out, spans = relative.against_market(prices, monthly, market)
    assert list(spans) == list(relative.PERIODS)
    span = spans["3m"]
    assert (span.start, span.end) == (DAYS[-64], DAYS[-1])
    assert span.market == pytest.approx(market[span.end] / market[span.start] - 1)
    assert out.at["FAST", "vsMarket3m"] == pytest.approx(prices["FAST"].iloc[-1] / prices["FAST"].iloc[-64] - 1 - span.market)
    assert out.at["FAST", "vsMarket1y"] > 0 > out.at["SLOW", "vsMarket1y"]
    assert np.isnan(out.at["NEW", "vsMarket1y"]) and np.isnan(out.at["NEW", "vsMarket5y"])
    assert spans["ytd"].start == pd.Timestamp("2025-12-31")


def test_long_periods_are_per_year_from_the_nearest_month_end(history):
    prices, monthly, market = history
    monthly.loc["2026-11-30", ["FAST", "SPY"]] = [prices.loc["2026-11-30", "FAST"], market["2026-11-30"]]
    monthly.loc["2023-12-31", ["FAST", "SPY"]] = [prices["FAST"].iloc[-1] / 8, market.iloc[-1]]
    out, spans = relative.against_market(prices, monthly, market)
    assert spans["3y"].start == pd.Timestamp("2023-12-31")
    assert out.at["FAST", "return3y"] == pytest.approx(1, abs=0.03)  # eight times the money is a doubling a year
    assert spans["3y"].market == pytest.approx(0)


def test_dividends_paid_since_the_monthly_file_was_made(history):
    prices, monthly, market = history
    monthly["FAST"] *= prices.loc["2026-11-30", "FAST"] / monthly["FAST"].iloc[-1]
    before, _ = relative.against_market(prices, monthly, market)
    after, _ = relative.against_market(prices * 0.95, monthly, market)  # the daily file was adjusted again
    assert after.at["FAST", "return5y"] == pytest.approx(before.at["FAST", "return5y"])


def test_days_only_one_file_covers_are_left_out(history):
    prices, monthly, market = history
    _, spans = relative.against_market(prices, monthly, market[:-3])
    assert spans["1m"].end == DAYS[-4]


def test_short_periods_match_the_scan_numbers(history):
    prices, monthly, market = history
    out, _ = relative.against_market(prices, monthly, market)
    measured = signals.measure(prices, market)
    for column in ("return1w", "return1m", "return3m", "return6m", "return1y", "vsMarket3m", "vsMarket1y"):
        pd.testing.assert_series_equal(out[column], measured[column], check_names=False)


def test_missing_history_leaves_blanks(history):
    prices, _, market = history
    out, spans = relative.against_market(prices, pd.DataFrame(), market)
    assert "5y" not in spans and out["vsMarket5y"].isna().all() and out["vsMarket1m"].notna().any()
    out, spans = relative.against_market(prices, pd.DataFrame(), pd.Series(dtype=float))
    assert not spans and out.isna().all().all()
    assert relative.steadiness(prices, pd.DataFrame(), pd.Series(dtype=float)).isna().all().all()


def test_steadiness():
    rng = np.random.default_rng(1)
    moves = pd.Series(rng.normal(0, 0.01, len(DAYS)), index=DAYS)
    market = (1 + moves).cumprod()
    prices = pd.DataFrame({"HALF": (1 + moves / 2).cumprod(), "AGAINST": (1 - moves).cumprod()})
    out = relative.steadiness(prices, pd.DataFrame(), market)
    assert out.at["HALF", "downCapture"] == pytest.approx(0.5) and out.at["HALF", "upCapture"] == pytest.approx(0.5)
    assert out.at["HALF", "correlationMarket"] == pytest.approx(1) and out.at["AGAINST", "correlationMarket"] == pytest.approx(-1)
    fall = relative.market_fall(market)
    assert fall.market == pytest.approx((market / market.cummax() - 1).min()) and fall.start < fall.end
    assert out.at["AGAINST", "returnInFall"] > 0 > out.at["HALF", "returnInFall"]


def test_years_ahead_and_worst_fall(history):
    prices, monthly, market = history
    monthly.loc["2025-05-31", "FAST"] *= 0.5
    out = relative.steadiness(prices, monthly, market)
    assert out.at["FAST", "yearsAhead"] == 5 and out.at["SLOW", "yearsAhead"] == 0 and np.isnan(out.at["NEW", "yearsAhead"])
    assert out.at["FAST", "worstFall5y"] == pytest.approx(1 - 1.02 * 0.5)


def test_repeat_rate_sees_lasting_leads():
    ends = pd.date_range("2016-12-31", periods=121, freq="ME")
    steps = np.arange(len(ends))[:, None]
    rates = np.r_[np.full(30, 1.02), np.full(30, 1.0)]
    monthly = pd.DataFrame(rates ** steps, index=ends, columns=[f"S{i}" for i in range(60)]).assign(SPY=1.01 ** steps[:, 0])
    rate = relative.repeat_rate(monthly, 12)
    assert (rate.leaders, rate.others, rate.pairs) == (1, 0, 9)
    assert relative.repeat_rate(monthly, 36) is None  # too few windows
    assert relative.repeat_rate(monthly, 0) is None


def test_every_screen_has_a_collection():
    grouped = library.by_collection()
    assert sorted(key for keys in grouped.values() for key in keys) == sorted(scans.SCANS)
    assert all(grouped.values())
    names = [scan.name for scan in scans.SCANS.values()]
    assert len(set(names)) == len(names)
    assert all(scan.warning == (scan.group == library.WARNINGS) for scan in scans.SCANS.values())


def test_every_collection_has_one_kind_and_every_set_is_known():
    placed = [name for kind in library.KINDS.values() for name in kind.collections]
    assert sorted(placed) == sorted(library.COLLECTIONS)
    for name, kind in library.KINDS.items():
        assert len(kind.featured) == 4
        assert {library.kind_of(library.SCANS[key].group) for key in kind.featured} == {name}
    for investor in library.INVESTORS.values():
        assert len(set(investor.screens)) == len(investor.screens)
        assert set(investor.screens) <= set(library.SCANS)
        assert {"Fundamental", "Technical"} <= {library.kind_of(library.SCANS[key].group) for key in investor.screens}
    for entries in (library.KINDS, library.INVESTORS):
        assert len({entry.slug for entry in entries.values()}) == len(entries)

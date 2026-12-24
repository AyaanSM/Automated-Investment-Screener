"""Checks the volume, gap and breakout signals, and finding and showing screens. No network needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import scan_engine as scans
import scan_library as library
import volume_signals as volume


def history(days=400):
    index = pd.bdate_range(end="2026-12-23", periods=days)
    return pd.DataFrame({"Open": 100.0, "Close": 100.0, "Volume": 1000.0}, index=index)


def test_a_quiet_stock_sets_no_records():
    out = volume.measure(history())
    assert out["openGap"] == 0 and out["dayVolume"] == 1 and out["volumeTrend"] == 1
    assert out["weekVolumeRecord"] == 1 and out["bigUpDays"] == 0
    assert out["highestInDays"] == 399 and out["date"] == "2026-12-23"  # it never closed higher


def test_gap_breakout_and_heavy_day():
    daily = history()
    daily.iloc[100, 1] = 120.0
    daily.iloc[-1] = [106.0, 110.0, 5000.0]
    out = volume.measure(daily)
    assert out["openGap"] == pytest.approx(0.06) and out["dayVolume"] == pytest.approx(5)
    assert out["highestInDays"] == 299
    assert (out["bigUpDays"], out["bigDownDays"]) == (1, 0)
    assert out["weekVolumeRecord"] == pytest.approx(9000 / 5000)


def test_records_need_a_year_and_ignore_overlapping_weeks():
    assert np.isnan(volume.measure(history(200))["weekVolumeRecord"])
    daily = history()
    daily.iloc[-3, 2] = 5000.0  # inside the latest week, so it can't also be the old record
    assert volume.measure(daily)["weekVolumeRecord"] == pytest.approx(9000 / 5000)


def test_short_or_broken_histories():
    assert volume.measure(history(10)) is None
    daily = history(60).assign(Volume=0.0)
    out = volume.measure(daily)
    assert np.isnan(out["upVolumeShare"]) and np.isnan(out["dayVolume"])
    assert list(volume.measure_all({"A": history(), "B": history(5)}).index) == ["A"]


def test_rules_are_split_for_display():
    assert scans.split_rules("ROE > 5 and (P/E < 10 OR PEG < 1) AND Price > 3") == ["ROE > 5", "(P/E < 10 OR PEG < 1)", "Price > 3"]
    assert scans.split_rules("ROE > 5 OR Price > 3") == ["ROE > 5 OR Price > 3"]
    assert scans.metrics_in("ROE > 5 AND ROE < 9 AND pe < 3") == ["Return on equity", "P/E"]


def test_search_finds_screens_by_name_first():
    assert scans.find_screens("golden cross")[0] == "early-uptrend"
    assert "paying-down-debt" in scans.find_screens("debt")[:2]
    assert not scans.find_screens("zebra") and not scans.find_screens("c++ (")


def test_column_sets_use_known_metrics():
    for columns in library.COLUMN_SETS.values():
        assert set(columns) <= set(scans.FIELDS) and len(set(columns)) == len(columns)

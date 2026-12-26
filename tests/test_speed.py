"""Checks for what keeps pages fast: downloads in the background, one copy of slow results, and quick math that agrees with pandas."""

import sys
import threading
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import background
import ownership_engine
import price_signals
import screener_engine as engine
import tool_data
import warm_up


class Clock:
    now = 0

    def __call__(self):
        return self.now


def wait_for(kept):
    with kept._busy:
        pass


def test_nobody_waits_for_a_newer_download():
    clock, gate, answers = Clock(), threading.Event(), ["first", "second"]
    gate.set()

    def download():
        gate.wait(10)
        return answers.pop(0)

    kept = background.Kept(download, every=60, clock=clock)
    assert kept.current() == "first"
    clock.now = 61
    gate.clear()
    assert [kept.current() for _ in range(5)] == ["first"] * 5  # the download is still busy
    gate.set()
    wait_for(kept)
    assert kept.current() == "second" and not answers


def test_a_failed_download_keeps_the_last_good_one_and_is_tried_again_soon():
    clock, answers = Clock(), ["good", None, "newer"]
    kept = background.Kept(lambda: answers.pop(0), every=60, retry=5, clock=clock)
    assert kept.current() == "good"
    for clock.now, shown in ((61, "good"), (63, "good"), (67, "newer")):
        kept.current()
        wait_for(kept)
        assert kept.current() == shown
    assert not answers


def test_a_saved_copy_shows_while_the_first_download_runs():
    gate = threading.Event()
    kept = background.Kept(lambda: gate.wait(10) and "downloaded", every=60, start=lambda: "saved", clock=Clock())
    assert kept.current() == "saved"
    gate.set()
    wait_for(kept)
    assert kept.current() == "downloaded"


def gaps(rows=60, columns=30):
    """Prices with holes, a late listing and one that never traded."""
    random = np.random.default_rng(1)
    table = pd.DataFrame(100 * np.exp(random.normal(0, .02, (rows, columns)).cumsum(axis=0)), index=pd.bdate_range("2026-01-01", periods=rows)).add_prefix("S")
    table = table.mask(random.random(table.shape) < .05)
    table.loc[table.index[:40], "S1"], table["S2"] = np.nan, np.nan
    return table


def test_correlations_agree_with_pandas():
    moves = gaps().pct_change(fill_method=None)
    found, days = engine.correlation_with(moves, moves["S0"])
    pd.testing.assert_series_equal(found, moves.corrwith(moves["S0"]), check_names=False)
    assert days["S2"] == 0 and days["S0"] == moves["S0"].notna().sum()


def test_returns_since_a_date_agree_with_one_stock_at_a_time():
    prices = gaps()
    dates = pd.Series({"S0": "2026-02-03", "S1": "2026-02-03", "S2": "2026-02-03", "S3": "2025-12-01", "S4": "2027-01-01", "S5": None, "GONE": "2026-02-03", "S6": "2026-02-07"})
    expected = {}
    for ticker, date in dates.dropna().items():
        closes = prices[ticker].dropna() if ticker in prices else pd.Series(dtype=float)
        before = closes[closes.index < pd.Timestamp(date)] if len(closes) else closes
        if 0 < len(before) < len(closes):
            expected[ticker] = closes.iloc[-1] / before.iloc[-1] - 1
    assert set(expected) == {"S0", "S6"}
    pd.testing.assert_series_equal(price_signals.return_since(prices, dates), pd.Series(expected))
    assert price_signals.return_since(prices, dates[["GONE"]]).empty


def test_institutions_that_added_or_cut_are_counted():
    holders = pd.DataFrame({"ticker": ["A"] * 5 + ["B"] * 2, "change": [.2, .3, -.5, 0, .005, .4, .4]})
    counted = ownership_engine.institution_changes(holders)
    assert counted.to_dict("index") == {"A": {"institutionsAdding": 2, "institutionsCutting": 1}}


def test_a_changed_file_is_noticed_within_seconds(tmp_path, monkeypatch):
    file, now = tmp_path / "stocks.csv", Clock()
    monkeypatch.setitem(tool_data.SOURCES, "stocks", file)
    monkeypatch.setattr(tool_data.time, "monotonic", now)
    assert tool_data.modified("stocks") == 0
    file.write_text("ticker")
    now.now = 2
    assert tool_data.modified("stocks") == file.stat().st_mtime_ns


def test_warming_up_happens_once_and_survives_a_failure(monkeypatch):
    done, both = [], threading.Semaphore(0)
    monkeypatch.setattr(warm_up, "_started", False)
    monkeypatch.setattr(warm_up, "LINES", ((lambda: 1 / 0, lambda: (done.append("download"), both.release())), (lambda: (done.append("table"), both.release()),)))
    warm_up.start()
    warm_up.start()
    assert both.acquire(timeout=10) and both.acquire(timeout=10)
    assert sorted(done) == ["download", "table"]

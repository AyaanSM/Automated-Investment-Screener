"""Checks the pass mark for strategies, the price trend, and that the saved results match the rules in settings.py."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import backtest_engine as backtest
import screener_engine as engine
import settings
import strategy_test

RESULTS = pd.read_csv(ROOT / "data" / "strategy_results.csv", index_col="name")


def test_trend_leaves_out_the_latest_month():
    prices = pd.DataFrame({"A": [1.0] * 253}, index=pd.bdate_range("2025-01-01", periods=253))
    prices.iloc[100:232, 0] = 2.0  # the last day counted is the 22nd from the end
    prices.iloc[232:, 0] = 50.0
    assert engine.price_trend(prices)["A"] == 1.0
    assert engine.price_trend(prices.iloc[-100:]).isna().all()


def test_only_index_members_pass_when_asked():
    stocks = pd.DataFrame({"sector": ["Energy"] * 3, "indexes": ["S&P 500; Dow 30", "S&P MidCap 400", np.nan]})
    off = dict.fromkeys(engine.FILTERS)
    assert len(engine.apply_hard_filters(stocks, **off)) == 3
    assert list(engine.apply_hard_filters(stocks, **{**off, "sp500_only": True}).index) == [0]


def test_first_date_needs_enough_companies():
    coverage = pd.DataFrame({
        "date": ["2016-12-30", "2017-01-31", "2017-03-31", "2017-06-30"], "members": 500, "used": [399, 480, 400, 450],
    })
    assert strategy_test.first_date(coverage) == pd.Timestamp("2017-03-31")  # January isn't a quarter end


def test_later_calendars_trade_once_a_quarter():
    dates = pd.DataFrame({"date": pd.date_range("2020-03-31", periods=12, freq="ME")})
    months = [set(pd.to_datetime(strategy_test.calendar(dates, "2020-03-31", later)["date"]).dt.month) for later in (0, 1, 2)]
    assert months == [{3, 6, 9, 12}, {1, 4, 7, 10}, {2, 5, 8, 11}]


def test_every_check_is_needed_to_pass():
    checks = RESULTS[list(strategy_test.CHECKS)].astype(bool)
    assert (RESULTS["passed"] == checks.all(axis=1)).all()
    market = RESULTS.loc[backtest.BENCHMARK]
    winners = RESULTS[RESULTS["passed"]]
    assert (winners["firstReturn"] > market["firstReturn"]).all()
    assert (winners["secondReturn"] > market["secondReturn"]).all()
    assert (winners["costlyReturn"] - winners["allowance"].clip(lower=0) > market["cagr"]).all()


def test_saved_results_are_for_the_current_rules():
    """Fails when a strategy was changed in settings.py and fetch_backtest_data.py wasn't run again."""
    rules = settings.preset_rules({**settings.CANDIDATES, **settings.PRESETS})
    saved = {name: json.loads(text) for name, text in RESULTS["rules"].items() if text != "null" and isinstance(text, str)}
    assert saved == json.loads(json.dumps(rules))


@pytest.mark.parametrize("name", settings.PRESETS)
def test_every_strategy_can_be_drawn(name):
    assert set(settings.PRESETS[name]) == set(settings.PRESETS[settings.DEFAULT_PRESET])

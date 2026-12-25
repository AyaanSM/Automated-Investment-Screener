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
import technical_engine as technical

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
    rules = settings.tested_rules() | technical.RULES | {name: {"blend": parts} for name, parts in settings.BLENDS.items()}
    saved = {name: json.loads(text) for name, text in RESULTS["rules"].items() if text != "null" and isinstance(text, str)}
    assert saved == json.loads(json.dumps(rules))


@pytest.mark.parametrize("name", settings.PRESETS)
def test_every_strategy_can_be_drawn(name):
    assert set(settings.PRESETS[name]) == set(settings.PRESETS[settings.DEFAULT_PRESET])


def test_the_best_of_each_kind_comes_first():
    """The rule in docs/strategy-test-rules-3.md. The rest passed at least three checks or were asked for by name."""
    asked_for = {"Balanced GARP", "Deep Value", "Quality Compounder", "Defensive / Low Beta"}
    for kind in settings.KINDS:
        tested = RESULTS[RESULTS["kind"] == kind]
        offered = [name for name, rules in settings.PRESETS.items() if rules["kind"] == kind]
        assert offered[0] == strategy_test.best_first(tested)[0]
        checks = tested[list(strategy_test.CHECKS)].astype(int).sum(axis=1)
        assert (checks[[name for name in offered if name not in asked_for]] >= 3).all()
        others = checks.drop(offered)
        assert set(others[others >= 3].index) <= set(settings.BLENDS)


def test_a_blend_gives_each_part_the_same_money():
    days = pd.bdate_range("2024-01-01", periods=4)
    prices = pd.DataFrame({"A": [1.0, 1, 2, 2], "B": [1.0] * 4, "C": [1.0] * 4}, days)
    values, _ = backtest.simulate({days[0]: ["A", "B", "A", "C"]}, prices, pd.Series(0.0, days), 0, 1.0)
    assert values.iloc[-1] == pytest.approx(1.5)  # A was chosen by both parts, so it holds half the money


def test_a_shortlist_comes_before_the_ranking():
    stocks = pd.DataFrame({
        "ticker": list("ABCD"), "sector": "Energy", "marketCap": 100.0, "freeCashflow": [9.0, 8.0, 1.0, -5.0], "halfTrend": [0.1, 0.3, 0.9, 2.0],
    }).reindex(columns=["ticker", "sector", "marketCap", "freeCashflow", "halfTrend", "forwardPE", "pegRatio", "priceToBook", "returnOnEquity",
                        "operatingMargins", "revenueGrowth", "beta", "debtToEquity"])
    off = {**dict.fromkeys(engine.FILTERS), "require_positive_fcf": True}
    assert engine.run_strategy(stocks, off, (1, 1, 1, 1), "halfTrend", ("fcfYield", 2))["ticker"].tolist() == ["B", "A"]


def test_time_behind_the_market():
    months = pd.date_range("2020-01-31", periods=6, freq="ME")
    assert strategy_test.longest_behind(pd.Series([1, 2, 1.5, 1.9, 2.5, 2.4], months), pd.Series(1.0, months)) == 2


def test_every_tested_strategy_is_described():
    names = set(RESULTS.index) - {backtest.BENCHMARK, backtest.UNIVERSE}
    assert names == set(settings.ABOUT_TESTED) | set(settings.PRESETS)
    assert not set(settings.ABOUT_TESTED) & set(settings.PRESETS)


def walk(days=600, stocks=30):
    steps = np.random.default_rng(3).normal(0.0005, 0.02, (days, stocks))
    return pd.DataFrame(np.exp(steps.cumsum(axis=0)), pd.bdate_range("2023-01-02", periods=days), [f"S{i}" for i in range(stocks)])


def test_a_technical_choice_never_uses_later_prices():
    prices = walk()
    prices[technical.MARKET], prices["cash"] = prices["S0"], 0.0
    ends = pd.Series(prices.index, prices.index).groupby(prices.index.to_period("M")).last()
    members = [ticker for ticker in prices if ticker.startswith("S") and ticker != technical.MARKET]
    snapshots = pd.concat(pd.DataFrame({"date": f"{end:%Y-%m-%d}", "ticker": members}) for end in ends[14:20])
    for name in ("Six-Month Trend", "Trend with a Brake"):
        picks = strategy_test.technical_picks(name, snapshots, prices, ends.iloc[14])
        date = sorted(picks)[1]
        later = prices.copy()
        later.loc[later.index > date] = later.loc[later.index > date] * np.random.default_rng(4).uniform(0.2, 5, len(prices.columns))
        assert strategy_test.technical_picks(name, snapshots, later, ends.iloc[14])[date] == picks[date]


@pytest.mark.parametrize("name", [name for name, rules in settings.PRESETS.items() if rules["kind"] == settings.TECHNICAL])
def test_the_app_ranks_like_the_test(name):
    measured = technical.measure(walk())
    rules = technical.RULES[name]
    assert settings.PRESETS[name]["rank_by"] == rules["by"]
    assert engine.FIGURES[rules["by"]] == rules["highest"]
    stocks = measured.rename_axis("ticker").reset_index()
    assert engine.rank_by_figure(stocks, rules["by"])["ticker"].tolist() == technical.rank(measured, name)


def test_market_switch_and_strongest_market():
    days = pd.bdate_range("2024-01-01", periods=300)
    rising, falling = pd.Series(np.linspace(1, 2, 300), days), pd.Series(np.linspace(2, 1, 300), days)
    cash = pd.Series(0.0001, days)
    for market, abroad, switch, strongest in (
        (rising, falling, ["SPY"], ["SPY"]), (rising, rising * rising, ["SPY"], ["EFA"]), (falling, rising, [], ["AGG"]),
    ):
        funds = pd.DataFrame({"SPY": market, "EFA": abroad, "AGG": 1.0})
        assert technical.choose_funds("Market Switch", funds, cash) == switch
        assert technical.choose_funds("Strongest Market", funds, cash) == strongest


def test_waiting_trades_later():
    prices = pd.DataFrame({"A": np.arange(1.0, 21)}, pd.bdate_range("2024-01-01", periods=20))
    cash = pd.Series(0.0, prices.index)
    values, _ = backtest.simulate({prices.index[0]: ["A"]}, prices, cash, 0, 1.0, wait=5)
    assert values.index[0] == prices.index[6]
    assert values.iloc[-1] == pytest.approx(20 / 7)


def test_low_pe_leaves_out_losses():
    stocks = pd.DataFrame({"ticker": list("ABC"), "trailingPE": [10.0, -3.0, 5.0]})
    assert engine.rank_by_figure(stocks, "trailingPE")["ticker"].tolist() == ["C", "A"]


def test_small_companies_do_not_change_the_scores_of_the_core():
    rng = np.random.default_rng(1)
    columns = ["forwardPE", "pegRatio", "priceToBook", "freeCashflow", "marketCap", "returnOnEquity", "operatingMargins", "revenueGrowth", "beta", "debtToEquity"]
    stocks = pd.DataFrame(rng.normal(1, 1, (60, len(columns))).round(1), columns=columns)  # rounded, so that some are equal
    stocks.loc[::7, "forwardPE"] = np.nan
    stocks = stocks.assign(ticker=[f"T{n}" for n in range(60)], sector="Energy", indexes=["Most traded"] * 40 + [engine.LISTED] * 20)
    everyone = engine.compute_composite_score(stocks, 25, 25, 25, 25).set_index("ticker")
    core = engine.compute_composite_score(stocks[:40], 25, 25, 25, 25).set_index("ticker")
    assert everyone.loc[core.index, "compositeScore"].equals(core["compositeScore"])
    assert everyone["compositeScore"].between(0, 100).all()
    plain = stocks["returnOnEquity"][:40].rank(pct=True)
    assert engine.rank_against(stocks["returnOnEquity"], engine.in_core(stocks))[:40].tolist() == pytest.approx(plain.tolist())

"""Checks India's lists of markets and movers. No network needed."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import indian_market_view as view
import indian_markets

TABLE = pd.DataFrame({
    "ticker": ["A.NS", "B.NS", "C.NS", "D.NS"], "price": [10.0, 20.0, 30.0, 40.0], "averageVolume": [100.0, 5.0, 50.0, None],
    "return1d": [0.02, -0.03, 0.05, 0.0], "return1y": [-0.1, 0.4, 0.2, None],
}).set_index("ticker", drop=False)


def test_every_market_has_prices_collected_and_a_place():
    assert set(view.NAMES) <= set(indian_markets.NAMES)
    assert all(symbol in view.NAMES for tab in view.TABS.values() for symbol in tab.compared)
    assert view.tab_of("^CNXIT") == "sectors" and view.tab_of("GOLDBEES.NS") == "market" and view.tab_of("TITAN.NS") is None


def test_last_move():
    move = view.last_move(pd.Series([100.0, 110.0, 99.0, None]))
    assert move["price"] == 99 and move["points"] == -11 and move["change"] == pytest.approx(-0.1)
    assert view.last_move(pd.Series([100.0])) is None


def test_lists():
    assert list(view.ranked(TABLE, "Gainers").index) == ["C.NS", "A.NS"]
    assert list(view.ranked(TABLE, "Losers").index) == ["B.NS"]
    assert list(view.ranked(TABLE, "Gainers", "return1y").index) == ["B.NS", "C.NS"]
    assert list(view.ranked(TABLE, "Most traded", rows=2).index) == ["C.NS", "A.NS"]


def test_headline():
    day = pd.Timestamp("2026-12-24")
    assert view.headline(TABLE, {"^NSEI": {"change": -0.01}}, day) == "The market went down on Thursday"
    assert view.headline(TABLE, {"^NSEI": {"change": 0.0001}}, day) == "The market barely moved on Thursday"
    assert view.headline(TABLE, {}, day) == "The market went up on Thursday"

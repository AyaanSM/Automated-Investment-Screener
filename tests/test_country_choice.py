"""Checks which country's data a page gets. No network needed."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import countries
import country_choice as choice
import tool_data
from countries import INDIA, US


@pytest.fixture
def visit(monkeypatch, tmp_path):
    """A visit with an address and what the browser remembers, on a site with or without India's data."""
    state, params, cookies = {}, {}, {}
    monkeypatch.setattr(choice.st, "session_state", state)
    monkeypatch.setattr(choice.st, "query_params", params)
    monkeypatch.setattr(choice.st, "context", SimpleNamespace(cookies=cookies))
    monkeypatch.setattr(choice, "DATA_DIR", tmp_path)

    def start(india=True, remembered=None, **address):
        if india:
            (tmp_path / "in").mkdir(exist_ok=True)
            (tmp_path / "in" / "stock_data.csv").write_text("ticker\n")
        params.clear()
        params.update(address)
        cookies.clear()
        if remembered:
            cookies[choice.COOKIE] = remembered
        choice.resolve()
        return choice.current()

    return start


def test_without_the_data_there_is_only_the_usa(visit):
    assert visit(india=False, country="in", remembered="in", stock="TITAN.NS") is US
    assert choice.available() == [US]


def test_a_link_wins_over_the_last_pick(visit):
    assert visit(remembered="in") is INDIA
    assert visit(remembered="in", stock="NKE") is US
    assert visit(remembered="in") is US  # and stays for the rest of the visit
    assert visit(country="in") is INDIA
    assert visit(stock="TITAN.NS") is INDIA


def test_a_pick_wins_over_the_address_of_the_page(visit):
    visit(country="us", stock="NKE")
    choice.st.session_state["last_stock"] = "NKE"
    choice.pick("in")
    assert not choice.st.query_params and "last_stock" not in choice.st.session_state
    choice.resolve()
    assert choice.current() is INDIA


def test_a_changed_cookie_does_no_harm(visit):
    assert visit(remembered="<script>") is US


def test_each_country_has_its_own_files():
    assert tool_data._place("stocks", US) == tool_data.SOURCES["stocks"]
    assert tool_data._place("stocks", INDIA) == tool_data.DATA_DIR / "in" / "stock_data.csv"
    assert tool_data._place("universe", INDIA) == tool_data.DATA_DIR / "in" / "tickers.csv"
    assert tool_data._place("commodities", INDIA) == tool_data.SOURCES["commodities"]


def test_the_market_column_is_found_under_one_name():
    monthly = pd.DataFrame({"TITAN.NS": [1.0], "NIFTYBEES.NS": [2.0]})
    assert list(tool_data._with_market_name(monthly, INDIA)) == ["TITAN.NS", "SPY"]
    assert countries.US.benchmark == "SPY"

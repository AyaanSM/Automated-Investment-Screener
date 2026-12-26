import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import dashboard_view
import funds_view
import indian_market_view
import tables

COLUMNS = ["Ticker", "Company", "Sector", "Market cap", "Forward P/E"]


def test_a_phone_shows_numbers_beside_the_name():
    config = {"Company": st.column_config.TextColumn(width=190, help="The company"), "Market cap": st.column_config.NumberColumn(width=90)}
    options = tables.for_phone(COLUMNS, {"column_config": config, "height": 579, "row_height": 36})
    assert options["column_order"] == ["Ticker", "Company", "Market cap", "Forward P/E", "Sector"]
    assert options["column_config"]["Company"]["width"] < 190 and options["column_config"]["Company"]["help"] == "The company"
    assert options["column_config"]["Market cap"]["width"] == 90
    assert options["height"] == tables.MOST_HEIGHT and options["row_height"] == 36


def test_the_page_keeps_its_own_options():
    config = {"Company": st.column_config.TextColumn(width=190)}
    tables.for_phone(COLUMNS, {"column_config": config, "height": 579})
    assert config["Company"]["width"] == 190  # a page may keep and reuse them


def test_short_tables_and_tables_about_sectors_stay_as_they_are():
    options = tables.for_phone(["Sector", "Stocks", "1 month"], {"height": 200})
    assert options["column_order"] == ["Sector", "Stocks", "1 month"] and options["height"] == 200


def test_an_index_that_names_the_rows_is_narrowed():
    options = tables.for_phone(["AAPL", "MSFT"], {}, index="Metric")
    assert options["column_config"]["Metric"]["width"] == tables.TITLES["Metric"]
    assert options["column_order"] == ["AAPL", "MSFT"]


def test_every_page_draws_its_tables_here():
    direct = [path.name for path in ROOT.glob("*.py") if "st.dataframe(" in path.read_text() and path.name != "tables.py"]
    assert not direct


def _picked(*cells):
    return SimpleNamespace(selection=SimpleNamespace(cells=list(cells)))


def test_only_a_ticker_or_a_name_opens_something():
    assert tables.opened(_picked((3, "Ticker"))) == 3
    assert tables.opened(_picked((0, "Company"))) == 0
    assert [tables.opened(_picked((3, column))) for column in ("Price", "Value", "Sector", "Past year")] == [None] * 4
    assert tables.opened(_picked()) is None


def test_every_table_that_opens_something_asks_here_what_was_clicked():
    """A page that looks at the click itself would open a stock from any number again."""
    direct = [path.name for path in ROOT.glob("*.py") if "cells[0]" in path.read_text() and path.name != "tables.py"]
    assert not direct


def test_a_click_on_a_number_keeps_the_open_fund():
    shown = pd.DataFrame({"Ticker": ["VOO", "QQQ"], "Fund": ["Vanguard", "Invesco"], "Cost": [0.03, 0.2]})
    assert funds_view.fund_to_show(shown, _picked((1, "Fund")), None) == "QQQ"
    assert funds_view.fund_to_show(shown, _picked((0, "Cost")), "QQQ") == "QQQ"
    assert funds_view.fund_to_show(shown, _picked((0, "Cost")), None) is None
    assert funds_view.fund_to_show(shown, _picked(), "QQQ") is None  # the picked cell was clicked again


def test_in_the_short_lists_only_the_name_is_a_link(monkeypatch):
    row = pd.DataFrame({"company": ["Nike"], "price": [70.5], "change": [0.02], "return1d": [0.02]}, index=["NKE"])
    monkeypatch.setattr(dashboard_view.market, "movers", lambda *_: row)
    monkeypatch.setattr(indian_market_view, "ranked", lambda *_, **__: row)
    for page in (dashboard_view, indian_market_view):
        text = page.movers_html(row, "Gainers")
        link = text[text.index("<a "):text.index("</a>")]
        assert "NKE" in link and "Nike" in link and "70.5" not in link and "2.0" not in link and "70.5" in text, text

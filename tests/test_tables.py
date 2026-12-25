import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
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

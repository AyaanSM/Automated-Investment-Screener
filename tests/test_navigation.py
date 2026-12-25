import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import landing_view
import scan_library
import screener_view
import top_bar


def page_names():
    """The names in app.py's PAGES. Importing app.py would run the whole app."""
    pages = (ROOT / "app.py").read_text().split("PAGES = {", 1)[1].split("\n}", 1)[0]
    return set(re.findall(r'^    "?([\w ]+)"?: st\.Page', pages, re.M))


def test_every_link_leads_to_a_page():
    names = page_names()
    assert {item.page for group in top_bar.MENU.values() for item in group} <= names
    assert set(top_bar.MAIN_PAGES) <= names
    linked = {name for group in landing_view.TOOLS.values() for name in group}
    assert linked <= names | set(screener_view.VIEWS)


def test_every_page_is_in_the_menu():
    in_menu = {item.page for group in top_bar.MENU.values() for item in group}
    assert page_names() - in_menu == {"Home", "Stock", "OLD_SCREENER"}  # the logo, the tables and old links lead to these


def test_search_covers_tools_screens_and_stocks():
    options = top_bar.search_options({"MSFT": "Microsoft", "AAPL": "Apple Inc."})
    assert options["tool", "Portfolio"] == "Portfolio"
    assert any(kind == "screen" for kind, _ in options)
    assert list(options)[-2:] == [("stock", "AAPL"), ("stock", "MSFT")]
    assert options["stock", "AAPL"] == "AAPL, Apple Inc."


def test_landing_page_screens_exist():
    assert set(landing_view.POPULAR_SCREENS) <= set(scan_library.SCANS)

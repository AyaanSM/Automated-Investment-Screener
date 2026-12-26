import re
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import landing_view
import scan_library
import screener_view
import search_box
import top_bar


def page_names():
    """The names in app.py's PAGES. Importing app.py would run the whole app."""
    pages = (ROOT / "app.py").read_text().split("PAGES = {", 1)[1].split("\n}", 1)[0]
    return set(re.findall(r'^    "?([\w ]+)"?: st\.Page', pages, re.M))


def test_every_link_leads_to_a_page():
    names = page_names()
    assert {item.page for item in top_bar.ITEMS} <= names
    assert set(top_bar.MAIN_PAGES) <= names
    linked = {name for group in landing_view.TOOLS.values() for name in group}
    assert linked <= names | set(screener_view.VIEWS)


def test_every_page_is_in_the_menu():
    in_menu = {item.page for item in top_bar.ITEMS}
    assert page_names() - in_menu == {"Home", "Stock", "OLD_SCREENER", "OLD_SMART_MONEY", "Account", "Privacy"}  # the logo, tables, old links, Sign in and the footer lead to these


def test_more_repeats_nothing_from_the_bar():
    more = [item for items in top_bar.MENU.values() for item in items]
    assert not {item.name for item in more} & {item.name for item in top_bar.MAIN}
    assert all(item.params for item in more if item.page in top_bar.MAIN_PAGES)


def test_search_covers_tools_screens_and_stocks():
    options = top_bar.search_options({"MSFT": "Microsoft", "AAPL": "Apple Inc."})
    assert options["tool", "Portfolio"] == "Portfolio"
    assert any(kind == "screen" for kind, _ in options)
    assert list(options)[-2:] == [("stock", "AAPL"), ("stock", "MSFT")]
    assert options["stock", "AAPL"] == "AAPL, Apple Inc."


def test_search_takes_only_what_it_offered(monkeypatch):
    labels = top_bar.search_options({"AAPL": "Apple Inc."})
    assert {kind for kind, _ in labels} == set(search_box.KINDS)

    def pick(found):
        monkeypatch.setattr(search_box.st, "session_state", {search_box.KEY: SimpleNamespace(found=found)})
        return search_box.picked(labels)

    assert pick(["stock", "AAPL"]) == ("stock", "AAPL")
    for wrong in (["stock", "NOPE"], ["stock", ["AAPL"]], ["stock"], "stock", None):
        assert pick(wrong) is None


def test_landing_page_screens_exist():
    assert {*landing_view.POPULAR_SCREENS, *landing_view.SPARE_SCREENS} <= set(scan_library.LISTED)


def test_the_page_script_names_parts_that_exist():
    """search_box/page.js finds these by their keys, so renaming one would quietly switch its help off."""
    script = (ROOT / "search_box" / "page.js").read_text()
    code = "".join(path.read_text() for path in ROOT.glob("*.py"))
    keys = set(re.findall(r"\.st-key-([\w-]+)", script))
    assert keys == {"menu", "full_menu", "more", "all_pages", "portfolio_save"}
    assert all(f'key="{key}"' in code for key in keys)


def test_more_is_short_and_the_search_finds_the_rest():
    more = {item.name for items in top_bar.MENU.values() for item in items}
    found = top_bar.search_options({})
    assert len(more) <= 10
    for item in top_bar.ELSEWHERE:
        assert item.name not in more and ("tool", item.name) in found
    assert set(top_bar.PART_OF) <= {item.page for item in top_bar.ELSEWHERE}


def test_pages_that_left_the_menu_are_linked_to():
    code = "".join(path.read_text() for path in ROOT.glob("*_view.py"))
    for item in top_bar.ELSEWHERE:
        if item.name != "New listings":  # the Market Dashboard's calendar draws this page itself
            assert re.search(rf'(link_to\(|": \(|page_tabs\(.*)"{item.page}"', code), item.page
    assert "listings_view.draw_listings()" in (ROOT / "calendar_view.py").read_text()

"""Checks for the finished pages in fast_site/: they get built, lead somewhere and have what the browser needs."""

import gzip
import json
import re
import subprocess
import sys
from itertools import accumulate
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "/a-folder"
LEFT_OUT = {"markets", "screener", "watchlist", "charts", "compare", "returns", "backtest", "owners", "filings", "listings", "methodology", "privacy"}  # not built here, to save time


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """In a process of its own, as the builder puts a stand-in in place of Streamlit."""
    out = tmp_path_factory.mktemp("site")
    done = subprocess.run([sys.executable, ROOT / "fast_site/build.py", "--out", out, "--base", BASE, "--stocks", "NKE,KO", "--pages", "funds,calculators,strategies,portfolio", "--workers", "2"], capture_output=True, text=True)
    assert done.returncode == 0 and "Not built" not in done.stdout, done.stdout + done.stderr[-3000:]
    return out


@pytest.fixture(scope="module", params=["index.html", "stock/NKE.html", "funds.html", "calculators.html", "strategies.html"])
def page(request, site):
    return (site / request.param).read_text(encoding="utf-8")


def test_pages_show_the_companys_own_figures(site):
    nike, coke = ((site / f"stock/{ticker}.html").read_text(encoding="utf-8") for ticker in ("NKE", "KO"))
    assert "<h1>Nike" in nike and "<h1>Coca-Cola" in coke
    assert "Nike, Inc. is an" in nike and "Nike, Inc. is an" not in coke  # nothing is left over from the page before


def test_every_link_leads_somewhere(page, site):
    links = re.findall(r'<a [^>]*?href="([^"]*)"', page)
    assert len(links) > 12
    for link in links:
        assert link.startswith(("#", "https://", f"{BASE}/")), link
        if link.startswith(f"{BASE}/"):
            name = re.split(r"[#?]", link.removeprefix(f"{BASE}/"))[0] or "index"
            if name in LEFT_OUT:
                continue
            assert (site / name).is_file() or (site / f"{name}.html").is_file(), link


def test_files_that_a_page_asks_for_exist(page, site):
    files = set(re.findall(rf"{BASE}/(assets/[\w.-]+)", page))
    assert len(files) >= 8
    assert not [name for name in files if not (site / name).is_file()]


def test_no_leftovers_of_python_or_of_icon_names(page):
    assert not re.search(r">(nan|None|NaN)<|:material/|object at 0x", page)


def test_colors_follow_the_visitors_screen(page):
    assert "prefers-color-scheme: dark" in page and "var(--c-page)" in page


def test_older_prices_join_the_newer_ones(site):
    recent, older = (json.loads((site / f"prices/NKE{end}.json").read_text()) for end in ("", ".older"))
    if not recent["older"]:
        pytest.skip("only the short starter file is here")
    before, after = (list(accumulate(part["t"])) for part in (older, recent["daily"]))
    assert before == sorted(before) and after == sorted(after) and before[-1] < after[0]
    assert min(accumulate(recent["daily"]["c"])) > 0


def _start(site, name):
    return json.loads(re.search(r"<script>window\.offherdPage = (.*?)</script>", (site / f"{name}.html").read_text(encoding="utf-8"))[1])


@pytest.mark.parametrize("name", ["funds", "calculators", "strategies"])
def test_every_ready_press_has_its_file(site, name):
    ways = _start(site, name)["ways"]
    assert len(ways) > 3
    for way in ways.values():
        if way.startswith("/"):
            continue
        piece = json.loads(gzip.decompress((site / f"pieces/{way}.gz").read_bytes()))
        assert piece["html"] and piece["link"]
        assert not re.search(r">(nan|None|NaN)<|:material/|object at 0x", piece["html"])


def test_the_browser_gets_all_that_python_needs(site):
    settings = json.loads(next((site / "assets").glob("runner*.json")).read_text())
    folder = site / settings["python"]["folder"].removeprefix(f"{BASE}/")
    for name in ("pyodide.mjs", "packages.zip", "plotly.zip"):
        assert (folder / name).is_file()
    for address in (settings["code"], *settings["tables"].values(), *settings["extra"].values()):
        assert (site / address.removeprefix(f"{BASE}/")).is_file()


VISIT = """
import sys
sys.path[:0] = ["fast_site", "."]
import page_writer, visits, writing
writing.Site.stocks = writing.Site.symbols = frozenset({"NKE", "KO"})
writing.save = lambda name, data: None
"""


def _visit(code):
    done = subprocess.run([sys.executable, "-c", VISIT + code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-3000:]


def test_a_press_changes_the_page():
    _visit("""
visit = visits.open("strategies", {}, {})
name = next(name for name, control in visit.page.controls.items() if "strategy_kind" in name)
after = visits.press(visit, name, 1)
assert after.page.html() != visit.page.html() and "Technical" in after.page.html()
""")


def test_strategies_open_at_options_and_then_change():
    """Pressing another kind after an address with options once failed, as the choices of the other kinds weren't there."""
    _visit("""
visit = visits.open("strategies", {"kind": "options"}, {})
name = next(name for name, control in visit.page.controls.items() if "strategy_kind" in name)
assert "How it would have done" in visits.press(visit, name, 0).page.html()
""")


def test_tables_come_as_streamlit_writes_them():
    _visit("""
import pandas as pd
page = page_writer.new_page()
page_writer.dataframe_call(pd.DataFrame({"Ticker": ["NKE"], "Company": ["<Nike>"], "Sector": ["Clothes"], "Gain": [0.1234], "Empty": [None]}), hide_index=True,
    column_config={"Gain": {"kind": "NumberColumn", "format": "percent"}})
text = page.html()
assert "&lt;Nike&gt;" in text and "12.34%" in text and ">nan<" not in text and ">None<" not in text, text
assert "named-2" in text and "last-3" in text, text
""")


def test_a_window_stays_open_while_its_own_controls_are_used():
    _visit("""
visit = visits.open("portfolio", {}, {})
opened = next(after for name, control in visit.page.controls.items() if control.kind == "button" for after in [visits.press(visit, name)] if after.page and after.page.windows)
file = {"name": "mine.csv", "bytes": list(b"Symbol,Quantity,Average cost\\nNKE,10,70\\nKO,5,60\\n")}
read = visits.press(opened, "portfolio_file", file)
assert "Use these 2 lines" in read.page.html()
used = visits.press(read, "portfolio_use_file")
assert not used.page.windows and "2 holdings" in used.page.html()
""")


def test_a_color_picked_for_light_screens_is_known_as_one():
    _visit("""
colors = page_writer.shades({"surface": "#ffffff"})
assert colors["surface"] == "#ffffff" and not colors["surface"] != "#ffffff"
""")

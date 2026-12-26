"""Checks for the finished pages in fast_site/: they get built, lead somewhere and have what the browser needs."""

import json
import re
import subprocess
import sys
from itertools import accumulate
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "/a-folder"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """In a process of its own, as the builder puts a stand-in in place of Streamlit."""
    out = tmp_path_factory.mktemp("site")
    done = subprocess.run([sys.executable, ROOT / "fast_site/build.py", "--out", out, "--base", BASE, "--stocks", "NKE,KO", "--workers", "2"], capture_output=True, text=True)
    assert done.returncode == 0 and "Not built" not in done.stdout, done.stdout + done.stderr[-3000:]
    return out


@pytest.fixture(scope="module", params=["index.html", "stock/NKE.html"])
def page(request, site):
    return (site / request.param).read_text(encoding="utf-8")


def test_pages_show_the_companys_own_figures(site):
    nike, coke = ((site / f"stock/{ticker}.html").read_text(encoding="utf-8") for ticker in ("NKE", "KO"))
    assert "<h1>Nike" in nike and "<h1>Coca-Cola" in coke
    assert "Nike, Inc. is an" in nike and "Nike, Inc. is an" not in coke  # nothing is left over from the page before


def test_every_link_leads_somewhere(page, site):
    links = re.findall(r'<a [^>]*?href="([^"]*)"', page)
    assert len(links) > 20
    for link in links:
        assert link.startswith(("#", "https://", f"{BASE}/")), link
        if link.startswith(f"{BASE}/"):
            name = link.removeprefix(f"{BASE}/").split("#")[0] or "index"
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

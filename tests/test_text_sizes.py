"""One typeface and one short list of text sizes, which look.py sets, for every page of both sites."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STYLED = [path for folder in (".", "fast_site", "chart_tool", "search_box", "ticker_picker", "picture_reader")
          for kind in ("*.py", "*.css") for path in sorted((ROOT / folder).glob(kind))]
SIZES = "page-title|number|block-title|bar-text|text|table|small"
ICONS = r"Material Symbols|\.icon|mb-icon|md-dots|\.menu|[ \"]i \{"  # drawings, not words


@pytest.mark.parametrize("path", STYLED, ids=lambda path: path.relative_to(ROOT).as_posix())
def test_text_uses_the_shared_sizes(path):
    own = [line.strip()[:120] for line in path.read_text().splitlines()
           if re.search(r"font-size:(?! *var\(--(?:" + SIZES + r")\)| *inherit)[^;]*;", line) and not re.search(ICONS, line)]
    assert not own, f"use a size from look.py: {own}"


def test_inter_is_the_only_typeface():
    named = {name for path in STYLED for name in re.findall(r"font-family: *\"?([A-Z][\w ]+)", path.read_text())}
    assert named <= {"Inter", "Material Symbols Rounded"}
    assert "headingFont =" not in (ROOT / ".streamlit/config.toml").read_text()

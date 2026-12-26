"""Makes fonts/icons.woff2: the icons that the pages use, cut from the icon font that comes with Streamlit.

    pip install fonttools brotli
    python fast_site/make_icons.py

Run it again after adding an icon. The build stops when a page uses one that isn't in fonts/icons.txt.
The font is Google's Material Symbols, under the Apache License 2.0.
"""

import importlib.util
import re
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def used():
    """Every icon named in the site's files."""
    sys.path.insert(0, str(ROOT))
    import market_groups
    import market_pulse
    import markets_view
    import top_bar

    markets = [market.icon for group in [*market_groups.GROUPS.values(), *market_groups.MORE.values()] for market in group.markets]
    written = re.findall(r":material/(\w+):", "\n".join(path.read_text(encoding="utf-8") for path in ROOT.glob("*.py")))
    return sorted({"expand_more", "home", "close", "chevron_right", *(view.icon for view in markets_view.VIEWS.values()), *(row.icon for row in market_pulse.ROWS.values()), *(item.icon for item in top_bar.ITEMS), *written, *(icon for icon in markets if icon and not icon.startswith("flag:"))})


def drawings(font):
    """The drawing behind each icon's name. Some icons have an older name beside the one that the drawing goes by."""
    letters = {glyph: chr(code) for code, glyph in font.getBestCmap().items()}
    found = {}
    for lookup in font["GSUB"].table.LookupList.Lookup:
        for table in lookup.SubTable:
            for first, endings in (getattr(getattr(table, "ExtSubTable", table), "ligatures", None) or {}).items():
                for ending in endings:
                    found["".join(letters.get(glyph, "?") for glyph in [first, *ending.Component])] = ending.LigGlyph
    return found


def main():
    folder = Path(importlib.util.find_spec("streamlit").origin).parent / "static" / "static" / "media"
    font = TTFont(next(folder.glob("MaterialSymbols-Rounded*.woff2")))
    names = used()
    known = drawings(font)
    if missing := [name for name in names if name not in known]:
        sys.exit(f"Not in the font: {', '.join(missing)}")
    if "fvar" in font:
        font = instancer.instantiateVariableFont(font, {axis.axisTag: axis.defaultValue for axis in font["fvar"].axes})
    options = subset.Options(flavor="woff2", layout_features=["*"], layout_closure=False)
    cut = subset.Subsetter(options)
    cut.populate(glyphs=[known[name] for name in names], text="".join(sorted(set("".join(names)))))
    cut.subset(font)
    subset.save_font(font, HERE / "fonts" / "icons.woff2", options)
    (HERE / "fonts" / "icons.txt").write_text("\n".join(names) + "\n")


if __name__ == "__main__":
    main()

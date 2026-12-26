"""Packs the site's own Python for the visitor's browser, for what can't be known ahead: own rules, own holdings, own picks.

It saves three kinds of files. runner.js starts them in the background of a page (see there):

    assets/code.*.zip      app.py and every module that its pages use, with this folder's
    assets/kept.*.pkl.gz   the tables that the pages had to work out while the site was built, one file each
    assets/runner.*.json   where all of those are, with the versions of Python and pandas to load

The browser takes a table only once a page asks for it, so nobody downloads what they don't use.
"""

import gzip
import io
import json
import pickle
import sys
import zipfile
from pathlib import Path

import page_writer
import today_view
import tool_data
import writing
from writing import HERE, LIVE, ROOT, Site, named_by_content

FOLDERS = ("chart_tool", "search_box", "ticker_picker", "picture_reader", "flags")
NOT_KEPT = {"_bars", "_periods", "_bars_file", "_kept_bars", "_kept_news", "_live", "_small_table"}  # files and downloads, which a browser doesn't have
MOST = 40_000_000  # bytes of one table before it is packed


def name_of(module, function, key):
    """The same table has the same name here and in the browser."""
    return f"{module}.{function} {page_writer.hashed(key)}"


def _code():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as file:
        used = {Path(module.__file__).resolve() for module in list(sys.modules.values()) if getattr(module, "__file__", None)}
        ours = [path for path in used if path.suffix == ".py" and (path.parent == ROOT or path.parent == HERE) and path.name not in ("build.py", "engine.py")]
        others = [path for folder in FOLDERS for path in (ROOT / folder).rglob("*") if path.is_file()]
        for path in sorted({*ours, *others, ROOT / "app.py", HERE / "runner.py", HERE / "visits.py", HERE / "fonts" / "icons.txt"}):
            entry = zipfile.ZipInfo(str(path.relative_to(ROOT)))  # without a time, so that the same code gives the same file
            entry.compress_type = zipfile.ZIP_DEFLATED
            file.writestr(entry, path.read_bytes())
    return out.getvalue()


def _packed(value):
    data = pickle.dumps(value, protocol=5)
    return gzip.compress(data, 6, mtime=0) if len(data) <= MOST else None


def save_tables():
    """Every value in the caches of the page files, as {name: address}."""
    found = {}
    for (module, function), values in page_writer.kept_values().items():
        if function.split(".")[0] in NOT_KEPT:
            continue
        for key, value in values.items():
            try:
                data = _packed(value)
            except (pickle.PicklingError, AttributeError, TypeError):  # it holds code, so the browser makes it itself
                continue
            if data:
                found[name_of(module, function, key)] = named_by_content("kept.pkl.gz", data)
    return found


def save_all(python):
    """python has the addresses of the files of Python itself, Gives the address of the list of everything."""
    tables = save_tables()
    extra = {"snapshot": today_view.latest(), "news": tool_data._news()}
    return named_by_content("runner.json", json.dumps({
        "python": python, "code": named_by_content("code.zip", _code()), "tables": tables,
        "extra": {name: named_by_content("kept.pkl.gz", _packed(value)) for name, value in extra.items()},
        "modified": {name: tool_data.modified(name) for name in tool_data.SOURCES}, "today": str(tool_data._today()),
        "files": {str(path.relative_to(ROOT)): path.stat().st_mtime_ns for path in (ROOT / "data").rglob("*") if path.is_file()},  # the caches know a table by its file's age
        "base": Site.base, "root": Site.root, "country": Site.country.code, "live": LIVE, "follow": Site.follows, "stocks": sorted(Site.stocks), "symbols": sorted(Site.symbols), "pages": sorted(writing.PAGES), "places": writing.PLACES,
    }))



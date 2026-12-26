"""Makes a running app pick up new code after a deploy. No network.

Streamlit Cloud pulls new files without restarting the app. The files that app.py imports can stay in
memory in their old form, and so can app.py itself for as long as any visitor has the app open. New and
old code then get mixed, and pages fail until someone reboots the app.
"""

import os
import sys
import threading
from pathlib import Path

FOLDER = Path(__file__).resolve().parent

PARTS = ("chart_tool", "picture_reader", "search_box", "ticker_picker")

_lock = threading.Lock()
_seen = None


def forget_app():
    """Make Streamlit read app.py from disk on the next run. It has no public call for this."""
    from streamlit import runtime

    if runtime.exists():
        memory = getattr(runtime.get_instance(), "_script_cache", None)
        if memory is not None:
            memory.clear()


def _changes(folder, *endings):
    """When each file in a folder last changed. Every page asks this, and scandir answers ten times faster than glob."""
    try:
        with os.scandir(folder) as files:
            return {file.name: file.stat().st_mtime_ns for file in files if file.name.endswith(endings)}
    except FileNotFoundError:
        return {}


def forget_changed_modules(folder=FOLDER):
    """If any Python file here changed since the last call, unload them all so imports read the new ones."""
    global _seen
    files = {Path(name).stem: changed for name, changed in _changes(folder, ".py").items()}
    # chart_tool.py, picture_reader.py, search_box.py and ticker_picker.py read these when they are imported
    parts = {(part, name): changed for part in PARTS for name, changed in _changes(Path(folder) / part, ".js", ".css").items()}
    with _lock:
        if (files, parts) == _seen:
            return False
        for name in files:
            # app.py runs as the main script, and this file holds the record of what was seen.
            if name not in ("app", Path(__file__).stem):
                sys.modules.pop(name, None)
        _seen = files, parts
        return True

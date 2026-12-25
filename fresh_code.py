"""Makes a running app pick up new code after a deploy. No Streamlit and no network.

Streamlit Cloud pulls new files without restarting the app. app.py is read again on every visit, but
the files it imports can stay in memory in their old form. New and old code then get mixed, and the
page fails until someone reboots the app.
"""

import sys
import threading
from pathlib import Path

FOLDER = Path(__file__).resolve().parent

_lock = threading.Lock()
_seen = None


def forget_changed_modules(folder=FOLDER):
    """If any Python file here changed since the last call, unload them all so imports read the new ones."""
    global _seen
    files = {path.stem: path.stat().st_mtime_ns for path in Path(folder).glob("*.py")}
    # chart_tool.py and search_box.py read these when they are imported
    parts = {
        str(path): path.stat().st_mtime_ns for part in ("chart_tool", "search_box") for path in Path(folder).glob(f"{part}/*.*s")
    }
    with _lock:
        if (files, parts) == _seen:
            return False
        for name in files:
            # app.py runs as the main script, and this file holds the record of what was seen.
            if name not in ("app", Path(__file__).stem):
                sys.modules.pop(name, None)
        _seen = files, parts
        return True

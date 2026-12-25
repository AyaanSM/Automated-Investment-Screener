"""Makes a running app pick up new code after a deploy. No network.

Streamlit Cloud pulls new files without restarting the app. The files that app.py imports can stay in
memory in their old form, and so can app.py itself for as long as any visitor has the app open. New and
old code then get mixed, and pages fail until someone reboots the app.
"""

import sys
import threading
from pathlib import Path

FOLDER = Path(__file__).resolve().parent

_lock = threading.Lock()
_seen = None


def forget_app():
    """Make Streamlit read app.py from disk on the next run. It has no public call for this."""
    from streamlit import runtime

    if runtime.exists():
        memory = getattr(runtime.get_instance(), "_script_cache", None)
        if memory is not None:
            memory.clear()


def forget_changed_modules(folder=FOLDER):
    """If any Python file here changed since the last call, unload them all so imports read the new ones."""
    global _seen
    files = {path.stem: path.stat().st_mtime_ns for path in Path(folder).glob("*.py")}
    # chart_tool.py, picture_reader.py, search_box.py and ticker_picker.py read these when they are imported
    parts = {
        str(path): path.stat().st_mtime_ns for part in ("chart_tool", "picture_reader", "search_box", "ticker_picker") for path in Path(folder).glob(f"{part}/*.*s")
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

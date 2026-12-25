"""Reads the latest market snapshot. No Streamlit and no Yahoo.

GitHub takes a new snapshot about every minute while the market is open (see
.github/workflows/market-live.yml) and attaches it to the "market-data" release of the repository,
where the app can read it without a new deploy. A copy in data/ is saved after every close, for when
GitHub can't be reached and for running the app on your own computer.
"""

import gzip
import json
import urllib.request
from pathlib import Path

LOCAL_FILE = Path(__file__).resolve().parent / "data" / "market_today.json.gz"
REMOTE_FILE = "https://github.com/AyaanSM/Automated-Investment-Screener/releases/download/market-data/market_today.json.gz"
TIMEOUT = 6
REMOTE_INDIA = REMOTE_FILE.replace("market_today", "market_today_in")
LOCAL_OPTIONS = LOCAL_FILE.with_name("option_activity.json.gz")  # unusual options, which have their own unpack in option_activity.py
REMOTE_OPTIONS = REMOTE_FILE.replace("market_today", "option_activity")
NEEDED = {"taken", "marketTime", "state", "indexes", "sectors", "others", "stocks", "events"}


def unpack(raw):
    snapshot = json.loads(gzip.decompress(raw))
    if not NEEDED <= snapshot.keys() or not snapshot["stocks"]:
        raise ValueError("The market snapshot is incomplete")
    return snapshot


def pack(snapshot):
    # mtime=0 makes identical data give an identical file.
    return gzip.compress(json.dumps(snapshot, separators=(",", ":"), allow_nan=False).encode(), mtime=0)


def read_local(path=LOCAL_FILE, unpack=unpack):
    try:
        return unpack(Path(path).read_bytes())
    except (OSError, ValueError, EOFError):
        return None


def read_remote(url=REMOTE_FILE, unpack=unpack):
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as answer:
            return unpack(answer.read())
    except (OSError, ValueError, EOFError):  # URLError and timeouts are OSErrors
        return None


def newest(*snapshots):
    """The most recent of the snapshots that could be read, or None."""
    return max((s for s in snapshots if s), key=lambda s: s["taken"], default=None)

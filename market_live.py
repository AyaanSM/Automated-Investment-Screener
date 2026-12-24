"""Keeps one shared copy of the market, renewed about once a minute while somebody is looking.

No Streamlit here. All visitors read the same copy, so a hundred of them cause exactly as many requests to
Yahoo as one does: five a minute while the market is open, and none when nobody has the page open. The
requests run in the background, so no visitor waits for them.

If Yahoo refuses, it is left alone for a while and the snapshots that GitHub takes about every 15 minutes
are shown instead (see market_feed.py). Those also bring the headlines and the calendar.
"""

import threading
import time

import pandas as pd

import market_feed as feed
import market_today as market

EVERY = 60  # seconds between price updates while the market is open
EVERY_CLOSED = 30 * 60
FEED_EVERY = 120
LINES_EVERY = 300
PAUSES = (5 * 60, 15 * 60, 30 * 60)  # after one, two, and three or more refusals in a row


def pace(snapshot, now):
    """Seconds between updates. The clock says when trading can happen, and the snapshot whether it does."""
    now = market.as_new_york(now)
    minute = now.hour * 60 + now.minute
    if now.day_of_week > 4 or not 9 * 60 + 29 <= minute < 16 * 60 + 5:
        return EVERY_CLOSED
    # On a holiday or after an early close Yahoo doesn't report regular trading, so there's nothing to hurry for.
    started = snapshot and snapshot["state"] == "REGULAR" and market.session_date(snapshot) == now.date()
    return EVERY if started or minute < 9 * 60 + 45 else 10 * 60


def merge(base, quotes, lines):
    """The newest prices with the headlines and calendar of the last full snapshot."""
    if not quotes or quotes["taken"] <= base["taken"]:
        return base
    indexes = [item | {"line": (lines or {}).get(item["symbol"]) or []} for item in quotes["indexes"]]
    if not lines and market.session_date(base) == market.session_date(quotes):
        old = {item["symbol"]: item["line"] for item in base["indexes"]}
        indexes = [item | {"line": old.get(item["symbol"], [])} for item in indexes]
    # The small charts are renewed less often than the prices, so let them end at the price shown.
    indexes = [item | {"line": [*item["line"], round(item["price"], 2)] if item["line"] else []} for item in indexes]
    return base | quotes | {"indexes": indexes}


class LiveMarket:
    def __init__(self, fetch_quotes, fetch_lines, read_local=None, read_remote=None, clock=time.time):
        """fetch_quotes() gives the price part of a snapshot or None, fetch_lines() the small charts."""
        self._fetch_quotes, self._fetch_lines, self._clock = fetch_quotes, fetch_lines, clock
        self._read_local, self._read_remote = read_local or feed.read_local, read_remote or feed.read_remote
        self._busy = threading.Lock()
        self._base = self._quotes = self._lines = self._shown = None
        self._next_quotes = self._next_feed = self._next_lines = 0
        self._refusals = 0
        self.problem = ""  # why the last update failed, or empty

    def current(self):
        """The newest snapshot, or None. Starts an update in the background when one is due."""
        if self._shown is None:  # nothing to show yet, so this one time wait for the last saved snapshot
            with self._busy:
                if self._shown is None:
                    self._read_feed()
        if self._clock() >= min(self._next_quotes, self._next_feed) and self._busy.acquire(blocking=False):
            try:
                threading.Thread(target=self._update, daemon=True).start()
            except RuntimeError:  # no room for another thread
                self._busy.release()
        return self._shown

    def _update(self):
        try:
            self.update()
        finally:
            self._busy.release()

    def update(self):
        if self._clock() >= self._next_feed:
            self._read_feed()
        if self._clock() >= self._next_quotes and self._base:
            self._read_quotes()

    def _read_feed(self):
        self._next_feed = self._clock() + FEED_EVERY
        self._base = feed.newest(self._base, self._read_local(), self._read_remote())
        self._show()

    def _read_quotes(self):
        self._next_quotes = self._clock() + PAUSES[min(self._refusals, len(PAUSES) - 1)]  # in case this fails
        try:
            quotes = self._fetch_quotes()
        except Exception as exc:  # whatever goes wrong, the page has the last snapshot to show
            quotes, self.problem = None, f"{type(exc).__name__}: {exc}"[:120]
        if not quotes:
            self._refusals += 1
            print(f"No live prices, {self._refusals} times in a row. {self.problem}", flush=True)
            return
        self._refusals, self.problem = 0, ""
        same_day = self._quotes and market.session_date(self._quotes) == market.session_date(quotes)
        self._quotes = quotes
        now = self._clock()
        self._next_quotes = now + pace(quotes, pd.Timestamp(now, unit="s", tz="UTC"))
        if now >= self._next_lines or not same_day:
            self._next_lines = now + LINES_EVERY
            try:
                lines = self._fetch_lines()
                self._lines = lines if any(lines.values()) else None
            except Exception as exc:
                print(f"No day lines: {type(exc).__name__}", flush=True)
                self._lines = None
        self._show()

    def _show(self):
        self._shown = merge(self._base, self._quotes, self._lines) if self._base else None


def from_yahoo():
    """The live market fed by Yahoo. yfinance is only loaded once prices are fetched, as it is slow to start."""
    def quotes():
        import fetch_market
        return fetch_market.live_quotes()

    def lines():
        import fetch_market
        return fetch_market.fetch_day_lines(fetch_market.INDEXES)

    return LiveMarket(quotes, lines)

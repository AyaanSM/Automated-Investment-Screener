"""Keeps one copy of the newest market snapshot in memory, shared by all visitors. No Streamlit here.

The app never asks Yahoo for anything. Yahoo refuses shared cloud servers such as the one this app runs on
(tried on 2026-12-24: HTTP 401), and visitors shouldn't be able to use up a limit anyway. GitHub takes the
snapshots (see .github/workflows/market-live.yml), and this file fetches each new one in the background, so
no visitor waits for it and a hundred visitors cause as many downloads as one.
"""

import threading
import time

import pandas as pd

import countries
import market_feed as feed

EVERY = 20  # seconds between looks at GitHub during trading hours, where a new snapshot appears every minute
EVERY_CLOSED = 5 * 60


def pace(now, country=countries.US):
    """Seconds between looks. The clock alone decides, as a look on a holiday costs next to nothing."""
    now = countries.local(now, country)
    minute = now.hour * 60 + now.minute
    opens, closes = (moment.hour * 60 + moment.minute for moment in (country.opens, country.closes))
    trading = now.day_of_week < 5 and opens - 5 <= minute < closes + 15 + country.delay
    return EVERY if trading else EVERY_CLOSED


class LiveMarket:
    def __init__(self, read_local=None, read_remote=None, clock=time.time, country=countries.US):
        self._read_local, self._read_remote = read_local or feed.read_local, read_remote or feed.read_remote
        self._clock, self._country = clock, country
        self._busy = threading.Lock()
        self._shown = None
        self._next = 0

    def current(self):
        """The newest snapshot, or None. Starts a look in the background when one is due."""
        if self._shown is None:  # nothing to show yet, so this one time wait for it
            with self._busy:
                if self._shown is None:
                    self.update()
        elif self._clock() >= self._next and self._busy.acquire(blocking=False):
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
        now = self._clock()
        self._next = now + pace(pd.Timestamp(now, unit="s", tz="UTC"), self._country)
        self._shown = feed.newest(self._shown, self._read_local(), self._read_remote())

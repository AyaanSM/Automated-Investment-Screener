"""Keeps a downloaded thing in memory and renews it in the background, so that no visitor waits. No Streamlit.

    prices = background.Kept(download, every=3 * 3600)
    prices.current()     what was downloaded last, or None if nothing could be had yet

Only the very first call waits, and with start=, a function that reads a saved copy, not even that one does. A download
that fails returns None: the last good one stays, and the next try comes soon.
"""

import threading
import time

RETRY = 5 * 60  # seconds


class Kept:
    def __init__(self, download, every, start=None, retry=RETRY, clock=time.monotonic):
        self._download, self._every, self._retry, self._clock = download, every, retry, clock
        self._busy = threading.Lock()
        self._kept = start() if start else None
        self._next = float("-inf")

    def current(self):
        if self._kept is None:  # nothing to show yet, so this one time wait for it
            with self._busy:
                if self._kept is None:
                    self._renew()
        elif self._clock() >= self._next and self._busy.acquire(blocking=False):
            try:
                threading.Thread(target=self._renew_and_release, daemon=True).start()
            except RuntimeError:  # no room for another thread
                self._busy.release()
        return self._kept

    def _renew_and_release(self):
        try:
            self._renew()
        finally:
            self._busy.release()

    def _renew(self):
        self._next = self._clock() + self._retry
        found = self._download()
        if found is not None:
            self._kept, self._next = found, self._clock() + self._every

"""Keeps the app's memory low on a small free server. No Streamlit, no network and no file access.

Every visitor's page runs in a thread of its own. By default Linux gives each thread its own pool of memory and seldom
takes back what a pool no longer uses, so a few visitors at once can hold far more than the app needs. The settings belong
to the C library that the app's server uses. Where it is another one, such as on a Mac, nothing happens.
"""

import ctypes
import sys

import pyarrow

POOLS = 2
LARGE = 256 * 1024  # bytes
_POOL_SETTING, _LARGE_SETTING = -8, -3  # M_ARENA_MAX and M_MMAP_THRESHOLD in malloc.h


def _library():
    try:
        return ctypes.CDLL("libc.so.6") if sys.platform == "linux" else None
    except OSError:
        return None


def keep_low():
    """Let all threads use the same few pools, and hand every large table back to the system as soon as it is dropped.

    Call it once, as early as possible.
    """
    library = _library()
    if library:
        library.mallopt(_POOL_SETTING, POOLS)
        library.mallopt(_LARGE_SETTING, LARGE)
        pyarrow.set_memory_pool(pyarrow.system_memory_pool())  # its own pool would ignore both


def give_back():
    """Hand unused memory back to the system, for example after measuring every stock."""
    library = _library()
    if library:
        library.malloc_trim(0)

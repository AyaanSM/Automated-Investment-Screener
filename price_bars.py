"""Reads and writes the daily price bars behind the Charts page. No Streamlit and no Yahoo.

GitHub collects new bars after every close (see .github/workflows/price-bars.yml) and attaches the file to
the "market-data" release, replacing the last one, so that a new 5 MB file a day doesn't fill the repository's
history. The copy in data/ is only a starting point, for when GitHub can't be reached and for your own computer.

Prices are stored as whole cents, as the distance from the close, which makes the file a third of the size.
"""

import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

LOCAL_FILE = Path(__file__).resolve().parent / "data" / "price_bars.parquet"
REMOTE_FILE = "https://github.com/AyaanSM/Automated-Investment-Screener/releases/download/market-data/price_bars.parquet"
TIMEOUT = 15
MOST_BYTES = 40_000_000
COLUMNS = ["open", "high", "low", "close", "volume"]
ROWS_PER_GROUP = 50_000
VOLUME_DIGITS = 3


def _shorten(volume):
    """Volume to three significant digits, which is all a chart can show."""
    volume = volume.to_numpy(dtype=float)
    size = 10.0 ** (np.floor(np.log10(np.where(volume > 0, volume, 1))) - VOLUME_DIGITS + 1)
    return (np.round(volume / size) * size).astype("int64")


def pack(bars):
    """bars has one row per ticker and date, sorted, with prices in dollars."""
    cents = {name: (bars[name].astype(float) * 100).round().astype("int32") for name in COLUMNS[:4]}
    close = cents["close"]
    return pd.DataFrame({
        "ticker": bars["ticker"], "date": pd.to_datetime(bars["date"]).dt.date,
        "close": close.groupby(bars["ticker"]).diff().fillna(close).astype("int32"),
        **{name: cents[name] - close for name in ("open", "high", "low")}, "volume": _shorten(bars["volume"]),
    })


def unpack(packed):
    """One stock's bars, in dollars, indexed by date."""
    close = packed["close"].cumsum()
    out = pd.DataFrame({name: (packed[name] + close) / 100 for name in ("open", "high", "low")})
    out["close"], out["volume"] = close / 100, packed["volume"].astype(float)
    return out.set_index(pd.DatetimeIndex(pd.to_datetime(packed["date"]), name="date"))


def save(bars, path=LOCAL_FILE):
    temporary = Path(path).with_suffix(".tmp")
    pack(bars).to_parquet(temporary, index=False, compression="zstd", compression_level=19, row_group_size=ROWS_PER_GROUP)
    temporary.replace(path)


def read(path, ticker):
    return unpack(pd.read_parquet(path, filters=[("ticker", "==", ticker)]))


def download(url=REMOTE_FILE):
    """Path of a fresh copy from GitHub, or None if it can't be had or isn't a usable file."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as answer:
            content = answer.read(MOST_BYTES)
        with tempfile.NamedTemporaryFile(suffix=".parquet", delete=False) as file:
            file.write(content)
        last_day(file.name)
        return Path(file.name)
    except (OSError, ValueError, KeyError):  # URLError and timeouts are OSErrors, and a broken file is a ValueError
        return None


def last_day(path):
    return pd.to_datetime(pd.read_parquet(path, columns=["date"])["date"].max())


def newest():
    """The file with the latest bars, or None if there is no file at all."""
    files = [path for path in (LOCAL_FILE if LOCAL_FILE.exists() else None, download()) if path]
    return max(files, key=last_day, default=None)

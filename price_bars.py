"""Reads and writes the price bars behind the Charts page. No Streamlit and no Yahoo.

There are two files: ten years of daily bars, and 60 days of 15-minute bars, which is as far back as Yahoo goes.

GitHub collects new bars after every close (see .github/workflows/price-bars.yml) and attaches the files to
the "market-data" release, replacing the last ones, so that 35 MB of new files a day don't fill the repository's
history. The copy in data/ has only two years of daily bars. It is a starting point, for when GitHub can't be
reached and for your own computer, where fetch_bars.py replaces it with the full files.

Prices are stored as whole cents, as the distance from the close, which makes the file a third of the size.
"""

import logging
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

LOCAL_FILE = Path(__file__).resolve().parent / "data" / "price_bars.parquet"
LOCAL_INTRADAY = LOCAL_FILE.with_name("intraday_bars.parquet")
RELEASE = "https://github.com/AyaanSM/Automated-Investment-Screener/releases/download/market-data/"
NEW_YORK = "America/New_York"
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
    """bars has one row per ticker and date, sorted, with prices in dollars. Dates with a time of day keep it."""
    cents = {name: (bars[name].astype(float) * 100).round().astype("int32") for name in COLUMNS[:4]}
    close = cents["close"]
    dates = pd.to_datetime(bars["date"])
    return pd.DataFrame({
        "ticker": bars["ticker"], "date": dates.dt.date if dates.dt.tz is None else dates.dt.tz_convert("UTC").dt.as_unit("ms"),
        "close": close.groupby(bars["ticker"]).diff().fillna(close).astype("int32"),
        **{name: cents[name] - close for name in ("open", "high", "low")}, "volume": _shorten(bars["volume"]),
    })


def unpack(packed):
    """One stock's bars, in dollars, indexed by date, or by New York time for bars within the day."""
    close = packed["close"].cumsum()
    out = pd.DataFrame({name: (packed[name] + close) / 100 for name in ("open", "high", "low")})
    out["close"], out["volume"] = close / 100, packed["volume"].astype(float)
    dates = pd.DatetimeIndex(pd.to_datetime(packed["date"]), name="date")
    return out.set_index(dates if dates.tz is None else dates.tz_convert(NEW_YORK))


def save(bars, path=LOCAL_FILE):
    temporary = Path(path).with_suffix(".tmp")
    pack(bars).to_parquet(temporary, index=False, compression="zstd", compression_level=19, row_group_size=ROWS_PER_GROUP)
    temporary.replace(path)


def read(path, ticker):
    return unpack(pd.read_parquet(path, filters=[("ticker", "==", ticker)]))


def download(url):
    """Path of a fresh copy from GitHub, or None if it can't be had or isn't a usable file."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as answer:
            content = answer.read(MOST_BYTES)
        name = url.rsplit("/", 1)[-1]
        with tempfile.NamedTemporaryFile(prefix="offherd-", suffix=f"-{name}", delete=False) as file:
            file.write(content)
        try:
            last_day(file.name)
        except (OSError, ValueError, KeyError):
            Path(file.name).unlink()
            raise
        _tidy_up(name)
        return Path(file.name)
    except (OSError, ValueError, KeyError) as error:  # URLError and timeouts are OSErrors, and a broken file is a ValueError
        logging.getLogger(__name__).warning("Could not download %s: %r", url, error)
        return None


def _tidy_up(name):
    """Delete older downloads, which would fill the server's disk. The last one stays, as a visitor may be reading it."""
    files = sorted(Path(tempfile.gettempdir()).glob(f"offherd-*-{name}"), key=lambda path: path.stat().st_mtime_ns)
    for path in files[:-2]:
        path.unlink(missing_ok=True)


def last_day(path):
    return pd.to_datetime(pd.read_parquet(path, columns=["date"])["date"].max())


def newest(local, downloaded):
    """The file with the latest bars, or None if there is no file at all. downloaded is None if that failed."""
    files = [path for path in (downloaded, local if local.exists() else None) if path]
    # With the same last day, the larger file is the one that goes back further
    return max(files, key=lambda path: (last_day(path), path.stat().st_size), default=None)

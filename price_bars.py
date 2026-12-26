"""Reads and writes the price bars behind every price chart. No Streamlit and no Yahoo.

There are two files: daily bars as far back as Yahoo has them (Coca-Cola from 1962), and 60 days of 15-minute bars, which is
as far back as Yahoo goes. Both hold the core stocks, the funds and the markets. The 4,000 smaller companies are in PARTS
more files of each kind, and the app downloads one of those only when somebody opens a company in it.

GitHub collects new bars after every close (see .github/workflows/price-bars.yml) and attaches the files to
the "market-data" release, replacing the last ones, so that 80 MB of new files a day don't fill the repository's
history. data/price_start.parquet is a small copy with two years of daily bars, for when GitHub can't be reached.
On your own computer, fetch_bars.py writes the full files to data/, which git leaves out.

Prices are stored as whole numbers, as the distance from the close, which makes the file a third of the size. A unit is a
hundredth of a cent, because a share that has split many times is worth cents in its early years. Prices from $5 up are
rounded to the cent.
"""

import logging
import shutil
import tempfile
import urllib.request
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

LOCAL_FILE = Path(__file__).resolve().parent / "data" / "price_history.parquet"
STARTER = LOCAL_FILE.with_name("price_start.parquet")
LOCAL_INTRADAY = LOCAL_FILE.with_name("intraday_history.parquet")
LOCAL_STATEMENTS = LOCAL_FILE.with_name("statements_more.parquet")
PARTS = 10  # files for the companies outside the core, so that opening one of them downloads a tenth
RELEASE = "https://github.com/AyaanSM/Automated-Investment-Screener/releases/download/market-data/"
NEW_YORK = "America/New_York"
TIMEOUT = 15
UNIT = 0.0001
CENTS_FROM = 5  # dollars
COLUMNS = ["open", "high", "low", "close", "volume"]
ROWS_PER_GROUP = 50_000
VOLUME_DIGITS = 3


def _shorten(volume):
    """Volume to three significant digits, which is all a chart can show."""
    volume = volume.to_numpy(dtype=float)
    size = 10.0 ** (np.floor(np.log10(np.where(volume > 0, volume, 1))) - VOLUME_DIGITS + 1)
    return (np.round(volume / size) * size).astype("int64")


def _units(prices):
    prices = prices.astype(float)
    return (prices.round(2).where(prices >= CENTS_FROM, prices) / UNIT).round().astype("int64")


def part_of(path, ticker):
    """The file with a ticker from outside the core, such as price_history_more_3.parquet. path is the core's file."""
    return path.with_name(f"{path.stem}_more_{zlib.crc32(ticker.encode()) % PARTS}{path.suffix}")


def of_country(path, folder):
    """Another country's file beside the USA's, such as price_history_in.parquet for India. All of its companies are in one."""
    return path.with_name(f"{path.stem}_{folder}{path.suffix}")


def pack(bars):
    """bars has one row per ticker and date, sorted, with prices in dollars. Dates with a time of day keep it."""
    units = {name: _units(bars[name]) for name in COLUMNS[:4]}
    close = units["close"]
    dates = pd.to_datetime(bars["date"])
    return pd.DataFrame({
        "ticker": bars["ticker"], "date": dates.astype("date32[pyarrow]") if dates.dt.tz is None else dates.dt.tz_convert("UTC").dt.as_unit("ms"),
        "close": close.groupby(bars["ticker"]).diff().fillna(close).astype("int64"),
        **{name: units[name] - close for name in ("open", "high", "low")}, "volume": _shorten(bars["volume"]),
    })


def unpack(packed, zone=NEW_YORK):
    """One stock's bars, in its own currency, indexed by date, or by the market's own time for bars within the day."""
    close = packed["close"].cumsum()
    out = pd.DataFrame({name: (packed[name] + close) * UNIT for name in ("open", "high", "low")})
    out["close"], out["volume"] = close * UNIT, packed["volume"].astype(float)
    dates = pd.DatetimeIndex(pd.to_datetime(packed["date"]), name="date")
    return out.set_index(dates if dates.tz is None else dates.tz_convert(zone))


def save(bars, path=LOCAL_FILE):
    temporary = Path(path).with_suffix(".tmp")
    pack(bars).to_parquet(temporary, index=False, compression="zstd", compression_level=19, row_group_size=ROWS_PER_GROUP)
    temporary.replace(path)


def read(path, ticker, zone=NEW_YORK):
    return unpack(pd.read_parquet(path, filters=[("ticker", "==", ticker)]), zone)


def download(url):
    """Path of a fresh copy from GitHub, or None if it can't be had or isn't a usable file."""
    try:
        name = url.rsplit("/", 1)[-1]
        with urllib.request.urlopen(url, timeout=TIMEOUT) as answer, \
                tempfile.NamedTemporaryFile(prefix="offherd-", suffix=f"-{name}", delete=False) as file:
            shutil.copyfileobj(answer, file)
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


def downloaded(name):
    """The last download of a file that is still on the server's disk, or None. It outlives a deploy, which only empties the memory."""
    files = Path(tempfile.gettempdir()).glob(f"offherd-*-{name}")
    for path in sorted(files, key=lambda path: path.stat().st_mtime_ns, reverse=True):
        try:
            last_day(path)
            return path
        except (OSError, ValueError, KeyError):  # cut off halfway
            continue
    return None


def _tidy_up(name):
    """Delete older downloads, which would fill the server's disk. The last one stays, as a visitor may be reading it."""
    files = sorted(Path(tempfile.gettempdir()).glob(f"offherd-*-{name}"), key=lambda path: path.stat().st_mtime_ns)
    for path in files[:-2]:
        path.unlink(missing_ok=True)


def last_day(path):
    """Read from the file's own summary, as eight million dates would fill the server's memory. Statements have the
    last day of their period instead of a date."""
    about = parquet.ParquetFile(path).metadata
    column = about.schema.names.index("date" if "date" in about.schema.names else "periodEnd")
    return pd.Timestamp(max(about.row_group(n).column(column).statistics.max for n in range(about.num_row_groups)))


def newest(*paths):
    """The file with the latest bars, or None if none of them exists. A path may be None."""
    files = [path for path in paths if path and path.exists()]
    # With the same last day, the larger file is the one that goes back further
    return max(files, key=lambda path: (last_day(path), path.stat().st_size), default=None)

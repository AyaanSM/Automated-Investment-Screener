"""Which option contracts trade far more than usual, and how a few days of them are kept. No Streamlit and no network.

A contract counts as unusual when more of it traded in one day than were open before that day, which can't happen by the
same positions changing hands once. The rest of the rules drop trades that are rarely a view on a share:

- contracts that end the same day, which people trade in and out of for hours
- contracts far in the money, which mostly serve to collect dividends, to borrow or to exercise
- contracts of an index, most of which hedge large funds

Yahoo doesn't say whether a trade was bought or sold, so nothing here calls one bullish or bearish.
"""

import gzip
import json

import pandas as pd

MIN_VOLUME = 500  # contracts in a day, for 100 shares each
MIN_MONEY = 100_000  # dollars
DEEP = 0.05  # in the money by more than this share of the price
SHARES = 100  # per contract
MOST_ROWS = 2000  # kept for a day, the largest by money
DAYS_KEPT = 10
STOCK, FUND = "EQUITY", "ETF"  # as Yahoo writes them
CALL, PUT = "Call", "Put"
COLUMNS = ["symbol", "ticker", "kind", "strike", "ends", "volume", "open", "price", "time", "later"]
KEPT, PARTLY, CLOSED = "Mostly kept open", "Partly kept open", "Mostly closed"


# ---------------------------------------------------------------- the rules


def unusual(contracts, shares, day):
    """The unusual ones among contracts, largest first.

    contracts has COLUMNS without later, with time in seconds. shares maps a ticker to its {"type", "price"}. day is the
    trading day as text: contracts that last traded earlier still carry the volume of that earlier day.
    """
    table = contracts.drop_duplicates("symbol")
    traded = pd.to_datetime(table["time"], unit="s", utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    price = table["ticker"].map({ticker: share["price"] for ticker, share in shares.items() if share["type"] in (STOCK, FUND)})
    deep = (table["strike"] < price * (1 - DEEP)).where(table["kind"].eq(CALL), table["strike"] > price * (1 + DEEP))
    money = table["volume"] * table["price"] * SHARES
    # A missing number of open contracts isn't the same as none, so those rows can't be judged and price.notna() drops indexes
    good = (traded.eq(day) & price.notna() & ~deep & (table["ends"] > day) & (table["volume"] >= MIN_VOLUME)
            & (table["volume"] > table["open"]) & (money >= MIN_MONEY))
    return table[good].assign(money=money[good]).sort_values("money", ascending=False).head(MOST_ROWS).drop(columns="money").reset_index(drop=True)


def measure(session):
    """The rows of a saved day with everything the page shows."""
    table = pd.DataFrame(session["rows"], columns=COLUMNS)
    shares = session["shares"]
    for name in ("volume", "open", "price", "strike", "later"):
        table[name] = pd.to_numeric(table[name])
    part = lambda name: table["ticker"].map({ticker: share[name] for ticker, share in shares.items()})
    price = pd.to_numeric(part("price"))
    return table.assign(
        company=part("name"), type=part("type"), share=price, change=pd.to_numeric(part("change")),
        money=table["volume"] * table["price"] * SHARES,
        times=(table["volume"] / table["open"]).where(table["open"] > 0),
        away=table["strike"] / price - 1,
        days=(pd.to_datetime(table["ends"]) - pd.Timestamp(session["day"])).dt.days,
        after=[after(*row) for row in zip(table["volume"], table["open"], table["later"])],
    )


def after(volume, before, later):
    """What became of a day's trades, by how many contracts were open the next morning. Empty until that is known."""
    if pd.isna(later):
        return ""
    kept = (later - before) / volume
    return KEPT if kept >= 0.5 else PARTLY if kept > 0.1 else CLOSED


def by_ticker(table):
    """One row per stock, with the money in calls and in puts, largest first."""
    money = table.pivot_table(index="ticker", columns="kind", values="money", aggfunc="sum", fill_value=0).reindex(columns=[CALL, PUT], fill_value=0)
    first = table.drop_duplicates("ticker").set_index("ticker")[["company", "share", "change"]]
    found = first.join(money).join(table.groupby("ticker").agg(contracts=("symbol", "size"), volume=("volume", "sum")))
    return found.assign(money=found[CALL] + found[PUT]).sort_values("money", ascending=False)


# ---------------------------------------------------------------- the saved days


def add_day(sessions, session):
    """The days with this one added, newest first."""
    return sorted([*sessions, session], key=lambda day: day["day"], reverse=True)[:DAYS_KEPT]


def has_later(session):
    return any(row[COLUMNS.index("later")] is not None for row in session["rows"])


def add_later(session, opened):
    """The day with the contracts open the next morning, by symbol.

    Left alone while most numbers are the same as before, because then Yahoo hasn't renewed them yet.
    """
    rows = [dict(zip(COLUMNS, row)) for row in session["rows"]]
    known = [row for row in rows if opened.get(row["symbol"]) is not None]
    if not known or sum(opened[row["symbol"]] == row["open"] for row in known) > len(known) / 2:
        return session
    for row in known:
        row["later"] = opened[row["symbol"]]
    return session | {"rows": [[row[name] for name in COLUMNS] for row in rows]}


def pack(book):
    # mtime=0 makes identical data give an identical file.
    return gzip.compress(json.dumps(book, separators=(",", ":"), allow_nan=False).encode(), mtime=0)


def unpack(raw):
    book = json.loads(gzip.decompress(raw))
    if not {"taken", "sessions"} <= book.keys() or not book["sessions"]:
        raise ValueError("The option file is incomplete")
    return book


def unpack_held(raw):
    session = json.loads(gzip.decompress(raw))
    if not {"day", "shares", "rows"} <= session.keys():
        raise ValueError("The held day is incomplete")
    return session

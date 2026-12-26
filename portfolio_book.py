"""What a visitor owns: checking it, reading it from a CSV file, writing it back and pricing it.

No Streamlit, no network and no file access, so Stage 2 can import it as is.

A portfolio is a list of lots. A lot is one purchase, as a plain dict:
    {"ticker": "AAPL", "shares": 10.0, "cost": 150.0 or None, "date": "2024-03-15" or None}
cost is the price paid for one share. A custom holding is something BullKnight has no prices for, such as cash or a
house. It also has "name", "kind" and "price", which is the price the visitor typed and never moves by itself.

Files and saved portfolios come from visitors, so nothing in them is trusted: every value passes through clean_lots
or read_csv, sizes are limited, and what can't be used is reported and not dropped in silence.
"""

import csv
import datetime
import io
import math
import re

import pandas as pd

import countries

from portfolio_engine import SAME_COMPANY

KINDS = ("Stock", "Fund", "Bond", "Crypto", "Cash", "Real estate", "Other")
MOST_LOTS = 300
MOST_BYTES = 1_000_000
MOST_ROWS = 5_000
MOST_NAME = 60
LARGEST = 1e12  # more shares or dollars than this is a mistake
OLDEST = datetime.date(1950, 1, 1)

_TICKER = re.compile(r"[A-Z0-9][A-Z0-9.\-^=]{0,11}")
_INDIAN_TICKER = re.compile(r"[A-Z0-9][A-Z0-9&\-]{0,14}")
_NUMBER = re.compile(r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)?(?:\.\d+)?")
_DAY_FIRST = ("%d-%m-%Y", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%y")  # as Indian brokers write them
_DATE_STYLES = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y%m%d", "%Y/%m/%d", "%m-%d-%Y", "%b %d, %Y", "%d %b %Y", "%b-%d-%Y")

# Column names used by the large US brokers and by portfolio trackers, most telling first.
COLUMNS = {
    "ticker": ("ticker", "symbol", "tickersymbol", "securitysymbol", "stocksymbol", "symbolcusip"),
    "shares": ("quantity", "shares", "qty", "qtyquantity", "units", "numberofshares", "sharequantity", "currentquantity", "position"),
    "cost": (
        "costpershare", "costshare", "averagecostbasis", "avgcostbasis", "averagecost", "avgcost", "averageprice", "avgprice", "unitcost",
        "costprice", "purchaseprice", "pricepaid", "buyprice", "averagecostpershare", "costbasispershare", "costbasisshare", "cost",
    ),
    "total_cost": ("costbasistotal", "totalcostbasis", "totalcost", "costbasis", "bookvalue"),
    "date": ("purchasedate", "dateacquired", "acquired", "acquisitiondate", "opendate", "dateopened", "tradedate", "buydate", "datepurchased", "date"),
    "price": ("lastprice", "currentprice", "shareprice", "marketprice", "closeprice", "closingprice", "price", "last", "mark"),
    "name": ("name", "description", "company", "companyname", "securityname", "investmentname", "securitydescription", "security"),
    "kind": ("type", "kind", "assettype", "securitytype", "assetclass"),
}
CSV_HEADER = ["Ticker", "Name", "Quantity", "Cost per share", "Purchase date", "Last price", "Type"]


# ---------------------------------------------------------------- checking values

def amount(value):
    """A positive, sensible number, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if 0 < value <= LARGEST else None


def _day(value):
    """An ISO date that isn't in the future, or None."""
    try:
        day = datetime.date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return value if day and OLDEST <= day <= datetime.date.today() else None


def clean_ticker(value):
    """A ticker in this app's spelling (BRK.B becomes BRK-B), or None if it can't be one."""
    text, suffix = str(value).strip().upper(), countries.INDIA.suffix
    if text.endswith(suffix):  # an Indian one, as in M&M.NS
        return text if _INDIAN_TICKER.fullmatch(text[:-len(suffix)]) else None
    text = text.replace("/", "-").replace(".", "-")
    return SAME_COMPANY.get(text, text) if _TICKER.fullmatch(text) else None


def clean_name(value):
    return " ".join("".join(c if c.isprintable() else " " for c in str(value)).split())[:MOST_NAME]


def is_custom(lot):
    return "price" in lot


def clean_lots(value):
    """The usable lots in whatever the browser held."""
    lots = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("ticker"), str):
            continue
        ticker, shares = clean_ticker(item["ticker"]), amount(item.get("shares"))
        if not ticker or not shares:
            continue
        lot = {"ticker": ticker, "shares": shares, "cost": amount(item.get("cost")), "date": _day(item.get("date"))}
        if "price" in item:
            price = amount(item["price"])
            if not price:
                continue
            kind = item.get("kind")
            lot |= {"price": price, "name": clean_name(item.get("name") or ticker), "kind": kind if kind in KINDS else "Other"}
        lots.append(lot)
    return lots[:MOST_LOTS]


def lots_from_rows(rows, prices, total):
    """Turn rows of portfolio_engine.parse_holdings into (lots, problems).

    Dollars become shares at today's price. Percentages, and plain names shared equally, become shares of a
    portfolio worth total dollars.
    """
    rows, problems = rows.copy(), []
    if rows.empty:
        return [], problems
    if rows["amount"].isna().all():
        rows = rows.drop_duplicates("ticker")
        rows = rows.assign(amount=100 / len(rows), unit="percent")
    stated = rows.loc[rows["unit"].eq("percent"), "amount"].sum()
    lots = []
    for row in rows.itertuples():
        price = prices.get(row.ticker)
        if pd.isna(row.amount):
            problems.append((row.ticker, "no amount given"))
        elif row.unit == "shares":
            lots.append({"ticker": row.ticker, "shares": row.amount, "cost": None if pd.isna(row.cost) else row.cost, "date": None})
        elif price is None or pd.isna(price):
            problems.append((row.ticker, "no price"))
        else:
            dollars = row.amount if row.unit == "dollars" else row.amount / stated * total
            lots.append({"ticker": row.ticker, "shares": round(dollars / price, 4), "cost": None, "date": None})
    return clean_lots(lots), problems


# ---------------------------------------------------------------- CSV files

class UnreadableFile(ValueError):
    """The file can't be used. The message is written for the visitor."""


def _decode(raw):
    if len(raw) > MOST_BYTES:
        raise UnreadableFile("This file is larger than 1 MB. A list of holdings should be much smaller.")
    if raw.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise UnreadableFile("This is an Excel file. Open it, choose Save as, pick CSV, and upload that.")
    if raw.startswith(b"%PDF"):
        raise UnreadableFile("This is a PDF. Look for a Download or Export button that gives a CSV file.")
    codes = ("utf-16",) if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "cp1252")
    for code in codes:
        try:
            text = raw.decode(code)
        except UnicodeDecodeError:
            continue
        if "\x00" not in text:
            return text
    raise UnreadableFile("This doesn't look like a CSV file.")


def _table(text):
    """The file's cells. The separator is the one that splits the most lines into the most columns."""
    lines = text.splitlines()[:50]
    separator = max(",;\t|", key=lambda mark: sum(line.count(mark) for line in lines))
    rows = []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=separator):
            if any(cell.strip() for cell in row):
                rows.append([cell.strip() for cell in row])
            if len(rows) > MOST_ROWS:
                raise UnreadableFile(f"This file has more than {MOST_ROWS:,} lines. Upload only your holdings.")
    except csv.Error:
        raise UnreadableFile("This doesn't look like a CSV file.") from None
    return rows


def _find_columns(row):
    """Maps each known field to its column in a header row."""
    names = [re.sub(r"[^a-z]", "", cell.lower()) for cell in row]
    return {field: next(names.index(name) for name in options if name in names) for field, options in COLUMNS.items() if set(options) & set(names)}


def read_number(text):
    """(number, readable). An empty cell or a dash gives (None, True). Brackets mean a negative number."""
    text = text.strip().strip("'\"").replace("$", "").replace("USD", "").replace("₹", "").replace("INR", "").removeprefix("Rs.").replace(" ", "").replace("\u2212", "-").removeprefix("+")
    if text.lower() in ("", "-", "--", "n/a", "na", "nan"):
        return None, True
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    sign, digits = (-1, text[1:]) if text.startswith("-") else (1, text)
    if not digits or not _NUMBER.fullmatch(digits):
        return None, False
    return sign * float(digits.replace(",", "")), True


def read_date(text, day_first=False):
    """An ISO date, or None. 03/04/2024 is March 4, the US order, unless the day comes first."""
    text = text.strip().split("T")[0]
    for part in dict.fromkeys((text, text.split(" ")[0])):  # the second drops a time of day
        for style in (*(_DAY_FIRST if day_first else ()), *_DATE_STYLES):
            try:
                return _day(datetime.datetime.strptime(part, style).date().isoformat())
            except ValueError:
                continue
    return None


def read_csv(raw, known, day_first=False):
    """Read a broker's export or our own template.

    raw is the file's bytes and known holds every ticker with prices. Returns (lots, problems, notes). problems lists
    (what, reason) for lines left out, and notes are sentences about what was changed. A holding without prices
    here becomes a custom one if the file gives its price. Raises UnreadableFile if there is nothing to read.
    """
    rows = _table(_decode(raw))
    # Brokers put the account's name and the date above the header.
    header, columns = next(
        ((at, found) for at, row in enumerate(rows[:40]) if {"ticker", "shares"} <= (found := _find_columns(row)).keys()), (None, None),
    )
    if columns is None:
        first = rows[0] if rows else []
        if len(first) < 2 or not clean_ticker(first[0]) or not read_number(first[1])[0]:
            raise UnreadableFile("There is no column named Ticker or Symbol next to one named Quantity or Shares. Our template shows what works.")
        header, columns = -1, {"ticker": 0, "shares": 1, "cost": 2, "date": 3}

    lots, problems, renamed, custom, undated = [], [], set(), {}, set()
    for row in rows[header + 1:]:
        cell = lambda field: row[columns[field]] if columns.get(field, len(row)) < len(row) else ""
        written, (shares, readable) = cell("ticker")[:MOST_NAME], read_number(cell("shares"))
        if not written or _find_columns(row).keys() >= {"ticker", "shares"}:  # a total, a footnote or a second header
            continue
        ticker = clean_ticker(written)
        if (indian := f"{written.strip().upper()}{countries.INDIA.suffix}") in known:
            ticker = indian
        if shares is None and readable:
            problems.append((written, "no quantity" if ticker in known else "no quantity, such as cash or a total"))
            continue
        if not readable or not amount(abs(shares)):
            problems.append((written, "the quantity is zero" if shares == 0 else "the quantity can't be read"))
            continue
        if shares < 0:
            problems.append((written, "a short position, which isn't supported"))
            continue
        if ticker is None:
            problems.append((written, "not a stock or fund ticker"))
            continue

        cost = read_number(cell("cost"))[0]
        if cost is None and (total := read_number(cell("total_cost"))[0]):
            cost = round(total / shares, 4)
        lot = {"ticker": ticker, "shares": shares, "cost": cost, "date": read_date(cell("date"), day_first)}
        if cell("date") and not lot["date"]:
            undated.add(ticker)
        if ticker not in known:
            price = amount(read_number(cell("price"))[0])
            if not price:
                problems.append((written, "not in our data"))
                continue
            kind = next((kind for kind in KINDS if kind.lower() == cell("kind").lower()), "Other")
            # Several lots of one thing share one price
            custom.setdefault(ticker, {"price": price, "name": clean_name(cell("name") or ticker), "kind": kind})
            lot |= custom[ticker]
        elif ticker != indian and ticker != written.upper().replace(".", "-").replace("/", "-"):
            renamed.add(f"{written.upper()} as {ticker}")
        lots.append(lot)

    left_out = max(len(lots) - MOST_LOTS, 0)
    lots = clean_lots(lots)
    notes = []
    if custom:
        notes.append(f"We have no prices for {_listed(custom)}, so {'it was' if len(custom) == 1 else 'they were'} added as custom, at the price in your file.")
    if renamed:
        notes.append(f"Counted {_listed(renamed)}, the same company's other kind of share.")
    if undated:
        notes.append(f"The purchase date of {_listed(undated)} couldn't be read, so it was left empty.")
    if left_out:
        notes.append(f"Only the first {MOST_LOTS} lines were kept, and {left_out} more were left out.")
    if not lots and not problems:
        raise UnreadableFile("There are no holdings in this file.")
    return lots, problems, notes


def _listed(names, most=6):
    names = sorted(names)
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _safe_cell(text):
    """Spreadsheets run a cell that starts with one of these as a formula."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def write_csv(lots, names, prices):
    """The portfolio as a file that read_csv, and any spreadsheet, can open."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    for lot in lots:
        price = lot["price"] if is_custom(lot) else prices.get(lot["ticker"])
        writer.writerow([
            lot["ticker"], _safe_cell(lot["name"] if is_custom(lot) else str(names.get(lot["ticker"], ""))), f"{lot['shares']:.10g}",
            "" if lot["cost"] is None else f"{lot['cost']:.10g}", lot["date"] or "",
            "" if price is None or pd.isna(price) else f"{price:.10g}", lot["kind"] if is_custom(lot) else "",
        ])
    return out.getvalue().encode()


# ---------------------------------------------------------------- pricing

def as_rows(lots):
    """The lots as portfolio_engine.py takes them: ticker, amount, unit and cost."""
    return pd.DataFrame(
        [(lot["ticker"], lot["shares"], "shares", math.nan if lot["cost"] is None else lot["cost"]) for lot in lots],
        columns=["ticker", "amount", "unit", "cost"],
    )


def with_custom(lots, quotes, names):
    """(quotes, names) with the custom holdings added. Their price is the visitor's, so they have no change today."""
    own = {lot["ticker"]: lot for lot in lots if is_custom(lot)}
    if not own:
        return quotes, names
    prices = pd.DataFrame({"price": {t: lot["price"] for t, lot in own.items()}, "change": math.nan})
    return pd.concat([quotes[~quotes.index.isin(prices.index)], prices]), {**names, **{t: lot["name"] for t, lot in own.items()}}


def positions(lots, quotes):
    """One row per ticker, largest first: shares, cost, price, change, value, dayGain, gain, gainShare and weight.

    cost and the total gain cover only the lots whose cost is known, and partlyPaid says whether some aren't.
    Tickers without a price are left out.
    """
    rows = as_rows(lots)
    rows = rows.assign(price=rows["ticker"].map(quotes["price"]), change=rows["ticker"].map(quotes["change"])).dropna(subset="price")
    rows["value"] = rows["amount"] * rows["price"]
    paid = rows["cost"].notna()
    rows["spent"], rows["paidShares"], rows["paidValue"] = rows["amount"] * rows["cost"], rows["amount"].where(paid), rows["value"].where(paid)
    out = rows.groupby("ticker", sort=False).agg(
        shares=("amount", "sum"), price=("price", "first"), change=("change", "first"), value=("value", "sum"),
        spent=("spent", lambda part: part.sum(min_count=1)), paidShares=("paidShares", "sum"), paidValue=("paidValue", "sum"),
    )
    out["cost"] = out["spent"] / out["paidShares"].where(out["paidShares"] > 0)
    out["dayGain"] = out["value"] - out["value"] / (1 + out["change"])
    out["gain"] = out["paidValue"] - out["spent"]
    out["gainShare"] = out["gain"] / out["spent"]
    out["partlyPaid"] = (out["paidShares"] > 0) & (out["paidShares"] < out["shares"] * (1 - 1e-9))
    out["weight"] = out["value"] / out["value"].sum()
    return out.sort_values("value", ascending=False, kind="stable")


def against_index(lots, closes, index, start=None):
    """What each holding earned, and what the same money would have earned in an index over the same days.

    closes maps a ticker to its daily closes, adjusted for splits and dividends, and index is the same for the fund or index
    compared with. Without start, each lot counts from the day it was bought, for the money it cost, and lots without a cost
    or a date are left out. With start, every lot counts from that day, or from its purchase if that is known and later.

    Returns one row per ticker, the most helpful first: money, gain, indexGain, change, indexChange, effect and late, plus
    lots, the number of purchases counted. effect is in shares of all the money, and the effects add up to the difference
    between the whole portfolio and the index. late says that the first price is from after start, so fewer days count.
    """
    rows = []
    for lot in lots:
        prices, bought = closes.get(lot["ticker"]), pd.Timestamp(lot["date"]) if lot["date"] else None
        if is_custom(lot) or prices is None or not len(prices) or (start is None and (bought is None or not lot["cost"])):
            continue
        day = bought if start is None or (bought is not None and bought > start) else start
        after = prices[prices.index >= day]
        if len(after) < 2:
            continue
        late = after.index[0] > day + pd.Timedelta(days=7)
        if late and start is None:  # the purchase date is from before the first price on file
            continue
        other = index[(index.index >= after.index[0] if late else index.index >= day) & (index.index <= after.index[-1])]
        if len(other) < 2 or other.index[0] > day + pd.Timedelta(days=7) and not late:
            continue
        money = lot["shares"] * (lot["cost"] if start is None else after.iloc[0])
        rows.append((lot["ticker"], money, money * (after.iloc[-1] / after.iloc[0] - 1), money * (other.iloc[-1] / other.iloc[0] - 1), late, 1))
    table = pd.DataFrame(rows, columns=["ticker", "money", "gain", "indexGain", "late", "lots"])
    table = table.groupby("ticker", sort=False).agg({"money": "sum", "gain": "sum", "indexGain": "sum", "late": "any", "lots": "sum"})
    table["change"], table["indexChange"] = table["gain"] / table["money"], table["indexGain"] / table["money"]
    table["effect"] = (table["gain"] - table["indexGain"]) / table["money"].sum()
    return table.sort_values("effect", ascending=False, kind="stable")


def against_market(lots, closes, market):
    """What the dated lots returned, and what the same money in the market would have. Returns (yours, theirs, lots counted), or None."""
    table = against_index(lots, closes, market)
    if table.empty:
        return None
    money = table["money"].sum()
    return table["gain"].sum() / money, table["indexGain"].sum() / money, int(table["lots"].sum())


def value_over_time(lots, closes):
    """What today's shares were worth on each past day, from the day that all of them had a price."""
    shares = as_rows([lot for lot in lots if not is_custom(lot)]).groupby("ticker")["amount"].sum()
    held = {ticker: closes[ticker] for ticker in shares.index if ticker in closes and len(closes[ticker])}
    if not held:
        return pd.Series(dtype=float)
    # Funds that price once a day can miss a day that stocks have
    table = pd.DataFrame(held).sort_index().ffill(limit=5).dropna()
    return table @ shares[table.columns]

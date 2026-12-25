"""Insider trades and large owners. No Streamlit, no network and no file access.

Only open-market buys and sales count as insider trades. Shares received as pay, gifts and option
exercises are left out, because they say little about what the insider thinks of the price.
"""

import re

import pandas as pd

TRADE_COLUMNS = ["ticker", "date", "insider", "position", "kind", "shares", "price", "value"]
HOLDER_COLUMNS = ["ticker", "holder", "reported", "share", "value", "change"]
BUY, SELL = "Buy", "Sale"
KEEP_DAYS = 180
_TRADE = re.compile(r"(Purchase|Sale) at price ([\d.,]+)")


def tidy_name(name):
    """SMITH JOHN A as Smith John A. The source lists surnames first."""
    return " ".join(word.capitalize() if word.isupper() and len(word) > 2 and "." not in word[:-1] else word for word in str(name).split())


def tidy_trades(ticker, raw, today):
    """Open-market trades of the past KEEP_DAYS from the provider's table of insider transactions."""
    since = pd.Timestamp(today) - pd.Timedelta(days=KEEP_DAYS)
    rows = []
    for trade in (raw if raw is not None else pd.DataFrame()).to_dict("records"):
        found = _TRADE.match(str(trade.get("Text") or ""))
        date = pd.to_datetime(trade.get("Start Date"), errors="coerce")
        if not found or pd.isna(date) or date < since or not trade.get("Value", 0) > 0:
            continue
        rows.append({
            "ticker": ticker, "date": f"{date:%Y-%m-%d}", "insider": tidy_name(trade["Insider"]),
            "position": trade.get("Position") or "", "kind": BUY if found[1] == "Purchase" else SELL,
            "shares": trade.get("Shares"), "price": float(found[2].rstrip(".").replace(",", "")),
            "value": trade["Value"],
        })
    return rows


def tidy_holders(ticker, raw):
    """The largest institutions. share is the part of the company owned, change is since last quarter."""
    return [
        {
            "ticker": ticker, "holder": " ".join(str(row["Holder"]).split()),
            "reported": f"{pd.Timestamp(row['Date Reported']):%Y-%m-%d}", "share": row.get("pctHeld"),
            "value": row.get("Value"), "change": row.get("pctChange"),
        }
        for row in (raw if raw is not None else pd.DataFrame()).to_dict("records")
        if row.get("Holder") and pd.notna(row.get("Date Reported"))
    ]


def insider_summary(trades, since):
    """Per ticker: number of different buyers and sellers, dollars bought and sold, since the date."""
    recent = trades[trades["date"] >= f"{pd.Timestamp(since):%Y-%m-%d}"]
    out = pd.DataFrame(index=pd.Index(sorted(recent["ticker"].unique()), name="ticker"))
    for kind, who, amount in ((BUY, "insiderBuyers", "insiderBought"), (SELL, "insiderSellers", "insiderSold")):
        side = recent[recent["kind"] == kind].groupby("ticker")
        out[who] = side["insider"].nunique()
        out[amount] = side["value"].sum()
    return out.fillna(0.0)


def institution_changes(holders, least=5):
    """Per ticker: how many of the listed institutions added to their stake, and how many cut it.

    Tickers with fewer than `least` listed institutions are left out.
    """
    known = holders.dropna(subset=["change"])
    grouped = known.groupby("ticker")["change"]
    out = pd.DataFrame({
        "institutionsAdding": grouped.apply(lambda changes: int(changes.gt(0.01).sum())),
        "institutionsCutting": grouped.apply(lambda changes: int(changes.lt(-0.01).sum())),
    })
    return out[grouped.size() >= least]


def find_owner(holders, text):
    """Stakes whose owner's name contains every word of the text, largest first."""
    match = pd.Series(True, index=holders.index)
    for word in re.findall(r"\w+", text.lower()):
        match &= holders["holder"].str.lower().str.contains(word, regex=False)
    return holders[match].sort_values("value", ascending=False)

"""What well-known investors own, and what they bought and sold in their latest quarter.

Pure logic: no Streamlit, no network, no file access. fetch_smart_money.py downloads the reports this works on.

US investors with $100 million or more in US stocks send the SEC a list of them (Form 13F) within 45 days of each
quarter's end. The list has shares and options on them. It has no short positions, no cash, no bonds and few foreign
stocks, so it is not everything an investor owns.
"""

import numpy as np
import pandas as pd

import institution_history as history

HOLDING_COLUMNS = ["investor", "ticker", "name", "kind", "shares", "value", "sharesBefore", "valueBefore", "weight"]
MOVE_COLUMNS = ["investor", "quarter", "ticker", "name", "shares", "sharesBefore", "amount", "weight"]
STOCK, PUT, CALL = "", "put", "call"
KEPT, KEPT_SOLD = 400, 100  # holdings per investor in the file, the largest first
KEPT_MOVES = 150  # changes per investor and quarter in the file, the largest first
SAME_COMPANY = {"GOOG": "GOOGL"}  # two kinds of share with nearly the same price, of which the app has one
SAME = 0.005  # a change in shares smaller than this is none
MOST_CHANGE = 10  # ten times as many shares more
PICKY = 150  # an investor with more stocks than this isn't choosing single companies, so the shared lists leave them out
BIG_BET = 0.05
NEW, ADDED, HELD, TRIMMED, SOLD = "New", "Increased", "Unchanged", "Reduced", "Sold out"
COUNTS = {"new": NEW, "added": ADDED, "trimmed": TRIMMED, "out": SOLD}  # columns with the number of stocks each happened to
QUARTER_COLUMNS = ["investor", "quarter", "filed", "value", "positions", *COUNTS]


def in_dollars(lines, closes):
    """The lines of one report with values in dollars. Some still report thousands, which their prices give away.

    closes maps a ticker to its price that day. lines has ticker, shares and value."""
    price = lines["value"] / lines["shares"]
    ratio = (price / lines["ticker"].map(closes).astype(float)).where(lambda r: r > 0).dropna()
    thousands = len(ratio) > 0 and abs(np.log(ratio.median() * history.THOUSANDS)) < np.log(3)
    return lines.assign(value=lines["value"] * (history.THOUSANDS if thousands else 1))


def settle(lines, closes):
    """Every investor's lines, in dollars and in today's shares, without the slips in single reports.

    lines also has investor, period and cusip. closes maps a period to {ticker: price}, in today's shares."""
    lines = pd.concat([in_dollars(part, closes[period]) for (_, period), part in lines.groupby(["investor", "period"], sort=False)], ignore_index=True)
    price = (lines["value"] / lines["shares"]).where(lambda p: p > 0)
    same = [lines["cusip"], lines["period"]]
    # The price most reports agree on. Alone, a report can only be checked against the stock's own price.
    usual = price.groupby(same).transform("median").where(price.groupby(same).transform("count") >= history.FEW_REPORTS)
    close = pd.Series([closes[period].get(ticker, np.nan) for period, ticker in zip(lines["period"], lines["ticker"])], index=lines.index, dtype=float)
    splits = pd.Series([history.split_since(then, now) for then, now in zip(usual.fillna(price), close)], index=lines.index, dtype=float)
    other = usual.notna() & close.notna() & splits.isna()  # a symbol that has gone to another company since
    splits = splits.fillna(1.0)
    expected = usual.fillna(close * splits)
    # A price far from everybody else's comes from a wrong number of shares far more often than from a wrong value
    wrong = np.abs(np.log(price / expected)) > np.log(np.where(usual.notna(), history.SAME_PRICE, 2 * history.SAME_PRICE))  # a spin-off moves the close
    shares = lines["shares"].where(~wrong, lines["value"] / expected)
    return lines.assign(shares=(shares * splits).round(), ticker=lines["ticker"].mask(other, ""))


def beside(now, before):
    """One investor's holdings now, with those of the quarter before beside them. Both have ticker, cusip, name, kind,
    shares and value. A stock that was sold out has 0 shares now. Before the first report, nothing is known (NaN)."""
    def added_up(lines):
        lines = lines.assign(id=lines["ticker"].where(lines["ticker"].ne(""), lines["cusip"]))
        return lines.groupby(["id", "kind"]).agg(ticker=("ticker", "first"), name=("name", "first"), shares=("shares", "sum"), value=("value", "sum"))

    new = added_up(now)
    if before is None:
        out = new.assign(sharesBefore=np.nan, valueBefore=np.nan)
    else:
        old = added_up(before)
        out = new.join(old[["shares", "value"]].add_suffix("Before"), how="outer")
        for column in ("ticker", "name"):
            out[column] = out[column].fillna(old[column])
        out[["shares", "value", "sharesBefore", "valueBefore"]] = out[["shares", "value", "sharesBefore", "valueBefore"]].fillna(0)
    out = out.reset_index("kind")
    stocks = out["kind"].eq(STOCK)
    return out.assign(weight=(out["value"] / out.loc[stocks, "value"].sum()).where(stocks)).reset_index(drop=True)


def compare(now, before):
    """beside(), with only the largest holdings and the largest that were sold out."""
    out = beside(now, before)
    held = out[out["shares"] > 0].nlargest(KEPT, "value")
    sold = out[~(out["shares"] > 0)].nlargest(KEPT_SOLD, "valueBefore")
    return pd.concat([held, sold]).reset_index(drop=True)


def moves(now, before):
    """(the largest changes in one quarter, how many stocks each thing happened to). Options are left out.

    amount is what the shares that came or went were worth at the end of the quarter, or before it for a stock that was sold out."""
    out = beside(now, before)
    out = out[out["kind"].eq(STOCK)]
    did = action(out)
    counts = {name: int(did.eq(what).sum()) for name, what in COUNTS.items()}
    price = (out["value"] / out["shares"]).where(out["shares"] > 0, out["valueBefore"] / out["sharesBefore"])
    out = out.assign(amount=(out["shares"] - out["sharesBefore"]).abs() * price)[did.isin(COUNTS.values())]
    return out.nlargest(KEPT_MOVES, "amount").reset_index(drop=True), counts


def action(table):
    """What happened to each holding since the quarter before, in one word."""
    now, before = table["shares"], table["sharesBefore"]
    change = now / before - 1
    picks = np.select([before.isna(), now.eq(0), before.eq(0), change > SAME, change < -SAME], ["", SOLD, NEW, ADDED, TRIMMED], HELD)
    return pd.Series(picks, index=table.index, dtype=object)


def change(table):
    """The change in the number of shares, as a fraction. Empty for new holdings, for those that stayed the same, and
    for a stake that was next to nothing before, where the percentage would say nothing."""
    moved = (table["shares"] / table["sharesBefore"] - 1).where(table["sharesBefore"] > 0)
    return moved.where((moved.abs() > SAME) & (moved <= MOST_CHANGE))


def latest(quarters):
    """Each investor's newest quarter, one row per investor."""
    return quarters.sort_values("quarter").drop_duplicates("investor", keep="last").set_index("investor")


def comparable(quarters):
    """The investors behind the shared lists: those who reported on the newest quarter and choose single companies."""
    last = latest(quarters)
    return last.index[last["quarter"].eq(last["quarter"].max()) & last["positions"].le(PICKY)]


def shared(holdings, investors):
    """One row per stock: how many of these investors own it and what they did with it."""
    table = holdings[holdings["investor"].isin(investors) & holdings["kind"].eq(STOCK) & holdings["ticker"].ne("")]
    did = action(table)
    names = table.assign(owner=table["investor"].where(table["shares"] > 0), bet=table["weight"].ge(BIG_BET),
                         new=did.eq(NEW), bought=did.isin([NEW, ADDED]), sold=did.isin([TRIMMED, SOLD]), out=did.eq(SOLD))
    out = names.groupby("ticker").agg(owners=("owner", "nunique"), new=("new", "sum"), bought=("bought", "sum"), sold=("sold", "sum"),
                                      out=("out", "sum"), bets=("bet", "sum"), value=("value", "sum"), weight=("weight", "max"))
    return out.assign(net=out["bought"] - out["sold"])


# A list of stocks: its title, what it says, the column that ranks it and the fewest investors that count
SCREENS = {
    "owned": ("Most owned", "Stocks that the most of these investors own.", "owners", 2),
    "bought": ("Most bought", "More of them bought than sold last quarter, counting new and larger stakes.", "net", 2),
    "new": ("New stakes", "Stocks that several of them bought for the first time last quarter.", "new", 2),
    "bets": ("Biggest bets", "Stocks that make up 5% or more of an investor's reported stocks.", "bets", 2),
    "sold": ("Most sold", "More of them sold than bought last quarter.", "net", 2),
}


def screen(table, key, most=50):
    """The stocks of one list, best first."""
    _, _, column, least = SCREENS[key]
    ranked = table.assign(rank=-table[column] if key == "sold" else table[column])
    ranked = ranked[ranked["rank"] >= least]
    return ranked.sort_values(["rank", "owners", "value"], ascending=False).head(most).drop(columns="rank")


def owners_of(holdings, ticker):
    """Which of the investors own a stock, the largest stake first."""
    found = holdings[holdings["ticker"].eq(ticker) & holdings["kind"].eq(STOCK) & (holdings["shares"] > 0)]
    return found.assign(action=action(found), change=change(found)).sort_values("value", ascending=False)

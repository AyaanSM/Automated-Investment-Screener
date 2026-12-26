"""What stands out about one stock: its price against its own past, what moved in the latest quarter, and who owns it.

Pure logic: no Streamlit, no network, no file access.

"Usual" is the middle value, not the average, because one odd year (a P/E of 150 after a bad one) would pull an average
far away from what was normal. A stock and its competitors are measured from the same statements in the same way.
None of these comparisons has been tested for predicting returns. A low price often has a reason.
"""

from typing import NamedTuple

import numpy as np
import pandas as pd

import company_ratios
import fundamentals
import ownership_engine as ownership
import statement_tables as tables
import stock_facts as facts
from statements import QUARTER, YEAR

PAST_YEARS = 5
FEWEST_MONTHS, FEWEST_YEARS = 24, 3  # less than this has no "usual"
FEWEST_RIVALS = 3
ABOUT_THE_SAME = 0.10  # of the usual value
SAME_MARGIN = 0.01  # for figures in percent, one point
LOWER, HIGHER = "lower", "higher"  # which side is better for a buyer
COMPARED = {  # by the names in fundamentals.MEASURES
    "pe": LOWER, "evEbitda": LOWER, "ps": LOWER, "pb": LOWER,
    "operatingMargin": HIGHER, "roe": HIGHER, "roce": HIGHER, "debtToEquity": LOWER, "dividendYield": HIGHER,
}
PRICED = ("pe", "evEbitda", "ps", "pb")
NEAR_QUARTER, NEAR_HALF, NEAR_YEAR = (70, 115), (165, 200), (340, 390)  # days between two reports that count as a quarter, half a year or a year apart
NOT_FOR_SUMMARY = "book value"  # the price has a box of its own there, so this comes after the other points
FARTHEST = 10  # a change or a margin over 1,000% only says that the figure behind it was close to zero
CORPORATION = "Institution- Corporation"  # Yahoo's word for an owner that isn't a person
ONE_HOLDING = 0.05
SAME_OWNERS = 0.15  # further apart, Yahoo and the SEC's reports count something else, such as a parent company
ONE_QUARTER = 95  # days
SMALLEST = 0.00005  # a holding that would show as 0.00%
STEADY = 0.01  # a holding that changed by less than this stayed the same


class Compared(NamedTuple):
    key: str
    name: str
    percent: bool
    now: float
    usual: float
    rivals: float
    better: str


class Moved(NamedTuple):
    name: str
    now: float
    before: float
    change: float  # a share of the value before, or points for a margin
    kind: str  # money or percent
    ago: str
    better: str


# ---------------------------------------------------------------- against its past and its competitors


def _latest(periods, row):
    """Every measure over the last twelve months, with today's multiples."""
    frame = company_ratios.with_latest(periods) if len(periods) else periods
    measured = fundamentals._by_period(frame, row["sector"] == fundamentals.FINANCIALS).iloc[-1] if len(frame) else pd.Series(dtype=float)
    measured = {**measured.to_dict(), **facts.multiples(row)}
    # The figures under Key numbers, so that the page doesn't give two for one stock.
    for name, column in (("roe", "returnOnEquity"), ("roce", "roce")):
        if pd.notna(shown := facts.number(row, column)) and not (name == "roce" and row["sector"] == fundamentals.FINANCIALS):
            measured[name] = shown
    return measured


def _usual(periods, closes, sector):
    """({measure: its middle value over the past years}, how many years that covers)."""
    years = tables.pick(periods, YEAR).tail(PAST_YEARS) if len(periods) else periods
    if len(years) < FEWEST_YEARS:
        return {}, 0
    financial = sector == fundamentals.FINANCIALS
    out = fundamentals._by_period(years, financial).median().to_dict()
    # A balance or margin known in only one of the years isn't usual.
    known = fundamentals._by_period(years, financial).notna().sum()
    out = {name: value for name, value in out.items() if known[name] >= FEWEST_YEARS}
    months = fundamentals._by_month(periods, closes, financial).tail(12 * PAST_YEARS) if len(closes.dropna()) else pd.DataFrame()
    for name in (*PRICED, "dividendYield"):
        out[name] = months[name].median() if name in months and months[name].notna().sum() >= FEWEST_MONTHS else np.nan
    return out, len(years)


def compare(row, periods, closes, rivals):
    """([Compared], years behind "usual"). rivals holds (row, periods) of each competitor.

    A competitor without statements we can read, such as a foreign company, counts only where Yahoo has the figure."""
    now, (usual, years) = _latest(periods, row), _usual(periods, closes, row["sector"])
    others = pd.DataFrame([_latest(theirs, line) for line, theirs in rivals])
    out = []
    for name, better in COMPARED.items():
        own = now.get(name, np.nan)
        theirs = others[name] if name in others else pd.Series(dtype=float)
        middle = theirs.median() if theirs.notna().sum() >= FEWEST_RIVALS else np.nan
        past = usual.get(name, np.nan)
        if pd.isna(own) or (name == "operatingMargin" and abs(own) > FARTHEST) or (pd.isna(past) and pd.isna(middle)):
            continue
        measure = fundamentals.MEASURES[name]
        out.append(Compared(name, measure.name, measure.unit == fundamentals.PERCENT, own, past, middle, better))
    return out, years


def side(now, other, percent=False):
    """-1 when now is lower than other, 1 when it is higher, 0 when they are about the same or can't be compared."""
    if pd.isna(now) or pd.isna(other):
        return 0
    near = SAME_MARGIN if percent else ABOUT_THE_SAME * abs(other)
    return 0 if abs(now - other) <= near else 1 if now > other else -1


def price_verdict(compared):
    """(cheap, usual or expensive; the measure behind it), or None. Earnings count first, then sales when there are none."""
    for name in PRICED:
        found = next((line for line in compared if line.key == name and pd.notna(line.usual)), None)
        if found:
            return {-1: "cheap", 0: "usual", 1: "expensive"}[side(found.now, found.usual)], found
    return None


def highlights(periods, row, most=2):
    """(good, risky), each as (the first few points of the stock, the others)."""
    good, bad = tables.pros_and_cons(periods, row) if len(periods) else ([], [])
    bad = sorted(bad, key=lambda point: NOT_FOR_SUMMARY in point)  # keeps the order of the others
    first = [point for point in bad if NOT_FOR_SUMMARY not in point][:most]
    return (good[:most], good[most:]), (first, bad[len(first):])


# ---------------------------------------------------------------- the latest quarter


def _before(dates, end, near):
    gap = (end - dates).dt.days
    return dates[(gap >= near[0]) & (gap <= near[1])]


def _change(now, before):
    change = facts.growth(now, before)
    return change if abs(change) <= FARTHEST else np.nan


def latest_quarter(periods, sector):
    """(the quarter's last day, [Moved]): sales, profit and margin against a year before, and debt against the balance sheet before.

    Indian companies publish a balance sheet twice a year, so theirs is compared over half a year."""
    quarters = tables.pick(periods, QUARTER) if len(periods) else periods
    if quarters.empty:
        return None, []
    ends = pd.to_datetime(quarters["periodEnd"])
    end, year_ago = ends.iloc[-1], _before(ends, ends.iloc[-1], NEAR_YEAR)
    measured, out = fundamentals._by_period(quarters, sector == fundamentals.FINANCIALS), []
    then = measured.loc[year_ago.index[-1]] if len(year_ago) else None
    for name, label, better in (("revenue", "Sales", HIGHER), ("netIncome", "Net profit", HIGHER), ("operatingMargin", "Operating margin", HIGHER)):
        now = measured[name].iloc[-1]
        before = then[name] if then is not None else np.nan
        if pd.notna(now):
            percent = name == "operatingMargin"
            if percent and max(abs(now), abs(before) if pd.notna(before) else 0) > FARTHEST:
                continue
            out.append(Moved(label, now, before, now - before if percent else _change(now, before), "percent" if percent else "money", "a year ago", better))
    if sector != fundamentals.FINANCIALS:  # what a bank owes is its business
        # The quarter that ends a fiscal year can have its balance sheet in the yearly report only.
        sheets = pd.concat([quarters, tables.pick(periods, YEAR)]).dropna(subset=["debt"])
        sheets = sheets.assign(end=pd.to_datetime(sheets["periodEnd"])).drop_duplicates("end").sort_values("end")
        if len(sheets) and abs((sheets["end"].iloc[-1] - end).days) <= 10:
            for near, ago in ((NEAR_QUARTER, "a quarter ago"), (NEAR_HALF, "half a year ago"), (NEAR_YEAR, "a year ago")):
                earlier = _before(sheets["end"], sheets["end"].iloc[-1], near)
                if len(earlier):
                    now, before = sheets["debt"].iloc[-1] * 1e6, sheets.loc[sheets["end"].eq(earlier.iloc[-1]), "debt"].iloc[0] * 1e6
                    if now or before:
                        out.append(Moved("Debt", now, before, _change(now, before), "money", ago, LOWER))
                    break
    return end, out


def large_owners(owners):
    """(how many of the largest institutions added shares, how many sold some, how many are known), or None."""
    changes = owners["change"].dropna()
    return (int((changes > STEADY).sum()), int((changes < -STEADY).sum()), len(changes)) if len(changes) >= 3 else None


def insider_balance(trades):
    """Dollars bought and dollars sold by insiders in the trades given."""
    return tuple(float(trades.loc[trades["kind"].eq(kind), "value"].sum()) for kind in (ownership.BUY, ownership.SELL))


# ---------------------------------------------------------------- who owns it


def next_to(earlier, later):
    """Whether two quarters, named by their last day, follow each other. One can be missing in between."""
    return pd.Timestamp(later) - pd.Timestamp(earlier) <= pd.Timedelta(days=ONE_QUARTER)


def owner_groups(row, ownership_rows, owners, holders, india=False, past=None, named=None):
    """The shareholding pattern: [{key, count, shares: {quarter: share}, people: [{name, note, share, change}]}].

    Shares lent to short sellers count twice, so institutions can pass 100%. They are cut there, and the public gets the rest.
    A person's part of the company is left out when it can't be right: Berkshire's insiders report another kind of share.
    Two insiders with exactly as many shares are one holding if it is large, reported by a person and by the company
    that person runs. In small ones it happens by chance, as when a family splits its shares evenly.
    India's list also names institutions, which belong with the others of their kind. Its holdings are from the last
    filing of each owner, which can be a year old, so they carry their month.
    past (quarter, institutions, institutionCount) and named (holder, then a column per quarter) come from the SEC's 13F
    reports. They reach further back but say nothing about insiders, so the other two groups are unknown for those quarters.
    Where they are far from Yahoo's figure for the last quarter, only that figure is shown.
    """
    quarters = ownership_rows.sort_values("quarter")
    held = {r.quarter: (r.insiders, r.institutions) for r in quarters.itertuples() if pd.notna(r.institutions)}
    if not held and pd.notna(row.get("insiderShare")) and pd.notna(row.get("institutionShare")):
        held = {"": (row["insiderShare"], row["institutionShare"])}
    if not held:
        return []
    last, filed = max(held), {} if past is None else {r.quarter: (r.institutions, r.institutionCount) for r in past.itertuples()}
    if last and filed and next_to(max(filed), last) and abs(filed[max(filed)][0] - held[last][1]) <= SAME_OWNERS:
        # One source for the whole row, so that no change is made up. The SEC's file comes some weeks after Yahoo's figure.
        insiders = {**{quarter: own for quarter, (own, _) in held.items()}, max(filed): held.get(max(filed), held[last])[0]}
        held, last = {quarter: (insiders.get(quarter, np.nan), share) for quarter, (share, _) in filed.items()}, max(filed)
    known = {quarter for quarter in held if quarter == last or pd.notna(held[quarter][0])}
    inside = {quarter: np.nan if quarter not in known else 0.0 if pd.isna(own) else min(own, 1.0) for quarter, (own, _) in held.items()}
    funds = {quarter: min(both, 1.0) for quarter, (_, both) in held.items()}
    public = {quarter: max(1 - inside[quarter] - funds[quarter], 0.0) if quarter in known else np.nan for quarter in held}
    counts = {**dict(zip(quarters["quarter"], quarters["institutionCount"])), **{quarter: count for quarter, (_, count) in filed.items()}}
    count = counts.get(last, np.nan)

    issued, several = facts.number(row, "sharesOutstanding"), "-" in str(row.name).split(".")[0]
    people, corporate, seen = [], [], set()
    for r in holders[holders["group"].eq("Insider")].itertuples():
        share = np.nan if several or not issued > 0 or r.shares > issued else r.shares / issued
        if r.shares in seen and share > ONE_HOLDING:
            continue
        seen.add(r.shares)
        role = "" if pd.isna(r.role) else str(r.role)
        firm = role == CORPORATION
        note = ", ".join(part for part in ("" if firm else role, f"{pd.Timestamp(r.reported):%b %Y}" if india and pd.notna(r.reported) else "") if part)
        (corporate if firm and india else people).append({"name": r.holder, "note": note, "share": share, "change": np.nan})
    if named is not None and len(named) and last in named and len(funds) > 1:
        dates = [quarter for quarter in sorted(funds) if quarter in named]
        table = named.set_index("holder")[dates].astype(float)
        changes = table[dates[-1]] / table[dates[-2]] - 1 if len(dates) > 1 and next_to(dates[-2], dates[-1]) else table[dates[-1]] * np.nan
        owners = owners.iloc[:0]
        large = [{"name": holder, "note": "" if line[dates[-1]] > 0 else "Sold, or no longer reported", "share": line[dates[-1]], "change": changes.iloc[i], "shares": line.to_dict()} for i, (holder, line) in enumerate(table.iterrows())]
    else:
        large = []
    large += [{"name": r.holder, "note": "", "share": r.share, "change": r.change} for r in owners.itertuples() if r.share >= SMALLEST]
    few = [{"name": r.holder, "note": "", "share": r.share, "change": r.change} for r in holders[holders["group"].eq("Fund")].itertuples() if r.share >= SMALLEST]
    return [
        {"key": "institutions", "count": count, "counts": counts, "shares": funds, "people": large or corporate, "funds": few},
        {"key": "insiders", "count": np.nan, "shares": inside, "people": people, "funds": []},
        {"key": "public", "count": np.nan, "shares": public, "people": [], "funds": []},
    ]

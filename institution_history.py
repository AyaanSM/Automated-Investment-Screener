"""How much of each US company the large investors owned at the end of each past quarter, from their Form 13F reports.

Pure logic: no network, no file access.

An investor who manages $100 million or more tells the SEC every quarter how many shares of each US stock they hold.
The reports name a security by its CUSIP number and count shares as they were on that day, so three things need care:
    which stock a CUSIP is        from the symbols in the SEC's lists of failed deliveries, checked against our price
    splits since then             from the same price: a report's value per share against our split-adjusted close
    mistakes in single reports    a line whose value per share is far from everybody else's is left out
The reports say nothing about short positions, about investors below the limit or about most foreign ones.
"""

import re
from fractions import Fraction

import numpy as np
import pandas as pd

ORIGINAL, REPORT, AMENDED = "", "13F-HR", "13F-HR/A"
MORE_HOLDINGS = "NEW HOLDINGS"  # an amendment that adds to the report. Any other kind replaces it
THOUSANDS = 1000  # some still report values in thousands of dollars, which stopped being right in 2023
SAME_PRICE = 1.5  # how many times a line's price can differ from the usual one
FEW_REPORTS = 3
NEAR_SPLIT = 0.015  # how close a price has to come to a split
FARTHEST_SPLIT = 1000
SAME_SHARES = 0.15  # two counts of a company's shares this close count the same kind of share
SAME_HOLDING = 0.02
AGREE, FAR_OFF = 0.05, 0.25  # two sources of a share count, and one that can't be right
FEWEST_OF_USUAL = 0.3  # a quarter with fewer institutions than this part of the usual number has reports missing
MOST_OWNED = 1.6  # shares lent to short sellers count twice, but more than this is a mistake
SUDDEN = 1.5
NAMED = 10  # the largest holders to keep per stock
ONCE_LARGE, MOST_GONE = 0.03, 3  # holders who sold out are kept if they owned this much, up to this many
SMALLEST = 0.00005  # shown as 0.00%


def plain_symbol(symbol):
    """BRK-B, BRK.B and BRKB are the same stock in different lists."""
    return re.sub(r"[^A-Z0-9]", "", str(symbol).upper())


def symbols_of(fails, tickers):
    """{CUSIP: ticker} for our tickers. fails has cusip, symbol and date.

    A CUSIP that had several of our symbols gets the newest. One that lost its symbol, as after a merger into a new legal
    company, keeps the last. If the symbol has gone to another company since, the price shows it (split_since)."""
    ours = {plain_symbol(ticker): ticker for ticker in tickers}
    found = {}
    for cusip, symbol in zip(*(fails.sort_values("date")[name] for name in ("cusip", "symbol"))):
        if (plain := plain_symbol(symbol)) in ours:
            found[cusip] = ours[plain]
    return found


def reports_that_count(reports):
    """{accession number: whether it only adds to another}, for the reports to add up. reports has accession, cik, period,
    filed, kind and amendment.

    The last full report of an investor for a quarter counts, with the holdings added after it."""
    kept = {}
    order = reports.sort_values(["filed", "accession"])
    for _, group in order.groupby(["cik", "period"], sort=False):
        adds = (group["kind"].eq(AMENDED) & group["amendment"].eq(MORE_HOLDINGS)).to_numpy()
        names = group["accession"].to_numpy()
        full = np.flatnonzero(~adds)
        start = full[-1] if len(full) else -1
        kept |= {name: bool(adds[i]) for i, name in enumerate(names) if i == start or (adds[i] and i > start)}
    return kept


def without_repeats(lines):
    """Leaves out what an added report only repeats. Some investors send the whole list again and call it an addition.

    lines has cik, period, cusip, shares and added, one line per report and CUSIP."""
    key = ["cik", "period", "cusip"]
    full = lines[~lines["added"]].groupby(key)["shares"].sum()
    before = full.reindex(pd.MultiIndex.from_frame(lines[key])).to_numpy()
    return lines[~(lines["added"].to_numpy() & (np.abs(lines["shares"].to_numpy() / before - 1) <= SAME_HOLDING))]


def usual_prices(lines):
    """The value per share that most reports agree on, by CUSIP and quarter. lines has cusip, period, value and shares."""
    prices = lines["value"] / lines["shares"]
    found = prices.groupby([lines["cusip"], lines["period"]]).agg(["median", "size"])
    return found["median"].where(found["size"] >= FEW_REPORTS)


def without_mistakes(lines, usual):
    """The lines whose price per share is right, also when the value was given in thousands."""
    price = (lines["value"] / lines["shares"]).to_numpy()
    expected = usual.reindex(pd.MultiIndex.from_frame(lines[["cusip", "period"]])).to_numpy()
    off = np.abs(np.log(np.where(price > 0, price, np.nan) / expected))
    in_thousands = np.abs(np.log(np.where(price > 0, price, np.nan) * THOUSANDS / expected))
    return lines[(np.fmin(off, in_thousands) <= np.log(SAME_PRICE)) | np.isnan(expected)]


def split_since(then, now):
    """How many of today's shares one share of that day became, from its price then and the same day's price in today's
    shares. None if the two can't belong to the same stock."""
    if not (then > 0 and now > 0):
        return None
    ratio = then / now
    size = max(ratio, 1 / ratio)
    near = Fraction(size).limit_denominator(4 if size < 3 else 2 if size < 10 else 1)  # 5 for 4 happens, 17 for 4 doesn't
    near = near if ratio >= 1 else 1 / near
    if abs(ratio / float(near) - 1) <= NEAR_SPLIT and 1 / FARTHEST_SPLIT <= ratio <= FARTHEST_SPLIT:
        return float(near)
    # A spin-off lowers the old prices without changing the number of shares.
    return 1.0 if 1 / SAME_PRICE <= ratio <= 2 * SAME_PRICE else None


def shares_then(counted, split, now, newest, newest_split=1.0):
    """The company's shares at the end of a quarter, in today's shares, or NaN.

    counted is the count in the company's report for that quarter and newest the one for the last quarter. A report can
    count every class of shares, while a ticker is one of them, so the change since then is applied to today's count."""
    def today(count, factor):  # a later report can already have restated the count for the split
        options = [value for value in (count, count * factor) if value > 0]
        return min(options, key=lambda value: abs(np.log(value / now))) if options else np.nan

    if not (now > 0 and counted > 0):
        return np.nan
    if newest > 0:
        last = newest if abs(newest * newest_split / now - 1) > SAME_SHARES and abs(newest / now - 1) <= SAME_SHARES else newest * newest_split
        if abs(last / now - 1) > SAME_SHARES:
            return now * counted * split / last
    return today(counted, split)


def possible(total):
    """Which rows of the history can be right. total has ticker, institutions and institutionCount, a row per quarter.

    A quarter in which institutions seem to own half as much again as usual, and more than the whole company, has a wrong
    number of shares behind it."""
    by_stock = total.groupby("ticker")
    usual, count = by_stock["institutions"].transform("median"), by_stock["institutionCount"].transform("median")
    sudden = (total["institutions"] > 1) & (total["institutions"] > SUDDEN * usual)
    return (total["institutions"] <= MOST_OWNED) & ~sudden & (total["institutionCount"] >= FEWEST_OF_USUAL * count)


def best_count(sheet, cover, statement):
    """One number of shares out of up to three sources, each in today's shares: the balance sheet, the cover of the report
    and the average behind earnings per share. The average is never exact, so it only decides which of the others is off."""
    exact = [value for value in (sheet, cover) if value > 0]
    if len(exact) == 2 and abs(sheet / cover - 1) <= AGREE:
        return sheet
    if not exact:
        return statement
    if not statement > 0:
        return exact[0]
    nearest = min(exact, key=lambda value: abs(np.log(value / statement)))
    return nearest if abs(nearest / statement - 1) <= FAR_OFF else statement


def one_family(name):
    """Vanguard's holdings moved from one reporting company to two in 2026, and they are followed as one."""
    return "Vanguard" if re.match(r"VANGUARD (GROUP|CAPITAL MANAGEMENT|PORTFOLIO MANAGEMENT)", str(name).upper()) else str(name)


def tidy(name):
    """VANGUARD GROUP INC as Vanguard Group Inc."""
    name = re.sub(r"\s*/[A-Z]{2,3}/?$", "", str(name).strip(), flags=re.IGNORECASE)  # the state, as in BANK OF AMERICA CORP /DE/
    if name.upper().startswith("UBS AM, A DISTINCT"):
        return "UBS Asset Management"
    if name.upper() == "FMR LLC":
        return "Fidelity (FMR LLC)"
    if name.upper().startswith("PRICE T ROWE"):
        return "T. Rowe Price"
    small, keep = {"Of", "And", "The", "For", "De"}, {"LLC", "LP", "LLP", "NA", "N.A.", "AG", "PLC", "SA", "S.A.", "AB", "ASA", "UBS", "JPMORGAN", "BNP", "FMR", "TIAA", "AQR", "PNC", "HSBC", "RBC", "USA", "US", "UK", "II", "III", "SE", "L.P.", "L.L.C.", "BMO", "TD", "CIBC", "ING", "D.E.", "DZ", "NV", "KKR", "TCW", "GQG", "IFM", "LSV", "PGIM", "GIC"}
    words = " ".join(str(name).split()).split(" ")
    if any(len(word) > 3 and re.search("[a-z]", word) for word in words):
        return " ".join(words)
    out = [word if word.strip(",") in keep else word.capitalize() for word in words]
    return " ".join(word.lower() if i and word in small else word for i, word in enumerate(out)).replace("JPMORGAN", "JPMorgan").replace("Blackrock", "BlackRock")


def largest(shares, quarters):
    """The holders to name: the largest of the last quarter, then those who were large and sold out.

    shares has one row per holder and one column per quarter."""
    last = shares[quarters[-1]].fillna(0)
    top = last[last >= SMALLEST].nlargest(NAMED).index
    before = shares[quarters].max(axis=1)[last < SMALLEST]
    return [*top, *before[before >= ONCE_LARGE].nlargest(MOST_GONE).index]

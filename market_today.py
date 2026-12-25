"""Works out what happened in the market today from one saved snapshot of quotes.

Pure logic: no Streamlit, no network and no file access. A snapshot is the dictionary that
fetch_market.py saves. Changes are decimals (0.01 = 1%).

Limits worth knowing
    Only the core stocks are ranked, so a tiny company that doubled today won't show up.
    During the trading day volume is still building, so "times normal" starts near zero each morning.
    Today's yearly highs and lows use the day's extremes, while price_signals.py uses closing prices.
"""

import re

import pandas as pd

import countries

NEW_YORK = "America/New_York"
FIRST_UPDATE = pd.Timedelta(minutes=20)  # after the open
LATE_AFTER = pd.Timedelta(minutes=10)  # updates come about every minute
OLD_PRICE = pd.Timedelta(minutes=10)  # Yahoo gives some exchanges' prices about 15 minutes late
LITTLE_CHANGED = 0.001
SHARE_OF_MOST = 0.6
MATCH_TOLERANCE = 0.002

PERIODS = {"1 day": 0, "1 week": 5, "1 month": 21, "3 months": 63, "This year": None, "1 year": 251}
LISTS = {
    "Gainers": "change", "Losers": "change", "Most traded": "dollars", "Unusual volume": "timesNormal",
    "Yearly highs": "marketCap", "Yearly lows": "marketCap",
}
# Words that start many company names, so on their own they don't identify one in a headline.
COMMON_WORDS = {
    "the", "first", "american", "united", "general", "national", "international", "global", "advanced", "applied",
    "west", "western", "southern", "north", "new", "old", "home", "public", "royal", "capital", "digital", "energy",
    "live", "element", "best", "target", "block", "gap", "match", "smith", "service", "core", "texas", "progressive",
    "five", "geo",
}


# ---------------------------------------------------------------- when

def as_new_york(moment):
    return pd.Timestamp(moment).tz_convert(NEW_YORK)


def country_of(snapshot):
    """The country whose market a snapshot shows. The USA's snapshots don't name theirs."""
    return countries.named(snapshot.get("country"))


def session_date(snapshot):
    """The trading day the prices belong to."""
    return countries.local(snapshot["marketTime"], country_of(snapshot)).date()


def is_open(snapshot, now):
    """Whether the market is open now, as far as the last snapshot can tell.

    Holidays and early closes come from Yahoo's own state in the snapshot, so no calendar is needed.
    """
    country = country_of(snapshot)
    now = countries.local(now, country)
    return snapshot["state"] == "REGULAR" and session_date(snapshot) == now.date() and country.opens <= now.time() < country.closes


def age_text(age):
    minutes = max(int(age.total_seconds() // 60), 0)
    if minutes < 2:
        return "just now"
    if minutes < 90:
        return f"{minutes} minutes ago"
    hours = round(minutes / 60)
    return f"{hours} hours ago" if hours < 36 else f"{round(hours / 24)} days ago"


def last_expected_session(now, country=countries.US):
    """The latest weekday whose trading day should be in the data. Holidays aren't known here."""
    now = countries.local(now, country)
    day = now.normalize()
    first = pd.Timestamp.combine(now.date(), country.opens) + FIRST_UPDATE + pd.Timedelta(minutes=country.delay)
    if now.tz_localize(None) < first:
        day -= pd.Timedelta(days=1)
    while day.day_of_week > 4:
        day -= pd.Timedelta(days=1)
    return day.date()


def freshness(snapshot, now):
    """How current the prices are: a label, a sentence and whether something looks wrong."""
    country = country_of(snapshot)
    # Where every price is late, its own time is the honest one, and not the time it was collected
    now, taken = countries.local(now, country), countries.local(snapshot["marketTime" if country.delay else "taken"], country)
    age, day = now - taken, session_date(snapshot)
    if is_open(snapshot, now):
        late = age > LATE_AFTER + pd.Timedelta(minutes=country.delay)
        label = "Market open"
        detail = f"Prices from {clock(taken)} {country.city} time, {age_text(age)}."
        if late:
            detail += " The next update is late."
        return {"label": label, "detail": detail, "late": late, "open": True}
    # One missing weekday is normal around a holiday. More than that means updates have stopped.
    missed = len(pd.bdate_range(day, last_expected_session(now, country))) - 1
    partial = snapshot["state"] == "REGULAR"
    when = f"{pd.Timestamp(day):%A, %B} {day.day}"
    detail = f"Prices from {when}, {clock(taken)} {country.city} time, before the close." if partial else f"Closing prices from {when}."
    if missed > 1:
        detail += " Newer prices haven't arrived."
    return {"label": "Market closed", "detail": detail, "late": missed > 1 or partial, "open": False}


def clock(moment):
    return f"{moment:%I:%M %p}".lstrip("0")


# ---------------------------------------------------------------- what

def stock_table(snapshot):
    """One row per stock, without those that haven't traded in the latest session."""
    table = pd.DataFrame(snapshot["stocks"])
    traded = pd.to_datetime(table["time"], unit="s", utc=True).dt.tz_convert(country_of(snapshot).zone).dt.date
    table = table[traded.eq(session_date(snapshot)) & table["change"].notna() & table["price"].gt(0)].copy()
    table["dollars"] = table["price"] * table["volume"]
    table["timesNormal"] = table["volume"] / table["averageVolume"].where(table["averageVolume"] > 0)
    return table.set_index("ticker", drop=False)


def all_prices(snapshot):
    """Price and today's change of every company, those outside the core included.

    A small company can go days without a trade. Its last price still counts, but it has no change today.
    """
    table = pd.DataFrame([*snapshot["stocks"], *snapshot.get("more", [])]).set_index("ticker")[["price", "change", "time"]].astype(float)
    table = table[table["price"].gt(0)]
    traded = pd.to_datetime(table["time"], unit="s", utc=True).dt.tz_convert(country_of(snapshot).zone).dt.date
    return table[["price"]].assign(change=table["change"].where(traded.eq(session_date(snapshot))))


def delayed_note(table, taken):
    """Says how many of the stocks shown have a price that was already old when it was collected."""
    late = int((pd.Timestamp(taken).timestamp() - table["time"]).gt(OLD_PRICE.total_seconds()).sum())
    if not late:
        return ""
    which = "These prices were" if late == len(table) else f"{late} of these {len(table)} prices {'was' if late == 1 else 'were'}"
    return f"{which} already over 10 minutes old at Yahoo."


def breadth(table):
    """How many stocks rose and fell, and the size of the moves."""
    change = table["change"].round(4)
    return {
        "up": int(change.gt(0).sum()), "down": int(change.lt(0).sum()), "flat": int(change.eq(0).sum()),
        "total": len(table), "median": change.median(),
    }


def yearly_record(table, side):
    """Stocks whose price today reached the highest or lowest level of the past year."""
    old_enough = table["daysListed"].isna() | table["daysListed"].ge(365)
    if side == "high":
        return table[old_enough & table["dayHigh"].ge(table["yearHigh"])]
    return table[old_enough & table["dayLow"].le(table["yearLow"])]


def movers(table, name, rows=None):
    """One of the ranked lists. Yearly highs and lows show the largest companies first."""
    if name == "Yearly highs":
        chosen = yearly_record(table, "high")
    elif name == "Yearly lows":
        chosen = yearly_record(table, "low")
    elif name == "Gainers":
        chosen = table[table["change"] > 0]
    elif name == "Losers":
        chosen = table[table["change"] < 0]
    else:
        chosen = table
    chosen = chosen.dropna(subset=[LISTS[name]]).sort_values(LISTS[name], ascending=name == "Losers", kind="stable")
    return chosen.head(rows) if rows else chosen


def past_returns(table, closes, period, session):
    """Return over a period that ends with the snapshot. Returns (returns, day they run through).

    closes are the saved adjusted closes, which can end on an earlier day than the snapshot. Today's
    change is added only when they end on the session right before it. Otherwise a day would be missing
    from the middle, so the return stops at the last saved close and the page has to say so.
    """
    if PERIODS[period] == 0:
        return table["change"], session
    session = pd.Timestamp(session)
    # The snapshot's own day is always taken from the snapshot, which is the newer of the two.
    past = closes[closes.index < session].ffill(limit=5)
    past = past[[ticker for ticker in table.index if ticker in past]]
    last = past.iloc[-1]
    gap = (last / (table["price"] / (1 + table["change"])).reindex(last.index) - 1).abs().median()
    joined = bool(gap < MATCH_TOLERANCE)
    # With today's change added, today is the last day of the period, so one saved day less is needed.
    days = PERIODS[period]
    if days is None:
        year = (session if joined else past.index[-1]).year
        before = past[past.index.year < year]
        base = before.iloc[-1] if len(before) else pd.Series(float("nan"), index=last.index)
    else:
        back = days if joined else days + 1
        base = past.iloc[-back] if len(past) >= back else pd.Series(float("nan"), index=last.index)
    growth = last / base
    if joined:
        growth = growth * (1 + table["change"].reindex(last.index))
    through = session if joined else past.index[-1]
    return (growth - 1).reindex(table.index), through.date()


def sector_moves(snapshot):
    moves = pd.Series({item["name"]: item["change"] for item in snapshot["sectors"]}, dtype=float)
    return moves.dropna().sort_values(ascending=False)


def summarize(snapshot, table, now):
    """The day in one headline and one sentence."""
    index = next((item for item in snapshot["indexes"] if item["symbol"] == country_of(snapshot).index), None)
    counts, sectors = breadth(table), sector_moves(snapshot)
    live = is_open(snapshot, now)
    move = index["change"] if index else counts["median"]
    share = (counts["up"] if move > 0 else counts["down"]) / max(counts["total"], 1)
    if abs(move) < LITTLE_CHANGED:
        title = "The market is little changed" if live else "The market barely moved"
    else:
        verb = ("is up" if live else "rose") if move > 0 else ("is down" if live else "fell")
        if share >= SHARE_OF_MOST:
            title = f"The market {verb}, along with most stocks"
        elif share >= 1 - SHARE_OF_MOST:
            title = f"The market {verb}, but stocks {'are' if live else 'were'} split"
        else:
            title = f"The market {verb}, but most stocks didn't"
    detail = f"{counts['up']:,} of {counts['total']:,} stocks {'are up' if live else 'rose'} and {counts['down']:,} {'are down' if live else 'fell'}."
    if len(sectors) > 1:
        best, worst = sectors.index[0], sectors.index[-1]
        detail += (
            f" {best} {'leads' if live else 'led'} at {sectors.iloc[0]:+.1%}, and {worst} "
            f"{'is' if live else 'was'} weakest at {sectors.iloc[-1]:+.1%}."
        )
    return title + ".", detail


def day_words(snapshot, now):
    """How to call the day of the prices: "today" or "on Thursday"."""
    day = session_date(snapshot)
    return "today" if day == countries.local(now, country_of(snapshot)).date() else f"on {pd.Timestamp(day):%A}"


def plain_title(snapshot, table, now):
    """What the market did, in words a child knows."""
    index = next((item for item in snapshot["indexes"] if item["symbol"] == country_of(snapshot).index), None)
    move, when = index["change"] if index else breadth(table)["median"], day_words(snapshot, now)
    if is_open(snapshot, now):
        return "The market is almost flat today" if abs(move) < LITTLE_CHANGED else f"The market is {'up' if move > 0 else 'down'} today"
    return f"The market barely moved {when}" if abs(move) < LITTLE_CHANGED else f"The market went {'up' if move > 0 else 'down'} {when}"


def out_of_ten(table):
    """If the market were ten stocks, how many went up, stayed flat and went down."""
    counts = breadth(table)
    total = max(counts["total"], 1)
    up = round(10 * counts["up"] / total)
    down = min(round(10 * counts["down"] / total), 10 - up)
    return up, 10 - up - down, down


# ---------------------------------------------------------------- what comes next

def coming_results(table, now, days=7):
    """Companies due to report within the coming days, soonest day first and largest first within it."""
    now = as_new_york(now)
    when = pd.to_datetime(table["nextEarnings"], unit="s", utc=True).dt.tz_convert(NEW_YORK)
    day = when.dt.normalize()
    today = now.normalize()
    chosen = table[(when >= now - pd.Timedelta(hours=1)) & (day <= today + pd.Timedelta(days=days))].copy()
    chosen["when"] = when.reindex(chosen.index)
    chosen["day"] = day.reindex(chosen.index)
    # Yahoo uses the middle of the day, or midnight, when it doesn't know the hour.
    chosen["session"] = [
        "Before the open" if 4 <= t.hour < 10 else "After the close" if t.hour >= 16 else "" for t in chosen["when"]
    ]
    return chosen.sort_values(["day", "marketCap"], ascending=[True, False])


def coming_events(snapshot, now):
    now = pd.Timestamp(now)
    return [event for event in snapshot["events"] if pd.Timestamp(event["time"]) >= now - pd.Timedelta(hours=1)]


# ---------------------------------------------------------------- headlines

def name_in_headline(company):
    """The part of a company's name that a headline would use."""
    words = re.sub(r"[^\w&'\- ]", " ", company).split()
    if words and words[0].lower() == "the":
        words = words[1:]
    if not words:
        return company
    return " ".join(words[:2]) if words[0].lower() in COMMON_WORDS or len(words[0]) < 3 else words[0]


def about_us_market(title):
    """Whether a general market headline is about the US, since Yahoo mixes in other countries' markets."""
    return not re.search(r"\b(Canad\w*|UK|Europe\w*|Asia\w*|India\w*|Austral\w*|Japan\w*|Hong Kong|German\w*|TSX|FTSE|ASX|Nifty|Sensex) (Stock|Shares|Markets?)\b", title, flags=re.IGNORECASE)


def mentions(title, ticker, company):
    """Whether a headline is about this company. Yahoo also returns loosely related stories."""
    name = re.escape(name_in_headline(company))
    if re.search(rf"\b{name}(?!\w)", title):
        return True
    # Short symbols such as A, IT or GEO are also ordinary words, so they only count in brackets.
    if len(ticker) > 3 and re.search(rf"\b{re.escape(ticker)}\b", title):
        return True
    return f"({ticker})" in title

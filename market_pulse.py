"""What is new in the market, as short lists of events. No Streamlit, no network and no file access.

Every list is a table with the columns in COLUMNS, whichever source it comes from, so pulse_view.py draws all of them in
one way. NEW is the past week for what has happened, and the coming week for what is still ahead.
"""

import html
from typing import NamedTuple

import pandas as pd

import filings_engine as filings
import ownership_engine as ownership
from earnings_calls import with_attachments

COLUMNS = ["day", "ticker", "text", "amount", "way", "url", "topic", "size"]
WEEK, MONTH = 7, 30  # days
AHEAD, PAST = "ahead", "past"
PULSE, TRADES, ACTIONS = "Market pulse", "Latest trades", "Corporate actions"
GROUPS = (PULSE, TRADES, ACTIONS)
BOUGHT, SOLD = "up", "down"
STAKE = "Investor took a 5%+ stake to seek influence"
BUYBACK = "Company offers to buy back shares"
MERGERS = {
    "Offer to buy the company's shares": "Offer for a company's shares, as buyer or target",
    "Merger paperwork": "Filed the plan for a merger",
    "Merger vote": "Asks its owners to vote on a merger",
    "Change of control": "Has a new owner in charge",
}


class Row(NamedTuple):
    key: str  # in the address, as in ?pulse=insiders
    title: str
    icon: str  # a Material Symbols name
    group: str
    about: str
    when: str = PAST
    note: str = ""  # below the list
    button: str = "Open"  # beside an event that has a document


ROWS = {row.key: row for row in (
    Row("announcements", "Announcements", "campaign", PULSE, "What companies told the government. They have four business days to report anything important.",
        note="Sorted by the codes companies give the SEC, not by reading the text, so open the filing before drawing a conclusion. Results and yearly reports have rows of their own. Companies based outside the US report in other ways and are mostly missing."),
    Row("industries", "Industries", "factory", PULSE, "How each industry is doing, from the strongest to the weakest."),
    Row("calls", "Earnings calls", "call", PULSE, "Companies that just told investors how the last three months went. Open the press release to see the numbers.",
        note="Dated by the day the results were filed. Nearly all companies hold their call within a day of it. From the SEC.", button="Press release"),
    Row("coming-calls", "Upcoming calls", "phone_in_talk", PULSE, "When companies will talk about their results. Anyone can listen in on their websites.", AHEAD,
        note="New York time. Only calls that already have a time are listed. A day can still change. Source: Yahoo Finance."),
    Row("annual-reports", "Annual reports", "menu_book", PULSE, "The long yearly report, with everything a company does, earns, owes and worries about.",
        note="From the SEC. Companies based outside the US file a different report, which isn't listed here.", button="Report"),
    Row("foreign", "Foreign investors", "public", PULSE, "Whether people and governments outside the US put money into US stocks or took it out."),
    Row("results", "Upcoming results", "event", PULSE, "When companies will say how much they sold and earned.", AHEAD,
        note="An expected day is a guess from past years. Source: Yahoo Finance."),
    Row("stakes", "Large stakes", "pie_chart", TRADES, "Investors who now own more than 5% of a company and may push it to change.",
        note="From Schedule 13D reports to the SEC. The filing names the investor and says what they want. A listed company that owns a stake in another one is shown too."),
    Row("insiders", "Insider trades", "badge", TRADES, "Bosses, directors and owners of more than 10% who bought or sold shares of their company. Buying says more, because people sell for many reasons.",
        note="Only trades on the open market. Shares received as pay, gifts and used options are left out. Many sales were planned months earlier. Source: Yahoo Finance."),
    Row("splits", "Splits", "call_split", ACTIONS, "A split changes the number of shares. What you own is worth the same.", AHEAD,
        note="When many shares become one, the price was often very low, and the company may be trying to stay on the exchange. Source: Yahoo Finance."),
    Row("bonus", "Splits and bonus shares", "call_split", ACTIONS, "Owners got more shares, and the price fell to match. What they own is worth the same.",
        note="The day is the first one at the new price. The free data doesn't say which was a split and which a bonus. Source: Yahoo Finance."),
    Row("buybacks", "Buyback offers", "currency_exchange", ACTIONS, "Companies that offer to buy their own shares back from the people who own them.",
        note="From offers filed with the SEC. Everyday buybacks on the exchange aren't filed one by one, so they are missing."),
    Row("dividends", "Dividends", "payments", ACTIONS, "Cash that companies are about to pay their owners.", AHEAD,
        note="The day the money is paid. To get it, you must have owned the stock on an earlier day. The amount is for a whole year. Source: Yahoo Finance."),
    Row("paid-dividends", "Dividends", "payments", ACTIONS, "Cash that companies are paying their owners.",
        note="The first day a buyer no longer gets the dividend. The money arrives later. Source: Yahoo Finance."),
    Row("mergers", "Takeovers and mergers", "handshake", ACTIONS, "Companies that are being bought, or that want to join another one.",
        note="From the SEC's merger forms. The same form is sometimes used to swap old bonds for new ones."),
)}


def _table(rows):
    table = pd.DataFrame(rows, columns=COLUMNS)
    return table.assign(day=pd.to_datetime(table["day"]))


def _filed(listed, texts):
    """Filings as events. texts gives each one's text, in the same order, or is one text for all."""
    return _table({
        "day": listed["filed"].to_numpy(), "ticker": listed["ticker"].to_numpy(), "text": texts if isinstance(texts, str) else list(texts), "amount": "", "way": "",
        "url": listed["url"].to_numpy(), "topic": listed["topic"].to_numpy(), "size": 0.0,
    })


def _topics(main, others):
    """All of a filing's topics. Most have an investor update beside the news itself, which says nothing more."""
    return "; ".join([main, *(name for name in others.split("; ") if name and name not in (filings.INVESTORS, filings.OTHER))])


def _is_results(listed):
    also = listed["alsoAbout"].fillna("").str.split("; ").map(lambda topics: filings.RESULTS in topics)
    return listed["form"].isin(["8-K", "8-K/A"]) & (listed["topic"].eq(filings.RESULTS) | also)


def from_filings(listed):
    """{row: its events} from the SEC's list."""
    results, notice = _is_results(listed), listed["form"].isin(["8-K", "8-K/A"])
    news, calls = listed[notice & ~results], listed[results & listed["form"].eq("8-K")].drop_duplicates(["ticker", "filed"])
    annual, stakes = listed[listed["form"].eq("10-K")], listed[listed["topic"].eq(STAKE)].drop_duplicates(["ticker", "filed"])
    buybacks, mergers = listed[listed["topic"].eq(BUYBACK)], listed[listed["topic"].isin(MERGERS)].drop_duplicates(["ticker", "topic"])
    return {
        "announcements": _filed(news, [_topics(*pair) for pair in zip(news["topic"], news["alsoAbout"].fillna(""))]),
        "calls": _filed(calls.assign(url=calls["url"].map(with_attachments)), ""),  # the numbers are in an attachment
        "annual-reports": _filed(annual, ""),
        "stakes": _filed(stakes, ["Stake of more than 5%"] * len(stakes)),
        "buybacks": _filed(buybacks, ["Offers to buy back its own shares"] * len(buybacks)),
        "mergers": _filed(mergers, mergers["topic"].map(MERGERS)),
    }


def insiders(trades, money):
    """One event per person, day and kind of trade, because a large order is often reported in many pieces. money writes an amount."""
    whole = trades.groupby(["date", "ticker", "insider", "kind"], as_index=False).agg(position=("position", "first"), value=("value", "sum"))
    bought = whole["kind"].eq(ownership.BUY)
    return _table({
        "day": whole["date"], "ticker": whole["ticker"],
        "text": [f"{name}, {role}" if role else name for name, role in zip(whole["insider"], whole["position"].fillna(""))],
        "amount": [f"{'Bought' if up else 'Sold'} {money(value)}" for up, value in zip(bought, whole["value"])],
        "way": bought.map({True: BOUGHT, False: SOLD}), "url": "", "topic": bought.map({True: "Bought", False: "Sold"}), "size": whole["value"],
    })


def split_text(before, after):
    """5 new shares for 1 old one, in words."""
    before, after = float(before), float(after)
    if after < before:
        return f"Every {before / after:g} shares become 1" if (before / after).is_integer() else f"Every {before:g} shares become {after:g}"
    return f"Every share becomes {after / before:g}" if (after / before).is_integer() else f"Every {before:g} shares become {after:g}"


def splits(table):
    return _table({
        "day": table["date"], "ticker": table["ticker"], "text": [split_text(*pair) for pair in zip(table["before"], table["after"])],
        "amount": "", "way": "", "url": "", "topic": "", "size": 0.0,
    })


def dividends(table, exact):
    """Coming payments. exact writes an amount per share."""
    return _table({
        "day": table["date"], "ticker": table["ticker"], "text": [f"{share:.1f}% of the price a year" if pd.notna(share) else "" for share in table["yield"]],
        "amount": [f"{exact(amount)} a year" for amount in table["yearly"]], "way": "", "url": "", "topic": "", "size": 0.0,
    })


def actions(table, exact):
    """{row: its events} from fetch_india.py's list of past splits and dividends."""
    cut, paid = table[table["kind"].eq("split")], table[table["kind"].eq("dividend")]
    return {
        "bonus": _table({"day": cut["date"], "ticker": cut["ticker"], "text": [_more_shares(times) for times in cut["amount"]], "amount": "", "way": "", "url": "", "topic": "", "size": 0.0}),
        "paid-dividends": _table({"day": paid["date"], "ticker": paid["ticker"], "text": "A share", "amount": [exact(amount) for amount in paid["amount"]], "way": "", "url": "", "topic": "", "size": 0.0}),
    }


def _more_shares(times):
    """Yahoo gives one number for a split, such as 1.5 for a bonus of one share for every two."""
    for before in range(1, 101):
        after = times * before
        if abs(after - round(after)) < 0.002 * before and round(after):
            return split_text(before, round(after))
    return f"Every share becomes {times:.3g}"


def calls(table, clock):
    """Coming earnings calls. clock writes a moment's time of day."""
    when = pd.to_datetime(table["time"], utc=True).dt.tz_convert("America/New_York")
    return _table({
        "day": when.dt.tz_localize(None).dt.normalize(), "ticker": table["ticker"], "text": "", "amount": [clock(moment) for moment in when],
        "way": "", "url": "", "topic": "", "size": 0.0,
    })


def results(tickers, days, guesses, sessions=None):
    """Companies' next reports. A guessed day says so."""
    return _table({
        "day": pd.to_datetime(pd.Series(list(days))).dt.normalize(), "ticker": list(tickers), "text": ["Expected" if str(guess) == "True" else "Confirmed" for guess in guesses],
        "amount": list(sessions) if sessions is not None else "", "way": "", "url": "", "topic": "", "size": 0.0,
    })


# ---------------------------------------------------------------- choosing and counting

def within(table, today, when, days=MONTH):
    """The events of the coming or past days, today included in both, the nearest day first."""
    today = pd.Timestamp(today)
    first, last = (today, today + pd.Timedelta(days=days)) if when == AHEAD else (today - pd.Timedelta(days=days), today)
    return table[table["day"].between(first, last)].sort_values(["day", "size"], ascending=[when == AHEAD, False], kind="stable", ignore_index=True)


def count_text(table, today, when):
    """What stands beside a row, such as 12 new, or an empty text if nothing happened in a month."""
    week, month = (len(within(table, today, when, days)) for days in (WEEK, MONTH))
    if week:
        return f"{week:,} {'coming' if when == AHEAD else 'new'}"
    return f"{month:,} in {MONTH} days" if month else ""


# ---------------------------------------------------------------- foreign money

def flow_text(billions):
    """Bought $58.8B."""
    if abs(billions) < 0.05:
        return "Even"
    return f"{'Bought' if billions > 0 else 'Sold'} ${abs(billions):,.1f}B"


def flows_html(table, column="stocks"):
    """The months as bars from a middle line, newest first."""
    months = table[table["span"].eq("month")]
    largest = months[column].abs().max() or 1
    rows = "".join(
        f'<li><span>{pd.Timestamp(month):%b %Y}</span><i class="mp-bar"><i class="mp-{BOUGHT if value >= 0 else SOLD}" style="--w: {abs(value) / largest * 50:.1f}%"></i></i>'
        f"<b>{html.escape(flow_text(value))}</b></li>"
        for month, value in zip(months["month"][::-1], months[column][::-1])
    )
    return f'<ul class="mp-flows">{rows}</ul>'

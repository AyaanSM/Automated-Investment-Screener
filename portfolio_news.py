"""What is new and what is coming up for the holdings in a portfolio, and the dividends they pay. No Streamlit, no network
and no file access.

The events are the ones on the Market Dashboard (market_pulse.py), for a visitor's own tickers.

Limits: dividends are today's yearly rate times the shares. Companies can cut or stop them at any time, a fund's rate is
what it paid over the past year, and tax isn't taken off. India's data has no company announcements and no payment dates.
"""

import pandas as pd

import filings_engine as filings
import market_pulse as pulse

PAST_DAYS, AHEAD_DAYS = 30, 100  # every company reports within about 100 days
# Rows of the pulse that say what a company, or somebody who knows it well, did
PAST = ("announcements", "calls", "annual-reports", "stakes", "buybacks", "mergers", "splits", "bonus", "paid-dividends")
SAY = {"calls": "Reported its results", "annual-reports": "Yearly report", "paid-dividends": "Dividend a share"}
BUTTONS = {"calls": "Press release", "annual-reports": "Report"}


def _of(found, key, tickers):
    table = found.get(key)
    return pd.DataFrame(columns=pulse.COLUMNS) if table is None else table[table["ticker"].isin(tickers)]


def _join(parts):
    parts = [part for part in parts if len(part)]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=[*pulse.COLUMNS, "button"])


def insiders(trades, money):
    """One event per company for those who bought and one for those who sold, because large companies have dozens a month.
    trades are single trades of the past month, and money writes an amount."""
    if not len(trades):
        return trades
    rows = []
    for (ticker, way), part in trades.groupby(["ticker", "way"], sort=False):
        people = part["text"].nunique()
        did = "bought" if way == pulse.BOUGHT else "sold"
        rows.append({
            "day": part["day"].max(), "ticker": ticker, "text": f"{people} insiders {did} shares in the past month" if people > 1 else f"{part['text'].iloc[0]}, {did} shares",
            "amount": f"{did.capitalize()} {money(part['size'].sum())}", "way": way, "url": "", "topic": "insiders", "size": 0.0,
        })
    return pd.DataFrame(rows, columns=pulse.COLUMNS)


def past(found, tickers, today, money):
    """What happened at these companies in the past month, newest first. found is {row: its events}."""
    parts = []
    for key in PAST:
        part = pulse.within(_of(found, key, tickers), today, pulse.PAST, PAST_DAYS)
        parts.append(part.assign(text=SAY.get(key, part["text"]), button=BUTTONS.get(key, "Open")))
    parts[0] = parts[0][parts[0]["text"].ne(filings.OTHER)]  # says nothing without opening it
    trades = pulse.within(_of(found, "insiders", tickers), today, pulse.PAST, PAST_DAYS)
    parts.append(insiders(trades, money).assign(button="Open"))
    return _join(parts).sort_values(["day", "ticker"], ascending=[False, True], kind="stable", ignore_index=True)


def coming(found, tickers, today):
    """The next results, calls, dividend payments and splits of these companies, soonest first."""
    results = pulse.within(_of(found, "results", tickers), today, pulse.AHEAD, AHEAD_DAYS)
    calls = pulse.within(_of(found, "coming-calls", tickers), today, pulse.AHEAD, AHEAD_DAYS)
    paid = pulse.within(_of(found, "dividends", tickers), today, pulse.AHEAD, AHEAD_DAYS)
    splits = pulse.within(_of(found, "splits", tickers), today, pulse.AHEAD, AHEAD_DAYS)
    # Nearly every call is on the day of the results, and then one line says both
    times = calls.set_index(["ticker", "day"])["amount"].to_dict()
    about = ["Expected results" if text == "Expected" else "Results" for text in results["text"]]
    about = [f"{text}, call at {times.pop(key)}" if (key := (ticker, day)) in times else text for text, ticker, day in zip(about, results["ticker"], results["day"])]
    calls = calls[[key in times for key in zip(calls["ticker"], calls["day"])]]
    parts = [
        results.assign(text=about), calls.assign(text="Call about its results"), paid.assign(text="Pays its dividend", amount=""), splits,
    ]
    return _join([part.assign(button="Open") for part in parts]).sort_values(["day", "ticker"], kind="stable", ignore_index=True)


def income(positions, rates):
    """What each holding pays in a year, largest first: income, rate (a share), share (of today's price) and onCost.

    positions is from portfolio_book.positions, and rates is what a share of each ticker pays in a year. Holdings that pay nothing are left out.
    """
    out = positions[["shares", "price", "cost"]].assign(rate=rates.reindex(positions.index).astype(float))
    out = out[out["rate"] > 0]
    out = out.assign(income=out["shares"] * out["rate"], share=out["rate"] / out["price"], onCost=out["rate"] / out["cost"])
    return out.sort_values("income", ascending=False, kind="stable")

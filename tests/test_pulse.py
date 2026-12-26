"""Checks Market pulse: what counts as new, how each source becomes events, and the pages. No network needed."""

import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fetch_india
import fetch_pulse
import market_pulse as pulse
import pulse_view

TODAY = pd.Timestamp("2026-12-25")


def filing(ticker, form, topic, filed="2026-12-23", also=None):
    return {"ticker": ticker, "filed": filed, "form": form, "topic": topic, "alsoAbout": also, "serious": False, "url": f"https://www.sec.gov/{ticker}"}


def on(*days):
    return pulse.results(["A"] * len(days), list(days), [False] * len(days))


def test_new_is_a_week_and_a_quiet_week_shows_the_month():
    assert pulse.count_text(on("2026-12-25", "2026-12-18", "2026-12-17"), TODAY, pulse.PAST) == "2 new"
    assert pulse.count_text(on("2026-12-10", "2026-10-10"), TODAY, pulse.PAST) == "1 in 30 days"
    assert pulse.count_text(on("2026-12-24"), TODAY, pulse.AHEAD) == ""
    assert pulse.count_text(on("2026-12-25", "2027-01-01", "2027-01-02"), TODAY, pulse.AHEAD) == "2 coming"


def test_the_nearest_day_and_then_the_largest_company_comes_first():
    table = on("2026-12-20", "2026-12-24", "2026-12-24").assign(size=[9, 1, 5])
    assert pulse.within(table, TODAY, pulse.PAST)["size"].tolist() == [5, 1, 9]
    assert pulse.within(on("2027-01-05", "2026-12-28"), TODAY, pulse.AHEAD)["day"].is_monotonic_increasing


def test_each_filing_has_one_place():
    found = pulse.from_filings(pd.DataFrame([
        filing("A", "8-K", "Leadership change"), filing("B", "8-K", "Quarterly results"), filing("C", "8-K", "Write-down of assets", also="Quarterly results"),
        filing("D", "10-K", "Annual report"), filing("E", "SCHEDULE 13D", pulse.STAKE), filing("E", "SCHEDULE 13D", pulse.STAKE),
        filing("F", "SC TO-I", pulse.BUYBACK), filing("G", "S-4", "Merger paperwork"), filing("H", "10-Q", "Quarterly report"),
    ]))
    assert {key: table["ticker"].tolist() for key, table in found.items()} == {
        "announcements": ["A"], "calls": ["B", "C"], "annual-reports": ["D"], "stakes": ["E"], "buybacks": ["F"], "mergers": ["G"],
    }
    assert set(found) <= set(pulse.ROWS)
    assert found["mergers"]["text"].tolist() == ["Filed the plan for a merger"]


def test_an_order_filled_in_pieces_is_one_trade():
    trades = pd.DataFrame({
        "ticker": "A", "date": "2026-12-22", "insider": ["Doe Jane", "Doe Jane", "Doe Jane"], "position": ["Director", "Director", None],
        "kind": ["Sale", "Sale", "Buy"], "shares": 1, "price": 1.0, "value": [100.0, 50.0, 7.0],
    })
    found = pulse.insiders(trades, lambda value: f"${value:.0f}").sort_values("size")
    assert found["amount"].tolist() == ["Bought $7", "Sold $150"] and found["way"].tolist() == ["up", "down"]
    assert found["text"].tolist() == ["Doe Jane", "Doe Jane, Director"]


@pytest.mark.parametrize("before, after, text", [(5, 1, "Every 5 shares become 1"), (1, 4, "Every share becomes 4"), (2, 3, "Every 2 shares become 3"), (3, 2, "Every 3 shares become 2")])
def test_splits_in_words(before, after, text):
    assert pulse.split_text(before, after) == text


def test_indias_splits_and_dividends():
    found = pulse.actions(pd.DataFrame({
        "date": "2026-12-20", "ticker": ["A.NS", "B.NS", "C.NS", "D.NS"], "kind": ["split", "split", "split", "dividend"], "amount": [2.0, 1.5, 1.333333, 7.5],
    }), lambda amount: f"₹{amount:.2f}")
    assert found["bonus"]["text"].tolist() == ["Every share becomes 2", "Every 2 shares become 3", "Every 3 shares become 4"]
    assert found["paid-dividends"]["amount"].tolist() == ["₹7.50"]
    now = pd.Timestamp.now().normalize()
    bars = pd.DataFrame({"date": [now, now, now - pd.Timedelta(days=90)], "ticker": ["A.NS", "B.NS", "C.NS"], "stock splits": [2.0, 0, 5.0], "dividends": [0, 3.0, 1.0]})
    assert fetch_india.past_actions(bars)[["ticker", "kind", "amount"]].values.tolist() == [["A.NS", "split", 2.0], ["B.NS", "dividend", 3.0]]


def test_calls_are_in_new_york_time():
    found = pulse.calls(pd.DataFrame({"time": ["2027-01-06T01:30:00+00:00"], "ticker": ["A"]}), lambda moment: f"{moment:%H:%M}")
    assert found["day"].iloc[0] == pd.Timestamp("2027-01-05") and found["amount"].iloc[0] == "20:30"


def test_newer_trades_replace_only_the_companies_asked():
    def trades(ticker, date, value):
        return {"ticker": ticker, "date": date, "insider": "X", "position": "", "kind": "Buy", "shares": 1, "price": 1, "value": value}

    old = pd.DataFrame([trades("A", "2026-12-20", 1), trades("B", "2026-12-20", 2), trades("B", "2026-11-01", 3)])
    merged = fetch_pulse.merge_trades(old, [trades("A", "2026-12-23", 9)], ["A"], TODAY)
    assert merged[["ticker", "value"]].values.tolist() == [["A", 9], ["B", 2]]


def release(columns="<td>Jul</td><td>Aug</td><td>Sep</td><td>Oct</td>"):
    def line(name, *values):
        return f"<tr><td>1</td><td>{name}</td>{''.join(f'<td>{value}</td>' for value in values)}</tr>"

    parts = [line("Equities, net", "1,248.0", -10.9, -69.4, 58.8, -3.9), line("Treasury Bonds &amp; Notes, net", 1, 1, 1, 1, 1), line("Corporate Bonds, net", 1, 1, 1, 1, 1)]
    return f"International Capital (TIC) data for October 2026. <table><tr><td>Oct-26</td>{columns}</tr>{''.join(parts * 2)}</table>"


def test_foreign_money_adds_private_investors_and_governments():
    table = fetch_pulse.read_release(release())
    assert table["month"].tolist() == ["2026-10", "2026-07", "2026-08", "2026-09", "2026-10"] and table["span"].tolist() == ["year", *["month"] * 4]
    assert table["stocks"].tolist() == [2496.0, -21.8, -138.8, 117.6, -7.8]
    with pytest.raises(ValueError):
        fetch_pulse.read_release(release("<td>Jun</td><td>Jul</td><td>Aug</td><td>Sep</td>"))
    assert pulse.flow_text(-3.9) == "Sold $3.9B" and pulse.flow_text(58.8) == "Bought $58.8B" and pulse.flow_text(0.01) == "Even"


def test_what_a_source_says_cant_become_html():
    table = pulse.results(["A"], ["2026-12-28"], [False]).assign(text="<script>", url='https://x"onclick=', amount="<b>")
    text = pulse_view.events_html(table, {"A": "<i>Name"})
    assert "<script>" not in text and "<i>Name" not in text and 'x"onclick' not in text


def draw(code):
    import streamlit as st

    import indian_market_view
    import look
    import markets_view

    st.session_state["country"] = code
    (markets_view if code == "us" else indian_market_view).draw_markets(look.colors(False))


@pytest.mark.parametrize("code, key", [("us", key) for key in (None, "nonsense", *pulse.ROWS)] + [("in", key) for key in (None, "bonus", "paid-dividends", "results", "industries")])
def test_every_row_opens(code, key):
    app = AppTest.from_function(draw, kwargs={"code": code}, default_timeout=60)
    app.session_state["view" if code == "us" else "in_view"] = pulse_view.VIEW
    if key:
        app.query_params[pulse_view.PARAM] = key
    app.run()
    assert not app.exception

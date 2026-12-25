"""Draws the earnings calls on a stock's page: what is coming, how the past ones went, and links to read or hear them."""

import html

import numpy as np
import pandas as pd
import streamlit as st

import blocks
import countries
import country_choice
import earnings_calls as calls
import tool_data as data

OPEN = 4  # calls shown before the rest unfolds
ARROW = '<span aria-hidden="true"> ↗</span>'
WORDS = (
    ("Earnings call", "A phone or web meeting where managers explain the latest results and answer questions from analysts"),
    ("Profit per share", "The quarter's net profit divided by the number of shares, also called EPS. The forecast is the average of analysts' estimates, "
                         "which can leave out one-time items. Forecasts are on record for the latest four quarters or so"),
    ("Sales growth", "The quarter's sales against the same quarter a year before"),
    ("Net margin", "Net profit as a share of sales"),
    ("Stock move", "From the last closing price before the results to the closing price on the trading day after them"),
)


def _style(c):
    down = "#b3261e" if c["surface"] == "#ffffff" else "#f28b82"
    st.html(f"""<style>
    .calls-top {{display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px 24px;}}
    .calls-top div {{font-size: var(--table); line-height: 20px; color: {c["muted"]};}}
    .calls-top b {{display: block; font-size: var(--block-title); font-weight: 500; line-height: 26px; color: {c["ink"]};}}
    .calls-go {{display: flex; flex-wrap: wrap; align-items: center; gap: 10px 12px; margin: 16px 0 4px;}}
    .calls-go a, .calls-chips > * {{border: 1px solid {c["edge"]}; border-radius: 10px; font-size: var(--text); font-weight: 500; text-decoration: none; white-space: nowrap; color: {c["ink"]};}}
    .calls-go a {{padding: 9px 16px; line-height: 24px; background: {c["accent"]}; border-color: {c["accent"]}; color: {c["on_accent"]};}}
    .calls-go small {{font-size: var(--small); line-height: 20px; color: {c["muted"]};}}
    .calls-ask {{border-radius: 12px; background: {c["tint"]}; padding: 14px 18px; margin: 14px 0 16px;}}
    .calls-ask h3 {{font-size: var(--text); font-weight: 600; line-height: 22px; margin: 0 0 6px; padding: 0; color: {c["ink"]};}}
    .calls-ask ul {{margin: 0 !important; padding: 0 0 0 18px !important;}}
    .calls-ask li {{margin: 0 0 4px; font-size: var(--text); line-height: 23px; color: {c["muted"]};}}
    .calls-ask li b {{font-weight: 500; color: {c["ink"]};}}
    .calls-row {{display: grid; grid-template-columns: 1.15fr 1.5fr .8fr .9fr .8fr auto; gap: 4px 24px; align-items: center; padding: 12px 0; border-top: 1px solid {c["rule"]};}}
    .calls-row > div {{font-size: var(--text); line-height: 22px; color: {c["ink"]}; font-variant-numeric: tabular-nums; min-width: 0;}}
    .calls-row small {{display: block; font-size: var(--small); line-height: 18px; color: {c["muted"]};}}
    .calls-row .when {{font-weight: 500;}}
    .calls-row .when small {{font-weight: 400;}}
    .calls-row .up, .calls-row .Beat {{color: {c["accent"]};}}
    .calls-row .down, .calls-row .Missed {{color: {down};}}
    .calls-row .none {{color: {c["soft"]};}}
    .calls-row i {{font-style: normal; font-weight: 500;}}
    .calls-chips {{display: flex; gap: 8px;}}
    .calls-chips > * {{padding: 6px 12px; line-height: 22px;}}
    .calls-chips span {{color: {c["faded"]}; border-color: {c["rule"]};}}
    .calls-chips a:hover {{border-color: {c["accent"]}; color: {c["accent"]};}}
    .calls-more summary {{cursor: pointer; width: fit-content; padding: 11px 0; font-size: var(--text); font-weight: 500; color: {c["ink"]}; text-decoration: underline;}}
    .calls-more[open] summary {{color: {c["muted"]};}}
    @media (max-width: 1000px) {{
      .calls-top {{grid-template-columns: 1fr 1fr;}}
      .calls-row {{grid-template-columns: repeat(4, 1fr); gap: 10px 16px; padding: 16px 0; align-items: start;}}
      .calls-row .when, .calls-chips {{grid-column: 1 / -1;}}
    }}
    @media (max-width: 640px) {{
      .calls-row {{grid-template-columns: 1fr 1fr;}}
      .calls-go a {{flex: 1 1 100%; text-align: center;}}
      .calls-chips > * {{flex: 1; text-align: center; padding: 10px 8px !important;}}
    }}
    </style>""")


def _day(when):
    return f"{when:%b} {when.day}, {when.year}"


def _local(stamp, country):
    return pd.Timestamp(stamp, unit="s", tz="UTC").tz_convert(country.zone)


def _amount(value, currency, country):
    """Earnings per share. A forecast in another currency than the share price names it."""
    if not np.isfinite(value):
        return "n/a"
    return countries.exact(value, country) if currency == country.currency else f"{value:,.2f} {html.escape(currency)}"


def _change(value, text):
    return f'<span class="{"up" if value > 0 else "down" if value < 0 else ""}">{text}</span>' if np.isfinite(value) else '<span class="none">n/a</span>'


def _coming(company, row, now, country):
    """(label, date, note) for the next call or results."""
    call = company["callTime"] if company is not None else np.nan
    if pd.notna(call) and _local(call, country) > now:
        when = _local(call, country)
        return "Next call", _day(when), f"{when:%A}, {when.hour % 12 or 12}:{when:%M %p}, {country.city} time"
    stamp = company["nextResults"] if company is not None else np.nan
    when = _local(stamp, country) if pd.notna(stamp) else pd.NaT
    guess = company is None or str(company["nextIsEstimate"]) == "True"
    if pd.isna(when) or when.normalize() < now.normalize():
        saved = pd.to_datetime(row.get("nextEarnings"))
        when, guess = (saved.tz_localize(country.zone), str(row.get("nextEarningsIsEstimate")) == "True") if pd.notna(saved) else (pd.NaT, True)
    if pd.isna(when) or when.normalize() < now.normalize():
        return "Next results", "Not announced", "No date is known yet"
    return "Next results", _day(when), "An estimate from past dates" if guess else "The call usually follows the same day"


def _tiles(found, company, row, now, country):
    out = [_coming(company, row, now, country)]
    if found and pd.notna(found[0].day):
        last, call = found[0], company["callTime"] if company is not None else np.nan
        note = f"For the quarter to {_quarter(last.end)}"
        if pd.notna(call) and abs(_local(call, country).tz_localize(None).normalize() - last.day) <= calls.SAME_EVENT and _local(call, country) <= now:
            when = _local(call, country)
            out.append(("Latest call", _day(when), note))
        else:
            out.append(("Latest results", _day(last.day), note))
        beat, judged = calls.record(found)
        if judged:
            out.append(("Beat the forecast", f"{beat} of {judged} times", "Profit per share against analysts' average"))
        usual = calls.usual_move(found)
        if usual is not None:
            out.append(("Usual stock move", f"{usual:.1%} up or down", "In the two days around results"))
    return "".join(f"<div>{html.escape(name)}<b>{html.escape(value)}</b>{html.escape(note)}</div>" for name, value, note in out)


def _quarter(end):
    return f"{end - pd.Timedelta(days=5):%b %Y}"  # one that ends in the first days of a month belongs to the month before


def _chip(url, text, about):
    if not url:
        return f'<span title="Not on record">{text}</span>'
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener" title="{about}">{text}</a>'


def _line(call, country):
    against = f'{_amount(call.forecast, call.currency, country)} expected' if np.isfinite(call.forecast) else ""
    judged = f' <i class="{call.verdict}">{call.verdict}</i>' if call.verdict else ""
    margin = f"{call.margin:.1%}" if np.isfinite(call.margin) else '<span class="none">n/a</span>'
    cells = [
        f'<div class="when">{_day(call.day)}<small>Quarter to {_quarter(call.end)}</small></div>' if pd.notna(call.day)
        else f'<div class="when">Quarter to {_quarter(call.end)}<small>Date not on record</small></div>',
        f"<div><small>Profit per share</small>{_amount(call.eps, call.currency, country)}{judged}<small>{against}</small></div>",
        f'<div><small>Sales growth</small>{_change(call.sales_growth, f"{call.sales_growth:+.1%}")}</div>',
        f"<div><small>Net margin</small>{margin}</div>",
        f'<div><small>Stock move</small>{_change(call.move, f"{call.move:+.1%}")}</div>',
    ]
    if country.filings:
        cells.append(f'<div class="calls-chips">{_chip(call.results, "Results", "The press release, and slides if the company filed them")}{_chip(call.report, "Full report", "The quarterly or annual report")}</div>')
    return f'<div class="calls-row">{"".join(cells)}</div>'


def draw(ticker, row, periods, reports, colors):
    """The whole block, for a stock of the visitor's country. row is its line in the scan table."""
    country = country_choice.current()
    now = pd.Timestamp.now(tz=country.zone)
    company, saved = data.next_call_of(ticker), data.load("calls")
    results = saved[saved["ticker"].eq(ticker)]
    bars = data.load_bars(ticker)
    closes = bars["close"] if len(bars) else pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    found = calls.history(results, periods, reports, closes, country)

    _style(colors)
    site, address, what = calls.source(ticker, country)
    link = f'<a href="{address}" target="_blank" rel="noopener">{what}{ARROW}</a>'
    out = f'<div class="calls-top">{_tiles(found, company, row, now, country)}</div>'
    out += f'<div class="calls-go">{link}<small>Opens {site}, a separate site. Smaller companies may have none.</small></div>'
    asked = calls.questions(found)
    if asked:
        lines = "".join(f"<li><b>{html.escape(fact)}</b> {html.escape(question)}</li>" for fact, question in asked)
        out += f'<div class="calls-ask"><h3>What to look for in the latest call</h3><ul>{lines}</ul></div>'
    out += "".join(_line(call, country) for call in found[:OPEN])
    if len(found) > OPEN:
        rest = "".join(_line(call, country) for call in found[OPEN:])
        out += f'<details class="calls-more"><summary>Show {len(found) - OPEN} earlier</summary>{rest}</details>'
    if not found:
        out += '<p class="block-note">No past results are on record for this company.</p>'
    st.html(out)
    blocks.words(WORDS)

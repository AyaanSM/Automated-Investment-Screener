"""Parts of a stock's page that sum it up: the short summary, the key ratios in context, the analyst estimates, what
changed in the latest quarter, the growth cards and the shareholding pattern.

Only drawing happens here. The math is in stock_brief.py and stock_facts.py. company_page.py decides where each part goes.
Every table keeps its first column in view, because on a phone the others are swiped.
"""

import html

import numpy as np
import pandas as pd
import streamlit as st

import blocks
import countries
import country_choice
import ownership_engine as ownership
import statement_tables as tables
import stock_brief as brief
import stock_facts as facts
import tool_data as data
from statements import YEAR
from stock_view import dollars

BLANK = '<td class=""></td>'  # a cell that has nothing to say
COMPARED_AS = {"EV / EBITDA": "evEbitda", "Price / Book": "pb"}  # a multiple in stock_facts.valuation, and in stock_brief.COMPARED
RECENT_TRADES = 90  # days of insider trades that count as this quarter's
SPANS = (("10Y", "10 years"), ("5Y", "5 years"), ("3Y", "3 years"))
OWNERS = {  # what a group of owners is called, and who is in it
    "institutions": ("Institutions", "Funds, banks, insurers and pensions"), "insiders": ("Insiders", "Managers, directors and founders"),
    "public": ("Public", "Everyone else"),
}


def market():
    """The index a stock is held against, as people call it."""
    return country_choice.current().index_name


def exact(value, digits=2):
    """A price or another amount in full, in the visitor's currency."""
    return countries.exact(value, country_choice.current(), digits)


def count(value):
    """A number of shares in the words that amounts use: 1.2B or 88.7 crore."""
    return dollars(value).replace(country_choice.current().sign, "")


def written(value, form):
    """form.format(value), with the digits grouped the Indian way in India."""
    digits = {"{:,.0f}": 0, "{:,.1f}": 1, "{:,.2f}": 2}.get(form)
    country = country_choice.current()
    return form.format(value) if digits is None or country is countries.US else countries.grouped(value, digits, country)


def cell(text, kind=""):
    return f'<td class="{kind if text else "none"}">{text or "n/a"}</td>'


def moved(value):
    """A change in percent, green when it is up and red when it is down."""
    return cell("" if pd.isna(value) else f"{value * 100:+,.1f}%", "up" if value > 0 else "down" if value < 0 else "")


def numbers(head, body, bars=""):
    """A small table. head holds the columns' titles as HTML, and body holds (name, cells, whether it belongs to the row above)."""
    head = f'<thead><tr><th></th>{"".join(f"<th scope='col'>{name}</th>" for name in head)}</tr></thead>' if head else ""
    rows = "".join(f'<tr{" class='sub'" if sub else ""}><th scope="row">{name}</th>{"".join(cells)}</tr>' for name, cells, sub in body)
    return f'<div class="co-numbers"><table>{head}<tbody>{bars}{rows}</tbody></table></div>'


def style(c):
    down = "#b3261e" if c["surface"] == "#ffffff" else "#f28b82"
    st.html(f"""<style>
    .st-key-company .up {{color: {c["accent"]};}}
    .st-key-company .down {{color: {down};}}

    /* The summary */
    .co-brief {{display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px;}}
    .co-brief section, .co-grow section {{border: 1px solid {c["line"]}; border-radius: 12px; padding: 14px 18px; min-width: 0;}}
    :is(.co-brief, .co-grow) h3 {{font-size: var(--text); font-weight: 600; line-height: 22px; margin: 0 0 6px; padding: 0; color: {c["ink"]};}}
    .co-brief h3 i {{display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 8px; background: {c["soft"]};}}
    .co-brief .good h3 i {{background: {c["accent"]};}}
    .co-brief .risk h3 i {{background: {down};}}
    .co-brief p {{font-size: var(--text); line-height: 23px; margin: 0 0 6px; color: {c["muted"]};}}
    .co-brief .co-range {{margin-top: 10px;}}
    .co-brief .co-more[open] summary {{margin-bottom: 2px;}}

    /* Key ratios in context, and the estimates */
    .co-card td small.up {{color: {c["accent"]};}}
    .co-card td small.down {{color: {down};}}
    .co-card.tall td:nth-child(2) {{font-weight: 500;}}
    .co-card td small {{display: inline-block; width: 64px; margin-left: 8px; text-align: left; font-size: var(--small); color: {c["muted"]};}}
    .co-card.tall :is(th, td.none):nth-child(n+3) {{padding-right: 72px;}}
    .co-est td.up {{color: {c["accent"]};}}
    .co-est td.down {{color: {down};}}
    .co-est th[scope="row"] small {{margin-left: 6px; font-size: var(--small); font-weight: 400; color: {c["muted"]};}}
    .co-est :is(th, td):first-child {{min-width: 0; max-width: none; white-space: nowrap;}}
    .co-est.co-peers :is(th, td) {{padding: 6px 4px;}}
    .co-est.co-peers :is(th, td):first-child {{padding-left: 24px;}}
    .co-est.co-peers :is(th, td):last-child {{padding-right: 24px;}}
    .co-est.co-peers thead th {{padding-top: 0; padding-bottom: 4px;}}
    .co-est.co-peers thead tr.over th {{padding-top: 6px; padding-bottom: 0;}}
    .co-est thead small {{display: inline; margin-left: 6px;}}
    /* The three tables stand in one row, and the last two move below when the first needs the width. */
    .co-estimates {{display: flex; flex-wrap: wrap; row-gap: 14px; margin: 0 -24px; overflow: hidden;}}
    .co-estimates > * {{flex: 1000 1 auto; max-width: 100%; margin: 0;}}
    .co-estimates > .co-views {{display: flex; flex-grow: 1;}}
    .co-views .co-table {{flex: 1 1 auto; position: relative; z-index: 2; margin: 0 0 0 -1px;}}
    .co-views .co-table table {{border-left-width: 1px;}}
    .co-estimates .co-est.co-peers:not(:last-child) :is(th, td):last-child {{padding-right: 8px;}}
    .co-views .co-est.co-peers + .co-est :is(th, td):first-child {{padding-left: 8px;}}
    .co-split {{display: flex; gap: 2px; height: 10px; margin: 14px 0 8px;}}
    .co-split i {{flex: var(--part) 0 0; min-width: 2px; background: {c["accent"]};}}
    .co-split i:first-child {{border-radius: 5px 0 0 5px;}}
    .co-split i:last-child {{border-radius: 0 5px 5px 0;}}
    .co-split i.b {{background: {c["soft"]};}}
    .co-split i.c {{background: {c["rule"]};}}
    .co-legend {{display: flex; flex-wrap: wrap; gap: 4px 20px; font-size: var(--table); line-height: 20px; color: {c["muted"]};}}
    .co-legend b {{font-weight: 500; color: {c["ink"]};}}
    .co-legend i {{display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; background: {c["accent"]};}}
    .co-legend .b i {{background: {c["soft"]};}}
    .co-legend .c i {{background: {c["rule"]};}}

    /* This quarter, and the growth cards */
    .co-quarter {{display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 18px 28px;}}
    .co-quarter div {{font-size: var(--table); line-height: 20px; color: {c["muted"]};}}
    .co-quarter b {{display: block; font-size: var(--block-title); font-weight: 600; line-height: 28px; color: {c["ink"]}; font-variant-numeric: tabular-nums;}}
    .co-quarter small {{font-size: var(--small);}}
    .co-quarter span {{font-weight: 500;}}
    .co-grow {{display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px;}}
    .co-grow p {{display: flex; justify-content: space-between; gap: 8px; margin: 0; font-size: var(--table); line-height: 30px; color: {c["muted"]};}}
    .co-grow b {{font-weight: 500; color: {c["ink"]}; font-variant-numeric: tabular-nums;}}
    .co-grow b.none {{font-weight: 400; color: {c["soft"]};}}
    .co-more summary {{cursor: pointer; font-size: var(--text); font-weight: 500; line-height: 32px; color: {c["link"]};}}
    .co-more[open] summary {{margin-bottom: 12px;}}

    /* The shareholding pattern */
    .co-own > div {{display: none;}}
    .co-own:has(.o0:checked) > .p0, .co-own:has(.o1:checked) > .p1, .co-own:has(.o2:checked) > .p2 {{display: block;}}
    .co-own > .co-groups {{display: flex;}}
    .co-own th small {{display: block; font-size: var(--small); font-weight: 400; line-height: 18px; color: {c["muted"]};}}
    .co-own .co-table {{margin-top: 14px;}}
    .co-own .co-table :is(th, td) {{padding-top: 8px; padding-bottom: 8px;}}
    .co-own .co-table :is(th, td):first-child {{min-width: 240px; max-width: 420px;}}
    .co-own tbody.more tr.head th {{font-weight: 500; color: {c["ink"]}; padding-top: 12px;}}
    .co-own .co-split {{max-width: 720px;}}
    .co-own .co-swipe {{display: none;}}
    @media (max-width: 1000px) {{
      .co-brief {{grid-template-columns: minmax(0, 1fr); gap: 10px;}}
      .co-grow {{grid-template-columns: 1fr 1fr;}}
    }}
    @media (max-width: 640px) {{
      .co-grow {{gap: 10px;}}
      .co-grow section {{padding: 12px 12px 8px;}}
      .co-grow h3 {{min-height: 44px;}}
      .co-quarter {{grid-template-columns: 1fr 1fr; gap: 14px 16px;}}
      .co-own .co-swipe {{display: block;}}
      .co-estimates {{margin: 0 -16px;}}
      .co-estimates > .co-views {{flex-direction: column; flex-basis: 100%; gap: 14px;}}
      .co-views .co-table {{margin: 0;}}
      .co-views .co-table table {{border-left-width: 0;}}
      .co-views .co-table :is(th, td) {{min-width: 0; max-width: none;}}
      .co-est {{--names: 144px;}}
      .co-est thead tr.over span small {{display: block; margin: 0;}}
      .co-estimates .co-est.co-peers.co-est :is(th, td):first-child {{padding-left: 16px;}}
      .co-estimates > .co-est :is(th, td):first-child {{min-width: var(--names); max-width: var(--names);}}
      .co-estimates > .co-est :is(th, td):not(:first-child) {{padding-right: 7px;}}
      .co-estimates .co-views .co-est.co-peers.co-est :is(th, td):last-child {{padding-right: 16px;}}
      .co-own .co-table {{--names: 146px;}}
      .co-own .co-table :is(th, td) {{padding-right: 6px; white-space: normal;}}
      .co-own .co-table :is(th, td):first-child {{min-width: var(--names); max-width: var(--names); padding-left: 16px;}}
      .co-card.tall td {{padding-left: 6px;}}
      .co-card.tall th:first-child {{white-space: normal;}}
      .co-own .co-table tbody.more th:first-child {{padding-left: 26px;}}
      .co-card td small {{display: block; width: auto; margin: 0; text-align: right; font-size: var(--small); line-height: 16px;}}
      .co-card.tall :is(th, td.none):nth-child(n+3) {{padding-right: 0;}}
      .co-card.tall :is(th, td) {{padding-top: 5px; padding-bottom: 5px;}}
    }}
    </style>""")


def _tone(value, better=brief.HIGHER):
    """The color of a change: green when it is good for owners, red when it is bad."""
    if pd.isna(value) or value == 0:
        return ""
    return "up" if (value > 0) == (better == brief.HIGHER) else "down"


def _money(value):
    """An amount with two decimals, as analysts write it."""
    if pd.isna(value):
        return ""
    if country_choice.current() is not countries.US:
        return dollars(value)
    size, unit = next(((size, unit) for size, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")) if abs(value) >= size), (1, ""))
    return f"{'-' if value < 0 else ''}${abs(value) / size:,.2f}{unit}"


# ---------------------------------------------------------------- the summary


def _ratio(value, percent):
    return "" if pd.isna(value) else f"{value * 100:,.1f}%" if percent else f"{value:,.1f}" if abs(value) >= 10 else f"{value:,.2f}"


def summary(periods, row, compared, price_range):
    """What is good, what is risky, and whether the price is high for this stock."""
    (good, more_good), (bad, more_bad) = brief.highlights(periods, row)
    unread = "Its statements can't be read yet." if not len(periods) else ""

    def lines(points):
        return "".join(f"<p>{html.escape(point)}</p>" for point in points)

    def box(kind, title, points, others=()):
        rest = f'<details class="co-more"><summary>Show {len(others)} more</summary>{lines(others)}</details>' if others else ""
        return f'<section class="{kind}"><h3><i></i>{title}</h3>{lines(points)}{rest}</section>'

    verdict = brief.price_verdict(compared)
    if verdict:
        level, line = verdict
        title = {"cheap": "Cheaper than usual", "usual": "Priced about as usual", "expensive": "More expensive than usual"}[level]
        text = f"{line.name} is {_ratio(line.now, False)}. Its usual level over the past years is {_ratio(line.usual, False)}"
        text += f", and the middle of its competitors is {_ratio(line.rivals, False)}." if pd.notna(line.rivals) else "."
    else:
        title, text = "Price against its past", "There isn't enough history to say what is usual for this stock."
    return (
        box("good", "What looks good", good or [unread or "Nothing stood out in the checks."], more_good) + box("risk", "What to watch", bad or [unread or "Nothing else stood out." if more_bad else unread or "Nothing stood out. That doesn't make it safe."], more_bad)
        + f'<section><h3><i></i>{title}</h3><p>{html.escape(text)}</p>{price_range}</section>'
    )


# ---------------------------------------------------------------- the cards


def _against(line, other):
    """The figure to compare with, and beside it in a word how the stock stands against it."""
    if pd.isna(other):
        return cell("")
    side = brief.side(line.now, other, line.percent)
    if line.key in brief.PRICED:
        word = {-1: "cheaper", 0: "similar", 1: "pricier"}[side]
    else:
        word = {-1: "lower", 0: "similar", 1: "higher"}[side]
    return f'<td>{_ratio(other, line.percent)}<small class="{_tone(side, line.better)}">{word}</small></td>'


def draw_cards(row, expected, today, compared, past_years, rivals):
    """The key ratios against the stock's own past and its competitors, then what the whole company costs.

    A multiple has one place on the page: the comparison if it is there, else the second card."""
    def plain(value, form):
        return "" if pd.isna(value) else form.format(value)

    def card(title, inside, kind=""):
        return f'<section class="co-card {kind}"><h3>{title}</h3>{inside}</section>'

    past = f"Past {past_years} years" if past_years else "Past years"
    lines = [(html.escape(line.name), [cell(_ratio(line.now, line.percent)), _against(line, line.usual), _against(line, line.rivals)], False) for line in compared]
    against = f"Competitors: {html.escape(', '.join(countries.short(name) for name in rivals))}. " if rivals else ""
    inside = numbers(["Now", past, "Competitors"], lines) + f"<p>{against}Both columns show the middle value.{' Debt here is without leases.' if any(line.key == 'debtToEquity' for line in compared) else ''}</p>" if lines else "<p>There isn't enough history to compare.</p>"
    out = card("Against its past and its competitors", inside, "tall")
    shown = {"P/E", *(name for name, key in COMPARED_AS.items() if any(line.key == key for line in compared))}  # the P/E is also a key number
    multiples = []
    for name, (last, coming) in facts.valuation(row, expected, today).items():
        multiples += [(name, last)] if name not in shown and pd.notna(last) else []
        multiples += [(f"{name}, next 12 months", coming)] if pd.notna(coming) else []
    out += card("Capital structure", numbers([], [
        *((name, [cell(_money(value))], False) for name, value in facts.capital(row).items() if pd.notna(value)),
        *([("Debt to equity", [cell(f'{row["debtToEquity"]:.2f}x')], False)] if pd.notna(row["debtToEquity"]) else []),
        *((name, [cell(plain(value, "{:,.1f}x"))], False) for name, value in multiples),
    ]))
    st.html(f'<div class="co-cards">{out}</div>')


# ---------------------------------------------------------------- analyst estimates


def _filled(value, form):
    """A figure, or a pale n/a when there is none."""
    return cell("n/a", "none") if pd.isna(value) else cell(written(value, form))


def _changed(value, digits=1):
    """A change in green or red, as a cell. One too large to mean anything is left out."""
    if pd.isna(value) or abs(value) > brief.FARTHEST:
        return cell("n/a", "none")
    value = round(value * 100, digits)
    return cell(f"{value:+,.{digits}f}%" if value else "0%", _tone(value))


def _sales_unit(sales):
    """The unit that suits every sales figure in the table: its name, its size and the form of the figures."""
    if country_choice.current() is countries.INDIA:
        return "₹ crore", countries.CRORE, "{:,.0f}"
    largest = max((value for value in sales if pd.notna(value)), default=0)
    return ("$ billion", 1e9, "{:,.2f}") if largest >= 1e9 else ("$ million", 1e6, "{:,.1f}")


def _estimate_table(years, quarters):
    """One row per period, with the figures for sales and for profit per share in two groups of columns."""
    periods = [*years, *quarters]
    unit, size, form = _sales_unit([p.sales for p in periods])
    sign = "₹" if country_choice.current() is countries.INDIA else "$"
    groups = {
        f"Sales<small>{unit}</small>": [
            ("Average", [p.sales / size for p in periods], form), ("Change", [p.sales_growth for p in periods], None),
            ("Lowest", [p.sales_range[0] / size for p in periods], form), ("Highest", [p.sales_range[1] / size for p in periods], form),
        ],
        f"Profit per share<small>{sign}</small>": [
            ("Average", [p.eps for p in periods], "{:,.2f}"), ("Change", [p.eps_growth for p in periods], None),
            ("Lowest", [p.eps_range[0] for p in periods], "{:,.2f}"), ("Highest", [p.eps_range[1] for p in periods], "{:,.2f}"),
        ],
        "": [("Analysts", [p.analysts if p.analysts > 0 else np.nan for p in periods], "{:,.0f}")],
    }
    if not any(p.sales > 0 for p in periods):  # such as a drug company that has nothing to sell yet
        groups.pop(next(iter(groups)))
    # A column without a single figure is left out.
    groups = {name: kept for name, inside in groups.items() if (kept := [column for column in inside if any(pd.notna(value) for value in column[1])])}
    columns = [(*column, not i) for inside in groups.values() for i, column in enumerate(inside)]

    def line(i, period):
        kind = "quarter" if i >= len(years) else "forecast" if period.forecast else "reported"
        out = ""
        for _, values, form, first in columns:
            # A year already reported has no range and no analysts, so its cells stay empty.
            text = BLANK if not period.forecast and pd.isna(values[i]) else _changed(values[i]) if form is None else _filled(values[i], form)
            out += text.replace('class="', 'class="first ', 1) if first else text
        return f'<tr><th scope="row">{period.name}<small>{kind}</small></th>{out}</tr>'

    over = "".join(f'<th scope="colgroup" colspan="{len(inside)}" class="first"><span>{name}</span></th>' for name, inside in groups.items())
    head = "".join(f'<th scope="col" class="{"first" if first else ""}">{name}</th>' for name, _, _, first in columns)
    body = "".join(line(i, period) for i, period in enumerate(periods))
    return f'<div class="co-table co-peers co-est" tabindex="0"><table><thead><tr class="over"><th></th>{over}</tr><tr><th>Period</th>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _small_table(title, headings, lines):
    """A table of a few rows. Each line is a name, its cells and whether it is the one that counts."""
    head = "".join(f'<th scope="col">{name}</th>' for name in headings)
    body = "".join(f'<tr class="{"own" if main else ""}"><th scope="row">{name}</th>{"".join(cells)}</tr>' for name, cells, main in lines)
    return f'<div class="co-table co-peers co-est"><table><thead><tr class="over"><th colspan="{len(headings) + 1}">{title}</th></tr><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _targets(row, expected):
    """Where analysts see the price in a year, and what they say to do. These are their views, passed on as they are."""
    low, mean, high, asked = (facts.number(expected, f"target{name}") for name in ("Low", "Mean", "High", "Analysts"))
    price, out = row["price"], ""
    if mean > 0 and high >= low > 0 and price > 0:
        lines = [(name, [cell(exact(value)), _changed(value / price - 1)], name == "Average") for name, value in (("Highest", high), ("Average", mean), ("Lowest", low))]
        title = f"Price target<small>{asked:.0f} analysts</small>" if asked > 1 else "Price target"
        out += _small_table(title, ["Price", "From today"], [*lines, ("Price today", [cell(exact(price)), BLANK], False)])
    votes = [max(0, facts.number(expected, name)) for name in ("buys", "holds", "sells")]  # a missing count is 0
    if total := sum(votes):
        lines = [(name, [cell(f"{vote:.0f}"), cell(f"{vote / total:.0%}")], False) for name, vote in zip(("Buy", "Hold", "Sell"), votes)]
        out += _small_table(f"Ratings<small>{total:.0f} analysts</small>", ["Analysts", "Share"], lines)
    return out


def draw_estimates(row, expected, today):
    years, quarters = facts.estimates(expected), facts.coming_quarters(expected, today)
    if not years and not quarters:
        st.html('<p class="co-note">No analyst forecasts on record. Few or no analysts follow this company.</p>')
        return
    views = f'<div class="co-views">{targets}</div>' if (targets := _targets(row, expected)) else ""
    st.html(f'<div class="co-estimates">{_estimate_table(years, quarters)}{views}</div>')
    change = facts.number(row, "forecastChange")
    if pd.notna(change) and years:
        ahead = "their profit forecast for the next 12 months"
        text = f"Analysts have {'raised' if change > 0 else 'cut'} {ahead} by {abs(change):.1%} in the past 90 days." if abs(change) >= 0.005 else f"Analysts have kept {ahead} about the same over the past 90 days."
        if change <= -1:
            text = "Analysts expected a profit for the next 12 months 90 days ago, and now they expect a loss."
        st.html(f'<p class="co-note">{text}</p>')
    blocks.words([
        ("Average", "The average of what analysts expect, and the reported figure for a year that is over. Forecasts are often too hopeful"), ("Change", "For a year it is against the year before, and for a quarter against the same quarter a year before"),
        ("Profit per share", "The profit that belongs to one share, also called EPS. Analysts leave out one-off costs, so it can differ from the reported figure"),
        ("Lowest and highest", "The most careful and the most hopeful analyst. Far apart means that they disagree"),
        ("Price target", "Where analysts think the price will be in about a year"),
    ])


# ---------------------------------------------------------------- the latest quarter


def draw_quarter(ticker, changes, today):
    """What moved in the latest quarter, a figure each."""
    def tile(name, value, note):
        return f"<div>{name}<b>{value}</b><small>{note}</small></div>"

    out = []
    for line in changes:
        if line.kind == "percent":
            value, points = f"{line.now * 100:,.1f}%", round(line.change * 100, 1)
            change = "" if pd.isna(points) else f"{points:+,.1f} points" if points else "No change"
        else:
            value, change = dollars(line.now), f"{line.change:+.1%}" if pd.notna(line.change) else ""
        if change:
            note = f'<span class="{_tone(round(line.change, 3), line.better)}">{change}</span> on {line.ago}'
        else:
            note = f"{dollars(line.before)} {line.ago}" if pd.notna(line.before) else ""
        out.append(tile(line.name, value, note))
    owners, trades = data.load("owners"), data.load("trades")
    counted = brief.large_owners(owners[owners["ticker"].eq(ticker)])
    if counted:
        added, cut, known = counted
        out.append(tile("Large owners", f"{added} bought, {cut} sold", f"Of the {known} largest institutions"))
    if country_choice.current().filings:
        since = f"{today - pd.Timedelta(days=RECENT_TRADES):%Y-%m-%d}"
        bought, sold = brief.insider_balance(trades[trades["ticker"].eq(ticker) & trades["date"].ge(since)])
        value = "No trades" if not bought and not sold else f"{dollars(bought)} bought" if not sold else f"{dollars(sold)} sold"
        note = f"{dollars(bought)} bought, past 3 months" if bought and sold else "By managers and directors, past 3 months"
        out.append(tile("Insiders", value, note))
    missing = "No quarterly figures on record." if country_choice.current().filings else "Yahoo Finance has no recent quarterly figures for this company. Its yearly figures are under Financials."
    st.html(f'<div class="co-quarter">{"".join(out)}</div>' if out else f'<p class="co-note">{missing}</p>')


# ---------------------------------------------------------------- the growth cards


def draw_growth(found, periods):
    """Four cards: how fast sales, profit and the share price grew each year, and the return on equity."""
    boxes = tables.growth_boxes(periods) if len(periods) else {}
    blank = {span: float("nan") for span, _ in (*SPANS, ("Latest", ""))}

    def card(title, rates, last):
        lines = "".join(
            f'<p>{name}<b class="{"none" if pd.isna(rate) else ""}">{"n/a" if pd.isna(rate) else f"{rate * 100:,.0f}%".replace("-0%", "0%")}</b></p>'
            for name, rate in ((name, rates[span]) for span, name in (*SPANS, last))
        )
        return f"<section><h3>{title}</h3>{lines}</section>"

    price = {span: own for span, (own, *_) in found.items()}
    st.html(
        '<div class="co-grow">' + card("Sales growth a year", {**blank, **dict(boxes.get("Sales growth", []))}, ("Latest", "Past year"))
        + card("Profit growth a year", {**blank, **dict(boxes.get("Profit growth", []))}, ("Latest", "Past year"))
        + card("Share price growth a year", price, ("1Y", "1 year"))
        + card("Return on equity", {**blank, **dict(boxes.get(tables.EQUITY_RETURN, []))}, ("Latest", "Last year")) + "</div>"
    )
    years = len(tables.pick(periods, YEAR)) if len(periods) else 0
    if years <= 10:
        st.html(f'<p class="co-note">The reports we have go back {years} years, so longer periods say n/a.</p>' if years > 1 else '<p class="co-note">There are too few yearly reports to measure growth.</p>')


# ---------------------------------------------------------------- the shareholding pattern


def _pattern(row, groups):
    """The table of owners. A group opens to show its largest holders by name."""
    quarters = sorted(next(iter(groups))["shares"])
    names = {**OWNERS, "insiders": OWNERS["insiders"] if country_choice.current().filings else ("Promoters and insiders", "Founders, parent companies and managers")}
    if not country_choice.current().filings:  # most Indian companies have a promoter with the largest part
        groups = sorted(groups, key=lambda group: ("insiders", "institutions", "public").index(group["key"]))
    known = any(pd.notna(one["change"]) for group in groups for one in group["people"])
    worth = row["marketCap"] * facts.listed_part(row)

    def share(value, digits=2):
        return "" if pd.isna(value) else "<0.01%".replace("<", "&lt;") if 0 < value < 0.0001 else f"{value * 100:.{digits}f}%"

    def line(name, note, values, change, value, kind=""):
        small = f"<small>{html.escape(note)}</small>" if note else ""
        cells = "".join(f"<td>{share(one)}</td>" for one in values)
        return f'<tr class="{kind}"><th scope="row">{name}{small}</th>{cells}{change}<td>{dollars(value * worth) if pd.notna(value) and value > 0 else ""}</td></tr>'

    def person(one):
        change = "<td></td>" if pd.isna(one["change"]) else f'<td class="{_tone(one["change"]) if abs(one["change"]) >= 0.0005 else ""}">{one["change"] * 100:+,.1f}%</td>'.replace(">-0.0%", ">0.0%").replace(">+0.0%", ">0.0%")
        values = [one["shares"].get(quarter, float("nan")) for quarter in quarters] if "shares" in one else [*[float("nan")] * (len(quarters) - 1), one["share"]]
        return line(html.escape(one["name"]), one["note"], values, change, one["share"])

    def heading(text):
        return f'<tr class="head"><th scope="row">{text}</th>{"<td></td>" * (len(quarters) + 2)}</tr>'

    body = ""
    for group in groups:
        name, note = names[group["key"]]
        values = [group["shares"][quarter] for quarter in quarters]
        points = (values[-1] - values[-2]) * 100 if len(values) > 1 and brief.next_to(*quarters[-2:]) else float("nan")
        change = "<td></td>" if pd.isna(points) else f'<td class="{_tone(points) if abs(points) >= 0.005 else ""}">{points:+.2f} points</td>'
        if group["count"] > 0:
            note = f"{group['count']:,.0f} funds, banks, insurers and pensions"
        inside = ""
        if group["people"]:
            if len([quarter for quarter in quarters if group.get("counts", {}).get(quarter, 0) > 0]) > 1:
                cells = "".join(f'<td>{group["counts"][quarter]:,.0f}</td>' if group["counts"].get(quarter, 0) > 0 else "<td></td>" for quarter in quarters)
                inside = f'<tr><th scope="row">Number of institutions</th>{cells}<td></td><td></td></tr>'
            inside += (heading("Largest institutions") if group["funds"] else "") + "".join(map(person, group["people"]))
        if group["funds"]:
            inside += heading("Largest funds, mostly run by these institutions") + "".join(map(person, group["funds"]))
        label = f'<label><input type="checkbox" aria-label="Show the names">{name}</label>' if inside else name
        body += f'<tbody>{line(label, note, values, change, values[-1])}</tbody>'
        body += f'<tbody class="more">{inside}</tbody>' if inside else ""
    head = "".join(f'<th scope="col">{pd.Timestamp(quarter):%b %Y}</th>' if quarter else '<th scope="col">Owns</th>' for quarter in quarters)
    changed = '<th scope="col">Change<small>in a quarter</small></th>' if known or len(quarters) > 1 else "<th></th>"
    table = f'<div class="co-table" tabindex="0"><table><thead><tr><th></th>{head}{changed}<th scope="col">Worth</th></tr></thead>{body}</table></div>'
    kinds = [(kind, names[group["key"]][0], group["shares"][quarters[-1]]) for kind, group in zip("abc", groups)]
    split = '<div class="co-split" aria-hidden="true">' + "".join(f'<i class="{kind}" style="--part: {part * 1000:.0f}"></i>' for kind, _, part in kinds if part > 0) + "</div>"
    legend = '<div class="co-legend">' + "".join(f'<span class="{kind}"><i></i>{name} <b>{part:.1%}</b></span>' for kind, name, part in kinds) + "</div>"
    hint = '<p class="co-note co-swipe">Swipe the table to the right for earlier quarters.</p>' if len(quarters) > 1 else ""  # on a phone only
    return split + legend + hint + table


def _trades(trades):
    rows = "".join(
        f'<tr><th scope="row">{html.escape(str(r.insider))}<small>{html.escape("" if pd.isna(r.position) else str(r.position))}</small></th>'
        f'<td class="{"up" if r.kind == ownership.BUY else "down"}">{"Bought" if r.kind == ownership.BUY else "Sold"}</td><td>{dollars(r.value)}</td>'
        f"<td>{pd.Timestamp(r.date):%b} {pd.Timestamp(r.date).day}, {pd.Timestamp(r.date).year}</td><td>{exact(r.price)}</td></tr>"
        for r in trades.itertuples()
    )
    head = "".join(f'<th scope="col">{name}</th>' for name in ("Trade", "Amount", "Date", "Price"))
    return f'<div class="co-table" tabindex="0"><table><thead><tr><th></th>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def draw_owners(ticker, row, share_count):
    """Who owns the company, what its insiders traded, and how many shares there are. share_count is a finished table."""
    def of(name):
        table = data.load(name)
        return table[table["ticker"].eq(ticker)]

    trades, filed = of("trades"), country_choice.current().filings
    past, named = data.past_owners(ticker)
    groups = brief.owner_groups(row, of("ownership"), of("owners"), of("holders"), india=not filed, past=past, named=named)
    parts = [("Who owns it", _pattern(row, groups) if groups else '<p class="co-note">Not on record.</p>')]
    if filed:
        parts.append((f"Insider trades ({len(trades)})" if len(trades) else "Insider trades", _trades(trades) if len(trades) else '<p class="co-note">No trades in the past six months.</p>'))
    if share_count:
        parts.append(("Number of shares", share_count))
    pick = "".join(f'<label><input type="radio" name="co-own" class="o{i}"{" checked" if i == 0 else ""}>{name}</label>' for i, (name, _) in enumerate(parts))
    st.html(f'<div class="co-own"><div class="co-groups" role="radiogroup" aria-label="What to show">{pick}</div>' + "".join(f'<div class="p{i}">{inside}</div>' for i, (_, inside) in enumerate(parts)) + "</div>")
    st.html('<p class="co-note">' + (
        "Institutions come from their reports to the SEC, due 45 days after a quarter ends. Earlier quarters aren't known for insiders, funds and the public. Insider trades are open-market buys and sales of the past six months. Shares lent to short sellers count twice, so the groups are rounded to fit 100%."
        if filed else "Names come from each owner's last filing, so some are missing and some are a year old. The split into foreign, Indian and government institutions isn't in our source.")
        + (" This company has more than one kind of share. The figures here are about the kind that trades under this ticker." if groups and facts.listed_part(row) < facts.ONE_KIND else "") + "</p>")

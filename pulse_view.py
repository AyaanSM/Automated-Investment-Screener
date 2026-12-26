"""Market pulse on the Market Dashboard: a list of what is new, where a click on a row shows what stands behind its number.

    ?view=Market+pulse                    the list (in India's dashboard the view has no address of its own)
    ?view=Market+pulse&pulse=insiders     one row

market_pulse.py holds the rows and turns each source into the same kind of events. A row without data, or without an event
in a month, is left out, so nobody opens an empty page.
"""

import functools
import html

import pandas as pd
import streamlit as st

import blocks
import countries
import country_choice
import market_board
import market_pulse as pulse
import market_today as market
import price_signals as signals
import today_view as today
import tool_data as data

VIEW, PARAM = "Market pulse", "pulse"
ICON = "vital_signs"
SHOWN = 40  # events at first, and how many more each click adds
EVERYTHING = "All"
MORE = {  # the page with everything on a row, and what it adds
    "announcements": ("Results and filings", "Search four months of filings by company or topic"),
    "insiders": ("Owners", "See which companies insiders bought or sold most, over six months"),
    "results": ("Results and filings", "See the latest results, and how the shares did since"),
}
RAW = ("pulse_filings", "pulse_trades", "splits", "dividends", "calls", "actions", "stocks", "foreign_flows")
BLOCKS = {pulse.PULSE: "pulse", pulse.TRADES: "trades", pulse.ACTIONS: "actions"}


def draw_styles(c):
    down = market_board.FALLING["dark" if c["surface"] != "#ffffff" else "light"]
    st.html(f"""<style>
    [class*="st-key-block_mp_"] {{padding: 1.1rem 1.2rem; gap: .5rem;}}
    .mp-box ul, .mp-list, .mp-flows {{list-style: none; margin: 0 !important; padding: 0 !important;}}
    .mp-box li, .mp-list li, .mp-flows li {{margin: 0 !important; padding: 0 !important; border-top: 1px solid {c['line']};}}
    .mp-box li:first-child, .mp-list li:first-child, .mp-flows li:first-child {{border-top: 0;}}
    .mp-row {{all: unset; box-sizing: border-box; width: 100%; min-height: 3.25rem; display: flex; align-items: center; gap: .75rem; cursor: pointer; color: {c['ink']}; font-size: var(--text); font-weight: 500;}}
    .mp-row:hover .mp-name {{text-decoration: underline;}}
    .mp-row:focus-visible {{outline: 2px solid {c['accent']}; outline-offset: 2px; border-radius: 8px;}}
    .mp-name {{flex: 1; min-width: 0;}}
    .mp-icon, .mp-row::after {{font-family: "Material Symbols Rounded"; font-feature-settings: "liga"; font-weight: 400; line-height: 1; font-size: 1.35rem;}}
    .mp-icon {{color: {c['accent']}; width: 1.35rem; overflow: hidden;}}
    .mp-row::after {{content: "chevron_right"; color: {c['muted']}; width: 1.35rem;}}
    .mp-pill {{background: {c['tint']}; color: {c['accent']}; border-radius: 999px; padding: .25rem .7rem; font-size: var(--table); white-space: nowrap; font-variant-numeric: tabular-nums;}}
    .mp-day {{color: {c['muted']}; font-size: var(--small); font-weight: 600; margin: .9rem 0 .1rem;}}
    .mp-day:first-child {{margin-top: 0;}}
    .mp-list {{font-size: var(--text); line-height: 1.4;}}
    .mp-list li {{display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1.5fr) auto; gap: .1rem 1rem; align-items: center; padding: .6rem 0 !important;}}
    .mp-list a {{color: {c['ink']}; text-decoration: none;}}
    .mp-list a:is(:hover, :focus-visible) {{text-decoration: underline;}}
    .mp-who b {{font-weight: 600; margin-right: .45rem;}}
    .mp-what {{color: {c['muted']}; font-size: var(--table);}}
    .st-key-block_mp_row [data-testid="stSelectbox"] {{max-width: 24rem;}}
    .mp-end {{grid-column: 3; display: flex; gap: .9rem; align-items: center; justify-content: flex-end; font-size: var(--table); font-weight: 500; white-space: nowrap; font-variant-numeric: tabular-nums;}}
    .mp-end a {{border: 1px solid {c['edge']}; border-radius: 10px; padding: .3rem .7rem;}}
    .mp-end a:hover {{border-color: {c['accent']}; color: {c['accent']}; text-decoration: none;}}
    .mp-end .mp-up {{color: {c['accent']};}} .mp-end .mp-down {{color: {down};}}
    .mp-flows li {{display: grid; grid-template-columns: 9rem minmax(0, 1fr) 8rem; gap: 1rem; align-items: center; padding: .7rem 0 !important; font-size: var(--text);}}
    .mp-flows b {{font-weight: 500; text-align: right; font-variant-numeric: tabular-nums;}}
    .mp-bar {{position: relative; height: 1.1rem; background: linear-gradient({c['edge']}, {c['edge']}) center / 1px 100% no-repeat;}}
    .mp-bar i {{position: absolute; top: 0; bottom: 0; width: var(--w); border-radius: 3px;}}
    .mp-bar .mp-up {{left: 50%; background: {c['accent']};}} .mp-bar .mp-down {{right: 50%; background: {down};}}
    .mp-year {{font-size: var(--text); margin: 0;}} .mp-year b {{font-weight: 600;}}
    .st-key-mp_groups [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {{gap: .75rem;}}
    @media (max-width: 900px) {{
      .st-key-mp_groups [data-testid="stHorizontalBlock"] {{flex-direction: column; gap: .75rem;}}
      .st-key-mp_groups [data-testid="stColumn"] {{width: 100%; flex: 1 1 auto;}}
    }}
    @media (max-width: 640px) {{
      [class*="st-key-block_mp_"] {{padding: .85rem;}}
      .mp-list li {{grid-template-columns: minmax(0, 1fr) auto;}}
      .mp-who {{grid-column: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
      .mp-what {{grid-column: 1; grid-row: 2;}}
      .mp-end {{grid-column: 2; grid-row: 1 / span 2; flex-direction: column; align-items: flex-end; gap: .35rem;}}
      .mp-end a {{padding: .45rem .75rem;}}
      .mp-flows li {{grid-template-columns: 5.5rem minmax(0, 1fr) 6.7rem; gap: .6rem; font-size: var(--table);}}
    }}
    </style>""")


# ---------------------------------------------------------------- the events

@data.shared(max_entries=len(countries.COUNTRIES))
def _sizes(modified, code):
    return data.load("stocks", countries.named(code)).drop_duplicates("ticker").set_index("ticker")[["company", "marketCap"]]


@st.cache_resource(show_spinner=False, max_entries=len(countries.COUNTRIES))
def _saved_events(modified, code):
    """{row: its events} from the saved files. Kept for every visitor and never changed."""
    country, found = countries.named(code), {}
    read = functools.partial(data.load, country=country)
    exact, money = functools.partial(countries.exact, country=country), functools.partial(countries.money, country=country)
    filings, trades, cuts, payments, calls, actions = (read(name) for name in RAW[:6])
    if len(filings):
        found |= pulse.from_filings(filings)
    if len(trades):
        found["insiders"] = pulse.insiders(trades, money)
    if len(cuts):
        found["splits"] = pulse.splits(cuts)
    if len(payments):
        found["dividends"] = pulse.dividends(payments, exact)
    if len(calls):
        found["coming-calls"] = pulse.calls(calls, market.clock)
    if len(actions):
        found |= pulse.actions(actions, exact)
    stocks = read("stocks")
    if "nextEarnings" in stocks:
        due = stocks.dropna(subset=["nextEarnings"])
        found["results"] = pulse.results(due["ticker"], due["nextEarnings"], due["nextEarningsIsEstimate"])
    sizes = _sizes(data.modified("stocks", country), code)["marketCap"]
    # Only stocks with a page here. The largest companies of a day come first, but the largest trades among insiders.
    found = {key: table[table["ticker"].isin(sizes.index)] for key, table in found.items()}
    return {key: table if key == "insiders" else table.assign(size=table["ticker"].map(sizes).fillna(0.0)) for key, table in found.items()}


def events(days=pulse.MONTH):
    """{row: its events}. days is how far ahead the reports of the largest companies are listed."""
    country = country_choice.current()
    found = dict(_saved_events(tuple(data.modified(name) for name in RAW), country.code))
    snapshot = today.latest() if country is countries.US else None
    if snapshot and "results" in found:  # its dates are a day old at most and the saved ones up to a week, but it has only the core
        due = market.coming_results(market.stock_table(snapshot), today.now(), days)
        fresh = pulse.results(due["ticker"], due["day"].dt.tz_localize(None), due["nextEarningsIsEstimate"], due["session"])
        others = found["results"][~found["results"]["ticker"].isin([stock["ticker"] for stock in snapshot["stocks"]])]
        found["results"] = pd.concat([fresh.assign(size=due["marketCap"].to_numpy()), others], ignore_index=True)
    return found


def this_day():
    """Today's date where the visitor's market is."""
    return today.now().tz_convert(country_choice.current().zone).tz_localize(None).normalize()


def pills(found):
    """{row: what stands beside it}, only for the rows that have something to show."""
    day, texts = this_day(), {}
    for key, row in pulse.ROWS.items():
        if key == "industries":
            stocks = data.core_table()
            texts[key] = f"{len(signals.group_strength(stocks, 'industry'))} groups" if stocks["industry"].notna().any() else ""
        elif key == "foreign":
            flows = data.load("foreign_flows")
            texts[key] = pulse.flow_text(flows["stocks"].iloc[-1]) if len(flows) else ""
        else:
            texts[key] = pulse.count_text(found[key], day, row.when) if key in found else ""
    return {key: text for key, text in texts.items() if text}


# ---------------------------------------------------------------- the list

_rows = st.components.v2.component("offherd_pulse_rows", isolate_styles=False, js="""
export default function ({ data, parentElement, setTriggerValue }) {
    let box = parentElement.querySelector(".mp-box");
    if (!box) {
        box = document.createElement("div");
        box.className = "mp-box";
        parentElement.appendChild(box);
    }
    if (box.dataset.stamp !== data.html) {
        box.innerHTML = data.html;
        box.dataset.stamp = data.html;
    }
    box.onclick = (event) => {
        const row = event.target.closest(".mp-row");
        if (row) setTriggerValue("pick", row.dataset.key);
    };
}
""")


def _open(key):
    st.query_params[PARAM] = key
    if key == "industries":
        st.session_state["group_by"] = "Industries"


def close():
    """Takes the open row out of the address."""
    if PARAM in st.query_params:
        del st.query_params[PARAM]


def rows_html(rows, texts):
    return "<ul>" + "".join(
        f'<li><button class="mp-row" data-key="{row.key}"><span class="mp-icon" aria-hidden="true">{row.icon}</span>'
        f'<span class="mp-name">{row.title}</span><span class="mp-pill">{html.escape(texts[row.key])}</span></button></li>'
        for row in rows
    ) + "</ul>"


def draw_group(group, texts):
    rows, key = [row for row in pulse.ROWS.values() if row.group == group and row.key in texts], f"mp_rows_{BLOCKS[group]}"

    def picked():
        choice = getattr(st.session_state.get(key), "pick", None)
        if choice in pulse.ROWS:  # it comes from the browser
            _open(choice)

    with blocks.block(f"mp_{BLOCKS[group]}", "" if group == pulse.PULSE else group):
        if group == pulse.PULSE:
            data.page_title(VIEW, "What is new. Click a row to see more.")
        _rows(key=key, data={"html": rows_html(rows, texts)}, on_pick_change=picked)


def draw_list(found):
    texts = pills(found)
    groups = [group for group in pulse.GROUPS if any(pulse.ROWS[key].group == group for key in texts)]
    with st.container(key="mp_groups"):
        left, right = st.columns(2, gap="small")
        for group in groups:
            with left if group == pulse.PULSE else right:
                draw_group(group, texts)
    note = f"New means the past {pulse.WEEK} days, and coming means the next {pulse.WEEK}."
    filed = data.load("pulse_filings")
    if len(filed):
        note += f" Filings are updated after every trading day, last with those of {today.day_text(pd.Timestamp(filed['filed'].max()))}."
    if country_choice.current() is countries.INDIA:
        note += " Company announcements, large trades, insider trades and what foreign investors buy belong to India's stock exchanges, which charge for showing them, so they aren't here."
    st.caption(note)


# ---------------------------------------------------------------- one row's events

def events_html(shown, names, button="Open"):
    """The events below a line for each day. button stands on the links to documents."""
    out = ""
    for day, table in shown.groupby("day", sort=False):
        rows = ""
        for event in table.itertuples():
            stock = html.escape(event.ticker, quote=True)
            amount = f'<span class="{f"mp-{event.way}" if event.way else ""}">{html.escape(event.amount)}</span>' if event.amount else ""
            link = f'<a href="{html.escape(event.url, quote=True)}" target="_blank" rel="noopener noreferrer">{button}</a>' if event.url else ""
            what = f'<span class="mp-what">{html.escape(event.text)}</span>' if event.text else ""
            rows += (
                f'<li><a class="mp-who" href="stock?stock={stock}" target="_self"><b>{html.escape(countries.short(event.ticker))}</b>{html.escape(str(names.get(event.ticker, "")))}</a>'
                f'{what}<span class="mp-end">{amount}{link}</span></li>'
            )
        out += f'<p class="mp-day">{today.day_text(day)}</p><ul class="mp-list">{rows}</ul>'
    return out


def pick_topic(row, table):
    """The events about what the visitor chooses, where a row has several kinds."""
    kinds = table["topic"].value_counts()
    if row.key == "insiders":
        kind = st.segmented_control("Kind", [EVERYTHING, "Bought", "Sold"], default=EVERYTHING, required=True, label_visibility="collapsed", key="mp_insiders")
    elif row.key == "announcements":
        kind = st.selectbox(
            "About", [EVERYTHING, *kinds.index], label_visibility="collapsed", key="mp_topic",
            format_func=lambda name: "All kinds of news" if name == EVERYTHING else f"{name} ({kinds.get(name, 0):,})",
        )
    else:
        return table
    return table if kind == EVERYTHING else table[table["topic"].eq(kind)]


def draw_events(row, table):
    shown = pick_topic(row, pulse.within(table, this_day(), row.when))
    if shown.empty:
        st.caption("Nothing in the past month." if row.when == pulse.PAST else "Nothing in the coming month.")
        return
    # The number belongs to one row and choice, so another one starts short again
    place = (row.key, st.session_state.get("mp_topic"), st.session_state.get("mp_insiders"))
    kept, count = st.session_state.get("mp_shown", (None, SHOWN))
    count = count if kept == place else SHOWN
    names = _sizes(data.modified("stocks"), country_choice.current().code)["company"]
    st.html(events_html(shown.head(count), names, row.button))
    if len(shown) > count:
        st.button(f"Show more ({len(shown) - count:,} left)", key="mp_more", on_click=lambda: st.session_state.update(mp_shown=(place, count + SHOWN)))


def draw_foreign():
    flows = data.load("foreign_flows")
    year = flows[flows["span"].eq("year")].iloc[0]
    last = pd.Timestamp(year["month"])
    st.html(pulse.flows_html(flows))
    st.html(f'<p class="mp-year">In the 12 months through {last:%B %Y}: <b>{pulse.flow_text(year["stocks"])}</b> in US stocks.</p>')
    st.caption(
        "What they bought minus what they sold, in billions of dollars. The US Treasury publishes it once a month, about six weeks after the month ends, "
        "and corrects it later, so the months don't always add up to the year."
    )


def draw_pulse(colors, draw_industries):
    """The view. draw_industries(colors) draws the page behind the row for industries."""
    draw_styles(colors)
    found, asked = events(), st.query_params.get(PARAM)
    row = pulse.ROWS.get(asked)
    if row is None or row.key not in pills(found):
        draw_list(found)
        return
    st.button(VIEW, icon=":material/arrow_back:", type="tertiary", key="mp_back", on_click=close)
    if row.key == "industries":
        draw_industries(colors)
        return
    with blocks.block("mp_row"):
        data.page_title(row.title, row.about)
        if row.key == "foreign":
            draw_foreign()
            return
        draw_events(row, found[row.key])
        if row.note:
            st.caption(row.note)
        if row.key in MORE and country_choice.current().filings:
            data.link_to(*MORE[row.key], ":material/arrow_forward:")

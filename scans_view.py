"""The ready-made screens page. Only drawing happens here.

The screens are listed in scan_library.py, their language is in scan_engine.py, and the comparison with
SPY is in relative_returns.py. The address holds what is open, so every view can be shared:
    ?scan=KEY  one screen     ?beat=1y  stocks ahead of SPY over a period
    ?q=RULES   own rules      ?view=match  stocks found by the most screens
"""

import html

import pandas as pd
import streamlit as st

import relative_returns as relative
import scan_engine as scans
import scan_library as library
import tool_data as data

STARTER = "Return on equity > 15 AND Forward P/E < 20 AND Revenue growth > 5"
MOST_COLUMNS = 8
FIRST_PERIOD = "1y"
CARDS_ACROSS = 3
LARGE = 10  # billions of dollars
SIZES = {"Any size": (0, None), "Over $100 billion": (100, None), "$10 to $100 billion": (10, 100), "Under $10 billion": (0, 10)}
ALL_SECTORS = "All sectors"


# ---------------------------------------------------------------- moving between views


def _go(**address):
    st.query_params.from_dict(address)


def _open_scan(key):
    _go(scan=key)


def _edit(key):
    scan = scans.SCANS[key]
    st.session_state.update(
        scan_query=scan.query, scan_columns=list(scan.columns), scan_sort=scan.sort,
        scan_ascending=scan.ascending, scan_ratio="",
    )
    _go(q=scan.query)


def _back():
    st.button("All screens", icon=":material/arrow_back:", type="tertiary", on_click=_go, key="sc_back")


def _style(colors):
    accent, muted, line, surface = (colors[name] for name in ("accent", "muted", "line", "surface"))
    st.html(f"""
<style>
.sc-question {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.45rem; font-weight: 700;
  letter-spacing: -.025em; line-height: 1.2; margin: 0;}}
.sc-text {{line-height: 1.55; margin: 0; max-width: 46em;}}
.sc-note {{color: {muted}; font-size: .92rem; line-height: 1.5; margin: 0; max-width: 52em;}}
.sc-bar {{display: flex; height: 12px; gap: 3px; margin: .2rem 0 .45rem;}}
.sc-bar i {{display: block; border-radius: 6px; background: {line}; min-width: 4px;}}
.sc-bar i:first-child {{background: {accent};}}
.sc-ends {{display: flex; justify-content: space-between; gap: 1rem; font-size: .92rem; color: {muted};}}
.sc-ends b {{color: {accent}; font-weight: 600;}}

.st-key-sc_race_all button p {{color: {surface};}}

/* A card is a drawing with a see-through button over it, so all of it can be clicked or reached by keyboard */
[class*="st-key-sc-card-"] {{position: relative; height: 100%; min-height: 9.6rem; border: 1px solid {line};
  background: {surface}; border-radius: 16px; padding: 1.1rem 1.2rem; transition: border-color .15s;}}
[class*="st-key-sc-card-"]:is(:hover, :focus-within) {{border-color: {accent};}}
[class*="st-key-sc-card-"]:has(:focus-visible) {{outline: 2px solid {accent}; outline-offset: 2px;}}
[class*="st-key-sc-card-"] [data-testid="stElementContainer"]:has(button) {{position: absolute; inset: 0; width: 100% !important;}}
[class*="st-key-sc-card-"] :is([data-testid="stButton"], button) {{width: 100%; height: 100%;}}
[class*="st-key-sc-card-"] button {{opacity: 0;}}
.sc-card b {{display: block; font-size: 1.04rem; font-weight: 600; line-height: 1.3; margin-bottom: .3rem;}}
.sc-card p {{color: {muted}; font-size: .93rem; line-height: 1.45; margin: 0 0 .7rem;}}
.sc-card span {{color: {accent}; font-size: .9rem; font-weight: 600;}}
</style>
""")


# ---------------------------------------------------------------- the gallery


def draw_gallery(table, matches):
    data.page_title("Discover", "Ready-made stock screens. Pick a question and see which stocks answer it.")

    spans, _, _ = data.market_race()
    if spans:
        with st.container(border=True, gap="small", key="sc-race"):
            st.html('<h2 class="sc-question">Which stocks are beating the market?</h2>')
            key = _choose_period(spans, st.session_state.get("sc_last_period"), _remember_period)
            ahead = _draw_race(table, spans, key)
            large = ahead[scans.in_units(ahead, "Market cap") >= LARGE].head(5)
            gap = relative.PERIODS[key].gap
            text, action = st.columns([4, 1.3], vertical_alignment="center")
            if len(large):
                leaders = ", ".join(f"{html.escape(t)} {_points(large.at[t, gap])}" for t in large.index)
                text.html(f'<p class="sc-note">Furthest ahead among companies over ${LARGE} billion, in points: {leaders}</p>')
            action.button(f"See all {len(ahead):,} stocks", type="primary", width="stretch",
                          on_click=_go, kwargs={"beat": key}, key="sc_race_all")

    if "sc_collection" not in st.session_state:
        st.session_state["sc_collection"] = st.session_state.get("sc_last_collection", library.AHEAD)
    name = st.pills("Kind of screen", list(library.COLLECTIONS), key="sc_collection", required=True, label_visibility="collapsed")
    st.session_state["sc_last_collection"] = name
    collection, keys = library.COLLECTIONS[name], library.by_collection()[name]
    st.html(f'<h2 class="sc-question">{html.escape(collection.question)}</h2>')
    for start in range(0, len(keys), CARDS_ACROSS):
        for column, key in zip(st.columns(CARDS_ACROSS), keys[start:start + CARDS_ACROSS]):
            with column:
                _draw_card(key, int(matches[key].sum()))
    st.html(f'<p class="sc-note">{html.escape(collection.caution)}</p>')
    with st.container(horizontal=True, gap="medium"):
        st.button("Write your own screen", icon=":material/edit:", type="tertiary", on_click=_go, kwargs={"view": "build"}, key="sc_own")
        st.button("See stocks on the most lists", icon=":material/stacks:", type="tertiary", on_click=_go, kwargs={"view": "match"}, key="sc_most")


def _draw_card(key, count):
    scan = scans.SCANS[key]
    found = f"{count:,} {'stock' if count == 1 else 'stocks'}" if count else "None today"
    with st.container(key=f"sc-card-{key}"):
        st.html(
            f'<div class="sc-card"><b>{html.escape(scan.name)}</b><p>{html.escape(scan.about)}</p><span>{found}</span></div>'
        )
        st.button(f"Open {scan.name}", on_click=_open_scan, args=(key,), key=f"sc_open_{key}")


# ---------------------------------------------------------------- beating the market


def _points(value):
    return f"{value * 100:+,.0f}"


def _day(date):
    return f"{date:%b} {date.day}, {date.year}"


def _remember_period():
    st.session_state["sc_last_period"] = st.session_state["sc_period"]


def _put_period_in_address():
    _go(beat=st.session_state["sc_period"])


def _choose_period(spans, current, on_change=None):
    """current is what the address or the last visit says. A click updates it before the page is drawn again."""
    st.session_state["sc_period"] = next(key for key in (current, FIRST_PERIOD, *spans) if key in spans)
    key = st.segmented_control(
        "Period", list(spans), key="sc_period", required=True, label_visibility="collapsed",
        format_func=lambda name: relative.PERIODS[name].label, on_change=on_change,
    )
    st.session_state["sc_last_period"] = key
    return key


def _draw_race(table, spans, key):
    """The share of stocks ahead of SPY as one sentence and one bar. Returns those stocks, furthest ahead first."""
    period, span = relative.PERIODS[key], spans[key]
    known = table[table[period.gap].notna()]
    ahead = known[known[period.gap] > 0].sort_values(period.gap, ascending=False)
    share = len(ahead) / len(known) if len(known) else 0
    yearly = " a year on average" if period.years else ""
    st.html(
        f'<p class="sc-text">SPY, a fund that follows the S&amp;P 500, returned <b>{span.market:+.1%}{yearly}</b> over '
        f"{period.title}, from {_day(span.start)} to {_day(span.end)}. "
        f"<b>{len(ahead):,} of {len(known):,}</b> stocks did better over the same dates.</p>"
    )
    st.html(
        f'<div class="sc-bar" aria-hidden="true"><i style="flex:{share:.4f}"></i><i style="flex:{1 - share:.4f}"></i></div>'
        f'<div class="sc-ends"><b>{share:.0%} ahead of SPY</b><span>{1 - share:.0%} behind or level</span></div>'
    )
    return ahead


def _race_caution(key, repeats, young):
    period, notes = relative.PERIODS[key], []
    if key in repeats:
        rate = repeats[key]
        notes.append(
            f"<b>Does a lead last?</b> Over the past ten years, {rate.leaders:.0%} of the stocks ahead of SPY in one period of "
            f"this length were ahead again in the next. Among the stocks behind, {rate.others:.0%} were. "
            f"That averages {rate.pairs} pairs of periods."
        )
    else:
        notes.append("A past lead doesn't say what comes next. There isn't enough history here to measure how often it repeats.")
    if period.years:
        notes.append(
            "The list holds today's companies, so those that failed or shrank along the way are missing. "
            "The real share that beat SPY was probably lower."
        )
    if young:
        notes.append(f"{young:,} stocks have no price from the start of the period and are left out.")
    st.html(f'<p class="sc-note">{" ".join(notes)}</p>')


def draw_beat(table):
    _back()
    spans, _, repeats = data.market_race()
    st.html('<h1 class="page-title">Beating the market</h1>')
    if not spans:
        data.missing("fetch_funds.py")
        return
    key = _choose_period(spans, st.query_params.get("beat"), _put_period_in_address)
    ahead = _draw_race(table, spans, key)
    period = relative.PERIODS[key]
    _race_caution(key, repeats, int(table[period.gap].isna().sum()))
    names = {field.column: name for name, field in scans.FIELDS.items()}
    draw_results(
        table, _narrow(ahead, "beat"), (names[period.gap], names[period.column], "Volatility", "Forward P/E"),
        names[period.gap], False, 0, f"beat-{key}",
    )


# ---------------------------------------------------------------- one screen


def _narrow(found, name):
    """Two quiet filters above a result table."""
    sector, size, _ = st.columns([1.3, 1.3, 2.4])
    chosen = sector.selectbox("Sector", [ALL_SECTORS, *sorted(found["sector"].dropna().unique())], key=f"sc_sector_{name}")
    low, high = SIZES[size.selectbox("Company size", list(SIZES), key=f"sc_size_{name}")]
    worth = scans.in_units(found, "Market cap")
    keep = worth.ge(low) & (worth.lt(high) if high else True) if low or high else pd.Series(True, index=found.index)
    if chosen != ALL_SECTORS:
        keep &= found["sector"].eq(chosen)
    return found[keep]


def draw_screen(table, key):
    scan = scans.SCANS[key]
    st.session_state["sc_last_collection"] = scan.group
    _back()
    st.html(
        f'<h1 class="page-title">{html.escape(scan.name)}</h1><p class="page-lead">{html.escape(scan.about)}</p>'
    )
    found, used, unknown = scans.run_query(table, scan.query)
    notes = [library.COLLECTIONS[scan.group].caution]
    _, fall, _ = data.market_race()
    if fall and any(scans.FIELDS[name].column == "returnInFall" for name in used):
        notes.append(f"SPY fell {-fall.market:.1%} from {_day(fall.start)} to {_day(fall.end)}.")
    st.html(f'<p class="sc-note">{html.escape(" ".join(notes))}</p>')
    if found.empty:
        st.info("**No stocks match today.** That is normal for a strict screen. Try another, or loosen its rules.",
                icon=":material/search:")
    else:
        draw_results(table, _narrow(found, key), scan.columns, scan.sort, scan.ascending, unknown, key)
    with st.expander("See or change the rules"):
        st.code(scan.query, language=None, wrap_lines=True)
        st.button("Change these rules", on_click=_edit, args=(key,), key="scan_edit")


def _download(shown, name):
    st.download_button(
        "Export results (CSV)", shown.to_csv(index=False).encode("utf-8-sig"), f"offherd-{name}.csv", "text/csv",
        icon=":material/download:", key=f"export_{name}",
    )


def draw_results(table, found, columns, sort, ascending, unknown, name, ratio=None):
    if found.empty:
        st.info("**No stocks match right now.** Loosen a rule or a filter.", icon=":material/search:")
        return
    found = found.assign(_order=scans.in_units(found, sort) if ratio is None or sort in scans.FIELDS else ratio.reindex(found.index))
    found = found.sort_values(["_order", "marketCap"], ascending=[ascending, False], na_position="last")
    extra = {} if ratio is None else {"Your ratio": (ratio, "%,.3f")}
    st.markdown(f"**{len(found):,} of {len(table):,} stocks**")
    shown = data.stock_table(found, list(columns), f"scan_table_{name}", extra=extra)
    text = "Click a row to open that stock's page."
    if unknown:
        text += f" {unknown:,} stocks couldn't be fully checked because a number is missing, and were left out if it mattered."
    st.caption(text)
    _download(shown, name)


# ---------------------------------------------------------------- writing your own


def _add_rule():
    state = st.session_state
    rule = f"{state['rule_metric']} {state['rule_sign']} {state['rule_value']:g}"
    text = state.get("scan_query", "").strip()
    state["scan_query"] = f"{text} AND {rule}" if text else rule


def draw_builder(table):
    _back()
    data.page_title("Write your own", "Search every stock with rules in plain words.")
    state = st.session_state
    if "scan_query" not in state:
        state["scan_query"] = st.query_params.get("q", STARTER)[:scans.MAX_LENGTH]
        state["scan_columns"] = ["Market cap", "Forward P/E", "Return on equity", "Revenue growth"]
        state["scan_sort"], state["scan_ascending"], state["scan_ratio"] = "Market cap", False, ""
    st.text_area(
        "Your rules", key="scan_query", height=110, max_chars=scans.MAX_LENGTH,
        help="Join rules with AND, OR and NOT. Compare metrics with + - * / and brackets.",
    )
    metric, sign, value, add = st.columns([3, 1, 1.4, 1.2], vertical_alignment="bottom")
    metric.selectbox("Add a rule", list(scans.FIELDS), key="rule_metric", index=list(scans.FIELDS).index("Return on equity"))
    sign.selectbox("Sign", [">", "<", ">=", "<=", "="], key="rule_sign", label_visibility="collapsed")
    value.number_input("Value", value=10.0, key="rule_value", label_visibility="collapsed")
    add.button("Add rule", on_click=_add_rule, width="stretch")

    with st.expander("Choose columns, sorting and your own ratio"):
        st.multiselect("Columns", list(scans.FIELDS), key="scan_columns", max_selections=MOST_COLUMNS)
        left, right = st.columns(2)
        left.text_input("Your own ratio", key="scan_ratio", placeholder="Cash / Market cap", max_chars=200)
        options = list(scans.FIELDS) + (["Your ratio"] if state["scan_ratio"].strip() else [])
        if state["scan_sort"] not in options:
            state["scan_sort"] = options[0]
        right.selectbox("Sort by", options, key="scan_sort")
        right.toggle("Smallest first", key="scan_ascending")
    with st.expander("Every metric you can use"):
        st.dataframe(
            pd.DataFrame([
                {"Metric": name, "Group": field.group, "Unit": field.unit or "number", "What it means": field.about,
                 "Also written": ", ".join(field.aliases), "Stocks with a value": int(table[field.column].notna().sum())}
                for name, field in scans.FIELDS.items()
            ]), hide_index=True, height=360,
        )
        st.caption("Write 15 for 15%, and 2 for $2 billion. Capital letters don't matter.")

    try:
        found, _, unknown = scans.run_query(table, state["scan_query"])
        ratio = scans.compute_ratio(table, state["scan_ratio"]) if state["scan_ratio"].strip() else None
    except scans.QueryError as error:
        st.warning(str(error).replace("$", "\\$"), icon=":material/edit:")
        return
    st.query_params["q"] = state["scan_query"]
    draw_results(table, found, state["scan_columns"], state["scan_sort"], state["scan_ascending"], unknown, "custom", ratio)
    st.caption("**To save or share this scan,** bookmark or copy this page's address. It holds your rules.")


# ---------------------------------------------------------------- stocks on the most lists


def draw_match(table, matches):
    ranked = scans.best_matches(matches)
    _back()
    data.page_title("On the most lists", "Stocks found by several screens have more than one thing going for them.")
    ticker = st.selectbox(
        "Look up a stock", sorted(table.index), index=None, key="match_ticker", placeholder="Ticker or company",
        format_func=data.name_of(table), label_visibility="collapsed",
    )
    if ticker:
        draw_stock_scans(ticker, matches)
    st.subheader("Found by the most screens")
    top = ranked.head(30)
    rows = table.loc[top.index].assign(_scans=top["scans"])
    good = [key for key, scan in scans.SCANS.items() if not scan.warning]
    names = {t: ", ".join(scans.SCANS[k].name for k in good if matches.at[t, k]) for t in top.index}
    shown = pd.DataFrame({
        "Ticker": rows["ticker"], "Company": rows["company"], "Sector": rows["sector"], "Screens": top["scans"],
        "Warnings": top["warnings"], "Found in": pd.Series(names),
    })
    data.stock_view.draw_clickable(
        shown, "match_table", row_height=36, height=36 * 16 + 3,
        column_config={
            "Ticker": st.column_config.TextColumn(width=70), "Screens": st.column_config.ProgressColumn(
                min_value=0, max_value=int(top["scans"].max()) if len(top) else 1, format="%d", color="primary", width=110),
            "Warnings": st.column_config.NumberColumn(width=80, help="Lists of trouble it also appears in"),
            "Found in": st.column_config.TextColumn(width=520),
        },
    )
    _download(shown, "scan-match")
    st.caption(
        "A high count isn't a recommendation. Several screens measure similar things, so a stock on a long run "
        "collects the trend and market-beating ones all at once."
    )


def draw_stock_scans(ticker, matches):
    """The scans one stock is in: what speaks for it, and what to worry about."""
    keys = [key for key in scans.SCANS if ticker in matches.index and matches.at[ticker, key]]
    good, bad = ([key for key in keys if scans.SCANS[key].warning is warning] for warning in (False, True))
    left, right = st.columns(2, gap="large")
    for column, title, chosen, empty in (
        (left, "What speaks for it", good, "It isn't in any of the positive screens right now."),
        (right, "What to worry about", bad, "It isn't on any of the warning lists. That doesn't make it safe."),
    ):
        with column:
            st.markdown(f"**{title}**")
            if not chosen:
                st.caption(empty)
            for key in chosen:
                scan = scans.SCANS[key]
                st.markdown(f"[{scan.name}](/scans?scan={key}): {scan.about}".replace("$", "\\$"))


# ---------------------------------------------------------------- the page


def draw_scans(colors):
    _style(colors)
    table, matches = data.scan_table(), data.scan_matches()
    address = st.query_params
    if address.get("scan") in scans.SCANS:
        draw_screen(table, address["scan"])
    elif "beat" in address:
        draw_beat(table)
    elif "q" in address or address.get("view") == "build":
        draw_builder(table)
    elif address.get("view") == "match":
        draw_match(table, matches)
    else:
        draw_gallery(table, matches)


def draw_scans_method():
    with st.expander("How the ready-made screens work"):
        st.markdown(
            """
- **Every screen is a list of rules** you can read and change. Nothing is hidden or adjusted by hand.
- **A missing number fails a rule,** because it can't be checked. That is why some large companies are absent
  from some screens.
- **Beating the market** means a higher return than SPY between the same two closing prices, dividends included
  on both sides. Periods up to a year use daily prices. Longer ones start at the month-end nearest to 3, 5 or 10
  years ago and are averages per year, so a gap of 5 means 5 points a year.
- **How often a lead repeats** is measured on back-to-back periods over the past ten years, counting a stock only when it has
  prices for both. The two shares are close to each other, so a past lead says little about the next period.
- **The stock list is today's.** Companies that failed, were bought or shrank are missing, which makes long periods
  look better than they were.
- **Years ahead of SPY** counts the last five stretches of 12 months, ending at the latest month-end.
- **Downside capture** is the average move on days when SPY fell, divided by SPY's average move on those days, over
  the past year. Upside capture does the same for rising days.
- **Prices are daily closes adjusted for dividends,** so highs and lows can differ slightly from the
  intraday ones a broker shows.
- **Growth over several years** uses twelve-month totals from SEC filings, as restated since. Acquisitions and
  spin-offs move them without the business itself changing.
- **The Piotroski score** needs all nine tests, so companies that don't report a gross margin have none. It uses
  assets at the end of each year, where the original paper uses the start.
- **The magic formula rank** adds each company's rank on operating income against company value to its rank on
  operating income against working capital plus plants and equipment.
- **ROCE** is operating income divided by equity plus debt.
- **None of the screens has been backtested here.** Chart patterns such as a golden cross have a weak record in
  academic studies, and screens run on today's survivors look better in hindsight than they were.
            """
        )

"""The Scans page. Only drawing happens here; the scans and their language are in scan_engine.py."""

import pandas as pd
import streamlit as st

import scan_engine as scans
import tool_data as data

READY, BUILD, MATCH = "Ready-made", "Build your own", "Scan match"
STARTER = "Return on equity > 15 AND Forward P/E < 20 AND Revenue growth > 5"
MOST_COLUMNS = 8


def _groups():
    found = {}
    for key, scan in scans.SCANS.items():
        found.setdefault(scan.group, []).append(key)
    return found


def _edit(key):
    scan = scans.SCANS[key]
    st.session_state.update(
        scan_mode=BUILD, scan_query=scan.query, scan_columns=list(scan.columns), scan_sort=scan.sort,
        scan_ascending=scan.ascending, scan_ratio="",
    )


def _download(shown, name):
    st.download_button(
        "Export results (CSV)", shown.to_csv(index=False).encode("utf-8-sig"), f"offherd-{name}.csv", "text/csv",
        icon=":material/download:", key=f"export_{name}",
    )


def draw_ready(table, matches):
    groups = _groups()
    # A shared link names the scan, so open its group first.
    wanted = st.query_params.get("scan", "")
    if "scan_group" not in st.session_state and wanted in scans.SCANS:
        st.session_state["scan_group"] = scans.SCANS[wanted].group
        st.session_state["scan_choice"] = wanted
    group = st.segmented_control(
        "Kind of scan", list(groups), key="scan_group", default=None if "scan_group" in st.session_state else next(iter(groups)),
        required=True, label_visibility="collapsed",
    )
    keys = groups[group]
    if st.session_state.get("scan_choice") not in keys:
        st.session_state["scan_choice"] = keys[0]
    key = st.pills(
        "Scan", keys, key="scan_choice", required=True, label_visibility="collapsed",
        format_func=lambda name: f"{scans.SCANS[name].name}  ·  {int(matches[name].sum())}",
    )
    st.query_params["scan"] = key
    st.query_params.pop("q", None)
    scan = scans.SCANS[key]
    found, _, unknown = scans.run_query(table, scan.query)

    with st.container(border=True):
        text, action = st.columns([5, 1.2], vertical_alignment="center")
        text.subheader(scan.name, anchor=False)
        text.markdown(scan.about.replace("$", "\\$"))
        action.button("Change the rules", on_click=_edit, args=(key,), width="stretch", key="scan_edit")
        st.code(scan.query, language=None, wrap_lines=True)
    draw_results(table, found, scan.columns, scan.sort, scan.ascending, unknown, key)


def draw_results(table, found, columns, sort, ascending, unknown, name, ratio=None):
    if found.empty:
        st.info("**No stocks match right now.** Loosen a rule, or try another scan.", icon=":material/search:")
        return
    found = found.assign(_order=scans.in_units(found, sort) if ratio is None or sort in scans.FIELDS else ratio.reindex(found.index))
    found = found.sort_values(["_order", "marketCap"], ascending=[ascending, False], na_position="last")
    extra = {} if ratio is None else {"Your ratio": (ratio, "%,.3f")}
    count, note = st.columns([1, 3], vertical_alignment="bottom")
    count.markdown(f"**{len(found):,} of {len(table):,} stocks**")
    shown = data.stock_table(found, list(columns), f"scan_table_{name}", extra=extra)
    _download(shown, name)
    text = "Click a row to open that stock's page."
    if unknown:
        text += f" {unknown:,} stocks couldn't be fully checked because a number is missing, and were left out if it mattered."
    st.caption(text)


def _add_rule():
    state = st.session_state
    rule = f"{state['rule_metric']} {state['rule_sign']} {state['rule_value']:g}"
    text = state.get("scan_query", "").strip()
    state["scan_query"] = f"{text} AND {rule}" if text else rule


def draw_builder(table):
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
    st.query_params.pop("scan", None)
    draw_results(table, found, state["scan_columns"], state["scan_sort"], state["scan_ascending"], unknown, "custom", ratio)
    st.caption("**To save or share this scan,** bookmark or copy this page's address. It holds your rules.")


def draw_match(table, matches):
    ranked = scans.best_matches(matches)
    st.markdown("Stocks that turn up in several scans have more than one thing going for them. Look one up, or see who leads.")
    ticker = st.selectbox(
        "Look up a stock", sorted(table.index), index=None, key="match_ticker", placeholder="Ticker or company",
        format_func=data.name_of(table), label_visibility="collapsed",
    )
    if ticker:
        draw_stock_scans(ticker, matches)
    st.subheader("In the most scans")
    top = ranked.head(30)
    rows = table.loc[top.index].assign(_scans=top["scans"])
    good = [key for key, scan in scans.SCANS.items() if not scan.warning]
    names = {t: ", ".join(scans.SCANS[k].name for k in good if matches.at[t, k]) for t in top.index}
    shown = pd.DataFrame({
        "Ticker": rows["ticker"], "Company": rows["company"], "Sector": rows["sector"], "Scans": top["scans"],
        "Warnings": top["warnings"], "Found in": pd.Series(names),
    })
    data.stock_view.draw_clickable(
        shown, "match_table", row_height=36, height=36 * 16 + 3,
        column_config={
            "Ticker": st.column_config.TextColumn(width=70), "Scans": st.column_config.ProgressColumn(
                min_value=0, max_value=int(top["scans"].max()) if len(top) else 1, format="%d", color="primary", width=110),
            "Warnings": st.column_config.NumberColumn(width=80, help="Lists of trouble it also appears in"),
            "Found in": st.column_config.TextColumn(width=520),
        },
    )
    _download(shown, "scan-match")
    st.caption(
        "A high count isn't a recommendation. Several scans measure similar things, so a stock on a long run "
        "collects trend scans all at once."
    )


def draw_stock_scans(ticker, matches):
    """The scans one stock is in: what speaks for it, and what to worry about."""
    keys = [key for key in scans.SCANS if ticker in matches.index and matches.at[ticker, key]]
    good, bad = ([key for key in keys if scans.SCANS[key].warning is warning] for warning in (False, True))
    left, right = st.columns(2, gap="large")
    for column, title, chosen, empty in (
        (left, "What speaks for it", good, "It isn't in any of the positive scans right now."),
        (right, "What to worry about", bad, "It isn't on any of the warning lists. That doesn't make it safe."),
    ):
        with column:
            st.markdown(f"**{title}**")
            if not chosen:
                st.caption(empty)
            for key in chosen:
                scan = scans.SCANS[key]
                st.markdown(f"[{scan.name}](/scans?scan={key}): {scan.about}".replace("$", "\\$"))


def draw_scans():
    data.page_title("Discover", "Ready-made searches over every stock, or your own rules in plain words.")
    table, matches = data.scan_table(), data.scan_matches()
    if "scan_mode" not in st.session_state:
        st.session_state["scan_mode"] = BUILD if "q" in st.query_params else READY
    mode = st.segmented_control("View", [READY, BUILD, MATCH], key="scan_mode", required=True, label_visibility="collapsed")
    if mode == READY:
        draw_ready(table, matches)
    elif mode == BUILD:
        draw_builder(table)
    else:
        draw_match(table, matches)


def draw_scans_method():
    with st.expander("How the scans work"):
        st.markdown(
            """
- **Every scan is a list of rules** you can read and change. Nothing is hidden or adjusted by hand.
- **A missing number fails a rule,** because it can't be checked. That is why some large companies are absent
  from some scans.
- **Prices are daily closes adjusted for dividends,** so highs and lows can differ slightly from the
  intraday ones a broker shows.
- **Growth over several years** uses twelve-month totals from SEC filings, as restated since. Acquisitions and
  spin-offs move them without the business itself changing.
- **The Piotroski score** needs all nine tests, so companies that don't report a gross margin have none. It uses
  assets at the end of each year, where the original paper uses the start.
- **The magic formula rank** adds each company's rank on operating income against company value to its rank on
  operating income against working capital plus plants and equipment.
- **ROCE** is operating income divided by equity plus debt.
- **None of the scans has been backtested here.** Chart patterns such as a golden cross have a weak record in
  academic studies, and scans run on today's survivors look better in hindsight than they were.
            """
        )

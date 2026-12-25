"""Draws the red flags. Only drawing happens here; the checks are in forensic_checks.py."""

import html
from pathlib import Path

import pandas as pd
import streamlit as st

import countries
import country_choice
import forensic_checks as forensic
import tables

DATA_DIR = Path(__file__).resolve().parent / "data"
FLAGS_FILE = DATA_DIR / "forensic_flags.csv"
SUMMARY_FILE = DATA_DIR / "forensic_summary.csv"

SEVERITY = {forensic.HIGH: "High", forensic.WATCH: "Watch"}
NOT_CHECKED = "Not checked"
SHORT_NAMES = {
    "cash_gap": "cash behind profit", "negative_fcf": "free cash flow", "receivables": "unpaid bills",
    "inventory": "inventory", "dilution": "dilution", "other_income": "outside income",
}


@st.cache_data(show_spinner=False)
def _load(modified, folder):
    def read(path):
        return pd.read_csv(path, keep_default_na=False, na_values=[""])

    summary = read(DATA_DIR / folder / SUMMARY_FILE.name)
    names = ["checksRun", "checksSkipped", "notApplicable"]
    summary[names] = summary[names].fillna("")
    return summary.set_index("ticker", drop=False), read(DATA_DIR / folder / FLAGS_FILE.name)


def load_flags():
    """(summary by ticker, flags), or (None, None) before the first run of fetch_forensic_data.py."""
    try:
        folder = country_choice.current().folder
        return _load(tuple((DATA_DIR / folder / file.name).stat().st_mtime_ns for file in (SUMMARY_FILE, FLAGS_FILE)), folder)
    except FileNotFoundError:
        return None, None


def stock_flags(ticker):
    """(summary row or None, table of that stock's flags, most serious first)."""
    summary, flags = load_flags()
    if summary is None or ticker not in summary.index:
        return None, pd.DataFrame(columns=forensic.FLAG_COLUMNS)
    return summary.loc[ticker], flags[flags["ticker"] == ticker]


def flag_labels(tickers):
    """Short text per ticker for a table: "1 high, 1 watch", "None found" or "Not checked"."""
    summary, _ = load_flags()

    def label(ticker):
        if ticker not in summary.index or summary.at[ticker, "status"] == "unavailable":
            return NOT_CHECKED
        high = summary.at[ticker, "high"]
        watch = summary.at[ticker, "flags"] - high
        return ", ".join(f"{n} {name}" for n, name in ((high, "high"), (watch, "watch")) if n) or "None found"

    return None if summary is None else [label(ticker) for ticker in tickers]


def _reports():
    return countries.words("SEC filings", country_choice.current())


def _names(ids):
    return ", ".join(SHORT_NAMES[name] for name in ids.split("; ") if name)


def draw_stock_flags(ticker):
    """One company's flags, what else was checked, and what couldn't be."""
    row, flags = stock_flags(ticker)
    if row is None or row["status"] == "unavailable":
        source = "the SEC's data service has" if country_choice.current().filings else "there are"
        st.caption(f"Not checked for red flags: {source} no recent numbers these checks can use.")
        return
    if flags.empty:
        ran = len(row["checksRun"].split("; "))
        st.markdown(f"**No red flags** in the {f'{ran} checks' if ran > 1 else 'one check'} that could run.")
    for flag in flags.itertuples():
        with st.container(border=True):
            st.markdown(f"**{flag.title}** · {SEVERITY[flag.severity]}")
            # Plain dollar signs would start a formula.
            st.markdown(flag.detail.replace("$", "\\$"))
            since = f"First raised by the filing of {pd.Timestamp(flag.since):%B %d, %Y}. " if pd.notna(flag.since) and flag.since else ""
            st.caption(
                since +
                f"Often harmless: {forensic.CHECKS[flag.flag].innocent[0].lower()}"
                f"{forensic.CHECKS[flag.flag].innocent[1:]}"
            )
    note = f"From its {_reports().lower() if country_choice.current() is not countries.US else _reports()} through {pd.Timestamp(row['periodEnd']):%B %d, %Y}."
    if row["checksSkipped"]:
        note += f" Couldn't be checked: {_names(row['checksSkipped'])}."
    if row["notApplicable"]:
        note += f" Doesn't apply: {_names(row['notApplicable'])}."
    st.caption(note)


def draw_red_flags(passing, top):
    """The Red flags view: the top of the shortlist first, then every stock that was checked."""
    st.subheader("Red flags in the filings")
    summary, flags = load_flags()
    if summary is None:
        st.info("**No red flag data yet.** Run `python fetch_forensic_data.py` to create it.")
        return
    leaders = passing.head(top)
    raised = flags[flags["ticker"].isin(leaders["ticker"])]
    flagged = raised["ticker"].nunique()
    unchecked = [
        t for t in leaders["ticker"] if t not in summary.index or summary.at[t, "status"] == "unavailable"
    ]
    if flagged:
        count = f"{flagged} of your top {len(leaders)} {'has' if flagged == 1 else 'have'} at least one red flag."
    else:
        count = f"None of your top {len(leaders)} raised a red flag." if len(leaders) > len(unchecked) else ""
    st.markdown(
        f"**{count}** Each company's own {_reports()} are checked for six warning signs. A flag is a question "
        "to look into before buying, not proof that anything is wrong."
    )
    if unchecked:
        st.caption("Not checked, because there are no recent numbers to use: " + ", ".join(map(countries.short, unchecked)) + ".")

    names = leaders.set_index("ticker")["company"]
    for ticker in leaders["ticker"]:
        its_flags = "".join(
            f'<div style="margin-top:.6rem">{html.escape(flag.title)} · {SEVERITY[flag.severity]}<br>'
            f'<span style="opacity:.75">{html.escape(flag.detail)}</span></div>'
            for flag in raised[raised["ticker"] == ticker].itertuples()
        )
        if its_flags:
            with st.container(border=True):
                st.html(f"<b>{html.escape(countries.short(ticker))}</b> {html.escape(names[ticker])}{its_flags}")

    st.markdown("**Look through every stock**")
    kinds = {name: check.title for name, check in forensic.CHECKS.items()}
    kind_box, level_box = st.columns([3, 1.4])
    kind = kind_box.selectbox(
        "Red flag", ["", *kinds], format_func=lambda name: kinds.get(name, "All red flags"),
        label_visibility="collapsed",
    )
    level = level_box.selectbox(
        "Severity", ["", *SEVERITY], format_func=lambda name: SEVERITY.get(name, "High and watch"),
        label_visibility="collapsed",
    )
    shown = flags
    if kind:
        shown = shown[shown["flag"] == kind]
    if level:
        shown = shown[shown["severity"] == level]
    table = pd.DataFrame({
        "Ticker": shown["ticker"].map(countries.short), "Severity": shown["severity"].map(SEVERITY), "Red flag": shown["title"],
        "What the filings show": shown["detail"], "Since": pd.to_datetime(shown["since"]),
    }).sort_values(["Since", "Ticker"], ascending=[False, True])
    if table["Since"].isna().all():  # known only where there are filings with dates
        table = table.drop(columns="Since")
    text = st.column_config.TextColumn
    tables.draw(table, hide_index=True, height=420, column_config={
        "Ticker": text(width=countries.ticker_width(shown["ticker"], 65)), "Severity": text(width=75), "Red flag": text(width=270),
        "What the filings show": text(width=480),
        "Since": st.column_config.DateColumn(
            format="MMM D, YYYY", width=110, help="Date of the filing that first raised the flag",
        ),
    })
    checked = summary["status"].ne("unavailable").sum()
    st.caption(
        f"{shown['ticker'].nunique():,} stocks shown. {checked:,} of {len(summary):,} could be checked. "
        "The How it works page gives the exact rules and their limits."
    )


def draw_flag_methodology():
    """The rules and limits, for the How it works page."""
    rows = "\n".join(
        f"| **{check.title}** | {check.rule} | {check.innocent} |" for check in forensic.CHECKS.values()
    )
    if country_choice.current().filings:
        payments, gaps = ", such as Visa", """- **Some companies can't be checked.** The SEC's free data service is months behind for some that file
  together with a subsidiary, including Duke Energy and Prologis. Others use labels these checks can't read,
  or only report once a year. They show as not checked, never as clean.
- **Since** is the date of the filing that first raised the flag, looking back two years at most."""
    else:
        payments, gaps = "", """- **Some companies can't be checked,** because their figures are missing at Yahoo Finance or are listed under other names.
  They show as not checked, never as clean."""
    st.markdown(countries.words(
        f"""
Six checks run on each company's own SEC filings, using the latest twelve months and the year before.

| Red flag | Raised when | Often harmless because |
|---|---|---|
{rows}

- **A flag is a question, not a verdict.** The limits are judgment calls. They haven't been tested for
  predicting returns or fraud, and they don't change a stock's score or remove it from the shortlist.
- **No flags doesn't mean clean.** These checks can't see fraud that is hidden in the reported numbers.
- **Acquisitions raise false alarms.** Unpaid bills, inventory and new shares arrive all at once, while the
  sales are only counted from the closing date.
- **Loss-making companies skip some tests.** The checks on cash, free cash flow and outside income all start
  from a reported profit, so a company without one can't raise them.
- **Financials are only checked for dilution,** because lending changes what the other figures mean. That
  also leaves out payment companies{payments}.
- **Recently listed companies aren't checked for dilution,** because listing itself multiplies the share count.
{gaps}
        """, country_choice.current(),
    ))

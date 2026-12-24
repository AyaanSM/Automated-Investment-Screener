"""Builds the weekly email: the top 10, how much they overlap, and new red flags.

No Streamlit, no network and no file access, so Stage 2 can import it as is.

Limits, also stated in the email itself:
- The ranking uses today's Yahoo figures, which can be late or wrong.
- Correlation covers one past year and says nothing certain about the next one.
- A red flag is a question to look into, never proof of wrongdoing. A stock with no flags is only
  clear of the checks that could be run on it.
"""

import html
import math

import pandas as pd

import screener_engine as engine
from settings import APP_URL, BRAND, CORRELATION_LIMIT, CORRELATION_STOCKS, DEFAULT_PRESET, preset_rules

FIRST_ISSUE_DAYS = 7  # how far back a flag counts as new when there is no earlier issue
OTHER_FLAGGED_STOCKS = 5  # how many newly flagged stocks outside the top 10 are named
CROWDED_SECTOR = 4  # this many of the top 10 in one sector gets a mention

INK, MUTED, LINE, ACCENT, TINT = "#202124", "#5f6670", "#e3e6e8", "#0b6b4f", "#e9f4ef"
FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;"


# ---------------------------------------------------------------- content

def build_report(stocks, prices, flags=None, checks=None, previous=None, preset=DEFAULT_PRESET):
    """Work out everything the email says.

    flags and checks are the tables in forensic_flags.csv and forensic_summary.csv. Leave them out and
    the report has no red flag section. previous is the last issue, as {"date": ..., "top": [tickers]}.
    """
    rules = preset_rules()[preset]
    ranked = engine.compute_composite_score(stocks, *rules["weights"])
    passing = engine.apply_hard_filters(ranked, **rules["filters"])
    top = passing.head(CORRELATION_STOCKS)
    tickers = top["ticker"].tolist()
    matrix = engine.compute_correlation_matrix(prices, tickers)
    pairs = engine.flag_concentration_risk(matrix, CORRELATION_LIMIT)
    sectors = top["sector"].value_counts()
    date = prices.index.max()

    before = previous["top"] if previous else None
    since = pd.Timestamp(previous["date"]) if previous else date - pd.Timedelta(days=FIRST_ISSUE_DAYS)
    return {
        "date": date,
        "preset": preset.removesuffix(" (Default)"),
        "scanned": len(stocks),
        "passing": len(passing),
        "top": top,
        "pairs": pairs,
        "not_compared": [ticker for ticker in tickers if ticker not in matrix.columns],
        "crowded": [(name, int(count)) for name, count in sectors.items() if count >= CROWDED_SECTOR],
        "added": [t for t in tickers if t not in before] if before is not None else [],
        "dropped": [t for t in before if t not in tickers] if before is not None else [],
        "is_first": before is None,
        "flags": None if flags is None or checks is None else _sort_flags(stocks, tickers, flags, checks, since),
    }


def _sort_flags(stocks, tickers, flags, checks, since):
    """Split the flags into those on the top 10 and new ones on other stocks, biggest companies first."""
    known = flags.merge(stocks[["ticker", "company", "marketCap"]], on="ticker")
    known["isNew"] = pd.to_datetime(known["since"]) > since
    known["order"] = known["ticker"].map({ticker: place for place, ticker in enumerate(tickers)})
    known["mild"] = known["severity"].ne("high")

    in_top = known[known["order"].notna()].sort_values(["order", "isNew", "mild"], ascending=[True, False, True])
    others = known[known["order"].isna() & known["isNew"]].sort_values(
        ["marketCap", "ticker", "mild"], ascending=[False, True, True]
    )
    named = others["ticker"].drop_duplicates().head(OTHER_FLAGGED_STOCKS)
    status = checks.drop_duplicates("ticker").set_index("ticker")["status"].reindex(tickers).fillna("unavailable")
    return {
        "top": in_top,
        "others": others[others["ticker"].isin(named)],
        "others_total": others["ticker"].nunique(),
        "unchecked": status.index[status.eq("unavailable")].tolist(),
        "partial": status.index[status.eq("partial")].tolist(),
        "since": since,
    }


def issue_record(report):
    """What the next issue needs to know about this one."""
    return {"date": f"{report['date']:%Y-%m-%d}", "top": report["top"]["ticker"].tolist()}


# ---------------------------------------------------------------- wording

def _plural(count, one, many):
    return f"{count:,} {one if count == 1 else many}"


def _join(names):
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def subject_line(report):
    if report["top"].empty:
        return "No stocks passed the screen this week"
    leader, count = report["top"].iloc[0]["ticker"], len(report["pairs"])
    if count:
        return f"{leader} leads this week, and {_plural(count, 'pair moves', 'pairs move')} together"
    return f"{leader} leads this week's top {len(report['top'])}"


def preview_text(report):
    if report["added"]:
        return f"New to the list: {_join(report['added'])}."
    return f"{report['passing']:,} of {report['scanned']:,} US stocks passed the {report['preset']} screen."


# ---------------------------------------------------------------- email

def _heading(text):
    return f'<h2 style="{FONT}font-size:19px;line-height:1.3;color:{INK};margin:34px 0 8px;">{text}</h2>'


def _text(body, color=INK, size=15):
    return f'<p style="{FONT}font-size:{size}px;line-height:1.55;color:{color};margin:0 0 12px;">{body}</p>'


def _number(value, pattern):
    return "n/a" if pd.isna(value) else pattern.format(value)


def _whole(value, unit=""):
    """Round halves up from one decimal, as the app's table does, so that both show the same number."""
    return "n/a" if pd.isna(value) else f"{math.floor(round(value, 1) + 0.5)}{unit}"


def _top_table(report):
    head = f"{FONT}font-size:12px;color:{MUTED};padding:6px 4px;border-bottom:1px solid {LINE};font-weight:600;"
    cell = f"{FONT}font-size:15px;color:{INK};padding:10px 4px;border-bottom:1px solid {LINE};vertical-align:top;"
    rows = ""
    for place, stock in enumerate(report["top"].itertuples(), 1):
        new = (
            f' <span style="background:{TINT};color:{ACCENT};font-size:11px;font-weight:600;'
            'padding:2px 6px;border-radius:6px;">New</span>'
        ) if stock.ticker in report["added"] else ""
        rows += (
            f'<tr><td style="{cell}color:{MUTED};" width="22">{place}</td>'
            f'<td style="{cell}"><b>{html.escape(stock.ticker)}</b>{new}<br>'
            f'<span style="font-size:13px;color:{MUTED};">{html.escape(stock.company)}, '
            f'{html.escape(stock.sector)}</span></td>'
            f'<td align="right" style="{cell}"><b>{_whole(stock.compositeScore)}</b></td>'
            f'<td align="right" style="{cell}">{_number(stock.forwardPE, "{:.1f}")}</td>'
            f'<td align="right" style="{cell}">{_whole(stock.returnOnEquity * 100, "%")}</td></tr>'
        )
    titles = "".join(f'<th align="right" style="{head}">{name}</th>' for name in ("Score", "Fwd P/E", "ROE"))
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">'
        f'<tr><th style="{head}"></th><th align="left" style="{head}">Stock</th>{titles}</tr>{rows}</table>'
    )


def _changes(report):
    if report["is_first"]:
        return ""
    if not report["added"] and not report["dropped"]:
        return _text("The same stocks made the list as in the last issue.", MUTED)
    parts = []
    if report["added"]:
        parts.append(f"<b>In:</b> {html.escape(_join(report['added']))}.")
    if report["dropped"]:
        parts.append(f"<b>Out:</b> {html.escape(_join(report['dropped']))}.")
    return _text(" ".join(parts))


def _overlap(report):
    compared = len(report["top"]) - len(report["not_compared"])
    if compared < 2:
        body = _text("There were too few stocks with price history to compare this week.")
    elif report["pairs"].empty:
        body = _text(f"No two of the {compared} stocks compared move closely together (all at or below {CORRELATION_LIMIT}).")
    else:
        rows = "".join(
            f"<li><b>{html.escape(p.ticker_a)} and {html.escape(p.ticker_b)}</b>, correlation {p.correlation:.2f}</li>"
            for p in report["pairs"].itertuples()
        )
        body = _text("These rise and fall together, so owning both is close to making the same bet twice:")
        body += f'<ul style="{FONT}font-size:15px;line-height:1.6;color:{INK};margin:0 0 12px;padding-left:20px;">{rows}</ul>'
    for sector, count in report["crowded"]:
        body += _text(f"{count} of the {len(report['top'])} are in {html.escape(sector)}.")
    if report["not_compared"]:
        body += _text(f"Too little price history to compare: {html.escape(_join(report['not_compared']))}.", MUTED, 13)
    return _heading("Hidden overlap") + body


def _flag_list(rows, mark_new):
    out = ""
    for ticker, group in rows.groupby("ticker", sort=False):
        items = "".join(
            f'<br>{"<b>New:</b> " if mark_new and flag.isNew else ""}'
            f"{html.escape(flag.title)}. <span style=\"color:{MUTED};\">{html.escape(flag.detail)}</span>"
            for flag in group.itertuples()
        )
        out += _text(f"<b>{html.escape(ticker)}</b>, {html.escape(group.iloc[0]['company'])}{items}")
    return out


def _red_flags(report):
    flags = report["flags"]
    if flags is None:
        return ""
    body = _text("A flag is a question to look into in the filings, not proof that something is wrong.", MUTED)
    if flags["top"].empty:
        body += _text(f"No flags on the top {len(report['top'])} from the checks that could be run.")
    else:
        body += _text(f"<b>In the top {len(report['top'])}</b>") + _flag_list(flags["top"], mark_new=True)
    for key, label in (("unchecked", "Not checked, because the filings lacked the data"), ("partial", "Only partly checked")):
        if flags[key]:
            body += _text(f"{label}: {html.escape(_join(flags[key]))}.", MUTED, 13)
    if flags["others_total"]:
        shown = flags["others"]["ticker"].nunique()
        title = f"New on other stocks since {flags['since']:%B} {flags['since'].day}"
        if flags["others_total"] > shown:
            title += f" (the {shown} largest of {flags['others_total']})"
        body += _text(f"<b>{title}</b>") + _flag_list(flags["others"], mark_new=False)
    return _heading("Red flags") + body


def render_email(report, footer=""):
    """The email body as HTML. Styles are inline and the layout is a table because mail apps need both."""
    day = f"{report['date']:%B} {report['date'].day}, {report['date'].year}"
    count = len(report["top"])
    if count:
        title = f"This week's top {count}" if count > 1 else "One stock stands out"
        main = _changes(report) + _top_table(report) + _overlap(report) + _red_flags(report)
    else:
        title = "Nothing stands out this week"
        main = _text("No stock passed every filter.") + _changes(report)
    intro = (
        f"{report['passing']:,} of {report['scanned']:,} US-listed stocks passed the {html.escape(report['preset'])} "
        f"screen. Prices through {day}."
    )
    button = (
        f'<p style="margin:32px 0;"><a href="{APP_URL}" style="{FONT}background:{ACCENT};color:#ffffff;'
        'font-size:15px;font-weight:600;text-decoration:none;padding:12px 20px;border-radius:10px;'
        'display:inline-block;">Open the live screen</a></p>'
    )
    limits = (
        "This is a starting list for your own research, not investment advice. Scores rank each stock against the "
        "others on value, quality, growth and risk. Figures come from Yahoo Finance and SEC filings and can be late "
        "or wrong. Correlations cover the past year and can change. The list only holds companies trading today, so "
        "past failures are missing. The Backtest tab in the app shows how this screen would have done against SPY."
    )
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff;"><tr><td align="center">'
        '<table width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;"><tr>'
        '<td align="left" style="padding:24px 16px;">'
        f'<p style="{FONT}font-size:17px;font-weight:700;color:{ACCENT};margin:0 0 20px;">{BRAND}</p>'
        f'<h1 style="{FONT}font-size:28px;line-height:1.15;color:{INK};margin:0 0 10px;">{title}</h1>'
        f"{_text(intro, MUTED)}{main}{button}{_text(limits, MUTED, 12)}{footer}"
        "</td></tr></table></td></tr></table>"
    )

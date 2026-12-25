"""The box with a company's earnings calls, for the documents on its page: one row per call, with buttons for what can be opened."""

import html

import earnings_calls as calls
from countries import INDIA


def style(c):
    return f"""<style>
    .co-papers {{display: grid; grid-template-columns: minmax(0, 2.1fr) minmax(0, 1fr); gap: 16px;}}
    .co-papers .co-docs {{grid-template-columns: repeat(3, 1fr);}}
    .calls-box {{scroll-margin-top: calc(var(--bar) + 72px);}}
    .calls-box a, .calls-box li span {{display: inline-block; border: 1px solid {c["edge"]}; border-radius: 10px; padding: 5px 12px; font-size: var(--table); font-weight: 500; line-height: 22px; white-space: nowrap;}}
    .calls-box a:hover {{border-color: {c["accent"]}; color: {c["accent"]}; text-decoration: none !important;}}
    .calls-box li span {{color: {c["faded"]}; border-color: {c["rule"]};}}
    .calls-box a.all {{background: {c["accent"]}; border-color: {c["accent"]}; color: {c["on_accent"]}; padding: 8px 14px;}}
    .calls-box > small {{margin: 6px 16px 8px 0;}}
    .calls-box ul {{max-height: 226px;}}
    .calls-box li {{display: flex; align-items: center; gap: 8px;}}
    .calls-box li b {{flex: 0 0 76px; font-weight: 400; color: {c["muted"]};}}
    .calls-alone {{max-width: 460px;}}
    @media (max-width: 1250px) {{ .co-papers {{grid-template-columns: minmax(0, 1fr);}} }}
    @media (max-width: 640px) {{
      .calls-box :is(a, li span) {{padding: 8px 12px;}}
      .calls-box ul {{max-height: 260px;}}
    }}
    </style>"""


def _button(url, text, about):
    if not url:
        return f'<span title="Not out yet">{text}</span>'
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener" title="{about}">{text}</a>'


def box(ticker, reports, country):
    """The box as HTML. India has no free list of single calls, so there it holds only the link to all of them."""
    site, address, what = calls.source(ticker, country)
    rows = "".join(
        f'<li><b>{call.day:%b %Y}</b>{_button(call.release, "Press release", "The results, and slides if the company filed them")}'
        f'{_button(call.report, "Full report", "The quarterly or annual report")}</li>'
        for call in calls.history(reports)
    )
    return (
        f'<div class="co-doc calls-box" id="calls"><h3>{"Concalls" if country is INDIA else "Earnings calls"}</h3>'
        f'<a class="all" href="{address}" target="_blank" rel="noopener">{what} ↗</a>'
        f"<small>For each call, on {site}. Small companies may have none.</small>{f'<ul>{rows}</ul>' if rows else ''}</div>"
    )

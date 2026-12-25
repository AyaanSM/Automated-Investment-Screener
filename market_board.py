"""The markets of the dashboard, group by group: each one's name, price and change today.

    market_board.draw_group("us", colors)               only the table, for any page
    market_board.draw_group("us", colors, explain=True) with a few plain words under each name
    market_board.draw_picker("home", "us", colors, lines, on_pick, chart)   the same, and a click on a row picks it

GROUPS maps each group's key to its title. What is in a group is listed in market_groups.py.
"""

import base64
import html
from functools import lru_cache
from pathlib import Path

import streamlit as st

import market_groups
import today_view

GROUPS = {key: group.title for key, group in market_groups.GROUPS.items()}
FLAGS = Path(__file__).resolve().parent / "flags"
FALLING = {"light": "#b93430", "dark": "#f08a84"}
SIZES, STYLES = ("Large", "Medium", "Small"), ("Value", "All", "Growth")
FULL_COLOR = 0.015  # a change of 1.5% or more gets the strongest color in the grid of styles
ROUNDS_TO_ZERO = 0.00005
ROWS_ON_PHONE = 5  # the rest of a list waits behind a button there


# ---------------------------------------------------------------- wording

def direction(change):
    """up, down or flat, judged by what the page shows, so that 0.00% never gets an arrow."""
    return "flat" if abs(change) < ROUNDS_TO_ZERO else "up" if change > 0 else "down"


def price_text(kind, price):
    if kind == "yield":
        return f"{price:.2f}%"
    if kind == "rate":
        return f"{price:,.2f}" if price >= 20 else f"{price:.4f}"
    sign = "$" if kind == "dollars" else ""
    return f"{sign}{price:,.{0 if price >= 10000 else 2}f}"


def points_text(kind, price, points):
    if points is None:
        return ""
    digits = 4 if kind == "rate" and price < 20 else 2
    text = f"{points:+,.{digits}f}"
    return text if text.strip("+-0.,") else text.lstrip("+-")


def change_text(kind, row):
    """The number in the colored label. A yield moves in points, and a percentage of a percentage misleads."""
    if kind == "yield":
        return points_text(kind, row["price"], row["points"] or 0)
    return f"{row['change']:+.2%}" if direction(row["change"]) != "flat" else "0.00%"


def direction_of(kind, row):
    return direction((row["points"] or 0) / 100) if kind == "yield" else direction(row["change"])


# ---------------------------------------------------------------- drawing

def styles(colors):
    down = FALLING["light" if colors["surface"] == "#ffffff" else "dark"]
    return f"""
    .mb-box {{container-type: inline-size;}}
    .mb {{width: 100%; border-collapse: collapse; table-layout: auto; font-size: 1rem; color: {colors['ink']}; font-variant-numeric: tabular-nums;}}
    .mb :is(td, th) {{border: 0; border-bottom: 1px solid {colors['line']}; padding: .28rem 0; text-align: right; vertical-align: middle; font-weight: 400; line-height: 1.3;}}
    .mb tr:last-child :is(td, th) {{border-bottom: 0;}}
    .mb tr {{position: relative;}}
    .mb th {{text-align: left; width: 99%; max-width: 0;}}
    .mb .mb-name {{display: flex; align-items: center; gap: .6rem; min-width: 0;}}
    .mb .mb-name > div {{min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600;}}
    .mb small {{color: {colors['muted']}; font-size: .9rem; font-weight: 400; margin-left: .55rem;}}
    .mb td {{white-space: nowrap; padding-left: .9rem;}}
    .mb .mb-points {{color: {colors['muted']};}}
    .mb-icon {{flex: 0 0 1.7rem; width: 1.7rem; height: 1.7rem; border-radius: 50%; display: grid; place-items: center; background: {colors['tint']}; color: {colors['accent']};
      font-family: "Material Symbols Rounded"; font-size: 1.1rem; font-weight: 400; line-height: 1; letter-spacing: normal; text-transform: none; white-space: nowrap; overflow: hidden; font-feature-settings: "liga"; user-select: none;}}
    img.mb-icon {{display: block; box-shadow: 0 0 0 1px {colors['line']};}}
    .mb-up {{color: {colors['accent']};}} .mb-down {{color: {down};}} .mb-flat {{color: {colors['muted']};}}
    .mb-move {{display: inline-block; min-width: 4.9rem; font-weight: 600; text-align: right;}}
    .mb-move i {{font-style: normal; font-size: .85em; margin-right: .3rem; vertical-align: .08em;}}
    .mb-pick {{all: unset; display: inline; cursor: pointer; font-weight: 600;}}
    .mb-pick::after {{content: ""; position: absolute; inset: 1px 0; border-radius: 8px;}}
    .mb-pick:hover::after {{background: {colors['accent']}; opacity: .07;}}
    .mb-pick:focus-visible::after {{outline: 2px solid {colors['accent']}; outline-offset: -2px;}}
    .mb tr.mb-on {{box-shadow: inset 4px 0 0 var(--mb-line, {colors['accent']});}}
    .mb th:has(.mb-pick) .mb-name {{padding-left: .7rem;}}
    .mb-grid {{width: 100%; border-collapse: separate; border-spacing: 4px; font-variant-numeric: tabular-nums; color: {colors['ink']};}}
    .mb-grid :is(th, td) {{border: 0; font-size: 1rem; font-weight: 500; text-align: center; padding: .2rem .3rem;}}
    .mb-grid th {{color: {colors['muted']}; font-weight: 500;}}
    .mb-grid tbody th {{text-align: left; width: 1%;}}
    .mb-grid td {{position: relative; padding: .75rem .2rem; border-radius: 10px; font-weight: 600;}}
    .mb-grid td.mb-on {{box-shadow: inset 0 0 0 3px var(--mb-line, {colors['accent']});}}
    @container (max-width: 590px) {{.mb .mb-points {{display: none;}}}}
    @container (max-width: 400px) {{.mb small {{display: none;}} }}
    .mb-more {{display: none;}}
    @media (max-width: 640px) {{
      .mb-box:not(.mb-all) .mb-more {{all: unset; display: block; cursor: pointer; color: {colors['accent']}; font-weight: 600; padding: .7rem 0 .2rem;}}
      .mb-box:not(.mb-all):has(.mb-more) tr:nth-child(n+{ROWS_ON_PHONE + 1}):not(.mb-on) {{display: none;}}
    }}
    @media (max-width: 640px) {{
      .mb {{font-size: .95rem;}} .mb .mb-name {{gap: .45rem;}} .mb th:has(.mb-pick) .mb-name {{padding-left: .5rem;}}
      .mb-icon {{flex-basis: 1.5rem; width: 1.5rem; height: 1.5rem; font-size: 1rem;}} .mb-move {{min-width: 4.6rem;}} .mb td:last-child {{padding-left: .7rem;}} .mb-move i {{margin-right: .2rem;}}
    }}
    @media (pointer: coarse) {{.mb :is(td, th) {{padding: .5rem 0;}}}}
    """


@lru_cache
def icon_html(icon):
    if not icon.startswith("flag:"):
        return f'<span class="mb-icon" aria-hidden="true">{icon}</span>' if icon else ""
    code = base64.b64encode((FLAGS / f"{icon[5:]}.svg").read_bytes()).decode()
    return f'<img class="mb-icon" alt="" src="data:image/svg+xml;base64,{code}">'


def move_html(kind, row):
    way = direction_of(kind, row)
    arrow = {"up": "▲", "down": "▼", "flat": ""}[way]
    return f'<span class="mb-move mb-{way}">{f"<i>{arrow}</i>" if arrow else ""}{change_text(kind, row)}</span>'


def _button(market, content, line):
    return (
        f'<button class="mb-pick" data-symbol="{html.escape(market.symbol)}" aria-label="{html.escape(market.name)}" '
        f'aria-pressed="{str(bool(line)).lower()}">{content}</button>'
    )


def table_html(group, board, explain=False, lines=None):
    """lines, if given, maps the symbols that are on the chart to their colors, and makes the rows clickable."""
    rows = []
    for market in group.markets:
        row = board.get(market.symbol)
        if not row:
            continue
        name, line = html.escape(market.name), (lines or {}).get(market.symbol)
        if lines is not None:
            name = _button(market, name, line)
        about = f"<small>{html.escape(market.about)}</small>" if explain and market.about else ""
        points = "" if market.kind == "yield" else points_text(market.kind, row["price"], row["points"])
        on = f' class="mb-on" style="--mb-line: {line}"' if line else ""
        rows.append(
            f'<tr{on}><th scope="row"><div class="mb-name">{icon_html(market.icon)}<div>{name}{about}</div></div></th>'
            f'<td>{price_text(market.kind, row["price"])}</td><td class="mb-points">{points}</td><td>{move_html(market.kind, row)}</td></tr>'
        )
    if not rows:
        return ""
    more = f'<button class="mb-more">Show all {len(rows)}</button>' if lines is not None and len(rows) > ROWS_ON_PHONE else ""
    return f'<table class="mb"><tbody>{"".join(rows)}</tbody></table>{more}'


def grid_html(group, board, colors, lines=None):
    """Three sizes of company by three styles, colored by the size of the move."""
    down = FALLING["light" if colors["surface"] == "#ffffff" else "dark"]
    if not any(market.symbol in board for market in group.markets):
        return ""
    rows = []
    for number, size in enumerate(SIZES):
        cells = ""
        for market in group.markets[number * 3:number * 3 + 3]:
            row = board.get(market.symbol)
            if not row:
                cells += "<td>n/a</td>"
                continue
            strength = 8 + 30 * min(abs(row["change"]) / FULL_COLOR, 1)
            color = down if row["change"] < 0 else colors["accent"]
            text, line = change_text("number", row), (lines or {}).get(market.symbol)
            if lines is not None:
                text = _button(market, text, line)
            on = ' class="mb-on"' if line else ""
            cells += f'<td{on} style="--mb-line: {line or "none"}; background: color-mix(in srgb, {color} {strength:.0f}%, {colors["surface"]})">{text}</td>'
        rows.append(f'<tr><th scope="row">{size}</th>{cells}</tr>')
    head = "".join(f'<th scope="col">{style}</th>' for style in STYLES)
    return f'<table class="mb-grid"><thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'.replace("<tr><td></td>", "<tr><th></th>")


def _html(key, colors, explain, lines=None):
    board = (today_view.latest() or {}).get("board") or {}
    group = market_groups.GROUPS[key]
    return grid_html(group, board, colors, lines) if key == "styles" else table_html(group, board, explain, lines)


@st.fragment(run_every=today_view.REDRAW_EVERY)
def draw_group(key, colors, explain=False):
    """One group's table and nothing else. Draws nothing while there are no prices."""
    content = _html(key, colors, explain)
    if content:
        st.html(f"<style>{styles(colors)}</style>{content}")


_picker = st.components.v2.component("offherd_market_rows", isolate_styles=False, js="""
export default function ({ data, parentElement, setTriggerValue }) {
    let box = parentElement.querySelector(".mb-box");
    const first = !box;
    if (!box) {
        box = document.createElement("div");
        box.className = "mb-box";
        parentElement.appendChild(box);
    }
    if (box.dataset.stamp !== data.html) {
        const focused = document.activeElement?.dataset?.symbol;
        const had = box.contains(document.activeElement);
        box.innerHTML = data.html;
        box.dataset.stamp = data.html;
        if (had && focused) box.querySelector(`[data-symbol="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
        // On a narrow screen the chart is far above the lists, so go there to show what the click did. The page is
        // still being redrawn at this moment, which would stop the movement, hence the short wait.
        if (Date.now() - (window.offherdPicked ?? 0) < 5000 && !first) {
            window.offherdPicked = 0;
            setTimeout(() => {
                const chart = document.querySelector(data.chart), place = chart?.getBoundingClientRect();
                if (!place || place.top > 60) return;
                const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
                chart.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
            }, 500);
        }
    }
    box.onclick = (event) => {
        if (event.target.closest(".mb-more")) box.classList.add("mb-all");
        const row = event.target.closest(".mb-pick");
        if (!row) return;
        setTriggerValue("pick", row.dataset.symbol);
        window.offherdPicked = Date.now();
    };
}
""")


def draw_picker(name, key, colors, lines, on_pick, chart):
    """One group whose rows can be clicked. name keeps two pickers apart. on_pick(symbol) is called with the row that was, and chart is
    the CSS selector of the chart that shows it."""
    content = _html(key, colors, True, lines)
    if not content:
        return
    name = f"mb_rows_{name}"

    def picked():
        symbol = getattr(st.session_state.get(name), "pick", None)
        if symbol in market_groups.MARKETS:  # it comes from the browser
            on_pick(symbol)

    _picker(key=name, data={"html": content, "chart": chart}, on_pick_change=picked)

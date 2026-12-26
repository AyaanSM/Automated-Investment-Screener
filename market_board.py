"""The lists of the dashboard: rows with a name and numbers, where a click on a row shows it on the chart beside it.

    market_board.draw_picker("home", "us", colors, lines, on_pick, chart)   one group of markets, each with its price and today's change
    market_board.draw_rows("rates", heads, rows, lines, on_pick, chart)     any rows with several numbers, sorted by a click on a heading

GROUPS maps each group's key to its title. What is in a group is listed in market_groups.py.
"""

import base64
import html
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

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
    if kind == "cents":
        return f"{price:,.2f}¢"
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
    .mb {{width: 100%; border-collapse: collapse; table-layout: auto; font-size: var(--table); color: {colors['ink']}; font-variant-numeric: tabular-nums;}}
    .mb :is(td, th) {{border: 0; border-bottom: 1px solid {colors['line']}; padding: .28rem 0; text-align: right; vertical-align: middle; font-weight: 400; line-height: 1.3;}}
    .mb tr:last-child :is(td, th) {{border-bottom: 0;}}
    .mb tr {{position: relative;}}
    .mb th {{text-align: left; width: 99%; max-width: 0;}}
    .mb .mb-name {{display: flex; align-items: center; gap: .6rem; min-width: 0;}}
    .mb .mb-name > div {{min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500;}}
    .mb small {{color: {colors['muted']}; font-size: var(--small); font-weight: 400; margin-left: .55rem;}}
    .mb td {{white-space: nowrap; padding-left: .9rem;}}
    .mb .mb-points {{color: {colors['muted']};}}
    .mb-icon {{flex: 0 0 1.7rem; width: 1.7rem; height: 1.7rem; border-radius: 50%; display: grid; place-items: center; background: {colors['tint']}; color: {colors['accent']};
      font-family: "Material Symbols Rounded"; font-size: 1.1rem; font-weight: 400; line-height: 1; letter-spacing: normal; text-transform: none; white-space: nowrap; overflow: hidden; font-feature-settings: "liga"; user-select: none;}}
    img.mb-icon {{display: block; box-shadow: 0 0 0 1px {colors['line']};}}
    .mb-up {{color: {colors['accent']};}} .mb-down {{color: {down};}} .mb-flat {{color: {colors['muted']};}}
    .mb-move {{display: inline-block; min-width: 4.9rem; font-weight: 600; text-align: right;}}
    .mb-move i {{font-style: normal; font-size: var(--small); margin-right: .3rem; vertical-align: .08em;}}
    .mb-pick {{all: unset; display: inline; cursor: pointer; font-weight: 500;}}
    .mb-pick::after {{content: ""; position: absolute; inset: 1px 0; border-radius: 8px;}}
    .mb-pick:hover::after {{background: {colors['accent']}; opacity: .07;}}
    .mb-pick:focus-visible::after {{outline: 2px solid {colors['accent']}; outline-offset: -2px;}}
    .mb tr.mb-on {{box-shadow: inset 4px 0 0 var(--mb-line, {colors['accent']});}}
    .mb th:has(.mb-pick) .mb-name {{padding-left: .7rem;}}
    .mb-grid {{width: 100%; border-collapse: separate; border-spacing: 4px; font-variant-numeric: tabular-nums; color: {colors['ink']};}}
    .mb-grid :is(th, td) {{border: 0; font-size: var(--table); font-weight: 500; text-align: center; padding: .2rem .3rem;}}
    .mb-grid th {{color: {colors['muted']}; font-weight: 500;}}
    .mb-grid tbody th {{text-align: left; width: 1%;}}
    .mb-grid td {{position: relative; padding: .75rem .2rem; border-radius: 10px; font-weight: 600;}}
    .mb-grid td.mb-on {{box-shadow: inset 0 0 0 3px var(--mb-line, {colors['accent']});}}
    @container (max-width: 590px) {{.mb .mb-points {{display: none;}}}}
    @container (max-width: 400px) {{.mb small {{display: none;}} }}
    .mb-more {{display: none;}}
    .mb thead th {{color: {colors['muted']}; font-size: var(--small); font-weight: 400; text-align: right; width: auto; max-width: none; padding-left: .9rem; white-space: nowrap;}}
    .mb thead th:first-child {{padding-left: 0; text-align: left;}}
    .mb-sort {{all: unset; cursor: pointer; border-radius: 4px;}}
    .mb-sort:hover {{color: {colors['ink']}; text-decoration: underline;}} .mb-sort:focus-visible {{outline: 2px solid {colors['accent']};}}
    [aria-sort] .mb-sort {{color: {colors['ink']}; font-weight: 600;}}
    [aria-sort=descending] .mb-sort::after {{content: " ↓";}} [aria-sort=ascending] .mb-sort::after {{content: " ↑";}}
    .mb-p td {{font-weight: 500;}} .mb-p td.mb-plain {{font-weight: 400;}}
    @container (max-width: 560px) {{.mb-p small {{display: none;}}}}
    @container (max-width: 470px) {{.mb-p .mb-extra {{display: none;}} .mb-p td, .mb-p thead th {{padding-left: .5rem;}}}}
    @media (max-width: 640px) {{
      .mb-box:not(.mb-all) .mb-more {{all: unset; display: block; cursor: pointer; color: {colors['accent']}; font-weight: 600; padding: .7rem 0 .2rem;}}
      .mb-box:not(.mb-all):has(.mb-more) tbody tr:nth-child(n+{ROWS_ON_PHONE + 1}):not(.mb-on) {{display: none;}}
    }}
    @media (max-width: 640px) {{
      .mb .mb-name {{gap: .45rem;}} .mb th:has(.mb-pick) .mb-name {{padding-left: .5rem;}}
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


class Row(NamedTuple):
    symbol: str  # what on_pick gets
    name: str
    about: str
    icon: str
    cells: tuple  # one Cell for every heading


class Cell(NamedTuple):
    text: str
    value: float | None = None  # what the column is sorted by
    way: str = ""  # up, down or flat, which colors it


class Head(NamedTuple):
    title: str
    extra: bool = False  # left out where there is little room, such as on a phone


def percent_cell(change):
    return Cell("n/a") if change is None else Cell("0.0%" if abs(change) < .0005 else f"{change:+.1%}", change, "flat" if abs(change) < .0005 else direction(change))


def rows_html(heads, rows, lines):
    """lines maps the symbols that are on the chart to their colors."""
    if not rows:
        return ""
    extra = ["mb-extra" if head.extra else "" for head in heads]
    top = "".join(f'<th scope="col" class="{more}"><button class="mb-sort">{html.escape(head.title)}</button></th>' for head, more in zip(heads, extra))
    body = ""
    for row in rows:
        line = lines.get(row.symbol)
        about = f"<small>{html.escape(row.about)}</small>" if row.about else ""
        cells = "".join(
            f'<td class="{f"mb-{cell.way}" if cell.way else "mb-plain"} {more}" data-value="{"" if cell.value is None else cell.value}">{html.escape(cell.text)}</td>'
            for cell, more in zip(row.cells, extra)
        )
        on = f' class="mb-on" style="--mb-line: {line}"' if line else ""
        body += f'<tr{on}><th scope="row"><div class="mb-name">{icon_html(row.icon)}<div>{_button(row, html.escape(row.name), line)}{about}</div></div></th>{cells}</tr>'
    more = f'<button class="mb-more">Show all {len(rows)}</button>' if len(rows) > ROWS_ON_PHONE else ""
    return f'<table class="mb mb-p"><thead><tr><th></th>{top}</tr></thead><tbody>{body}</tbody></table>{more}'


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
    group = market_groups.GROUPS.get(key) or market_groups.MORE[key]
    return grid_html(group, board, colors, lines) if key == "styles" else table_html(group, board, explain, lines)


_picker = st.components.v2.component("offherd_market_rows", isolate_styles=False, js="""
export default function ({ data, parentElement, setTriggerValue }) {
    let box = parentElement.querySelector(".mb-box");
    const first = !box;
    if (!box) {
        box = document.createElement("div");
        box.className = "mb-box";
        parentElement.appendChild(box);
    }
    // Rows without a number stay at the end either way
    function sort(column, down) {
        const heads = [...box.querySelectorAll("thead th")], body = box.querySelector("tbody");
        if (!heads[column]) return;
        const value = (row) => row.children[column].dataset.value;
        const rows = [...body.children].sort((a, b) => {
            const [x, y] = [value(a), value(b)];
            if (x === "" || y === "") return (x === "") - (y === "");
            return down ? y - x : x - y;
        });
        body.append(...rows);
        heads.forEach((head, n) => n === column ? head.setAttribute("aria-sort", down ? "descending" : "ascending") : head.removeAttribute("aria-sort"));
        box.dataset.sort = JSON.stringify([column, down]);
    }
    if (box.dataset.stamp !== data.html) {
        const focused = document.activeElement?.dataset?.symbol;
        const had = box.contains(document.activeElement);
        box.innerHTML = data.html;
        box.dataset.stamp = data.html;
        if (box.dataset.sort) sort(...JSON.parse(box.dataset.sort));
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
        const head = event.target.closest(".mb-sort")?.closest("th");
        if (head) sort([...head.parentElement.children].indexOf(head), head.getAttribute("aria-sort") !== "descending");
        const row = event.target.closest(".mb-pick");
        if (!row) return;
        setTriggerValue("pick", row.dataset.symbol);
        window.offherdPicked = Date.now();
    };
}
""")


def _draw(name, content, known, on_pick, chart):
    name = f"mb_rows_{name}"

    def picked():
        symbol = getattr(st.session_state.get(name), "pick", None)
        if symbol in known:  # it comes from the browser
            on_pick(symbol)

    if content:
        _picker(key=name, data={"html": content, "chart": chart}, on_pick_change=picked)


def draw_picker(name, key, colors, lines, on_pick, chart):
    """One group whose rows can be clicked. name keeps two pickers apart. on_pick(symbol) is called with the row that was, and chart is
    the CSS selector of the chart that shows it."""
    _draw(name, _html(key, colors, True, lines), market_groups.MARKETS, on_pick, chart)


def draw_rows(name, heads, rows, lines, on_pick, chart):
    """Like draw_picker, for rows with a number under each of the heads. The page needs styles() once."""
    _draw(name, rows_html(heads, rows, lines), {row.symbol for row in rows}, on_pick, chart)

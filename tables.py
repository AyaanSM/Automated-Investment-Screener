"""Every table of the site, so that all of them suit a phone as well as a computer.

    tables.draw(frame, hide_index=True, column_config={...})    takes what st.dataframe takes

A phone shows about 335 pixels of a table. As designed for a computer, the ticker, name and sector fill that, and the
numbers people came for start off screen. So on a phone the name is narrower, what a company does and when it listed come last, and the
table is low enough that a finger can still scroll the page past it. Nothing is left out.
"""

import streamlit as st

import blocks

TITLES = {"Company": 112, "Name": 112, "Fund": 130, "Strategy": 140, "Metric": 140}  # and their widths in pixels
LAST = ("Sector", "Industry", "Kind", "First day")
OPENS = ("Ticker", "Company", "Name", "Fund")  # the only columns where a click leads somewhere, such as to a stock's page
MOST_HEIGHT = 420  # pixels


def on_phone():
    """Whether the visitor's browser says it is on a phone. Tablets have the room for the normal tables."""
    return "Mobi" in (st.context.headers.get("User-Agent") or "")


def folded(title, open=False):
    """A part that phones show closed under its title, so that the page stays short. Larger screens show it as usual."""
    return st.expander(title, expanded=open) if on_phone() else st.container()


def folded_words(short, detail):
    """HTML that phones show as one short line, with the rest a tap away. Larger screens show only the detail."""
    return f'<p class="short">{short}</p><details class="words"><summary>All its numbers</summary>{detail}</details>' if on_phone() else detail


def folded_block(key, title, name):
    """A block with a title, for use in a with statement. On a phone, only name shows until a tap opens it."""
    return st.expander(name) if on_phone() else blocks.block(key, title)


def for_phone(columns, options, index=None):
    """The same options for st.dataframe, changed to suit a phone. Picked cells still count from the same rows. index is
    the name of the index, for a table that shows it."""
    options = dict(options)
    config = dict(options.get("column_config") or {})
    for name in [*columns, index]:
        if name in TITLES and isinstance(config.get(name) or {}, dict):
            config[name] = {**(config.get(name) or st.column_config.Column()), "width": TITLES[name]}
    order = options.get("column_order") or list(columns)
    if order[0] not in LAST:  # a table about sectors keeps them in front
        order = [name for name in order if name not in LAST] + [name for name in order if name in LAST]
    options |= {"column_config": config, "column_order": order}
    if isinstance(options.get("height"), int):
        options["height"] = min(options["height"], MOST_HEIGHT)
    return options


def opened(table):
    """The number of the row whose ticker or name was clicked. table is what st.dataframe returns or keeps in the session.
    A click on any other value opens nothing, as it is easily made by accident."""
    cells = table.selection.cells
    return cells[0][0] if cells and cells[0][1] in OPENS else None


def draw(table, **options):
    if on_phone():
        options = for_phone(list(table.columns), options, table.index.name)
    return st.dataframe(table, **options)

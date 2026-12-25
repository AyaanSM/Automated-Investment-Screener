"""What every page is built from: white blocks on the tinted page, and plain words for terms.

    with blocks.block("prices", "Prices", "What each share costs today."):
        ...

The styles are in look.py. A page gets its tinted background by having at least one block.
"""

import html

import streamlit as st

import scan_engine as scans


def heading(key, title="", note=""):
    """A block's title and one line about it. note may hold HTML, so escape anything in it that comes from data."""
    if not title:
        st.html(f'<div class="block-anchor" id="{key}"></div>')
        return
    note = f'<p class="block-note">{note}</p>' if note else ""
    st.html(f'<div class="block-head" id="{key}"><h2 class="block-title">{html.escape(title)}</h2>{note}</div>')


def block(key, title="", note=""):
    """A white part of the page about one topic, for use in a with statement. Its container key is block_ and the key."""
    frame = st.container(border=True, key=f"block_{key}")
    with frame:
        heading(key, title, note)
    return frame


def explain(term):
    """What a metric means in a few plain words, by its name or another name for it. Empty if it isn't known."""
    name = scans.NAMES.get(" ".join(term.lower().split()))
    return scans.FIELDS[name].about if name else ""


def explain_column(column):
    """Like explain, by the name of a column in the scan table, such as forwardPE."""
    return next((field.about for field in scans.FIELDS.values() if field.column == column), "")


def words(pairs, title="What these words mean"):
    """A line that opens a list of terms. pairs holds a term and its meaning, and those without a meaning are left out."""
    lines = "".join(f"<dt>{html.escape(term)}</dt><dd>{html.escape(meaning)}.</dd>" for term, meaning in pairs if meaning)
    if lines:
        st.html(f'<details class="words"><summary>{html.escape(title)}</summary><dl>{lines}</dl></details>')

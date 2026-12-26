"""What every page is built from: white blocks on the tinted page, and plain words for terms.

    with blocks.block("prices", "Prices", "What each share costs today."):
        ...

The styles are in look.py. A page gets its tinted background by having at least one block.
"""

import html
import importlib

import streamlit as st

import fresh_code
import scan_engine as scans

# For an app still running the version from before forget_app: take the new file and drop the old app.py.
# It can go once every running app has restarted.
if not hasattr(fresh_code, "forget_app"):
    importlib.reload(fresh_code).forget_app()


def heading(key, title="", note=""):
    """A block's title and one line about it. note may hold HTML, so escape anything in it that comes from data."""
    if not title:
        st.html(f'<div class="block-anchor" id="{key}"></div>')
        return
    note = f'<p class="block-note">{note}</p>' if note else ""
    st.html(f'<div class="block-head" id="{key}"><h2 class="block-title">{html.escape(title)}</h2>{note}</div>')


def block(key, title="", note="", fill=False):
    """A white part of the page about one topic, for use in a with statement. Its container key is block_ and the key.

    fill makes it as tall as its column, so that blocks side by side end level.
    """
    frame = st.container(border=True, key=f"block_{key}", height="stretch" if fill else "content")
    with frame:
        heading(key, title, note)
    return frame


def draw_figure(figure, **options):
    """st.plotly_chart with the site's text size for notes (--small in look.py) on every part of the drawing."""
    small = {"size": 13}
    figure.update_layout(font=small, legend_font=small, hoverlabel_font=small)
    figure.update_xaxes(tickfont=small, title_font=small)
    figure.update_yaxes(tickfont=small, title_font=small)
    st.plotly_chart(figure, **options)


def explain(term):
    """What a metric means in a few plain words, by its name or another name for it. Empty if it isn't known."""
    name = scans.NAMES.get(" ".join(term.lower().split()))
    return scans.FIELDS[name].about if name else ""


def explain_column(column):
    """Like explain, by the name of a column in the scan table, such as forwardPE."""
    return next((field.about for field in scans.FIELDS.values() if field.column == column), "")


def metric_words(names, title="What these words mean"):
    """words for metrics that scan_engine.py knows, by name."""
    words([(name, explain(name)) for name in names], title)


def words(pairs, title="What these words mean"):
    """A line that opens a list of terms. pairs holds a term and its meaning, and those without a meaning are left out."""
    lines = "".join(f"<dt>{html.escape(term)}</dt><dd>{html.escape(meaning)}.</dd>" for term, meaning in pairs if meaning)
    if lines:
        st.html(f'<details class="words"><summary>{html.escape(title)}</summary><dl>{lines}</dl></details>')

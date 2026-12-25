"""The search in the top bar, as a Streamlit component.

    found = search_box.draw(labels, on_found)

On a first visit the box is empty and nothing opens under it. After that it opens on what this visitor picked
before, newest first. That list stays in the visitor's own browser: no account, and nothing is kept on the
server, which only learns the one thing that was just picked. Clearing site data removes it.

Streamlit's own selectbox can't do this, because it opens on its whole list before anything is typed.
"""

from pathlib import Path

import streamlit as st

import browser_store

FOLDER = Path(__file__).resolve().with_suffix("")
KEY = "top_search"
PLACE = browser_store.PREFIX + "searches"
KINDS = {"tool": "Page", "screen": "Screen", "stock": "Stock"}  # the word beside each result

_HTML = """
<div class="search">
  <label class="field">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true">
      <circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21"/></svg>
    <input type="text" role="combobox" aria-label="Search stocks, screens and tools" aria-autocomplete="list"
      aria-expanded="false" aria-controls="found" placeholder="Search stocks, screens and tools"
      autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="search">
  </label>
  <div class="panel" hidden>
    <div class="head"><span>Recent searches</span><button type="button">Clear</button></div>
    <ul id="found" role="listbox" aria-label="Search results"></ul>
    <p class="nothing" role="status">Nothing matches. Try a ticker such as AAPL, or part of a company's name.</p>
  </div>
</div>
"""
_component = st.components.v2.component(
    "offherd_search", html=_HTML, css=(FOLDER / "search.css").read_text(),
    js="\n".join((FOLDER / name).read_text() for name in ("page.js", "search.js")),
)


def picked(labels):
    """What was just picked, for use in the on_found callback. It comes from the browser, so it is checked."""
    found = st.session_state[KEY].found
    found = tuple(found) if isinstance(found, list) and all(isinstance(part, str) for part in found) else None
    return found if found in labels else None


def draw(labels, on_found):
    """labels maps (kind, name) to the words shown, in the order that breaks ties between equal matches."""
    _component(
        key=KEY, on_found_change=on_found,
        data={"options": [[kind, name, label] for (kind, name), label in labels.items()], "place": PLACE, "kinds": KINDS},
    )

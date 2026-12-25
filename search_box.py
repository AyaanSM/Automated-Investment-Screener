"""The search in the top bar, as a Streamlit component.

    search_box.draw(labels, on_found)

A search with a misspelled name shows the closest ones instead of nothing: search.js counts the letters that differ.
Another page can have a search of its own by passing its own key and place, as Smart Investors on the Screener does.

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
KINDS = {"tool": "Page", "investor": "Investor", "option": "Option strategy", "screen": "Screen", "stock": "Stock"}  # the word beside each result

_HTML = """
<div class="search">
  <label class="field">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true">
      <circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21"/></svg>
    <input type="text" role="combobox" aria-autocomplete="list"
      aria-expanded="false" aria-controls="found" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="search">
  </label>
  <div class="panel" hidden>
    <div class="head"><span></span><button type="button">Clear</button></div>
    <ul id="found" role="listbox" aria-label="Search results"></ul>
    <p class="nothing" role="status"></p>
  </div>
</div>
"""
_component = st.components.v2.component(
    "offherd_search", html=_HTML, css=(FOLDER / "search.css").read_text(),
    js="\n".join((FOLDER / name).read_text() for name in ("page.js", "search.js")),
)


def picked(labels, key=KEY):
    """What was just picked, for use in the on_found callback. It comes from the browser, so it is checked."""
    found = st.session_state[key].found
    found = tuple(found) if isinstance(found, list) and all(isinstance(part, str) for part in found) else None
    return found if found in labels else None


def draw(labels, on_found, also=None, key=KEY, place=PLACE, hint="Search stocks, investors and tools", first=(), missing=None):
    """labels maps (kind, name) to the words shown, in the order that breaks ties between equal matches.

    also maps some of them to other words that find them. first lists what to offer before anything was ever picked.
    missing is what to say when even a misspelling can't explain the search."""
    also = also or {}
    _component(
        key=key, on_found_change=on_found,
        data={"options": [[kind, name, label, also.get((kind, name), "")] for (kind, name), label in labels.items()], "place": place, "kinds": KINDS,
              "hint": hint, "first": [list(item) for item in first], "missing": missing or "Nothing matches. Try a ticker such as AAPL, or part of a company's name."},
    )

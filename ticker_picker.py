"""A search box for one ticker, as a Streamlit component. It looks and types like the search in the top bar.

    ticker = ticker_picker.draw(options, chosen, key, on_pick)

options lists (ticker, name, kind) with the best known first, which is the order shown before anything is typed. kind is
a key of KINDS, and the list can be narrowed to one of them. chosen is the ticker to show in the box, or None.
Streamlit's own selectbox has no room for a second line, a kind or a filter.
"""

from pathlib import Path

import streamlit as st

import countries

FOLDER = Path(__file__).resolve().with_suffix("")
KINDS = {"stock": ("Stocks", "Stock"), "etf": ("ETFs", "ETF"), "fund": ("Mutual funds", "Mutual fund")}  # filter, and the word beside a result

_HTML = """
<div class="picker">
  <label class="field">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true">
      <circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21"/></svg>
    <input type="text" role="combobox" aria-label="Ticker or company" aria-autocomplete="list" aria-expanded="false"
      aria-controls="matches" placeholder="Search" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false">
  </label>
  <div class="panel" hidden>
    <div class="kinds" role="group" aria-label="Show"></div>
    <ul id="matches" role="listbox" aria-label="Matches"></ul>
    <p class="nothing" role="status">Nothing matches. If we don't cover it, add it under Custom holdings.</p>
  </div>
</div>
"""
_component = st.components.v2.component(
    "offherd_ticker_picker", html=_HTML, css=(FOLDER / "picker.css").read_text(), js=(FOLDER / "picker.js").read_text(),
)


def picked(key, options):
    """What was just picked, for use in on_pick. It comes from the browser, so it is checked."""
    ticker = getattr(st.session_state.get(key), "picked", None)
    return next((option[0] for option in options if countries.short(option[0]) == ticker), None)


def draw(options, chosen, key, on_pick):
    _component(
        key=key, on_picked_change=on_pick,
        data={"options": [[countries.short(ticker), *rest] for ticker, *rest in options], "chosen": countries.short(chosen or ""), "kinds": {kind: list(words) for kind, words in KINDS.items()}},
    )

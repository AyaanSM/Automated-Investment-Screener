"""Reads the words in a screenshot, as a Streamlit component. The picture never leaves the visitor's device.

    found = picture_reader.draw(key)

The visitor picks, drops or pastes up to six pictures. Their own browser reads them with Tesseract, a free text
reader whose files are in static/picture_reader/, so no reading service is involved and nothing is paid per picture.
The server gets only the words and their places, never the picture, and long numbers such as an account's are left
out before that. portfolio_picture.py turns the words into holdings.

found is a list with one entry for each picture: {"width", "height", "words": [[text, left, top, right, bottom,
confidence]]}. It comes from the browser, so clean() checks it.
"""

import math
from pathlib import Path

import streamlit as st

FOLDER = Path(__file__).resolve().with_suffix("")
MOST_PICTURES, MOST_WORDS = 6, 3000

_HTML = """
<div class="reader">
  <label class="drop">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="m4 17 5-4.5 3.5 3L16 12l4.5 4"/></svg>
    <b>Choose a screenshot</b>
    <span>You can also drop it here or paste it. Add more than one if your list is long.</span>
    <input type="file" accept="image/*" multiple>
  </label>
  <p class="private">Your picture is read on this device. It is never sent to us or to anyone else.</p>
  <p class="problem" role="alert" hidden></p>
  <div class="status" role="status" hidden><span></span><div class="track"><div class="bar"></div></div></div>
  <div class="shelf" hidden></div>
</div>
"""
_component = st.components.v2.component(
    "offherd_picture_reader", html=_HTML, css=(FOLDER / "reader.css").read_text(), js=(FOLDER / "reader.js").read_text(),
)


def _is_word(word):
    return (
        isinstance(word, list) and len(word) == 6 and isinstance(word[0], str)
        and all(isinstance(number, (int, float)) and math.isfinite(number) for number in word[1:])
    )


def clean(found):
    """Only the well-formed part of what the browser sent."""
    pictures = []
    for picture in found[:MOST_PICTURES] if isinstance(found, list) else []:
        words = picture.get("words") if isinstance(picture, dict) else None
        pictures.append([(word[0][:60], *word[1:]) for word in words[:MOST_WORDS] if _is_word(word)] if isinstance(words, list) else [])
    return pictures


def draw(key):
    """Returns the words of each picture read so far, or None before the first."""
    known = bool(getattr(st.session_state.get(key), "found", None))
    found = _component(key=key, on_found_change=lambda: None, data={"known": known}).found
    return clean(found) if found else None

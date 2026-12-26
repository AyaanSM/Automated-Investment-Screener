"""A notice at the top of every page once the site has another address, with a link that brings the visitor's lists along.

The lists are in the browser, and a browser keeps them apart for each address. The link carries them behind its #, a part that
browsers never send to a server, and fast_site/move.js takes them out at the other end. Off while settings.NEW_ADDRESS is empty.
"""

import json

import streamlit as st

import browser_store
from settings import BRAND, NEW_ADDRESS

_SCRIPT = """<script>
document.querySelectorAll('.moved a').forEach((link) => link.addEventListener('click', () => {
    try {
        const kept = Object.fromEntries(Object.keys(localStorage).filter((name) => name.startsWith(PREFIX)).map((name) => [name, localStorage.getItem(name)]));
        const bytes = new TextEncoder().encode(JSON.stringify(kept));
        let text = '';
        bytes.forEach((byte) => { text += String.fromCharCode(byte); });
        if (Object.keys(kept).length) link.href = link.href.split('#')[0] + '#' + encodeURIComponent(btoa(text));
    } catch (error) { /* a private window can refuse. The link then leads to the page without the lists */ }
}));
</script>"""


def draw():
    if not NEW_ADDRESS:
        return
    st.html(
        "<style>.moved {background: var(--st-background-color);} .moved a {color: inherit; font-weight: 500;}</style>"
        f'<div class="notice moved"><b>{BRAND} has a new, faster address.</b> '
        f'<a href="{NEW_ADDRESS}/move" target="_self">Go there and take your portfolio and watchlist along</a></div>'
        + _SCRIPT.replace("PREFIX", json.dumps(browser_store.PREFIX)), unsafe_allow_javascript=True,
    )

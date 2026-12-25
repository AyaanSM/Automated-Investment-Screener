"""Keeps small values, such as a watchlist, in the visitor's own browser. No account, and nothing on the server.

    saved = browser_store.read("watchlist", [])
    st.button("Clear", on_click=browser_store.write, args=("watchlist", []))

Call read() once per page run, before the value is needed. The first run of a visit returns the default, and
the page runs again by itself as soon as the browser answers. After that the session's own copy is used.
Call write() from a callback, or follow it with st.rerun(), because the browser is told on the next read().

Limits: the value stays in one browser on one device, and clearing site data removes it. It can hold anything
the visitor typed into their own browser, so check it before use.
"""

import json

import streamlit as st

PREFIX = "offherd:"
MOST_BYTES = 50_000

_SCRIPT = """
export default function ({ data, setStateValue }) {
    const place = data.prefix + data.name;
    try {
        if (data.write !== null) window.localStorage.setItem(place, data.write);
        if (!data.known) setStateValue("answer", window.localStorage.getItem(place) ?? "");
    } catch (error) {
        // Private windows can refuse storage. The page then works for this visit only.
        if (!data.known) setStateValue("answer", "");
    }
}
"""
_component = st.components.v2.component("offherd_browser_store", js=_SCRIPT)


def _slot(name):
    return st.session_state.setdefault(f"browser_{name}", {"known": False, "value": None, "write": None})


def is_ready(name):
    """Whether the browser has answered, so that "nothing saved" can be told from "not known yet"."""
    return _slot(name)["known"]


def read(name, default=None):
    slot = _slot(name)
    st.html("<style>.st-key-browser-store-" + name + " {position: absolute; height: 0; overflow: hidden;}</style>")
    with st.container(key=f"browser-store-{name}"):
        reply = _component(
            key=f"browser_part_{name}", on_answer_change=lambda: None,
            data={"prefix": PREFIX, "name": name, "write": slot["write"], "known": slot["known"]},
        )
    if not slot["known"] and reply.answer is not None:
        slot["known"] = True
        try:
            slot["value"] = json.loads(reply.answer) if reply.answer else None
        except ValueError:
            slot["value"] = None
    return default if slot["value"] is None else slot["value"]


def write(name, value):
    text = json.dumps(value)
    if len(text) > MOST_BYTES:
        raise ValueError(f"{name} is too large to keep in the browser")
    _slot(name).update(known=True, value=value, write=text)


_forget = st.components.v2.component("offherd_browser_forget", js="""
export default function ({ data }) {
    try {
        for (const place of Object.keys(window.localStorage)) if (place.startsWith(data.prefix)) window.localStorage.removeItem(place);
        document.cookie = data.prefix.replace(":", "_") + "country=; path=/; max-age=0"; // country_choice.py keeps the country there
    } catch (error) { /* storage is refused, so there is nothing to remove */ }
}
""")


def forget_all():
    """Remove everything the app keeps in this browser, under any name, and this visit's copies of it."""
    for key in [key for key in st.session_state if key.startswith("browser_") and isinstance(st.session_state[key], dict) and "known" in st.session_state[key]]:
        st.session_state[key] = {"known": True, "value": None, "write": None}
    _forget(key="browser_forget_all", data={"prefix": PREFIX})

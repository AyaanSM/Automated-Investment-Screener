"""Anonymous usage counts through GoatCounter, which sets no cookies.

Only the event name is sent, never a visitor's tickers or settings.
"""

import uuid

import streamlit as st

# Leave empty to switch the counts off.
GOATCOUNTER_CODE = ""  # "myscreener" if your GoatCounter address is myscreener.goatcounter.com


def count_event(name):
    """Queue an event, such as an export. It is sent on the next redraw."""
    st.session_state.setdefault("events", []).append(name)


def send_events():
    """Report the queued events through GoatCounter's image pixel."""
    if "counted_visit" not in st.session_state:
        st.session_state["counted_visit"] = True
        count_event("visit")
    events = st.session_state.pop("events", [])
    if GOATCOUNTER_CODE and events:
        # The random value stops browsers from reusing a cached pixel.
        st.html("".join(
            f'<img class="pixel" alt="" src="https://{GOATCOUNTER_CODE}.goatcounter.com/count'
            f'?p={name}&e={"false" if name == "visit" else "true"}&rnd={uuid.uuid4().hex}">'
            for name in events
        ))

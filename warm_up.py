"""Gets the slow parts ready as soon as the app starts, so that the first visitors after an update don't wait for them.

    warm_up.start()    call it once per page run. Only the first call after a start or a deploy does anything.

Everything goes into the same shared caches that the pages read, so nothing is worked out twice: a visitor who needs a
part that is being prepared waits for the rest of it only. Only the USA is prepared, as India's tables would take memory
that a visit to the USA doesn't need.
"""

import logging
import threading

import countries
import price_bars
import today_view
import tool_data

NAME = "warm-up"
_lock = threading.Lock()
_started = False  # a deploy loads this file again, which starts over


def _drawing():
    """Plotly reads most of itself only when the first figure is made."""
    import plotly.graph_objects as go

    go.Figure(go.Scatter(x=[1], y=[1])).to_json()


# Each line runs beside the others. Downloads mostly wait for the network, and the tables for the processor.
LINES = (
    (tool_data.scan_table, tool_data.scan_matches, tool_data.market_race, _drawing),
    (lambda: tool_data._bars_file(price_bars.LOCAL_FILE),),
    (lambda: today_view._live(countries.US.code).current(), tool_data._news, lambda: tool_data._bars_file(price_bars.LOCAL_INTRADAY),
     lambda: tool_data._bars_file(price_bars.LOCAL_STATEMENTS)),
)


def _not_ours(record):
    """Streamlit warns in the log each time a thread that isn't a visitor's asks for the visitor's country, which is then the USA."""
    return threading.current_thread().name != NAME


def _run(steps):
    for step in steps:
        try:
            step()
        except Exception:  # a page that needs this part tries again and shows what is wrong
            logging.getLogger(__name__).warning("Could not prepare %s", step, exc_info=True)


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True
    logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").addFilter(_not_ours)
    for steps in LINES:
        threading.Thread(target=_run, args=(steps,), daemon=True, name=NAME).start()

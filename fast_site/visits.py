"""Uses the site the way a visitor would: opens an address, presses a control, and gives the page that comes of it.

    visit = visits.open("markets")                    the page as it first opens
    after = visits.press(visit, "view", 3)            the same after its fourth button was pressed

build.py does this for every common press ahead of time, and saves what comes out. What a visitor's own input leads to
can't be known ahead, so runner.py does the same with it in the visitor's browser.
"""

import copy
import sys
from pathlib import Path

import page_writer

ROOT = Path(__file__).resolve().parent.parent
APP = compile((ROOT / "app.py").read_text(encoding="utf-8"), str(ROOT / "app.py"), "exec")
MOST_RUNS = 6  # a page that keeps sending visitors on has a fault
BY_THE_APP = ("tool_pages", "counted_visit", "browser_ratios")  # set again on every run, or of no use to a page


class Visit:
    """Where a visitor is, and what the page remembers. page is None once a press has led to another address."""

    def __init__(self, address, params, state, page=None):
        # The same address is always written the same way, with what decides the most in front
        self.params = dict(sorted(params.items(), key=lambda pair: (pair[0] not in ("view", "kind"), pair[0])))
        self.address, self.state, self.page = address, state, page

    @property
    def link(self):
        return f"/{self.address}" + (f"?{page_writer.urlencode(self.params)}" if self.params else "")


def _run(address, params, state, pressed=None, window=None):
    """Draws a page, and again as long as the page asks for it. window draws the window that the press was made in."""
    told, messages = {}, []
    for _ in range(MOST_RUNS):
        page = page_writer.new_page(address, params)
        page.state, page.pressed = state, pressed
        try:
            try:
                exec(APP, {"__name__": "__main__", "__file__": str(ROOT / "app.py")})
            except page_writer.Stop:
                pass
            if window and not page.windows:
                window()
        except page_writer.Again:
            params, pressed, window = dict(page.query), None, None
            continue
        except page_writer.Go as go:
            address, params, pressed = go.address, {name: str(value) for name, value in go.params.items()}, None
            window = None
            continue
        finally:
            told, messages = told | page.told, messages + page.messages
        page.told, page.messages = told, messages
        _forget_controls(page)
        return Visit(address, dict(page.query), page.state, page)
    raise RuntimeError(f"{address} never came to rest")


def _forget_controls(page):
    """As in Streamlit: what a part sent counts once, and a control that isn't on the page any more is forgotten."""
    seen = page.state.setdefault("controls_seen", {})
    for name, bound in seen.items():
        if name not in page.controls:
            page.state.pop(name, None)
            if bound:
                page.query.pop(name, None)
    for name, control in page.controls.items():
        if control.kind == "part" and "found" not in vars(page.state.get(name, page)).get("_values", {}):
            page.state.pop(name, None)
    page.state["controls_seen"] = {name: control.bound for name, control in page.controls.items() if control.kind not in ("part", "button")}


def open(address, params=None, state=None):
    return _run(address, dict(params or {}), {**page_writer.USUAL, **(state or {})})


def remembered(state):
    """What has to be known of a visit to go on with it elsewhere."""
    return {name: value for name, value in state.items() if name not in BY_THE_APP and value is not None and not (isinstance(value, dict) and value == {"known": True, "value": None, "write": None})}


def _use(visit, name, sent):
    """Sets a control and runs what the page file has for it, on a page of its own that shares nothing with the visit."""
    control = visit.page.controls[name]
    page = page_writer.new_page(visit.address, visit.params)
    page.state = {key: copy.deepcopy(value) for key, value in visit.state.items() if key not in ("tool_pages",)}
    page.state["tool_pages"] = visit.state.get("tool_pages")
    page.controls = visit.page.controls
    if control.kind != "button":
        page.state[name] = control.read(sent)
    if control.kind == "part":
        for trigger in sent:
            if trigger in control.args:
                control.args[trigger]()
    elif control.change:
        control.change(*control.args, **control.kwargs)
    return page


def press(visit, name, sent=None):
    page = _use(visit, name, sent)
    if ticker := page.state.get("open_stock"):  # app.py would only send the visitor on
        return Visit("stock", {"stock": ticker}, {})
    control = visit.page.controls[name]
    after = _run(visit.address, dict(page.query), page.state, name if control.kind == "button" else None, visit.page.windows.get(control.window))
    after.page.told = page.told | after.page.told
    after.page.messages = page.messages + after.page.messages
    return after


def row_link(name, change, row):
    """Where a click on a table's row leads. Only the table's own on_select runs for this, and the page stays as it is."""
    here = page_writer.PAGE
    page = page_writer.new_page(here.address, here.query)
    page.state = {**here.state, name: page_writer.picked_row(row)}
    try:
        change()
    except page_writer.Go as go:
        return Visit(go.address, go.params, {}).link
    finally:
        page_writer.PAGE = here
    if ticker := page.state.get("open_stock"):
        return f"/stock?stock={ticker}"
    return Visit(here.address, page.query, {}).link if page.query != here.query else None


page_writer.ROW_LINK = lambda name, change, row, line: row_link(name, change, row)
sys.modules.setdefault("visits", sys.modules[__name__])

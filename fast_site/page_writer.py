"""Stands in for Streamlit while pages are built, so that the site's own page files write plain HTML.

    page_writer.install()          before anything imports streamlit
    page = page_writer.new_page()  then run the code that draws a page, and read page.html() and page.parts

The page files (landing_view.py, company_page.py and the rest) stay as they are and know nothing of this. Every st. call
that they make adds the same elements that Streamlit would, with the same names, so the styles in look.py fit both.
A call that is missing fails loudly instead of leaving a gap.

Buttons, lists and other controls are written down in page.controls while the page is drawn. visits.py presses them.

Colors are written as CSS variables, because one page has to serve light and dark screens.
"""

import datetime
import functools
import hashlib
import html
import json
import pickle
import re
import sys
import types
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd

ICONS = set((Path(__file__).parent / "fonts" / "icons.txt").read_text().split())
GAPS = {"small": "1rem", "medium": "2rem", "large": "4rem", None: "0"}
ALIGN = {"left": "flex-start", "center": "center", "right": "flex-end", "distribute": "space-between", "top": "flex-start", "bottom": "flex-end"}
VOID = {"input", "img", "br"}


class Element:
    """One HTML element with others inside. Also what st.container and st.columns give back: st's calls work on it."""

    def __init__(self, tag, inside=(), **attributes):
        self.tag, self.inside = tag, list(inside)
        self.attributes = {name.rstrip("_").replace("_", "-"): value for name, value in attributes.items() if value not in (None, False, "")}

    def html(self, *args, **options):  # both the writer's own html() and st's, which a container has too
        if args:
            with self:
                return html_call(*args, **options)
        text = "".join(part if isinstance(part, str) else part.html() for part in self.inside)
        written = "".join(f" {name}" if value is True else f' {name}="{html.escape(str(value), quote=True)}"' for name, value in self.attributes.items())
        return f"<{self.tag}{written}>" + ("" if self.tag in VOID else f"{text}</{self.tag}>")

    def __enter__(self):
        PAGE.open.append(self)
        return self

    def __exit__(self, *_):
        PAGE.open.pop()

    def __getattr__(self, name):
        call = getattr(sys.modules[__name__], f"{name}_call", None) or CALLS.get(name)
        if name.startswith("__") or call is None:
            raise AttributeError(name)

        def inside(*args, **options):
            with self:
                return call(*args, **options)
        return inside


class Stop(Exception):
    """st.stop ends a page early."""


class Again(Exception):
    """st.rerun: draw the page from the start."""


class Go(Exception):
    """st.switch_page: draw another page."""

    def __init__(self, page, params=None):
        self.address, self.params = page if isinstance(page, str) else page.url_path, dict(params or {})


class Page:
    def __init__(self, address="", params=None):
        self.address, self.params = address, dict(params or {})
        self.body = Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock")
        self.open, self.parts, self.styles, self.links = [self.body], [], [], []
        self.query, self.state = dict(self.params), {}
        self.controls = {}  # what can be pressed or filled in, by name
        self.pressed = None  # the button that was pressed just now
        self.windows = {}  # what draws each window that is open over the page
        self.told = {}  # what the browser is asked to keep, by name. None removes it.
        self.messages = []
        self.reads = set()  # what the page looks up in the visitor's browser

    def html(self):
        return self.body.html()


class Current:
    """st.session_state or st.query_params. One object for good, as page files hold on to it, that looks into the page being drawn."""

    def __init__(self, name):
        object.__setattr__(self, "_name", name)

    def _all(self):
        return getattr(PAGE, self._name)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        found = self._all()
        return getattr(found, name) if hasattr(dict, name) else found.get(name)

    def __setattr__(self, name, value):
        self._all()[name] = value

    def __getitem__(self, name):
        return self._all()[name]

    def __setitem__(self, name, value):
        self._all()[name] = value

    def __delitem__(self, name):
        del self._all()[name]

    def __contains__(self, name):
        return name in self._all()

    def __iter__(self):
        return iter(list(self._all()))

    def __len__(self):
        return len(self._all())

    def to_dict(self):
        return dict(self._all())

    def from_dict(self, values):
        self._all().clear()
        self._all().update(values)


class Address(Current):
    """An address holds text, whatever was put in it."""

    def __setitem__(self, name, value):
        self._all()[name] = str(value)

    def from_dict(self, values):
        super().from_dict({name: str(value) for name, value in values.items()})


PAGE = Page()
USUAL = {}  # what every visit starts with: the country


def new_page(address="", params=None):
    """Start an empty page. params are what its address would hold after the question mark."""
    global PAGE
    PAGE = Page(address, params)
    PAGE.state.update(USUAL)
    return PAGE


def add(element):
    PAGE.open[-1].inside.append(element)
    return element


def key_class(key):
    return "st-key-" + re.sub(r"[^a-zA-Z0-9_-]", "-", str(key)) if key else ""


def boxed(kind, inside, key=None, width="stretch", **attributes):
    """An element the way Streamlit wraps it: its own box, and a box for its place on the page."""
    outer = Element("div", [Element("div", inside, class_=kind, data_testid=kind, **attributes)], class_=f"stElementContainer {key_class(key)}".strip(), data_testid="stElementContainer")
    if width == "content":
        outer.attributes["data-fit"] = True
    return add(outer)


# ---------------------------------------------------------------- text

STYLE = re.compile(r"<style>(.*?)</style>", re.S)


def html_call(body, *, width="stretch", unsafe_allow_javascript=False):
    PAGE.styles += STYLE.findall(body)
    body = STYLE.sub("", body)
    if body.strip():
        boxed("stHtml", [body], width=width)


def words(text):
    """The few marks of Markdown that the pages use inside a line."""
    text = str(text)
    kept = []

    def keep(found):
        kept.append(html.escape(found[1]))
        return f"\0{len(kept) - 1}\0"

    text = re.sub(r"\\([\\`*_\[\]$~:<>#{}.!()+-])", keep, text)
    text = re.sub(r"&lt;(/?(?:br|b|i))&gt;", r"<\1>", html.escape(text, quote=False))
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda found: f'<a href="{html.escape(found[2], quote=True)}"{outside(found[2])}>{found[1]}</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*\s][^*]*)\*", r"<em>\1</em>", text)
    text = re.sub(r":gray\[(.+?)\]", r'<span class="gray">\1</span>', text)
    text = re.sub(r":material/(\w+):", lambda found: icon(found[0]).html(), text)
    return re.sub("\0(\\d+)\0", lambda found: kept[int(found[1])], text)


def outside(url):
    return ' target="_blank" rel="noopener"' if url.startswith("http") else ""


def paragraphs(text):
    """Paragraphs and simple lists, which are all that the pages write."""
    out = []
    for part in re.split(r"\n\s*\n", str(text).strip()):
        lines = part.split("\n")
        first = next((at for at, line in enumerate(lines) if re.match(r"\s*(?:[-*]|\d+\.) ", line)), len(lines))
        if first:
            out.append(Element("p", [words("\n".join(lines[:first]))]))
        if first < len(lines):
            items = re.split(r"\n(?=\s*(?:[-*]|\d+\.) )", "\n".join(lines[first:]))
            out.append(Element("ol" if re.match(r"\s*\d", items[0]) else "ul", [Element("li", [words(re.sub(r"^\s*(?:[-*]|\d+\.) ", "", item))]) for item in items]))
    return out


def markdown_call(body, *, help=None, width="stretch", **_):
    if "<style>" in body:
        raise NotImplementedError("styles belong in st.html")
    boxed("stMarkdown", [Element("div", paragraphs(body), data_testid="stMarkdownContainer")], width=width, title=help)


def caption_call(body, **_):
    boxed("stMarkdown", [Element("div", [Element("div", paragraphs(body), data_testid="stMarkdownContainer")], data_testid="stCaptionContainer")])


def notice_call(body, icon=None, **_):
    boxed("stAlert", [Element("div", paragraphs(body), data_testid="stMarkdownContainer")])


def icon(name):
    """:material/download: as a picture letter from the icon font. make_icons.py puts the letters in the font."""
    name = name.removeprefix(":material/").strip(":")
    if name not in ICONS:
        raise ValueError(f"{name} isn't in fonts/icons.txt. Run fast_site/make_icons.py.")
    return Element("span", [name], class_="icon", aria_hidden="true", data_testid="stIconMaterial")


def label_of(text, mark=None):
    return [*([icon(mark)] if mark else []), Element("div", [Element("p", [words(text)])], data_testid="stMarkdownContainer")]


# ---------------------------------------------------------------- places

def container_call(*, border=False, key=None, width="stretch", height="content", horizontal=False, horizontal_alignment="left", vertical_alignment="top", gap="small", **_):
    kind = "stHorizontalBlock" if horizontal else "stVerticalBlock"
    style = f"justify-content: {ALIGN[horizontal_alignment]}; align-items: {ALIGN[vertical_alignment]}" if horizontal else f"min-height: {height}px" if isinstance(height, int) else None
    block = Element("div", class_=f"{kind} {'bordered ' if border else ''}{key_class(key)}".strip(), data_testid=kind, style=style, data_row=horizontal)
    add(Element("div", [block], data_testid="stLayoutWrapper", data_fit=width == "content", data_tall=height == "stretch"))
    return block


def columns_call(spec, *, gap="small", vertical_alignment="top", **_):
    shares = [1] * spec if isinstance(spec, int) else list(spec)
    blocks = [Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock") for _ in shares]
    # As Streamlit does it: each column takes its share of the row, less its part of the gaps
    boxes = [Element("div", [block], class_="stColumn", data_testid="stColumn", style=f"flex: {share} 1 calc({share / sum(shares):.4%} - {GAPS[gap]}); align-self: {ALIGN[vertical_alignment] if vertical_alignment != 'top' else 'stretch'}")
             for block, share in zip(blocks, shares)]
    add(Element("div", [Element("div", boxes, class_="stHorizontalBlock", data_testid="stHorizontalBlock", style=f"--gap: {GAPS[gap]}")], data_testid="stLayoutWrapper"))
    return blocks


def tabs_call(names, *, default=None, key=None, bind=None, **_):
    """The browser changes tabs by itself. An address can say which one is open first."""
    first = max(names.index(PAGE.query[key]) if bind and PAGE.query.get(key) in names else names.index(default) if default in names else 0, 0)
    blocks = [Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock") for _ in names]
    tabs = [Element("button", [Element("p", [words(name)])], role="tab", data_testid="stTab", type="button", aria_selected=str(at == first).lower(), tabindex="0" if at == first else "-1") for at, name in enumerate(names)]
    panels = [Element("div", [block], role="tabpanel", data_testid="stTabPanel", hidden=at != first) for at, block in enumerate(blocks)]
    add(Element("div", [Element("div", tabs, role="tablist"), *panels], class_=f"stTabs {key_class(key)}".strip(), data_testid="stTabs"))
    return blocks


def expander_call(label, expanded=False, *, icon=None, **_):
    block = Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock")
    add(Element("div", [Element("details", [Element("summary", [*([_mark(icon)] if icon else []), Element("p", [words(label)])], data_marked=bool(icon)), block], open=expanded)], class_="stExpander", data_testid="stExpander"))
    return block


OPEN_FOLD = "<script>innerWidth > 640 && (document.currentScript.previousElementSibling.firstChild.open = true)</script>"


def folded(title, open=False):
    """In place of tables.folded: closed on a phone, and always open on larger screens. The page doesn't know which it is on, so the browser decides."""
    block = expander_call(title, open)
    PAGE.open[-1].inside[-1].attributes["class"] += " fold"
    add(OPEN_FOLD)
    return block


def folded_words(short, detail):
    """In place of tables.folded_words, in the same way."""
    return f'<div class="fold"><p class="short">{short}</p><details class="words"><summary>All its numbers</summary>{detail}</details></div>' + OPEN_FOLD.replace(".firstChild", ".lastChild")


def folded_block(key, title, name):
    """In place of tables.folded_block: the block's title makes way for the fold's own on a phone."""
    import blocks
    with blocks.block(key, title):
        return folded(name)


def popover_call(label, *, icon=None, type="secondary", key=None, **_):
    block = Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock")
    # globals(), as the option is called icon too
    arrow = globals()["icon"]("expand_more")
    button = Element("button", [Element("span", label_of(label, icon), class_="label"), arrow], type="button", data_testid="stPopoverButton", data_kind=type, aria_expanded="false")
    add(Element("div", [Element("div", [button, Element("div", [block], data_testid="stPopoverBody", hidden=True)], class_="stPopover", data_testid="stPopover")], class_=key_class(key), data_testid="stLayoutWrapper"))
    return block


# ---------------------------------------------------------------- things to press

BUTTONS = {}  # where a button leads, by the start of its key, for one that is a plain link. The builder fills it.
MANY = 60  # A list with more choices than this is kept in a file of its own, and visitors search in it


class Control:
    """Something a visitor can use. read turns what the browser sends into the value that the page file expects."""

    def __init__(self, kind, read, change=None, args=None, kwargs=None, choices=()):
        self.kind, self.read, self.change, self.args, self.kwargs = kind, read, change, args or (), kwargs or {}
        self.bound = False  # whether its value is kept in the address
        self.window = None  # the window over the page that it is in, by title
        self.choices = list(choices)  # everything that the browser can send, where that is a short list


def control(kind, label, key, read, change=None, args=None, kwargs=None, choices=()):
    name = str(key or f"{kind}: {label}")
    if name in PAGE.controls:
        raise ValueError(f"Two controls are called {name}")
    PAGE.controls[name] = Control(kind, read, change if callable(change) else None, args, kwargs, choices)
    return name


def value_of(name, usual, fits=lambda _: True):
    """A control's value: what the visitor chose or the page file set, if it is still possible, or else the usual one."""
    if name not in PAGE.state or not fits(PAGE.state[name]):
        PAGE.state[name] = usual
    return PAGE.state[name]


def named(label, shown, **attributes):
    """A control's name above it, unless the page file hides it."""
    return [Element("label", [words(label)], class_="name", **attributes)] if shown == "visible" else []


def button_call(label, *, key=None, type="secondary", icon=None, help=None, disabled=False, width="content", on_click=None, args=None, kwargs=None, **_):
    link = next((address for start, address in BUTTONS.items() if str(key or label).startswith(start)), None)
    look = {"class_": "button", "data_testid": f"stBaseButton-{type}", "title": help}
    if link == "":  # left out
        return False
    if link:
        boxed("stButton", [Element("a", label_of(label, icon), href=link, **look)], key)
        return False
    name = control("button", label, key, lambda _: None, on_click, args, kwargs, [] if disabled else [None])
    boxed("stButton", [Element("button", label_of(label, icon), type="button", data_id=name, disabled=disabled, data_wide=width == "stretch", **look)], key)
    return PAGE.pressed == name


def download_button_call(label, data=None, file_name=None, mime=None, *, icon=None, disabled=False, type="secondary", key=None, help=None, **_):
    if disabled:
        return False
    address = FILES(file_name, data() if callable(data) else data)
    boxed("stDownloadButton", [Element("a", label_of(label, icon), class_="button", data_testid=f"stBaseButton-{type}", href=address, download=file_name, title=help)], key)
    return False


def FILES(name, content):
    raise NotImplementedError("the builder decides where files go")


def page_link_call(page, *, label=None, icon=None, query_params=None, help=None, **_):
    address = page if isinstance(page, str) else page.address
    if query_params:
        address += "?" + urlencode(query_params)
    link = Element("a", label_of(label, icon), data_testid="stPageLink-NavLink", href=address, title=help)
    boxed("stPageLink", [link])


def _in_address(name, options, usual, bind):
    """bind="query-params": the choice is kept in the address, unless it is the usual one."""
    if bind and name not in PAGE.state and name in PAGE.query:
        found = next((option for option in options if str(option) == PAGE.query[name]), None)
        if found is not None:
            PAGE.state[name] = found


def _row_of_buttons(kind, label, options, default, format_func, key, required, bind, change, args, kwargs, shown):
    options = list(options)
    name = control(kind, label, key, lambda at: None if not required and PAGE.state.get(name) == options[at] else options[at], change, args, kwargs, range(len(options)))
    _in_address(name, options, default, bind)
    chosen = value_of(name, default, lambda value: value in options or value is None and not required)
    if bind:
        PAGE.controls[name].bound = True
        PAGE.query.pop(name, None)
        if chosen != default:
            PAGE.query[name] = str(chosen)
    buttons = [Element("button", label_of(format_func(option)), type="button", role="radio", data_variant=kind, data_value=option, data_id=name, data_at=str(at), aria_checked=str(option == chosen).lower()) for at, option in enumerate(options)]
    boxed("stButtonGroup", [*named(label, shown), Element("div", buttons, role="radiogroup", aria_label=label)], key)
    return chosen


def segmented_control_call(label, options, *, default=None, format_func=str, key=None, required=False, bind=None, on_change=None, args=None, kwargs=None, label_visibility="visible", **_):
    return _row_of_buttons("segmented_control", label, options, default, format_func, key, required, bind, on_change, args, kwargs, label_visibility)


def pills_call(label, options, *, default=None, format_func=str, key=None, required=False, bind=None, on_change=None, args=None, kwargs=None, label_visibility="visible", **_):
    return _row_of_buttons("pills", label, options, default, format_func, key, required, bind, on_change, args, kwargs, label_visibility)


def radio_call(label, options, index=0, *, format_func=str, key=None, captions=None, horizontal=False, on_change=None, args=None, kwargs=None, label_visibility="visible", **_):
    options = list(options)
    name = control("radio", label, key, lambda at: options[at], on_change, args, kwargs, range(len(options)))
    chosen = value_of(name, options[index], lambda value: value in options)
    lines = [Element("div", [
        Element("label", [Element("input", type="radio", name=name, data_id=name, data_at=str(at), checked=option == chosen), *label_of(format_func(option))], data_testid="stRadioOption"),
        *([Element("div", [Element("p", [words(captions[at])])], data_testid="stRadioCaption")] if captions else []),
    ], data_selected=option == chosen) for at, option in enumerate(options)]
    boxed("stRadio", [*named(label, label_visibility), Element("div", lines, role="radiogroup", aria_label=label, data_row=horizontal)], key)
    return chosen


def selectbox_call(label, options, index=0, *, format_func=str, key=None, placeholder="Choose an option", on_change=None, args=None, kwargs=None, label_visibility="visible", disabled=False, help=None, **_):
    options = list(options)
    name = control("selectbox", label, key, lambda at: None if at is None else options[at], on_change, args, kwargs, range(len(options)) if len(options) <= MANY else ())
    chosen = value_of(name, options[index] if options and index is not None else None, lambda value: value in options or value is None and index is None)
    if len(options) > MANY:
        inside = [_search_in([format_func(option) for option in options], name, label, placeholder, [format_func(chosen)] if chosen is not None else [], 1)]
    else:
        blank = [Element("option", [html.escape(placeholder)], value="", selected=chosen is None)] if index is None else []
        choices = [Element("option", [html.escape(str(format_func(option)))], value=option if key == "country_picker" else str(at), selected=option == chosen) for at, option in enumerate(options)]
        inside = [Element("select", [*blank, *choices], aria_label=label, data_id=name, disabled=disabled)]
    boxed("stSelectbox", [*named(label, label_visibility), *inside], key, title=help)
    return chosen


def _search_in(names, name, label, placeholder, chosen, most=None):
    """A box to search a long list in. The names come in a file that every page with the same list shares."""
    picked = [Element("button", [Element("span", [html.escape(str(one))]), icon("close")], type="button", class_="tag", data_drop=str(names.index(one)), aria_label=f"Remove {one}") for one in chosen]
    full = most is not None and most > 1 and len(chosen) >= most
    field = Element("input", type="text", placeholder=placeholder, aria_label=label, autocomplete="off", spellcheck="false", role="combobox", aria_expanded="false", disabled=full)
    return Element("div", [*picked, field, Element("ul", role="listbox", aria_label=label, hidden=True)], class_="finder", data_id=name, data_one=most == 1 and bool(chosen), data_names=LISTS([str(one) for one in names]), data_most=most)


def LISTS(names):
    raise NotImplementedError("the builder decides where lists go")


def multiselect_call(label, options, *, key=None, max_selections=None, format_func=str, placeholder="Choose options", on_change=None, args=None, kwargs=None, label_visibility="visible", **_):
    options = list(options)
    name = control("multiselect", label, key, lambda picked: [options[at] for at in picked], on_change, args, kwargs)
    chosen = value_of(name, [], lambda value: isinstance(value, list) and set(value) <= set(options))
    if len(options) > MANY and name != "extra_ratios":  # site.js works with these boxes on a stock's page
        inside = _search_in([format_func(option) for option in options], name, label, placeholder, [format_func(option) for option in chosen], max_selections or 0)
    else:
        choices = [Element("label", [Element("input", type="checkbox", value=option, checked=option in chosen), Element("span", [html.escape(str(format_func(option)))])]) for option in options]
        inside = Element("div", choices, class_="choices", role="group", aria_label=label, data_most=max_selections, data_id=name)
    boxed("stMultiSelect", [*named(label, label_visibility), inside], key)
    return list(chosen)


def toggle_call(label, value=False, *, key=None, on_change=None, args=None, kwargs=None, help=None, disabled=False, role="switch", **_):
    name = control("toggle", label, key, bool, on_change, args, kwargs, [True, False])
    chosen = bool(value_of(name, value))
    boxed("stCheckbox", [Element("label", [Element("input", type="checkbox", role=role, checked=chosen, data_id=name, disabled=disabled), Element("span", [words(label)])], title=help)], key)
    return chosen


def checkbox_call(label, value=False, **options):
    return toggle_call(label, value, role="checkbox", **options)


def number_input_call(label, min_value=None, max_value=None, value="min", step=None, format=None, *, key=None, placeholder=None, icon=None, help=None, on_change=None, args=None, kwargs=None, label_visibility="visible", disabled=False, **_):
    usual = (0.0 if min_value is None else min_value) if value == "min" else value
    whole = all(isinstance(number, int) for number in (min_value, max_value, usual, step) if number is not None)

    def read(number):
        if number is None:
            return usual if usual is not None else None
        number = int(number) if whole else float(number)
        return min(max(number, number if min_value is None else min_value), number if max_value is None else max_value)

    name = control("number_input", label, key, read, on_change, args, kwargs)
    chosen = value_of(name, usual)
    form = format or ("%d" if whole else "%.2f")
    field = Element("input", type="number", inputmode="decimal", data_id=name, value="" if chosen is None else form % chosen, step=step or (1 if whole else "any"), placeholder=placeholder, aria_label=label, disabled=disabled,
                    min=None if min_value is None else str(min_value), max=None if max_value is None else str(max_value))
    boxed("stNumberInput", [*named(label, label_visibility, title=help), Element("div", [*([_mark(icon)] if icon else []), field], class_="field")], key)
    return chosen


def _mark(name):
    return globals()["icon"](name) if name.startswith(":material") else Element("span", [html.escape(name)], class_="mark")


def slider_call(label, min_value=0, max_value=100, value=None, step=None, format=None, *, key=None, help=None, on_change=None, args=None, kwargs=None, label_visibility="visible", **_):
    usual = min_value if value is None else value
    whole = all(isinstance(number, int) for number in (min_value, max_value, step or 1))
    number = int if whole else float
    name = control("slider", label, key, lambda sent: tuple(sorted(map(number, sent))) if isinstance(sent, list) else number(sent), on_change, args, kwargs)
    chosen = value_of(name, tuple(usual) if isinstance(usual, (list, tuple)) else usual)
    ends = list(chosen) if isinstance(chosen, (list, tuple)) else [chosen]
    form = format or ("%d" if whole else "%.2f")
    fields = [Element("input", type="range", min=str(min_value), max=str(max_value), step=str(step or (1 if whole else (max_value - min_value) / 100)), value=str(end), aria_label=label) for end in ends]
    shown = Element("output", [" – ".join(html.escape(printed(form, end)) for end in ends)])
    boxed("stSlider", [Element("div", [*named(label, label_visibility, title=help), shown], class_="head"), Element("div", fields, class_="range", data_id=name, data_format=form)], key)
    return chosen


def text_input_call(label, value="", *, key=None, placeholder=None, max_chars=None, icon=None, on_change=None, args=None, kwargs=None, label_visibility="visible", tag="input", height=None, help=None, **_):
    name = control("text_input", label, key, lambda text: str(text)[:max_chars], on_change, args, kwargs)
    chosen = value_of(name, value)
    if tag == "input":
        field = Element("input", type="text", data_id=name, value=chosen, placeholder=placeholder, maxlength=max_chars, aria_label=label, autocomplete="off", spellcheck="false")
    else:
        field = Element("textarea", [html.escape(chosen)], data_id=name, placeholder=placeholder, maxlength=max_chars, aria_label=label, spellcheck="false", style=f"height: {height}px" if isinstance(height, int) else None)
    boxed("stTextInput" if tag == "input" else "stTextArea", [*named(label, label_visibility, title=help), Element("div", [*([_mark(icon)] if icon else []), field], class_="field")], key)
    return chosen


def text_area_call(label, value="", **options):
    return text_input_call(label, value, tag="textarea", **options)


def date_input_call(label, value=None, *, min_value=None, max_value=None, key=None, on_change=None, args=None, kwargs=None, label_visibility="visible", **_):
    name = control("date_input", label, key, lambda text: datetime.date.fromisoformat(text) if text else None, on_change, args, kwargs)
    chosen = value_of(name, value)
    day = lambda date: date.isoformat() if date else None
    boxed("stDateInput", [*named(label, label_visibility), Element("div", [Element("input", type="date", data_id=name, value=day(chosen), min=day(min_value), max=day(max_value), aria_label=label)], class_="field")], key)
    return chosen


def file_uploader_call(label, *, type=None, key=None, label_visibility="visible", **_):
    """The file itself reaches the page file only for the run in which it was chosen, like a pressed button."""
    name = control("file_uploader", label, key, lambda sent: Upload(sent["name"], bytes(sent["bytes"])))
    chosen = PAGE.state.get(name)
    boxed("stFileUploader", [*named(label, label_visibility), Element("input", type="file", data_id=name, accept=",".join(f".{one}" for one in type or ()), aria_label=label)], key)
    return chosen


class Upload:
    def __init__(self, name, data):
        self.name, self._data, self.size = name, data, len(data)

    def getvalue(self):
        return self._data


# ---------------------------------------------------------------- tables

class Columns:
    """st.column_config: every kind of column as a plain dictionary."""

    def __getattr__(self, kind):
        def column(label=None, **options):
            return {"kind": kind, **({"label": label} if label else {}), **options}
        return column


NUMBER = re.compile(r"%([+-]?)(,?)(?:\.(\d+))?([dfgs%])")
WORDED = {"compact": lambda n: _compact(n), "localized": lambda n: f"{n:,.10g}" if abs(n) < 1e10 else f"{n:,.0f}", "percent": lambda n: f"{n:.2%}", "dollar": lambda n: f"${n:,.2f}"}
MOMENT = [("YYYY", "%Y"), ("MMMM", "%B"), ("MMM", "%b"), ("MM", "%m"), ("DD", "%d"), ("dddd", "%A"), ("ddd", "%a")]


def _compact(number):
    for size, letter in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(number) >= size:
            return f"{number / size:.3g}{letter}"
    return f"{number:.3g}"


def printed(form, value):
    """A number as Streamlit writes it for a column's format, such as "$%,.2f"."""
    if form in WORDED:
        return WORDED[form](value)

    def one(found):
        sign, commas, digits, kind = found.groups()
        if kind == "%":
            return "%"
        return format(int(value) if kind == "d" else value, f"{'+' if sign == '+' else ''}{commas}{f'.{digits}' if digits else ''}{kind}") if kind != "s" else str(value)
    return NUMBER.sub(one, form)


def date_text(form, value):
    value = pd.Timestamp(value)
    for theirs, ours in MOMENT:
        form = form.replace(theirs, f"\0{ours}\0")
    form = re.sub(r"(?<![%\0A-Za-z])D(?![A-Za-z])", f"\0{value.day}\0", form)
    return "".join(value.strftime(part) if part.startswith("%") else part for part in form.split("\0"))


def is_missing(value):
    return value is None or not isinstance(value, (list, tuple, dict)) and bool(pd.isna(value))


def cell(value, config):
    """What stands in a cell, its class, and what to sort it by."""
    if is_missing(value):
        return "", "", ""
    kind, form = config["kind"], config.get("format")
    number = isinstance(value, (int, float)) and not isinstance(value, bool) or hasattr(value, "dtype") and pd.api.types.is_number(value) and not pd.api.types.is_bool(value)
    if kind == "ImageColumn":
        return f'<img src="{html.escape(value, quote=True)}" alt="" loading="lazy">', "", ""
    if kind == "LinkColumn":
        text = config.get("display_text") or value
        return f'<a href="{html.escape(value, quote=True)}"{outside(value)}>{html.escape(text)}</a>', "", ""
    if isinstance(value, (pd.Timestamp, datetime.date)):
        return html.escape(date_text(form or "YYYY-MM-DD", value)), "", f"{pd.Timestamp(value):%Y%m%d%H%M}"
    if isinstance(value, (list, tuple)):
        return "".join(f"<span>{html.escape(str(one))}</span>" for one in value), "tags", ""
    if pd.api.types.is_bool(value):
        return "✓" if value else "", "", str(int(value))
    text = printed(form, value) if form and number else WORDED["localized"](value) if number and not isinstance(value, int) else str(value)
    if kind == "ProgressColumn":
        low, high = config.get("min_value") or 0, config.get("max_value") or 1
        share = min(max((value - low) / (high - low), 0), 1)
        return f'<span class="progress"><i style="width: {share:.0%}"></i></span>{html.escape(text)}', "bar", f"{value:.6g}"
    return html.escape(text), "number" if number else "", f"{value:.10g}" if number and text != f"{value:.10g}" else ""


FIRST_ROWS = 60  # The rest of a long table comes in a file, once somebody scrolls that far


def _heads(names, config, numbers=()):
    return "".join(
        f'<th scope="col"{f' title="{html.escape(config[name]["help"], quote=True)}"' if config.get(name, {}).get("help") else ""}{f' style="width: {config[name]["width"]}px; min-width: {config[name]["width"]}px"' if isinstance(config.get(name, {}).get("width"), int) else ""}{' class="number"' if name in numbers else ""}>'
        f'{html.escape(str(config.get(name, {}).get("label") or name))}</th>' for name in names
    )


def _own_styles(styled):
    """The styles that a pandas Styler gives its cells, by row and column number, and how it writes them."""
    styled._compute()
    return {place: "; ".join(f"{name}: {value}" for name, value in rules if value) for place, rules in styled.ctx.items()}, styled._display_funcs


def ROW_LINK(name, change, row, column):
    """Where a click on a cell leads. The builder asks the table's own on_select, with that cell picked."""
    raise NotImplementedError("the builder decides where a row leads")


def picked_cell(row, column):
    """What Streamlit gives a table's on_select when this cell is picked."""
    return Reply({"selection": types.SimpleNamespace(cells=[(row, column)], rows=[row])})


EMPTY = types.SimpleNamespace(selection=types.SimpleNamespace(cells=[], rows=[]))


def dataframe_call(data, *, column_config=None, column_order=None, hide_index=False, placeholder="", on_select=None, key=None, row_height=None, height=None, selection_mode=None, **_):
    import tables
    styles, forms = {}, {}
    if hasattr(data, "data"):
        styles, forms = _own_styles(data)
        data = data.data
    data = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
    config = {name: column if isinstance(column, dict) else {} for name, column in (column_config or {}).items() if column is not None}
    names = [name for name in column_order or data.columns if name in data.columns and (column_config or {}).get(name, "") is not None]
    if not hide_index:
        index = data.index.name or ""
        data = data.assign(**{index: data.index})
        names, config[index] = [index, *names], {"kind": "", **config.get(index, {})}
    opens = [name for name in names if name in tables.OPENS] if on_select else []
    at = {name: place for place, name in enumerate(data.columns)}
    picks, picked = callable(on_select), EMPTY
    if on_select == "rerun":  # the page itself looks at what was picked, and draws something for it
        name = control("dataframe", "", key, lambda row: picked_cell(row, opens[0]), choices=range(len(data)))
        picked = value_of(name, EMPTY)
    lines = []
    columns = {name: data[name].tolist() if not isinstance(data[name].dtype, pd.DatetimeTZDtype) else list(data[name]) for name in names}
    numbers = {name for name in names if pd.api.types.is_numeric_dtype(data[name]) and not pd.api.types.is_bool_dtype(data[name])}
    for row in range(len(data)):
        cells, link = [], ROW_LINK(key, on_select, row, opens[0]) if picks and opens else None
        for name in names:
            value, settings = columns[name][row], {"kind": "", **config.get(name, {})}
            text, kind, order = cell(value, settings)
            if (row, at[name]) in forms and not settings.get("format") and settings["kind"] not in ("ImageColumn", "ProgressColumn", "LinkColumn"):
                text = html.escape(str(forms[row, at[name]](value)))
            kind = kind or ("number" if name in numbers else "")  # an empty cell stands where the numbers do
            if (width := settings.get("width")) and isinstance(width, int) and not (styles.get((row, at[name])) or kind == "bar"):
                styles[row, at[name]] = f"max-width: {width}px"
            if link and text and name in opens:
                text = f'<a class="row" href="{html.escape(link, quote=True)}">{text}</a>'
            elif on_select == "rerun" and text and name in opens:
                text = f'<button type="button" class="row" data-id="{html.escape(key)}" data-at="{row}">{text}</button>'
            cells.append(f'<td{f' class="{kind}"' if kind else ""}{f' data-v="{order}"' if order else ""}{f' style="{html.escape(styles[row, at[name]], quote=True)}"' if styles.get((row, at[name])) else ""}>{text or html.escape(str(placeholder))}</td>')
        lines.append(f"<tr>{''.join(cells)}</tr>")
    tall = height if isinstance(height, int) else None
    more = ROWS(lines[FIRST_ROWS:]) if len(lines) > FIRST_ROWS else None
    boxed("stDataFrame", [f'<table{_on_phones(names)}><thead><tr>{_heads(names, config, numbers)}</tr></thead><tbody>{"".join(lines[:FIRST_ROWS])}</tbody></table>'], key, data_more=more, data_rows=str(len(lines)),
          style="; ".join([*([f"max-height: {tall}px"] if tall else ["max-height: 400px"] if len(lines) > 11 else []), *([f"--row: {row_height}px"] if row_height else [])]))
    return picked


def _on_phones(names):
    """What tables.for_phone does, as classes for site.css: narrower names, and what a company does after its numbers."""
    import tables
    last = [f"last-{at}" for at, name in enumerate(names, 1) if name in tables.LAST and names[0] not in tables.LAST]
    named = [(f"named-{at}", tables.TITLES[name]) for at, name in enumerate(names, 1) if name in tables.TITLES][:1]
    if not last and not named:
        return ""
    return f' class="{" ".join([*(["moved"] if last else []), *last, *(kind for kind, _ in named)])}"' + "".join(f' style="--named: {width}px; --columns: {len(names)}"' for _, width in named or [("", 0)])


def ROWS(lines):
    raise NotImplementedError("the builder decides where the rest of a long table goes")


def data_editor_call(data, *, column_config=None, hide_index=False, key=None, num_rows="fixed", disabled=(), **_):
    """A table that visitors can type in. Their changes are kept by row and column, as Streamlit does."""
    config = {name: column if isinstance(column, dict) else {} for name, column in (column_config or {}).items() if column is not None}
    name = control("data_editor", "", key, lambda sent: sent)
    changes = PAGE.state.get(name) or {}
    data = data.copy()
    for row, values in (changes.get("edited_rows") or {}).items():
        for column, value in values.items():
            if int(row) < len(data):
                data.loc[data.index[int(row)], column] = value
    data = data.drop(index=[data.index[int(row)] for row in changes.get("deleted_rows") or () if int(row) < len(data)])
    for values in changes.get("added_rows") or ():
        data.loc[len(data) if data.empty else data.index.max() + 1] = {column: values.get(column) for column in data.columns}
    names = [column for column in data.columns if (column_config or {}).get(column, "") is not None]
    if not hide_index:
        names.insert(0, data.index.name or "")
        data = data.assign(**{names[0]: data.index})
    fixed = names if disabled is True else [*disabled, *([] if hide_index else names[:1])]
    rows = ""
    for row, (_, line) in enumerate(data.iterrows()):
        cells = ""
        for column in names:
            settings = {"kind": "", **config.get(column, {})}
            if column in fixed or settings.get("disabled"):
                text, kind, _ = cell(line[column], settings)
                cells += f'<td{f' class="{kind}"' if kind else ""}>{text}</td>'
            else:
                value = "" if is_missing(line[column]) else line[column]
                cells += f"<td>{Element('input', type='number' if settings['kind'] == 'NumberColumn' else 'text', step='any', value=str(value), data_row=str(row), data_column=column, min=settings.get('min_value'), max=settings.get('max_value'), aria_label=f'{column}, row {row + 1}').html()}</td>"
        rows += f"<tr>{cells}{f'<td><button type="button" data-remove="{row}" aria-label="Remove row {row + 1}">{icon("close").html()}</button></td>' if num_rows == 'dynamic' else ''}</tr>"
    more = f'<button type="button" class="button" data-testid="stBaseButton-tertiary" data-add>{icon("add").html()}<p>Add a row</p></button>' if num_rows == "dynamic" else ""
    boxed("stDataEditor", [f'<table><thead><tr>{_heads(names, config)}{"<th></th>" if more else ""}</tr></thead><tbody>{rows}</tbody></table>{more}'], key, data_id=name, data_changes=as_json(changes))
    return data.drop(columns=[] if hide_index else names[:1])


# ---------------------------------------------------------------- parts with code of their own

COMPONENTS = {}  # name -> its html, css and js, for the builder to save


class Reply:
    """What the browser has answered, or blank."""

    def __init__(self, values=()):
        self._values = dict(values)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._values.get(name, "")


KEPT = {}  # what this browser keeps between visits, by name. Empty while pages are built.


def component(name, *, html="", css="", js="", isolate_styles=True):
    COMPONENTS[name] = {"html": html, "css": css, "js": js, "isolated": isolate_styles}

    def draw(*, key=None, data=None, **options):
        if name == "offherd_browser_store":
            PAGE.reads.add(data["name"])
            if data["write"] is not None:
                PAGE.told[data["name"]] = data["write"]
            return Reply({"answer": KEPT.get(data["name"], "")})
        if name == "offherd_browser_forget":
            PAGE.told.update(dict.fromkeys(KEPT))
            return Reply()
        changes = {option.removeprefix("on_").removesuffix("_change"): call for option, call in options.items() if option.startswith("on_") and callable(call)}
        found = PART(name, key, data)
        if found is not None:  # None for a part that only talks to the server
            PAGE.parts.append((name, key, data))
            if changes and key not in PAGE.controls:
                PAGE.controls[key] = Control("part", lambda sent: Reply(sent), changes, choices=SENDS(name, data))
            boxed("part", found, key, data_part=name, data_id=key if changes else None)
        return PAGE.state[key] if name == "offherd_picture_reader" and key in PAGE.state else Reply()
    return draw


def SENDS(name, data):
    """Everything that a part can send, where that is a short list."""
    return ()


def plotly_chart_call(figure, *, key=None, config=None, **_):
    text = CHARTS(figure)
    boxed("stPlotlyChart", [f'<script type="application/json">{text.replace("</", "<\\/")}</script>'], key, style=f"height: {figure.layout.height or 450}px")


def CHARTS(figure):
    return figure.to_json()


def PART(name, key, data):
    raise NotImplementedError("the builder decides how each part is saved")


# ---------------------------------------------------------------- the rest of st

_kept = {}


NOT_READY = object()


def READY(module, function, key):
    """A value that was worked out before, in the browser. The builder works out everything itself."""
    return NOT_READY


def kept_values():
    return _kept


def hashed(key):
    """The same for the builder and for a browser, where the files are in another folder and have other times."""
    text = re.sub(r"\b\d{19}\b", "a time", repr(key).replace(str(Path(__file__).resolve().parent.parent), ""))
    return hashlib.md5(text.encode()).hexdigest()


def _plain(value):
    try:
        hash(value)
        return value
    except TypeError:
        return pickle.dumps(value)


def cache(build=None, **_):
    """Both kinds of cache: a value is kept until the build ends. A name that starts with an underscore isn't part of the key."""
    if build is None:
        return cache
    names = build.__code__.co_varnames[:build.__code__.co_argcount]
    kept = _kept.setdefault((build.__module__, build.__qualname__), {})  # survives app.py being run again for each page

    @functools.wraps(build)
    def read(*args, **options):
        key = tuple(_plain(value) for name, value in zip(names, args) if not name.startswith("_")) + tuple((name, _plain(value)) for name, value in sorted(options.items()) if not name.startswith("_"))
        key += tuple(_plain(value) for value in args[len(names):])
        if key not in kept:
            found = READY(build.__module__, build.__qualname__, key)
            kept[key] = build(*args, **options) if found is NOT_READY else found
        return kept[key]

    read.clear = lambda *_: kept.clear()
    return read


cache.clear = lambda: None


def fragment(draw=None, **_):
    return draw if draw is not None else lambda inner: inner


def dialog(title, **_):
    """A window over the page. It stays open while its own controls are used (visits.py draws it again), and the browser closes it."""
    def wrap(draw):
        def shown(*args, **options):
            block = Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock")
            head = Element("div", [Element("h2", [words(title)]), Element("button", [icon("close")], type="button", data_close=True, aria_label="Close")], class_="head")
            add(Element("dialog", [head, block], data_testid="stDialog", aria_label=title))
            PAGE.windows[title] = lambda: shown(*args, **options)
            before = set(PAGE.controls)
            with block:
                draw(*args, **options)
            for name in PAGE.controls.keys() - before:
                PAGE.controls[name].window = title
        return shown
    return wrap


class Link:
    """st.Page: a place to go."""

    def __init__(self, run, *, title="", url_path="", default=False, **_):
        self.run, self.title, self.url_path = run, title, "" if default else url_path
        self.address = "/" + self.url_path


def _raises(what):
    def call(*args, query_params=None, **_):
        raise what(*args, **({"params": query_params} if what is Go else {}))
    return call


def _nothing(*_, **__):
    return None


def title_call(body, **_):
    boxed("stHeading", [Element("h1", [words(body)])])


def subheader_call(body, **_):
    boxed("stHeading", [Element("h3", [words(body)])])


def code_call(body, **_):
    boxed("stCode", [Element("pre", [Element("code", [html.escape(body)])])])


def metric_call(label, value, delta=None, *, delta_color="normal", chart_data=None, help=None, **_):
    text = "" if delta is None else str(delta)
    way = "off" if delta_color == "off" or not text else ("down" if text.startswith("-") else "up")
    way = {"up": "down", "down": "up"}.get(way, way) if delta_color == "inverse" else way
    boxed("stMetric", [Element("div", [words(label)], data_testid="stMetricLabel"), Element("div", [words(value)], data_testid="stMetricValue"),
                       *([Element("div", [html.escape(text)], data_testid="stMetricDelta", data_way=way)] if text else [])], title=help)


CALLS = {
    "write": markdown_call, "info": notice_call, "warning": notice_call, "error": notice_call, "success": notice_call,
}


def _module():
    st = types.ModuleType("streamlit")
    for name, call in list(globals().items()):
        if name.endswith("_call"):
            setattr(st, name.removesuffix("_call"), call)
    for name, call in CALLS.items():
        setattr(st, name, call)
    st.cache_data = st.cache_resource = cache
    st.fragment, st.Page, st.column_config = fragment, Link, Columns()
    st.stop, st.rerun, st.switch_page = _raises(Stop), _raises(Again), _raises(Go)
    st.set_page_config = _nothing
    st.navigation = lambda pages, **_: next(page for page in pages if page.url_path == PAGE.address)
    st.context = types.SimpleNamespace(theme=types.SimpleNamespace(type="light"), headers={}, cookies={})
    st.secrets, st.user = {}, {}
    st.components = types.SimpleNamespace(v2=types.SimpleNamespace(component=component))
    st.dialog = dialog
    st.toast = lambda body, **_: PAGE.messages.append(str(body))
    st.session_state, st.query_params = Current("state"), Address("query")
    st.login = st.logout = _nothing
    return st


st = None  # the stand-in itself, once it is in place


def install():
    global st
    runtime = types.ModuleType("streamlit.runtime")
    runtime.exists = lambda: False
    sys.modules["streamlit"], sys.modules["streamlit.runtime"] = _module(), runtime
    sys.modules["streamlit"].runtime = runtime
    st = sys.modules["streamlit"]


# ---------------------------------------------------------------- light and dark

class Shade(str):
    """The variable for a color. The page files compare the color of a block with white to learn whether the page is light,
    and pick a color for losses by it. The builder changes that color to the right pair afterwards."""

    def __eq__(self, other):
        return other == "#ffffff" if isinstance(other, str) and other.startswith("#") else str.__eq__(self, other)

    def __ne__(self, other):
        return not self == other

    __hash__ = str.__hash__

    def __getitem__(self, part):
        """A page file that takes a color apart, to make it see-through, gets the parts of the one for light screens."""
        return self.usual[part]


def shades(names):
    """names maps each color's name to its value on light screens."""
    found = {name: Shade(f"var(--c-{name.replace('_', '-')})") for name in names}
    for name, shade in found.items():
        shade.usual = names[name]
    return found


def as_json(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)

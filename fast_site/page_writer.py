"""Stands in for Streamlit while pages are built, so that the site's own page files write plain HTML.

    page_writer.install()          before anything imports streamlit
    page = page_writer.new_page()  then run the code that draws a page, and read page.html() and page.parts

The page files (landing_view.py, company_page.py and the rest) stay as they are and know nothing of this. Every st. call
that they make adds the same elements that Streamlit would, with the same names, so the styles in look.py fit both.
Only what Home and the stock page use is here. A call that is missing fails loudly instead of leaving a gap.

Colors are written as CSS variables, because one page has to serve light and dark screens.
"""

import functools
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
    """st.stop, st.rerun and st.switch_page end a page early."""


class Page:
    def __init__(self, address="", params=None):
        self.address, self.params = address, dict(params or {})
        self.body = Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock")
        self.open, self.parts, self.styles, self.links = [self.body], [], [], []
        self.query = Query(self.params)
        self.state = State()

    def html(self):
        return self.body.html()


class Query(dict):
    def to_dict(self):
        return dict(self)


class State(dict):
    __getattr__ = dict.get

    def __setattr__(self, name, value):
        self[name] = value


PAGE = Page()


def new_page(address="", params=None):
    """Start an empty page. params are what its address would hold after the question mark."""
    global PAGE
    PAGE = Page(address, params)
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
    return [Element("p", [words(part)]) for part in re.split(r"\n\s*\n", str(text).strip())]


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


def tabs_call(names, **_):
    blocks = [Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock") for _ in names]
    tabs = [Element("button", [Element("p", [words(name)])], role="tab", data_testid="stTab", type="button", aria_selected="false" if i else "true", tabindex="-1" if i else "0") for i, name in enumerate(names)]
    panels = [Element("div", [block], role="tabpanel", data_testid="stTabPanel", hidden=bool(i)) for i, block in enumerate(blocks)]
    add(Element("div", [Element("div", tabs, role="tablist"), *panels], class_="stTabs", data_testid="stTabs"))
    return blocks


def expander_call(label, expanded=False, **_):
    block = Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock")
    add(Element("div", [Element("details", [Element("summary", [Element("p", [words(label)])]), block], open=expanded)], class_="stExpander", data_testid="stExpander"))
    return block


def folded(title, open=False):
    """In place of tables.folded: closed on a phone, and always open on larger screens. The page doesn't know which it is on, so the browser decides."""
    block = expander_call(title, open)
    PAGE.open[-1].inside[-1].attributes["class"] += " fold"
    add("<script>innerWidth > 640 && (document.currentScript.previousElementSibling.firstChild.open = true)</script>")
    return block


def popover_call(label, *, icon=None, type="secondary", key=None, **_):
    block = Element("div", class_="stVerticalBlock", data_testid="stVerticalBlock")
    # globals(), as the option is called icon too
    arrow = globals()["icon"]("expand_more")
    button = Element("button", [Element("span", label_of(label, icon), class_="label"), arrow], type="button", data_testid="stPopoverButton", data_kind=type, aria_expanded="false")
    add(Element("div", [Element("div", [button, Element("div", [block], data_testid="stPopoverBody", hidden=True)], class_="stPopover", data_testid="stPopover")], class_=key_class(key), data_testid="stLayoutWrapper"))
    return block


# ---------------------------------------------------------------- things to press

BUTTONS = {}  # where a button leads, by the start of its key. The builder fills it.


def button_call(label, *, key=None, type="secondary", icon=None, help=None, disabled=False, width="content", **_):
    link = next((address for start, address in BUTTONS.items() if str(key or label).startswith(start)), None)
    if link is None:
        raise KeyError(f"No place to go for the button {key or label}")
    if link:  # an empty one is left out
        boxed("stButton", [Element("a", label_of(label, icon), class_="button", data_testid=f"stBaseButton-{type}", href=link, title=help)], key)
    return False


def download_button_call(label, data=None, file_name=None, mime=None, *, icon=None, disabled=False, **_):
    if disabled:
        return False
    address = FILES(file_name, data() if callable(data) else data)
    boxed("stDownloadButton", [Element("a", label_of(label, icon), class_="button", data_testid="stBaseButton-secondary", href=address, download=file_name)])
    return False


def FILES(name, content):
    raise NotImplementedError("the builder decides where files go")


def page_link_call(page, *, label=None, icon=None, query_params=None, help=None, **_):
    address = page if isinstance(page, str) else page.address
    if query_params:
        address += "?" + urlencode(query_params)
    link = Element("a", label_of(label, icon), data_testid="stPageLink-NavLink", href=address, title=help)
    boxed("stPageLink", [link])


def segmented_control_call(label, options, *, default=None, format_func=str, key=None, **_):
    chosen = PAGE.state.get(key, default)
    PAGE.state[key] = chosen
    buttons = [Element("button", label_of(format_func(option)), type="button", role="radio", data_variant="segmented_control", data_value=option, aria_checked=str(option == chosen).lower()) for option in options]
    boxed("stButtonGroup", [Element("div", buttons, role="radiogroup", aria_label=label)], key)
    return chosen


def selectbox_call(label, options, *, format_func=str, key=None, **_):
    chosen = PAGE.state.get(key, options[0])
    choices = [Element("option", [html.escape(format_func(option))], value=option, selected=option == chosen) for option in options]
    boxed("stSelectbox", [Element("select", choices, aria_label=label)], key)
    return chosen


def multiselect_call(label, options, *, key=None, max_selections=None, format_func=str, **_):
    choices = [Element("label", [Element("input", type="checkbox", value=option), Element("span", [html.escape(format_func(option))])]) for option in options]
    boxed("stMultiSelect", [Element("div", choices, class_="choices", role="group", aria_label=label, data_most=max_selections)], key)
    return PAGE.state.get(key) or []


def toggle_call(label, *, key=None, **_):
    chosen = bool(PAGE.state.get(key))
    boxed("stCheckbox", [Element("label", [Element("input", type="checkbox", role="switch", checked=chosen), Element("span", [words(label)])])], key)
    return chosen


# ---------------------------------------------------------------- tables

class Columns:
    """st.column_config: every kind of column as a plain dictionary."""

    def __getattr__(self, kind):
        def column(label=None, **options):
            return {"kind": kind, **({"label": label} if label else {}), **options}
        return column


def cell(value, config):
    if value is None or (not isinstance(value, (list, tuple)) and pd.isna(value)):
        return "", ""
    form = config.get("format")
    text = form % value if form and "%" in form and not isinstance(value, str) else str(value)
    if config["kind"] == "ProgressColumn":
        low, high = config.get("min_value", 0), config.get("max_value", 1)
        share = min(max((value - low) / (high - low), 0), 1)
        return f'<span class="progress"><i style="width: {share:.0%}"></i></span>{text}', "bar"
    return html.escape(text), "number" if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def dataframe_call(data, *, column_config=None, column_order=None, hide_index=False, placeholder="", on_select=None, key=None, **_):
    if hasattr(data, "data"):
        raise NotImplementedError("a styled table")
    config = {name: column if isinstance(column, dict) else {} for name, column in (column_config or {}).items()}
    names = list(column_order or data.columns)
    head = "".join(f'<th scope="col"{f' title="{html.escape(config[name]["help"], quote=True)}"' if config.get(name, {}).get("help") else ""}>{html.escape(str(config.get(name, {}).get("label") or name))}</th>' for name in names)
    rows = ""
    for _, row in data.iterrows():
        cells = ""
        for name in names:
            text, kind = cell(row[name], {"kind": "", **config.get(name, {})})
            if name == "Ticker" and on_select not in (None, "ignore"):
                text = f'<a class="row" href="stock?stock={html.escape(str(row[name]), quote=True)}">{text}</a>'
            cells += f'<td{f' class="{kind}"' if kind else ""}>{text or html.escape(placeholder)}</td>'
        rows += f"<tr>{cells}</tr>"
    boxed("stDataFrame", [f'<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>'], key)


# ---------------------------------------------------------------- parts with code of their own

COMPONENTS = {}  # name -> its html, css and js, for the builder to save


class Reply:
    """What the browser would have answered. Nothing is stored yet while a page is built."""

    def __init__(self, blank):
        self._blank = blank

    def __getattr__(self, _):
        return self._blank


def component(name, *, html="", css="", js="", isolate_styles=True):
    COMPONENTS[name] = {"html": html, "css": css, "js": js, "isolated": isolate_styles}

    def draw(*, key=None, data=None, **_):
        found = PART(name, key, data)
        if found is not None:  # None for a part that only talks to the server
            PAGE.parts.append((name, key, data))
            boxed("part", found, key, data_part=name)
        return Reply("")
    return draw


def PART(name, key, data):
    raise NotImplementedError("the builder decides how each part is saved")


# ---------------------------------------------------------------- the rest of st

_kept = {}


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
            kept[key] = build(*args, **options)
        return kept[key]

    read.clear = lambda *_: kept.clear()
    return read


cache.clear = lambda: None


def fragment(draw=None, **_):
    return draw if draw is not None else lambda inner: inner


class Link:
    """st.Page: a place to go."""

    def __init__(self, run, *, title="", url_path="", default=False, **_):
        self.run, self.title, self.url_path = run, title, "" if default else url_path
        self.address = "/" + self.url_path


def _stop(*_, **__):
    raise Stop


def _nothing(*_, **__):
    return None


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
    st.stop = st.rerun = st.switch_page = _stop
    st.set_page_config = _nothing
    st.navigation = lambda pages, **_: next(page for page in pages if page.url_path == PAGE.address)
    st.context = types.SimpleNamespace(theme=types.SimpleNamespace(type="light"), headers={}, cookies={})
    st.secrets, st.user = {}, {}
    st.components = types.SimpleNamespace(v2=types.SimpleNamespace(component=component))
    st.dialog = lambda *_, **__: lambda draw: draw
    # These belong to one page, and a page starts afresh
    st.__class__ = type("Module", (types.ModuleType,), {"session_state": property(lambda _: PAGE.state), "query_params": property(lambda _: PAGE.query)})
    return st


def install():
    runtime = types.ModuleType("streamlit.runtime")
    runtime.exists = lambda: False
    sys.modules["streamlit"], sys.modules["streamlit.runtime"] = _module(), runtime
    sys.modules["streamlit"].runtime = runtime


# ---------------------------------------------------------------- light and dark

class Shade(str):
    """The variable for a color. The page files compare the color of a block with white to learn whether the page is light,
    and pick a color for losses by it. The builder changes that color to the right pair afterwards."""

    def __eq__(self, other):
        return other == "#ffffff" if isinstance(other, str) and other.startswith("#") else str.__eq__(self, other)

    __hash__ = str.__hash__


def shades(names):
    return {name: Shade(f"var(--c-{name.replace('_', '-')})") for name in names}


def as_json(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)

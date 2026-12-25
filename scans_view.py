"""The Screener page: ready-made screens by kind, and a builder for your own. Only drawing happens here.

The screens are listed in scan_library.py, their language is in scan_engine.py, and the comparison with
SPY is in relative_returns.py. The address holds what is open, so every view can be shared:
    ?kind=technical  one kind of screen     ?for=hedge-fund  screens for one type of investor
    ?scan=KEY  one screen     ?beat=1y  stocks ahead of SPY over a period
    ?kind=smart-investors  well-known investors, drawn by smart_money_view.py
    ?kind=unusual-options  option trades far above the usual, drawn by option_activity_view.py
    ?q=RULES   own rules      ?view=match  stocks found by the most screens
"""

import html

import pandas as pd
import streamlit as st

import blocks
import browser_store
import countries
import country_choice
import option_activity_view as unusual_options
import relative_returns as relative
import scan_engine as scans
import scan_library as library
import smart_money_view as smart_investors
import tables
import tool_data as data
from screener_engine import in_core

STARTER = "Return on equity > 15 AND Forward P/E < 20 AND Revenue growth > 5"
MOST_COLUMNS = 8
FIRST_PERIOD = "1y"
LARGE = {"us": (10, "$10 billion"), "in": (50_000, "₹50,000 crore")}  # billions of dollars, or crores of rupees
SIZES = {
    "us": {"Over $100 billion": (100, None), "$10 to $100 billion": (10, 100), "$2 to $10 billion": (2, 10),
           "$300 million to $2 billion": (0.3, 2), "Under $300 million": (0, 0.3)},
    "in": {"Over ₹1 lakh crore": (100_000, None), "₹25,000 crore to ₹1 lakh crore": (25_000, 100_000), "Under ₹25,000 crore": (0, 25_000)},
}
INDEXES = {"us": ["S&P 500", "Nasdaq-100", "Dow 30", "S&P MidCap 400"], "in": ["Nifty 500"]}
REPORTS = {  # metric, and the most days it may be
    "Reports within a week": ("Days to results", 7), "Reports within a month": ("Days to results", 31),
    "Reported in the past week": ("Days since results", 7), "Reported in the past month": ("Days since results", 31),
}
CHARTS = "Charts"
ALL = "All"
SAVED = "Saved"
SMART = smart_investors.TITLE  # people and firms instead of screens, right after Technical
OPTIONS = unusual_options.TITLE  # after Smart Investors, for the USA only
EVERYONE = "Every investor"
CORE, EVERYTHING = "Most traded", "All"
MOST_SAVED = 50
LONGEST_NAME = 60
TAGS_WIDTH = 20  # letters that fit on one line of a card, beside "+2"


# ---------------------------------------------------------------- moving between views


def _go(**address):
    st.query_params.from_dict(address)


def _remember_scope():
    st.session_state["sc_kept_scope"] = st.session_state["sc_scope"]


def _scope():
    # Kept apart from the control, which Streamlit forgets while another page is open
    return st.session_state.get("sc_kept_scope", CORE)


def _choose_scope(place=st):
    """Which stocks every screen looks through. Draws nothing for a list without smaller companies, such as India's."""
    whole = data.scan_table()
    core = int(in_core(whole).sum())
    if core == len(whole):
        return
    st.session_state["sc_scope"] = _scope()
    place.segmented_control(
        "Stocks to look through", [CORE, EVERYTHING], key="sc_scope", required=True, on_change=_remember_scope, label_visibility="collapsed",
        format_func=lambda name: f"{name} ({core if name == CORE else len(whole):,})",
        help="The most-traded stocks include every member of the S&P 500, S&P MidCap 400, Nasdaq-100 and Dow 30. The rest are "
             "smaller companies, which trade less and have more gaps in their figures, and foreign ones such as Toyota and Shell.",
    )


def _edit(key):
    scan = data.screens()[key]
    st.session_state.update(
        scan_query=scan.query, scan_columns=list(scan.columns), scan_sort=scan.sort,
        scan_ascending=scan.ascending, scan_ratio="",
    )
    _go(q=scan.query)


# ---------------------------------------------------------------- saved screens


def _saved():
    """The visitor's saved screens, from their own browser: {"scan": key} or {"name": text, "q": rules}."""
    items = browser_store.read(country_choice.stored("screens"), [])
    good = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not all(isinstance(value, str) for value in item.values()):
            continue
        if item.get("scan") in data.screens():
            good.append({"scan": item["scan"]})
        elif item.get("q") and item.get("name"):
            good.append({"name": item["name"][:LONGEST_NAME], "q": item["q"][:scans.MAX_LENGTH]})
    return good[:MOST_SAVED]


def _save(saved, item):
    browser_store.write(country_choice.stored("screens"), [item, *saved][:MOST_SAVED])


def _forget(saved, item):
    browser_store.write(country_choice.stored("screens"), [other for other in saved if other != item])


def _save_named(saved, query):
    name = st.session_state.get("sc_save_name", "").strip() or "My screen"
    _save(saved, {"name": name[:LONGEST_NAME], "q": query})


def _draw_save(place, saved, item, key):
    if item in saved:
        place.button("Saved", icon=":material/bookmark_added:", type="tertiary", on_click=_forget, args=(saved, item), key=key,
                     help="Click to remove it from your saved screens")
    else:
        place.button("Save", icon=":material/bookmark:", type="tertiary", on_click=_save, args=(saved, item), key=key,
                     help="Kept in this browser only")


def _back():
    """Leads to the part of the gallery the visitor was last in."""
    st.button("All screens", icon=":material/arrow_back:", type="tertiary", on_click=_go,
              kwargs=st.session_state.get("sc_gallery", {}), key="sc_back")


def _chosen(options, name):
    """The option whose short name is in the address, as in ?kind=technical, or None."""
    wanted = st.query_params.get(name)
    return next((option for option, entry in options.items() if entry.slug == wanted), None)


def _show_gallery():
    """Put the visitor's choice of kind and investor in the address."""
    kind, investor = st.session_state["sc_kind"], st.session_state["sc_investor"]
    address = {}
    if kind == SAVED:
        address["kind"] = "saved"
    elif kind == SMART:
        address["kind"] = smart_investors.SLUG
    elif kind == OPTIONS:
        address["kind"] = unusual_options.SLUG
    elif kind in library.KINDS:
        address["kind"] = library.KINDS[kind].slug
    if investor in library.INVESTORS and kind not in (SMART, OPTIONS):
        address["for"] = library.INVESTORS[investor].slug
    _go(**address)


def draw_style(colors):
    accent, muted, line, surface, ink = (colors[name] for name in ("accent", "muted", "line", "surface", "ink"))
    edge, stripe = colors["edge"], colors["stripe"]
    on_accent = colors["on_accent"]
    # A see-through gray, so that it works on white and on the dark background.
    panel = f"color-mix(in srgb, {muted} 12%, transparent)"
    st.html(f"""
<style>
.sc-text {{line-height: 1.55; margin: 0; max-width: 46em;}}
.sc-note {{color: {muted}; font-size: var(--text); line-height: 1.5; margin: 0; max-width: 52em;}}
.sc-bar {{display: flex; height: 12px; gap: 3px; margin: .2rem 0 .45rem;}}
.sc-bar i {{display: block; border-radius: 6px; background: {line}; min-width: 4px;}}
.sc-bar i:first-child {{background: {accent};}}
.sc-ends {{display: flex; justify-content: space-between; gap: 1rem; font-size: var(--text); color: {muted};}}
.sc-ends b {{color: {ink}; font-weight: 500;}}

/* The numbers at the top of a screen */
.sc-facts {{display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; margin: .4rem 0;}}
.sc-facts > div {{background: {stripe}; border-radius: 12px; padding: .9rem 1.1rem;}}
.sc-facts b {{display: block; font-size: var(--number); font-weight: 700; letter-spacing: -.02em; line-height: 1.25; overflow-wrap: anywhere;}}
.sc-facts span {{display: block; color: {muted}; line-height: 1.45;}}

/* A card is a drawing with a see-through button over it, so all of it can be clicked or reached by keyboard */
[class*="st-key-sc-grid"] {{display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 225px), 1fr)); gap: .9rem;}}
[class*="st-key-sc-grid"] > div {{height: 100%; width: 100%; max-width: none;}}
[class*="st-key-sc-card-"] {{position: relative; height: 100%; border: 1px solid {edge}; background: {surface};
  border-radius: 12px; padding: 1.1rem; transition: border-color .15s;}}
[class*="st-key-sc-card-"]:is(:hover, :focus-within) {{border-color: {accent};}}
[class*="st-key-sc-card-"]:is(:hover, :focus-within) .sc-count {{background: {accent}; border-color: {accent}; color: {on_accent};}}
[class*="st-key-sc-card-"]:has(:focus-visible) {{outline: 2px solid {accent}; outline-offset: 2px;}}
[class*="st-key-sc-card-"] > [data-testid="stElementContainer"] {{height: 100%;}}
[class*="st-key-sc-card-"] [data-testid="stHtml"] {{height: 100%;}}
[class*="st-key-sc-card-"] [data-testid="stElementContainer"]:has(button) {{position: absolute; inset: 0; width: 100% !important;}}
[class*="st-key-sc-card-"] :is([data-testid="stButton"], button) {{width: 100%; height: 100%;}}
[class*="st-key-sc-card-"] button {{opacity: 0;}}
.sc-card {{display: flex; flex-direction: column; height: 100%;}}
.sc-card b {{font-size: var(--text); font-weight: 600; line-height: 1.3; margin-bottom: .5rem;}}
.sc-card p {{color: {muted}; font-size: var(--text); line-height: 1.5; margin: 0 0 1rem;}}
/* Looks like the button that the whole card is */
.sc-card .sc-count {{border: 1px solid {edge}; color: {ink}; font-weight: 500; text-align: center; border-radius: 9px; padding: .4rem .8rem;
  margin-top: auto; transition: background .15s, color .15s;}}
.sc-card .sc-count.sc-none {{background: none; border-color: transparent; color: {muted};}}
.sc-group {{font-size: var(--block-title); font-weight: 600; margin: 0; padding: 0;}}
.sc-group span {{display: block; color: {muted}; font-size: var(--text); font-weight: 400; letter-spacing: 0; line-height: 1.5; margin-top: .2rem;}}
.st-key-sc_kind, .st-key-sc_kind > div {{width: 100% !important;}}

/* Filters stay in one line that wraps, and column sets look like tabs that scroll sideways on a phone */
[class*="st-key-sc_columns"], [class*="st-key-sc_columns"] > div {{width: 100% !important;}}
:is([class*="st-key-sc_columns"], .st-key-sc_kind) [role="radiogroup"] {{flex-wrap: nowrap; overflow-x: auto; width: 100%; gap: 1.5rem; scrollbar-width: none;
  border-bottom: 1px solid {line};}}
:is([class*="st-key-sc_columns"], .st-key-sc_kind) [role="radiogroup"] button {{flex: none; background: none; border: 0; border-bottom: 2px solid transparent;
  border-radius: 0; margin: 0; padding: .5rem 0 .6rem; color: {muted};}}
:is([class*="st-key-sc_columns"], .st-key-sc_kind) [role="radiogroup"] button p {{font-size: var(--text); font-weight: 500;}}
:is([class*="st-key-sc_columns"], .st-key-sc_kind) [role="radiogroup"] button:hover {{color: {ink};}}
:is([class*="st-key-sc_columns"], .st-key-sc_kind) [role="radiogroup"] button[aria-checked="true"] {{background: none !important; color: {ink}; border-bottom-color: {accent};}}

.sc-note + .sc-tags {{margin-top: .5rem;}}
.sc-tags {{display: flex; flex-wrap: wrap; gap: .35rem;}}
.sc-tags span {{background: {panel}; color: {ink}; border-radius: 999px; padding: .25rem .75rem; font-size: var(--table); line-height: 1.35;}}
.sc-card .sc-tags {{margin-bottom: .7rem; flex-wrap: nowrap;}}
.sc-card .sc-tags span {{background: {panel}; color: {muted}; font-size: var(--small); padding: .2rem .6rem;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
.sc-card .sc-tags span.sc-more {{flex: none;}}
@media (max-width: 640px) {{
  /* Over a visitor's own list, the filters stay one row that slides sideways */
  [class*="st-key-sc-filters-"] {{flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none;}}
  [class*="st-key-sc-filters-"] > div {{flex: none;}}
  .sc-facts {{grid-template-columns: 1fr; gap: .4rem;}}
  .sc-facts > div {{padding: .55rem .8rem;}}
  .sc-facts :is(b, span) {{display: inline; font-size: var(--text);}}
  .sc-facts b {{margin-right: .35em;}}
  /* The opening page shows each kind as one row of cards that slides sideways, with the next card in sight */
  [class*="st-key-sc-head-"] {{flex-wrap: wrap;}}
  [class*="st-key-sc-head-"] > div:first-child {{flex: 0 0 100%;}}
  [data-testid="stVerticalBlock"]:has(> * > [class*="st-key-sc-head-"]) [class*="st-key-sc-grid"] {{grid-auto-flow: column; grid-template-columns: none;
    grid-auto-columns: 82%; overflow-x: auto; scroll-snap-type: x mandatory; scrollbar-width: none; margin: 0 -1rem; padding: 2px 1rem; width: calc(100% + 2rem); max-width: none; scroll-padding: 1rem;}}
  [data-testid="stVerticalBlock"]:has(> * > [class*="st-key-sc-head-"]) [class*="st-key-sc-grid"] > div {{scroll-snap-align: start;}}
}}
</style>
""")


# ---------------------------------------------------------------- the gallery


def draw_gallery(table, matches, saved):
    people = st.query_params.get("kind") == smart_investors.SLUG
    options = _shows_options()
    with blocks.block("intro"):
        data.page_title(
            "Screener", smart_investors.ABOUT if people else unusual_options.ABOUT if options else f"A screen is a ready-made list of stocks that share something, such as steady growth or a high dividend. "
            f"Pick one of {len(data.screens())} to see which of {len(table):,} {country_choice.current().people} stocks fit today.",
        )
        search, create = st.columns([3, 1.1], vertical_alignment="bottom")
        wanted = ""
        if people:
            with search:
                smart_investors.draw_tab_search()
        elif options:
            with search:
                unusual_options.draw_tab_day()
        else:
            wanted = search.text_input(
                "Search screens", key="sc_search", placeholder="Search screens, such as dividend or low debt", icon=":material/search:",
                label_visibility="collapsed",
            ).strip()
        create.button("Create your own", icon=":material/add:", width="stretch", on_click=_go, kwargs={"view": "build"}, key="sc_own")
        if not wanted:
            name, investor = _choose_gallery(saved)
        if not people and not options:
            _choose_scope()
    if wanted:
        _draw_search(wanted, matches)
    elif name == SMART:
        smart_investors.draw_tab()
    elif name == OPTIONS:
        unusual_options.draw_tab()
    elif name == SAVED:
        _draw_saved(table, matches, saved)
    elif investor != EVERYONE:
        _draw_for_investor(name, investor, matches)
    elif name == ALL:
        for kind, entry in library.KINDS.items():
            keys = [key for c in entry.collections for key in library.by_collection(data.screens())[c]]
            if keys:
                first = [key for key in entry.featured if key in keys]
                _draw_part(kind, data.words(entry.about), (first + [key for key in keys if key not in first])[:len(entry.featured)], matches, len(keys))
        with blocks.block("most", "Stocks on the most lists", "Some stocks fit many screens at once. See which ones, and which screens found them."):
            st.button("See stocks on the most lists", on_click=_go, kwargs={"view": "match"}, key="sc_most")
    else:
        _draw_kind(name, table, matches)


def _shows_options():
    return st.query_params.get("kind") == unusual_options.SLUG and country_choice.has(OPTIONS)


def _choose_gallery(saved):
    """The kind of screen and the type of investor to show."""
    kinds = [ALL, *library.KINDS] + ([SAVED] if saved else [])
    kinds.insert(kinds.index("Technical") + 1, SMART)
    if country_choice.has(OPTIONS):
        kinds.insert(kinds.index(SMART) + 1, OPTIONS)
    # The address decides, so that the browser's Back button and shared links work. A click updates it first.
    showing_saved = bool(saved) and st.query_params.get("kind") == "saved"
    people = st.query_params.get("kind") == smart_investors.SLUG
    st.session_state["sc_kind"] = SAVED if showing_saved else SMART if people else OPTIONS if _shows_options() else _chosen(library.KINDS, "kind") or ALL
    st.session_state["sc_investor"] = _chosen(library.INVESTORS, "for") or EVERYONE
    st.session_state["sc_gallery"] = {name: st.query_params[name] for name in ("kind", "for") if name in st.query_params}
    left, right = st.columns([4.4, 1.3], vertical_alignment="bottom")
    with left:
        name = st.segmented_control(
            "Kind of screen", kinds, key="sc_kind", required=True, on_change=_show_gallery, label_visibility="collapsed",
        )
    if people or _shows_options():
        return name, EVERYONE
    investor = right.selectbox(
        "Screens for", [EVERYONE, *library.INVESTORS], key="sc_investor", on_change=_show_gallery, label_visibility="collapsed",
        format_func=lambda name: f"For: {name.lower()}",
    )
    return name, investor


def _open_kind(kind):
    address = {"kind": library.KINDS[kind].slug}
    if "for" in st.query_params:
        address["for"] = st.query_params["for"]
    _go(**address)


def _draw_part(kind, about, keys, matches, total=0):
    """One block of the opening page. total adds a way to see the rest of its screens."""
    slug = library.KINDS[kind].slug
    with st.container(border=True, key=f"block_{slug}"):
        with st.container(horizontal=True, vertical_alignment="center", key=f"sc-head-{slug}"):
            with st.container(width="stretch"):
                blocks.heading(slug, kind, html.escape(about))
            if total > len(keys):
                st.button(f"See all {total} screens", type="primary", on_click=_open_kind, args=(kind,), key=f"sc_all_{slug}",
                          help=f"Every screen under {kind}")
        _draw_cards([_ready_card(key, matches) for key in keys], slug)
        _explain_metrics(keys)


def _explain_metrics(keys):
    """The meaning of every term on the cards of these screens."""
    names = dict.fromkeys(name for key in keys for name in scans.metrics_in(data.screens()[key].query))
    data.explain(names)


def _draw_kind(name, table, matches):
    """Every screen of one kind, with a block for each collection."""
    kind = library.KINDS[name]
    if library.AHEAD in kind.collections:
        _draw_race_panel(table)
    for collection in kind.collections:
        entry, keys = library.COLLECTIONS[collection], library.by_collection(data.screens())[collection]
        if not keys:
            continue
        with blocks.block(f"part_{list(library.COLLECTIONS).index(collection)}", collection, html.escape(entry.question)):
            _draw_cards([_ready_card(key, matches) for key in keys], collection)
            st.html(f'<p class="sc-note"><b>Keep in mind:</b> {html.escape(entry.caution)}</p>')
            _explain_metrics(keys)
    if name == "Fundamental":
        with blocks.block("strategies", "Rank every company instead", "A strategy scores each one on value, quality, growth and "
                          "risk, and you decide how much each counts."):
            data.link_to("Strategies", "Open Strategies", ":material/arrow_forward:")


def _draw_for_investor(name, investor, matches):
    """The starting set for one type of investor, under the kind each screen belongs to."""
    entry = library.INVESTORS[investor]
    with blocks.block("investor", investor, html.escape(entry.about)):
        st.html('<p class="sc-note">These lists are our starting points, not advice. Every other screen is under Every investor.</p>')
    shown = 0
    for kind in library.KINDS if name == ALL else [name]:
        keys = [key for key in entry.screens if key in data.screens() and library.kind_of(library.SCANS[key].group) == kind]
        if keys:
            _draw_part(kind, library.KINDS[kind].about, keys, matches)
        shown += len(keys)
    if not shown:
        _say("Nothing here for this type of investor.", "Choose another kind of screen, or every investor.")


def _draw_saved(table, matches, saved):
    cards = []
    for number, item in enumerate(saved):
        if "scan" in item:
            cards.append(_ready_card(item["scan"], matches))
            continue
        try:
            count = len(scans.run_query(table, item["q"])[0])
            rules = scans.split_rules(item["q"])
        except scans.QueryError:  # a metric was renamed since, or the visitor edited the stored text
            count, rules = 0, [item["q"]]
        cards.append((f"own-{number}", item["name"], "", rules, count, {"q": item["q"]}))
    with blocks.block("saved", "Your saved screens", "Saved in this browser only. Clearing your browsing data removes them."):
        _draw_cards(cards, "saved")


def _draw_race_panel(table):
    spans, _, _ = data.market_race()
    if not spans:
        return
    with blocks.block("race", "Which stocks are beating the market?"):
        key = _choose_period(spans, st.session_state.get("sc_last_period"), _remember_period)
        ahead = _draw_race(table, spans, key)
        least, size = LARGE[country_choice.current().code]
        large = ahead[scans.in_units(ahead, "Market cap") >= least].head(5)
        gap = relative.PERIODS[key].gap
        text, action = st.columns([4, 1.3], vertical_alignment="center")
        if len(large):
            leaders = ", ".join(f"{html.escape(countries.short(t))} {_points(large.at[t, gap])}" for t in large.index)
            text.html(f'<p class="sc-note">Furthest ahead among companies over {size}, in points: {leaders}</p>')
        action.button(f"See all {len(ahead):,} stocks", type="primary", width="stretch",
                      on_click=_go, kwargs={"beat": key}, key="sc_race_all")


def _say(lead, text):
    st.html(f'<div class="notice"><b>{html.escape(lead)}</b> {html.escape(text)}</div>')


def _draw_search(wanted, matches):
    found = scans.find_screens(wanted, data.screens())
    if not found:
        _say("No screen matches that.", "Try a word such as dividend, debt or growth, or create your own.")
        return
    with blocks.block("found", f"{len(found)} {'screen' if len(found) == 1 else 'screens'} for \u201c{wanted}\u201d"):
        _draw_cards([_ready_card(key, matches) for key in found], "found")
        _explain_metrics(found)


def _ready_card(key, matches):
    scan = data.screens()[key]
    return key, scan.name, scan.about, [data.words(name) for name in scans.metrics_in(scan.query)], int(matches[key].sum()), {"scan": key}


def _draw_cards(cards, name):
    with st.container(key=f"sc-grid-{name.replace(' ', '-').lower()}"):
        for card in cards:
            _draw_card(*card)


def _tags(texts, more=0):
    rest = f'<span class="sc-more">+{more}</span>' if more > 0 else ""
    return '<div class="sc-tags">' + "".join(f"<span>{html.escape(text)}</span>" for text in texts) + rest + "</div>"


def _draw_card(key, name, about, tags, count, address):
    found = f"See {count:,} {'stock' if count == 1 else 'stocks'}" if count else "None right now"
    text = f"<p>{html.escape(about)}</p>" if about else ""
    fit = 2 if len("".join(tags[:2])) <= TAGS_WIDTH else 1
    with st.container(key=f"sc-card-{key}"):
        st.html(
            f'<div class="sc-card"><b>{html.escape(name)}</b>'
            f'{_tags(tags[:fit], len(tags) - fit)}{text}<span class="sc-count{'' if count else ' sc-none'}">{found}</span></div>'
        )
        st.button(f"Open {name}", on_click=_go, kwargs=address, key=f"sc_open_{key}")


# ---------------------------------------------------------------- beating the market


def _points(value):
    return f"{value * 100:+,.0f}"


def _day(date):
    return f"{date:%b} {date.day}, {date.year}"


def _remember_period():
    st.session_state["sc_last_period"] = st.session_state["sc_period"]


def _put_period_in_address():
    _go(beat=st.session_state["sc_period"])


def _choose_period(spans, current, on_change=None):
    """current is what the address or the last visit says. A click updates it before the page is drawn again."""
    st.session_state["sc_period"] = next(key for key in (current, FIRST_PERIOD, *spans) if key in spans)
    key = st.segmented_control(
        "Period", list(spans), key="sc_period", required=True, label_visibility="collapsed",
        format_func=lambda name: relative.PERIODS[name].label, on_change=on_change,
    )
    st.session_state["sc_last_period"] = key
    return key


def _draw_race(table, spans, key):
    """The share of stocks ahead of the market as one sentence and one bar. Returns those stocks, furthest ahead first."""
    period, span = relative.PERIODS[key], spans[key]
    known = table[table[period.gap].notna()]
    ahead = known[known[period.gap] > 0].sort_values(period.gap, ascending=False)
    share = len(ahead) / len(known) if len(known) else 0
    yearly = " a year on average" if period.years else ""
    st.html(data.words(
        f'<p class="sc-text">SPY, a fund that follows the S&amp;P 500, returned <b>{span.market:+.1%}{yearly}</b> over '
        f"{period.title}, from {_day(span.start)} to {_day(span.end)}. "
        f"<b>{len(ahead):,} of {len(known):,}</b> stocks did better over the same dates.</p>"
    ))
    st.html(data.words(
        f'<div class="sc-bar" aria-hidden="true"><i style="flex:{share:.4f}"></i><i style="flex:{1 - share:.4f}"></i></div>'
        f'<div class="sc-ends"><b>{share:.0%} ahead of SPY</b><span>{1 - share:.0%} behind or level</span></div>'
    ))
    return ahead


def _race_caution(key, repeats, young):
    period, notes = relative.PERIODS[key], []
    if key in repeats:
        rate = repeats[key]
        notes.append(
            f"<b>Does a lead last?</b> Over the past ten years, {rate.leaders:.0%} of the stocks ahead of SPY in one period of "
            f"this length were ahead again in the next. Among the stocks behind, {rate.others:.0%} were. "
            f"That averages {rate.pairs} pairs of periods."
        )
    else:
        notes.append("A past lead doesn't say what comes next. There isn't enough history here to measure how often it repeats.")
    if period.years:
        notes.append(
            "The list holds today's companies, so those that failed or shrank along the way are missing. "
            "The real share that beat SPY was probably lower."
        )
    if young:
        notes.append(f"{young:,} stocks have no price from the start of the period and are left out.")
    st.html(data.words(f'<p class="sc-note">{" ".join(notes)}</p>'))


def draw_beat(table):
    _back()
    spans, _, repeats = data.market_race()
    with blocks.block("intro"):
        data.page_title("Beating the market", "Stocks that earned more than the market as a whole. Choose how far back to look.")
        _choose_scope()
        if not spans:
            data.missing("fetch_funds.py")
            return
        key = _choose_period(spans, st.query_params.get("beat"), _put_period_in_address)
        ahead = _draw_race(table, spans, key)
        period = relative.PERIODS[key]
        _race_caution(key, repeats, int(table[period.gap].isna().sum()))
    names = {field.column: name for name, field in scans.FIELDS.items()}
    draw_results(
        table, ahead, (names[period.gap], names[period.column], "Volatility", "Forward P/E"),
        names[period.gap], False, 0, f"beat-{key}",
    )


# ---------------------------------------------------------------- one screen


def _filter_choice(label, options, key, several=False):
    """A quiet button that opens a choice. Its text shows what is chosen."""
    chosen = st.session_state.get(key)
    if several and chosen and not set(chosen) <= set(options):  # the list has changed since, so a choice may be gone
        chosen = st.session_state[key] = [name for name in chosen if name in options]
    if several and chosen:
        label = chosen[0] if len(chosen) == 1 else f"{label}: {len(chosen)}"
    elif chosen:
        label = chosen
    with st.popover(label, key=f"{key}_open"):
        if several:
            return st.multiselect("Show only", options, key=key, placeholder="All")
        return st.pills("Show only", options, key=key, label_visibility="collapsed")


def narrow(found, name):
    """Filters above a result table. Each lists only what the results contain."""
    keep = pd.Series(True, index=found.index)
    chosen = _filter_choice("Sector", sorted(found["sector"].dropna().unique()), f"sc_sector_{name}", True)
    if chosen:
        keep &= found["sector"].isin(chosen)
    # Industries follow the sector, or the list would be over a hundred long.
    chosen = _filter_choice("Industry", sorted(found.loc[keep, "industry"].dropna().unique()), f"sc_industry_{name}", True)
    if chosen:
        keep &= found["industry"].isin(chosen)
    if "indexes" in found:
        chosen = _filter_choice("Index", INDEXES[country_choice.current().code], f"sc_index_{name}")
        if chosen:
            keep &= found["indexes"].fillna("").map(lambda text: chosen in text.split("; "))
    sizes = SIZES[country_choice.current().code]
    chosen = _filter_choice("Company size", list(sizes), f"sc_size_{name}")
    if chosen:
        low, high = sizes[chosen]
        worth = scans.in_units(found, "Market cap")
        keep &= worth.ge(low) & (worth.lt(high) if high else True)
    chosen = _filter_choice("Results date", list(REPORTS), f"sc_results_{name}")
    if chosen:
        metric, most = REPORTS[chosen]
        keep &= scans.in_units(found, metric).le(most)
    return found[keep]


def draw_screen(table, key, saved):
    scan = data.screens()[key]
    if "sc_gallery" not in st.session_state:  # the visitor came by a link, so "All screens" leads to its kind
        st.session_state["sc_gallery"] = {"kind": library.KINDS[library.kind_of(scan.group)].slug}
    _back()
    found, used, unknown = scans.run_query(table, scan.query)
    with blocks.block("intro"):
        data.page_title(scan.name, scan.about)
        _choose_scope()
        if len(found):
            _draw_facts(table, found)
        rules, actions = st.columns([4, 1.5], vertical_alignment="center")
        rules.html(f'<p class="sc-note">A stock is listed when it meets every rule:</p>{_tags(scans.split_rules(scan.query))}')
        actions = actions.container(horizontal=True, horizontal_alignment="right", gap="medium")
        _draw_save(actions, saved, {"scan": key}, "sc_save")
        actions.button("Edit rules", icon=":material/tune:", type="tertiary", on_click=_edit, args=(key,), key="scan_edit")
        data.explain(used)
    if found.empty:
        _say("No stocks match right now.", "That is normal for a strict screen. Try another, or edit its rules.")
    else:
        draw_results(table, found, scan.columns, scan.sort, scan.ascending, unknown, key)
    notes = [library.COLLECTIONS[scan.group].caution]
    investors = [name.lower() for name, entry in library.INVESTORS.items() if key in entry.screens]
    if investors:
        notes.append(f"Part of the starting set for: {', '.join(investors)}.")
    _, fall, _ = data.market_race()
    if fall and any(scans.FIELDS[name].column == "returnInFall" for name in used):
        notes.append(data.words(f"SPY fell {-fall.market:.1%} from {_day(fall.start)} to {_day(fall.end)}."))
    volume = data.load("volume")
    if len(volume) and any(scans.FIELDS[name].group == scans.TRADING for name in used):
        notes.append(f"Volume and opening gaps are from {_day(pd.Timestamp(volume['date'].max()))}. They are updated weekly.")
    blocks.block("caution", "Before you rely on it", html.escape(" ".join(notes)))


def _draw_facts(table, found):
    """How many stocks a screen found and what they are like, in three numbers."""
    largest = found.loc[found["marketCap"].idxmax()]
    typical, everyone = (scans.in_units(stocks, "1-year return").median() for stocks in (found, table))
    facts = [(f"{len(found):,} {'stock' if len(found) == 1 else 'stocks'}", f"fit today, out of {len(table):,}")]
    if pd.notna(typical):
        facts.append((f"{typical:+.0f}%", f"typical return over the past year, against {everyone:+.0f}% for all stocks here"))
    facts.append((largest["company"], f"is the largest, worth {data.stock_view.dollars(largest['marketCap'])}"))
    st.html('<div class="sc-facts">' + "".join(f"<div><b>{html.escape(a)}</b><span>{html.escape(b)}</span></div>" for a, b in facts) + "</div>")


def _download(shown, name, place=st):
    place.download_button(
        "Download", shown.to_csv(index=False).encode("utf-8-sig"), f"offherd-{name}.csv", "text/csv",
        icon=":material/download:", key=f"export_{name}", width="stretch", type="primary",
    )


def choose_columns(columns, sort, key="sc_columns"):
    """Tabs with other sets of columns. The one the list is sorted by always stays in view."""
    known = data.metrics()
    sets = {title: names for title, names in library.COLUMN_SETS.items() if sum(name in known for name in names) >= min(3, len(names))}
    options = [library.OVERVIEW, *sets, CHARTS]
    if st.session_state.get(key) not in options:  # nothing chosen yet, or a set that the other country lacks
        st.session_state[key] = library.OVERVIEW
    chosen = st.segmented_control("Columns", options, key=key, required=True, format_func=data.words, label_visibility="collapsed")
    if chosen == library.OVERVIEW:
        return chosen, list(columns)
    names = ["1-year return"] if chosen == CHARTS else [name for name in sets[chosen] if name in known]
    return chosen, names + [name for name in [sort] if name in scans.FIELDS and name not in names]


def draw_results(table, found, columns, sort, ascending, unknown, name, ratio=None):
    if found.empty:
        _say("No stocks match right now.", "Loosen a rule to see some.")
        return
    with blocks.block("stocks", "The stocks", "Click a row to open that stock's page."):
        order = None if ratio is None or sort in scans.FIELDS else ratio
        draw_found(table, found, columns, sort, ascending, name, order, unknown,
                   extra={} if ratio is None else {"Your ratio": (ratio, "%,.3f")})


def draw_own(rows, name, draw_overview, prices):
    """The same filters and tabs over a visitor's own list, in its own order.

    rows is like the scan table. draw_overview gets the tickers that are left and draws the first tab. The
    other tabs leave out what has no figures for them, and say so.
    """
    found = rows
    if rows["sector"].notna().sum() > 1:
        with st.container(horizontal=True, gap="small", key=f"sc-filters-{name}"):
            found = narrow(rows, name)
    key, last = f"sc_columns_{name}", f"sc_last_columns_{name}"
    # Streamlit forgets the tab while another page is open, and people come back here after each stock they look at
    st.session_state.setdefault(key, st.session_state.get(last, library.OVERVIEW))
    chosen, columns = choose_columns((), None, key)
    st.session_state[last] = chosen
    if found.empty:
        _say("Nothing on your list fits these filters.", "Clear one to see more.")
        return
    if len(found) < len(rows):
        st.caption(f"Showing {len(found)} of {len(rows)}.")
    if chosen == library.OVERVIEW:
        draw_overview(list(found.index))
        return
    if chosen == CHARTS:
        known = pd.Series([ticker in prices and prices[ticker].count() > 1 for ticker in found.index], index=found.index)
    else:
        known = pd.concat([scans.in_units(found, column) for column in columns], axis=1).notna().any(axis=1)
    shown, absent = found[known], list(found.index[~known])
    if shown.empty:
        _say("We have no figures of this kind for these.", "They describe companies, so funds and custom holdings have none." if chosen != CHARTS else "")
        return
    if chosen == CHARTS:
        data.chart_table(shown, columns, f"own_{name}_charts", prices)
    else:
        data.stock_table(shown, columns, f"own_{name}_{chosen}")
    if absent:
        st.caption(f"Not in this tab, because we have no such figures: {', '.join(map(countries.short, absent))}.".replace("$", "\\$"))
    blocks.metric_words(columns, "What the columns mean")


def draw_found(table, found, columns, sort, ascending, name, order=None, unknown=0, extra=None, lead=None, words=()):
    """Filters, sets of columns, the stocks and a download. Strategies uses it too, so both pages work the same.

    order holds a value for each stock to sort by when sort isn't a metric. lead and extra add columns of their own, as
    in tool_data.stock_table, with extra only in the overview. words explains them.
    """
    with st.container(horizontal=True, gap="small"):
        found = narrow(found, name)
    chosen, columns = choose_columns(columns, sort)
    if found.empty:
        _say("No stocks are left after the filters.", "Clear one to see some.")
        return
    found = found.assign(_order=scans.in_units(found, sort) if order is None else order.reindex(found.index))
    found = found.sort_values(["_order", "marketCap"], ascending=[ascending, False], na_position="last")
    count, action = st.columns([5, 1], vertical_alignment="center")
    prices = data.load("prices")
    count.markdown(f"**{len(found):,} of {len(table):,} stocks**, with prices through {_day(prices.index.max())}")
    if chosen == CHARTS:
        shown = data.chart_table(found, columns, f"scan_table_{name}_charts", prices, lead)
    else:
        shown = data.stock_table(found, columns, f"scan_table_{name}_{chosen}", lead=lead,
                                  extra=extra if chosen == library.OVERVIEW or lead is None else None)
    _download(shown, name, action)
    if unknown:
        st.caption(f"{unknown:,} {'stock' if unknown == 1 else 'stocks'} couldn't be fully checked because a number is missing, and that can keep a stock off the list.")
    data.explain(columns, "What the columns mean", words)


# ---------------------------------------------------------------- writing your own


def _add_rule():
    state = st.session_state
    rule = f"{data.words(state['rule_metric'])} {state['rule_sign']} {state['rule_value']:g}"
    text = state.get("scan_query", "").strip()
    state["scan_query"] = f"{text} AND {rule}" if text else rule


def draw_builder(table, saved):
    _back()
    with blocks.block("intro"):
        data.page_title("Create your own screen", "Write rules in plain words, and every stock that meets them is listed below.")
        _choose_scope()
        state, known = st.session_state, data.metrics()
        if "scan_columns" in state:  # chosen in another country, which has other metrics
            state["scan_columns"] = [name for name in state["scan_columns"] if name in known]
        if "scan_query" not in state:
            state["scan_query"] = st.query_params.get("q", STARTER)[:scans.MAX_LENGTH]
            state["scan_columns"] = ["Market cap", "Forward P/E", "Return on equity", "Revenue growth"]
            state["scan_sort"], state["scan_ascending"], state["scan_ratio"] = "Market cap", False, ""
        st.text_area(
            "Your rules", key="scan_query", height=110, max_chars=scans.MAX_LENGTH,
            help="Join rules with AND, OR and NOT. Compare metrics with + - * / and brackets.",
        )
        metric, sign, value, add = st.columns([3, 1, 1.4, 1.2], vertical_alignment="bottom")
        metric.selectbox("Add a rule", known, key="rule_metric", index=known.index("Return on equity"), format_func=data.words)
        sign.selectbox("Sign", [">", "<", ">=", "<=", "="], key="rule_sign", label_visibility="collapsed")
        value.number_input("Value", value=10.0, key="rule_value", label_visibility="collapsed")
        add.button("Add rule", on_click=_add_rule, width="stretch")

        with st.expander("Choose columns, sorting and your own ratio"):
            st.multiselect("Columns", known, key="scan_columns", format_func=data.words, max_selections=MOST_COLUMNS)
            left, right = st.columns(2)
            left.text_input("Your own ratio", key="scan_ratio", placeholder="Cash / Market cap", max_chars=200)
            options = known + (["Your ratio"] if state["scan_ratio"].strip() else [])
            if state["scan_sort"] not in options:
                state["scan_sort"] = options[0]
            right.selectbox("Sort by", options, key="scan_sort", format_func=data.words)
            right.toggle("Smallest first", key="scan_ascending")
        with st.expander("Every metric you can use"):
            tables.draw(
                pd.DataFrame([
                    {"Metric": data.words(name), "Group": field.group, "Unit": data.unit_name(field.unit), "What it means": data.words(field.about),
                     "Also written": ", ".join(field.aliases), "Stocks with a value": int(table[field.column].notna().sum())}
                    for name, field in scans.FIELDS.items() if name in known
                ]), hide_index=True, height=360,
            )
            st.caption(data.words("Write 15 for 15%, and 2 for $2 billion. Capital letters don't matter."))

    try:
        found, _, unknown = scans.run_query(table, state["scan_query"])
        ratio = scans.compute_ratio(table, state["scan_ratio"]) if state["scan_ratio"].strip() else None
    except scans.QueryError as error:
        st.warning(str(error).replace("$", "\\$"), icon=":material/edit:")
        return
    st.query_params["q"] = state["scan_query"]
    draw_results(table, found, state["scan_columns"], state["scan_sort"], state["scan_ascending"], unknown, "custom", ratio)
    with blocks.block("save", "Keep this screen", "It stays in this browser. To share it, copy this page's address, which holds your rules."):
        _draw_save_named(saved, state["scan_query"])


def _draw_save_named(saved, query):
    mine = next((item for item in saved if item.get("q") == query), None)
    name, action, _ = st.columns([2, 1, 3], vertical_alignment="bottom")
    if mine:
        name.markdown(f"Saved as **{mine['name']}**".replace("$", "\\$"))
        action.button("Remove", on_click=_forget, args=(saved, mine), key="sc_forget")
    else:
        name.text_input("Save this screen as", key="sc_save_name", placeholder="My screen", max_chars=LONGEST_NAME)
        action.button("Save", icon=":material/bookmark:", on_click=_save_named, args=(saved, query), width="stretch", key="sc_save_own")


# ---------------------------------------------------------------- stocks on the most lists


def draw_match(table, matches):
    ranked = scans.best_matches(matches)
    _back()
    with blocks.block("intro"):
        data.page_title("On the most lists", "Stocks found by several screens have more than one thing going for them.")
        _choose_scope()
        ticker = st.selectbox(
            "Look up a stock", sorted(table.index), index=None, key="match_ticker", placeholder="Ticker or company",
            format_func=data.name_of(), label_visibility="collapsed",
        )
        if ticker:
            draw_stock_scans(ticker, matches)
    top = ranked.head(30)
    rows = table.loc[top.index].assign(_scans=top["scans"])
    good = [key for key, scan in data.screens().items() if not scan.warning]
    names = {t: ", ".join(data.screens()[k].name for k in good if matches.at[t, k]) for t in top.index}
    shown = pd.DataFrame({
        "Ticker": rows["ticker"], "Company": rows["company"], "Sector": rows["sector"], "Screens": top["scans"],
        "Warnings": top["warnings"], "Found in": pd.Series(names),
    })
    with blocks.block("stocks", "Found by the most screens", "Click a row to open that stock's page."):
        data.stock_view.draw_clickable(
            shown, "match_table", row_height=36, height=36 * 16 + 3,
            column_config={
                "Ticker": st.column_config.TextColumn(width=70), "Screens": st.column_config.ProgressColumn(
                    min_value=0, max_value=int(top["scans"].max()) if len(top) else 1, format="%d", color="primary", width=110),
                "Warnings": st.column_config.NumberColumn(width=80, help="Lists of trouble it also appears in"),
                "Found in": st.column_config.TextColumn(width=520),
            },
        )
        _download(shown, "scan-match", st.columns([1, 5])[0])
        st.caption(
            "A high count isn't a recommendation. Several screens measure similar things, so a stock on a long run "
            "collects the trend and market-beating ones all at once."
        )


def draw_stock_scans(ticker, matches):
    """The scans one stock is in: what speaks for it, and what to worry about."""
    screens = data.screens()
    keys = [key for key in screens if ticker in matches.index and matches.at[ticker, key]]
    good, bad = ([key for key in keys if screens[key].warning is warning] for warning in (False, True))
    left, right = st.columns(2, gap="large")
    for column, title, chosen, empty in (
        (left, "What speaks for it", good, "It isn't in any of the positive screens right now."),
        (right, "What to worry about", bad, "It isn't on any of the warning lists. That doesn't make it safe."),
    ):
        with column:
            st.markdown(f"**{title}**")
            if not chosen:
                st.caption(empty)
            for key in chosen:
                scan = screens[key]
                st.markdown(f"[{scan.name}](/screener?scan={key}): {scan.about}".replace("$", "\\$"))


# ---------------------------------------------------------------- the page


def draw_scans(colors):
    draw_style(colors)
    smart_investors.draw_style(colors)
    if smart_investors.is_open():
        smart_investors.draw_inside()
        return
    table, matches = data.scan_table(), data.scan_matches()
    if _scope() == CORE:
        table = table[in_core(table)]
        matches = matches.loc[table.index]
    address, saved = st.query_params, _saved()
    if address.get("scan") in data.screens():
        draw_screen(table, address["scan"], saved)
    elif "beat" in address:
        draw_beat(table)
    elif "q" in address or address.get("view") == "build":
        draw_builder(table, saved)
    elif address.get("view") == "match":
        draw_match(table, matches)
    else:
        draw_gallery(table, matches, saved)


def draw_scans_method():
    owners = """- **Institutional owners** are the ten largest per stock, from quarterly filings that arrive weeks late. They include
  index funds, which buy whatever is in their index.
""" if country_choice.current().filings else ""
    with st.expander("How the ready-made screens work"):
        st.markdown(data.words(
            f"""
- **The sets for each type of investor** are our own picks of what an individual, a fund manager, a hedge fund or a
  large investor tends to look for. They aren't advice, and the rules are the same whoever opens them.
{owners}- **Trading $500 million a day** is a simple test of whether a large order can be filled without moving the price much.
  It says nothing about the spread or how trading dries up in a crisis.
- **Every screen is a list of rules** you can read and change. Nothing is hidden or adjusted by hand.
- **A missing number fails a rule,** because it can't be checked. That is why some large companies are absent
  from some screens.
- **Beating the market** means a higher return than SPY between the same two closing prices, dividends included
  on both sides. Periods up to a year use daily prices. Longer ones start at the month-end nearest to 3, 5 or 10
  years ago and are averages per year, so a gap of 5 means 5 points a year.
- **How often a lead repeats** is measured on back-to-back periods over the past ten years, counting a stock only when it has
  prices for both. The two shares are close to each other, so a past lead says little about the next period.
- **The stock list is today's.** Companies that failed, were bought or shrank are missing, which makes long periods
  look better than they were.
- **Volume records and gaps** use five years of daily trading. They describe the last trading day in the data, which
  is refreshed weekly for volume, so an opening gap can be days old by the time you read it.
- **Years ahead of SPY** counts the last five stretches of 12 months, ending at the latest month-end.
- **Downside capture** is the average move on days when SPY fell, divided by SPY's average move on those days, over
  the past year. Upside capture does the same for rising days.
- **Prices are daily closes adjusted for dividends,** so highs and lows can differ slightly from the
  intraday ones a broker shows.
- **Growth over several years** uses twelve-month totals from SEC filings, as restated since. Acquisitions and
  spin-offs move them without the business itself changing.
- **The Piotroski score** needs all nine tests, so companies that don't report a gross margin have none. It uses
  assets at the end of each year, where the original paper uses the start.
- **The magic formula rank** adds each company's rank on operating income against company value to its rank on
  operating income against working capital plus plants and equipment.
- **ROCE** is operating income divided by equity plus debt.
- **None of the screens has been backtested here.** Chart patterns such as a golden cross have a weak record in
  academic studies, and screens run on today's survivors look better in hindsight than they were.
            """
        ))

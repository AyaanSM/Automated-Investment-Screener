"""The look every page shares: one accent color, the logo and the styles.

A soft tinted page holds white blocks, one for each topic, so that it is clear where a topic ends. Ink and
gray carry the text, and green marks what can be clicked. The blocks are drawn by blocks.py. The dark panel
is the only large dark area, and "glow" is the same green made readable on it.
"""

import base64
import html

LIGHT = {
    "accent": "#0b6b4f", "heat": "#0b6b4f", "zone": "rgba(11, 107, 79, 0.06)", "surface": "#ffffff",
    "panel": "#f1f4f2", "ink": "#1c211f", "muted": "#4c5652", "line": "#dbe2de", "faded": "#c3c8cc",
    "hero": "#0a2b21", "page": "#eaf0ec", "stripe": "#f6f9f7", "stripe2": "#edf3ef", "rule": "#d8e1dc", "edge": "#b4bfb9", "soft": "#5c6762",
    "bars": "#c5dfd6", "good": "#7de8ca", "bad": "#f3b4b4", "shadow": "rgba(29, 41, 63, .24)", "tint": "#e9f4ef", "on_accent": "#ffffff",
    "link": "#1c211f",  # links in tables and text, underlined under the mouse. Green is for buttons and gains.
}
DARK = {
    "accent": "#4cc79b", "heat": "#1c7d5d", "zone": "rgba(76, 199, 155, 0.10)", "surface": "#16181a",
    "panel": "#212427", "ink": "#eceeee", "muted": "#b4bbb8", "line": "#34383b", "faded": "#5b6166",
    "hero": "#0f3529", "page": "#0b0f0d", "stripe": "#1c1f22", "stripe2": "#23272a", "rule": "#33383d", "edge": "#566059", "soft": "#a3aba7",
    "bars": "#25493c", "good": "#2f7d63", "bad": "#7f4747", "shadow": "transparent", "tint": "#1b2f28", "on_accent": "#0a2b21",
    "link": "#eceeee",
}
ON_HERO = {"glow": "#5fe0ad", "hero_text": "#ffffff", "hero_muted": "#b9cfc6", "herd": "#46695c"}


def colors(dark):
    return {**(DARK if dark else LIGHT), **ON_HERO}


def svg_image(svg, alt, size=""):
    """Wrap a drawing as an image, because Streamlit strips inline SVG from HTML."""
    data = base64.b64encode(svg.encode()).decode()
    return f'<img src="data:image/svg+xml;base64,{data}" alt="{html.escape(alt)}" {size}>'


def logo(c):
    """A knight's helmet with the horns of a bull. The name beside it is text, in the app's own font."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 128 128">'
        f'<rect width="128" height="128" rx="30" fill="{c["accent"]}"/><g transform="translate(14 14)">'
        f'<path fill="{c["surface"]}" d="M26 34C12 32 8 20 12 10c6 10 14 12 24 12h28c10 0 18-2 24-12 4 10 0 22-14 24v18c0 18-10 30-24 38-14-8-24-20-24-38z"/>'
        f'<path fill="none" stroke="{c["accent"]}" stroke-width="8" stroke-linecap="round" d="M34 42h32M50 42v32"/></g></svg>'
    )


def style(c):
    """The styles every page shares. A page's own styles live in its own file."""
    logo_url = "data:image/svg+xml;base64," + base64.b64encode(logo(c).encode()).decode()
    return f"""
<style>
:root {{--bar-full: 4rem; --bar: var(--bar-full);}} /* the height of the top bar, and what shows of it right now */
/* Text sizes, the only ones to use. Nothing goes below --small. */
:root {{
  --page-title: 1.75rem;    /* 28px, bold: one per page */
  --number: 1.625rem;       /* 26px, bold: the one main number of a block, such as a price */
  --block-title: 1.125rem;  /* 18px, semi-bold (600) */
  --bar-text: .9375rem;     /* 15px, medium (500): the top bar and its menus */
  --text: .9375rem;         /* 15px: normal text, buttons and boxes to type in */
  --table: .875rem;         /* 14px: tables, and labels beside numbers */
  --small: .8125rem;        /* 13px: notes, dates and sources */
}}
@media (max-width: 640px) {{
  /* 16px for text, because an iPhone zooms in on a box with smaller text */
  :root {{--page-title: 1.625rem; --number: 1.5rem; --bar-text: 1rem; --text: 1rem;}}
}}
.block-container {{max-width: 1240px; padding: calc(var(--bar-full) + 1.4rem) 2.5rem 4rem;}}
/* Parts that show nothing in the page itself must not leave a gap */
[data-testid="stLayoutWrapper"]:is(:has(> .st-key-top_bar), :has(> [class*="st-key-browser-store"])) {{position: absolute;}}
/* The headline font is for the logo and page titles. Everything else is Inter, which stays clear when small. */
h1, .finding {{font-family: "Bricolage Grotesque", sans-serif;}}
h2, h3 {{font-family: Inter, sans-serif; letter-spacing: -.01em;}}

/* Text that sets no size of its own. Text inside buttons, labels and the like follows its part. */
[data-testid="stMain"] :is([data-testid="stMarkdown"] [data-testid="stMarkdownContainer"], [data-testid="stHtml"], [data-testid="stAlert"] p) {{font-size: var(--text);}}
.stApp :where([data-testid="stMain"] [data-testid="stHtml"]) :where(p, li, dl, dt, dd) {{font-size: inherit;}} /* weak, so that any class wins */

[data-testid="stMain"] strong {{font-weight: 500;}} /* bold is for titles and main numbers */

/* Blocks: every topic on its own white card. The page is tinted once it has one. */
[data-testid="stMain"]:has([class*="st-key-block_"]) {{background: {c["page"]};}}
[class*="st-key-block_"] {{background: {c["surface"]}; border: 1px solid {c["line"]}; border-radius: 16px; padding: 1.5rem;}}
.block-title {{font-size: var(--block-title); font-weight: 600; line-height: 1.25; margin: 0; padding: 0; color: {c["ink"]};}}
.block-note {{color: {c["muted"]}; font-size: var(--text); line-height: 1.55; margin: .2rem 0 0; max-width: 46em;}}
[data-testid="stElementContainer"]:has(> * > .block-anchor) {{position: absolute;}}
.block-head, .block-anchor {{scroll-margin-top: calc(var(--bar) + 1.2rem);}}

/* On a tinted page, a part that opens is a white block of its own */
[data-testid="stMain"]:has([class*="st-key-block_"]) [data-testid="stExpander"] details {{background: {c["surface"]};}}
[data-testid="stExpander"] summary p {{font-size: var(--text); font-weight: 500;}}

/* What a term means, in plain words */
.words summary {{cursor: pointer; width: fit-content; color: {c["muted"]}; font-weight: 500; padding: .35rem 0;}}
.words summary:hover {{color: {c["link"]}; text-decoration: underline;}}
.words dl {{display: grid; grid-template-columns: minmax(8rem, 15rem) 1fr; gap: .55rem 1.5rem; margin: .5rem 0 0; line-height: 1.5;}}
.words dt {{font-weight: 500; color: {c["ink"]};}}
.words dd {{margin: 0; color: {c["muted"]};}}

/* The bar across the top of every page. Streamlit's own bar keeps only its settings menu. */
[data-testid="stHeader"] {{background: transparent; height: var(--bar-full);}}
[data-testid="stHeader"], [data-testid="stHeader"] * {{pointer-events: none;}}
[data-testid="stHeader"] :is(button, button *) {{pointer-events: auto;}}
/* The "running" sign would cover the menu button while a page loads */
[data-testid="stStatusWidget"] {{position: fixed; top: auto; bottom: 1rem; right: 1.2rem;}}
.st-key-top_bar {{position: fixed; inset: 0 0 auto 0; height: var(--bar-full); padding: 0 4rem 0 2.5rem; z-index: 999980;
  background: {c["surface"]}; border-bottom: 1px solid {c["line"]}; flex-wrap: nowrap; gap: clamp(.9rem, 1.6vw, 1.6rem);}}
/* The app's owner sees extra buttons on Streamlit Cloud. They sit in a corner, so that the bar is the same for everyone. */
[data-testid="stToolbarActions"]:not(:empty) {{position: fixed; bottom: 1rem; left: 1rem; background: {c["surface"]};
  border: 1px solid {c["line"]}; border-radius: 12px; padding: .2rem;}}
.st-key-top_bar > * {{width: auto; flex: 0 0 auto;}}
.st-key-top_bar > :has(> .st-key-search) {{flex: 0 1 400px; min-width: 0;}}
.st-key-top_bar > :has(> .st-key-main_pages) {{margin-left: auto;}}
.st-key-logo a {{padding: 0; background: none; gap: .5rem;}}
.st-key-logo a::before {{content: ""; width: 30px; height: 30px; background: url("{logo_url}") center / contain no-repeat;}}
.st-key-logo a p {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.4rem; font-weight: 700;
  letter-spacing: -.03em; color: {c["ink"]};}}
.st-key-country {{width: 6.6rem;}}
.st-key-country [data-baseweb="select"] > div {{border-radius: 12px; font-weight: 600; cursor: pointer;}}
.st-key-main_pages {{flex-wrap: nowrap; gap: .1rem;}}
.st-key-main_pages a {{padding: .45rem clamp(.5rem, 2.9vw - 1.8rem, .85rem); border-radius: 10px;}}
.st-key-main_pages a:hover {{background: {c["panel"]};}}
.st-key-main_pages a p {{white-space: nowrap; font-size: var(--bar-text); font-weight: 500; color: {c["ink"]};}}
.st-key-page_tabs {{gap: .4rem;}}
.st-key-page_tabs a {{padding: .4rem .9rem; border: 1px solid {c["edge"]}; border-radius: 999px;}}
.st-key-page_tabs a p {{text-decoration: none !important; white-space: nowrap;}}
.st-key-page_tab_open a {{background: {c["tint"]}; border-color: {c["accent"]};}}
.st-key-page_tab_open a p {{color: {c["accent"]} !important;}}
.st-key-open_page a, .st-key-open_page a:hover {{background: {c["tint"]};}}
.st-key-main_pages .st-key-open_page a p {{color: {c["accent"]};}}

/* More, or Menu where the window is narrow, is the one solid button in the bar */
:is(.st-key-more, .st-key-all_pages) [data-testid="stPopoverButton"] {{background: {c["accent"]}; color: {c["on_accent"]};
  padding: .4rem .95rem; border-radius: 10px;}}
:is(.st-key-more, .st-key-all_pages) [data-testid="stPopoverButton"]:is(:hover, :focus, :active) {{color: {c["on_accent"]};
  filter: brightness(1.12);}}
:is(.st-key-more, .st-key-all_pages) [data-testid="stPopoverButton"] :is(p, span) {{color: inherit;}}
:is(.st-key-more, .st-key-all_pages) [data-testid="stPopoverButton"] p {{font-size: var(--bar-text); font-weight: 500; white-space: nowrap;}}

/* The menus behind them */
.st-key-menu {{gap: 2.2rem; flex-wrap: nowrap; align-items: flex-start; padding: .3rem .4rem;}}
.st-key-menu > div {{width: 235px; gap: .1rem;}}
:is(.st-key-menu, .st-key-full_menu) :is([data-testid="stElementContainer"], [data-testid="stPageLink"]) {{width: 100%;}}
:is(.st-key-menu, .st-key-full_menu) a {{width: 100%; padding: .3rem .5rem; border-radius: 9px;}}
:is(.st-key-menu, .st-key-full_menu) a > span:last-child {{overflow: visible;}}
:is(.st-key-menu, .st-key-full_menu) a:hover {{background: {c["panel"]};}}
:is(.st-key-menu, .st-key-full_menu) a p {{font-size: var(--bar-text); font-weight: 400;}}
.menu-group {{color: {c["muted"]}; font-size: var(--table); padding: 0 .5rem; margin-bottom: .35rem;}}

/* Titles */
.page-title {{font-size: var(--page-title); font-weight: 700; letter-spacing: -.025em; line-height: 1.15;
  margin: 0 0 .45rem; padding: 0;}}
.page-lead {{color: {c["muted"]}; font-size: var(--text); line-height: 1.5; margin: 0; max-width: 46em;}}
.result-title {{font-size: var(--number); font-weight: 700; letter-spacing: -.02em; line-height: 1.2; margin-bottom: .4rem;}}

/* The dark panel: one per page at most, for the thing that page is about */
.hero {{background: {c["hero"]}; color: {c["hero_text"]}; border-radius: 22px; padding: 1.6rem 1.8rem;
  display: flex; flex-wrap: wrap; align-items: center; gap: 1.5rem 2.5rem;}}
.hero-text {{flex: 1 1 380px; min-width: 0;}}
.finding {{color: {c["hero_text"]}; font-size: var(--page-title); font-weight: 700; line-height: 1.15;
  letter-spacing: -.025em; margin: 0 0 .7rem; padding: 0; text-wrap: balance;}}
.finding span {{display: block;}}
.hero p {{color: {c["hero_muted"]}; font-size: var(--text); line-height: 1.55; margin: 0; max-width: 34em;}}
.hero p b {{color: {c["hero_text"]}; font-weight: 500;}}
.hero figure {{flex: 1 1 400px; min-width: 0; margin: 0;}}
.hero img {{display: block; width: 100%; height: auto;}}
.hero figcaption {{color: {c["hero_muted"]}; font-size: var(--small); line-height: 1.45; margin-top: .5rem;}}

/* Links in text stay underlined, because they are no longer green */
[data-testid="stMarkdownContainer"] a {{color: {c["link"]}; text-decoration: underline; text-decoration-color: {c["edge"]}; text-underline-offset: .2em;}}
[data-testid="stMain"] [data-testid="stMultiSelect"] [data-tag] {{background: {c["panel"]}; border: 1px solid {c["line"]}; color: {c["ink"]};}}
[data-testid="stMarkdownContainer"] a:hover {{text-decoration-color: currentColor;}}

/* Buttons. type="primary" is the main one, at most one in each block. type="tertiary" and page links read as links. */
[data-testid^="stBaseButton-"]:not(.st-key-top_bar *) p, [data-testid="stPopoverButton"]:not(.st-key-top_bar *) p,
[data-testid="stPageLink"]:not(.st-key-top_bar *, .st-key-menu *, .st-key-full_menu *) p {{font-size: var(--text);}}
[data-testid="stMain"] :is(input, textarea):not(.st-key-top_bar *) {{font-size: var(--text);}}
[data-testid="stMain"] :is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-secondary"]) p {{font-weight: 500;}}
[data-testid="stMain"] [data-testid="stBaseButton-secondary"], [data-testid="stPopoverButton"]:not(.st-key-top_bar *) {{border-color: {c["edge"]};}}
[data-testid="stMain"] [data-testid="stBaseButton-secondary"]:hover {{border-color: {c["accent"]}; background: {c["tint"]};}}
[data-testid="stMain"] [data-testid="stBaseButton-tertiary"], [data-testid="stPageLink"]:not(.st-key-top_bar *, .st-key-menu *, .st-key-full_menu *) :is(a, p) {{color: {c["link"]};}}
[data-testid="stMain"] [data-testid="stBaseButton-tertiary"] p, [data-testid="stPageLink"]:not(.st-key-top_bar *, .st-key-menu *, .st-key-full_menu *) p {{font-weight: 500; text-decoration: underline; text-decoration-color: {c["edge"]}; text-underline-offset: .2em;}}
[data-testid="stMain"] [data-testid="stBaseButton-tertiary"]:hover p, [data-testid="stPageLink"]:not(.st-key-top_bar *, .st-key-menu *, .st-key-full_menu *):hover p {{text-decoration-color: currentColor;}}

/* White on the bright green of dark mode is hard to read */
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {{color: {c["on_accent"]};}}

/* A finger that moves up or down over a drawing scrolls the page. See search_box/page.js too. */
.js-plotly-plot .plotly :is(.drag, .nsewdrag, svg) {{touch-action: pan-y !important;}}

/* The line under every page */
.st-key-footer {{align-items: center; padding-top: 1.5rem;}}

/* Neutral notice, so that warnings don't bring in a second color */
.notice {{background: {c["tint"]}; border-radius: 14px; padding: 1rem 1.2rem; line-height: 1.5;}}
.pixel {{position: absolute; width: 1px; height: 1px; opacity: 0;}}

[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p {{color: {c["muted"]}; font-size: var(--table);}}
[data-testid="stMetricValue"] {{font-size: var(--number); font-weight: 700; letter-spacing: -.02em;}}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{color: {c["muted"]}; font-size: var(--small); line-height: 1.5; opacity: 1;}}
[data-testid="stVerticalBlock"].st-key-kpis {{padding: .6rem 0;}}

/* Tabs as plain words with a line under the open one */
[data-testid="stTabs"] [role="tablist"] {{gap: 1.7rem; border-bottom: 1px solid {c["line"]};}}
[data-testid="stTab"] {{padding: .6rem 0 .7rem; height: auto; color: {c["muted"]};
  border-bottom: 2px solid transparent; margin-bottom: -1px;}}
[data-testid="stTab"] p {{font-size: var(--text); font-weight: 500;}}
[data-testid="stTab"][aria-selected="true"] {{color: {c["ink"]}; border-bottom-color: {c["accent"]};}}
[data-testid="stTabs"] :is(.react-aria-SelectionIndicator, [data-baseweb="tab-highlight"],
  [data-baseweb="tab-border"]) {{display: none;}}

/* With less room, one menu holds every page and the direct links go */
.st-key-top_bar > :has(> .st-key-all_pages) {{display: none;}}
@media (max-width: 1240px) {{
  .st-key-top_bar > :is(:has(> .st-key-main_pages), :has(> .st-key-more)) {{display: none;}}
  .st-key-top_bar > :has(> .st-key-all_pages) {{display: flex; margin-left: auto;}}
  .st-key-full_menu {{display: grid; grid-template-columns: repeat(3, auto); gap: 1.6rem;}}
  .st-key-full_menu > div {{gap: .1rem;}}
}}
/* On a phone the bar has two rows, the logo with the menu and then the search. search_box/page.js sets data-scrolled
   while someone reads on, and the first row then slides away until they scroll back up. */
@media (max-width: 640px) {{
  :root {{--bar-full: 6.7rem;}}
  :root[data-scrolled] {{--bar: 3.5rem;}}
  .block-container {{padding: calc(var(--bar-full) + .75rem) .75rem 3rem;}}
  [data-testid="stToolbar"] {{display: none;}} /* the theme follows the phone's own setting */
  .st-key-top_bar {{height: var(--bar-full); padding: .45rem .9rem .6rem; flex-wrap: wrap; align-content: space-between; gap: 0;
    transition: transform .2s;}}
  :root[data-scrolled] .st-key-top_bar {{transform: translateY(calc(var(--bar) - var(--bar-full)));}}
  .st-key-top_bar > :has(> .st-key-search) {{order: 3; flex: 0 0 100%;}}
  .st-key-top_bar > :has(> .st-key-country) {{margin-left: auto; margin-right: .4rem;}}
  .st-key-top_bar > :has(> .st-key-country) ~ :has(> .st-key-all_pages) {{margin-left: 0;}}
  /* The name, the country and the menu share one row, so on a small phone the name and the gaps shrink */
  .st-key-logo a {{gap: .35rem;}}
  .st-key-logo a::before {{width: 28px; height: 28px;}}
  .st-key-logo a p {{font-size: clamp(.95rem, 4.7vw, 1.35rem);}}
  .st-key-all_pages [data-testid="stPopoverButton"] {{padding: .4rem clamp(.4rem, 2.3vw, .9rem); min-height: 2.7rem;}}
  .st-key-all_pages [data-testid="stPopoverButton"] p {{font-size: var(--bar-text);}}
  /* The menu takes the screen under the first row */
  [data-testid="stPopoverBody"]:has(.st-key-full_menu) {{position: fixed !important; transform: none !important; inset: 3.4rem 0 0 0 !important;
    width: 100% !important; max-width: none !important; max-height: none !important; border-radius: 0; border-width: 1px 0 0; padding: 1rem .9rem 5rem;
    overflow-y: auto; background: {c["surface"]};}}
  .st-key-full_menu {{display: flex; flex-direction: column; gap: 1.1rem;}}
  .st-key-full_menu > div > div {{display: grid; grid-template-columns: 1fr 1fr; gap: .4rem;}}
  .st-key-full_menu [data-testid="stElementContainer"]:has(.menu-group) {{grid-column: 1 / -1;}}
  .st-key-full_menu a {{background: {c["stripe2"]}; padding: .55rem .5rem; gap: .4rem;}}
  .st-key-full_menu a p {{font-size: clamp(.86rem, 3.9vw, 1rem); font-weight: 500; white-space: nowrap;}}
  .st-key-full_menu :is([data-testid="stElementContainer"], [data-testid="stPageLink"]) {{height: auto; margin: 0;}}
  .menu-group {{margin-bottom: 0; padding: 0;}}
  /* A row of choices stays one row that slides sideways, and fingers get enough to hit */
  [data-testid="stButtonGroup"] [role="radiogroup"]:has([data-variant="segmented_control"]) {{flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none;}}
  [data-testid="stButtonGroup"] button[data-variant] {{flex: none; min-height: 2.6rem;}}
  /* The buttons of a table or drawing can't wait for a mouse on a phone, and would cover the words above */
  [data-testid="stElementToolbar"], .modebar-container {{display: none !important;}}
  [data-testid="stMarkdownContainer"] table {{display: block; overflow-x: auto;}}
  .st-key-kpis [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap;}}
  .st-key-kpis [data-testid="stColumn"] {{flex: 1 1 40%; min-width: 40%;}}
  [class*="st-key-block_"] {{padding: 1.1rem 1rem; border-radius: 14px;}}
  .words dl {{grid-template-columns: 1fr; gap: 0;}}
  .words dd {{margin-bottom: .7rem;}}
  .hero {{padding: 1.5rem 1.3rem; border-radius: 18px;}}
  [data-testid="stTabs"] [role="tablist"] {{gap: 1.2rem;}}
}}
@media (max-width: 359px) {{ /* the smallest phones: the country gives up some room too */
  .st-key-top_bar .st-key-country, .st-key-top_bar > :has(> .st-key-country) {{width: 5rem !important; min-width: 0;}}
  .st-key-top_bar .st-key-country * {{min-width: 0;}}
}}
</style>
"""

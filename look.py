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


# "BULLARROW" as outlines, so that no page has to load a font for one word. The letters are Outfit SemiBold's (SIL Open
# Font License), but the A is drawn without its bar, so that it repeats the arrowhead's shape.
LETTERS = (
    'M14.2 102V86.2H40.3Q47.2 86.2 51.1 81.9Q55 77.7 55 71.8Q55 67.9 53.3 64.6Q51.6 61.3 48.3 59.4Q45 57.5 40.3 57.5H14.2V41.8H38.1Q44.'
    '1 41.8 47.7 38.8Q51.4 35.9 51.4 29.9Q51.4 23.8 47.7 20.8Q44.1 17.8 38.1 17.8H14.2V2H40.4Q50.4 2 57.1 5.6Q63.9 9.3 67.3 15.2Q70.7 2'
    '1.1 70.7 28Q70.7 36.6 65.5 42.8Q60.3 48.9 50.4 51.9L51.2 45.7Q62.3 48.8 68.3 56Q74.4 63.2 74.4 73.3Q74.4 81.2 70.5 87.7Q66.6 94.2 '
    '59.1 98.1Q51.6 102 41 102ZM0 102V2H19.2V102ZM136.3 103.4Q124.5 103.4 115.3 98.2Q106.1 93 100.9 83.9Q95.6 74.8 95.6 63.3V2H114.9V63'
    '.9Q114.9 70.6 117.7 75.4Q120.5 80.2 125.4 82.9Q130.3 85.5 136.3 85.5Q142.4 85.5 147.1 82.9Q151.8 80.2 154.6 75.4Q157.3 70.6 157.3 '
    '64V2H176.8V63.5Q176.8 75 171.6 84Q166.3 93 157.3 98.2Q148.2 103.4 136.3 103.4ZM203 102V2H222.3V102ZM217.2 102V84.8H268.1V102ZM289.'
    '2 102V2H308.5V102ZM303.4 102V84.8H354.3V102ZM494.3 60.2V45.1H517.5Q524.6 45.1 528.5 41.5Q532.4 37.8 532.4 31.4Q532.4 25.6 528.5 21'
    '.7Q524.6 17.8 517.5 17.8H494.3V2H519.2Q528.9 2 536.2 5.8Q543.5 9.5 547.6 16.1Q551.6 22.6 551.6 31.2Q551.6 40 547.6 46.5Q543.5 52.9'
    ' 536.1 56.6Q528.7 60.2 518.9 60.2ZM480.1 102V2H499.4V102ZM534.7 102 501.7 58.8 519.5 53.2 558.2 102ZM590.5 60.2V45.1H613.7Q620.8 4'
    '5.1 624.7 41.5Q628.6 37.8 628.6 31.4Q628.6 25.6 624.7 21.7Q620.8 17.8 613.7 17.8H590.5V2H615.4Q625 2 632.4 5.8Q639.7 9.5 643.7 16.'
    '1Q647.8 22.6 647.8 31.2Q647.8 40 643.7 46.5Q639.7 52.9 632.3 56.6Q624.9 60.2 615.1 60.2ZM576.2 102V2H595.6V102ZM630.9 102 597.9 58'
    '.8 615.6 53.2 654.3 102ZM718.5 103.6Q707.5 103.6 698.1 99.6Q688.6 95.6 681.6 88.6Q674.5 81.5 670.6 72.1Q666.6 62.6 666.6 51.8Q666.'
    '6 41 670.5 31.7Q674.4 22.3 681.4 15.3Q688.5 8.3 697.9 4.3Q707.3 0.4 718.2 0.4Q729.3 0.4 738.7 4.3Q748.1 8.3 755.1 15.3Q762.2 22.3 '
    '766.1 31.7Q770.1 41.1 770.1 51.9Q770.1 62.7 766.1 72.1Q762.2 81.5 755.1 88.6Q748.1 95.6 738.8 99.6Q729.4 103.6 718.5 103.6ZM718.2 '
    '85.5Q727.9 85.5 735 81.2Q742.1 77 746.2 69.4Q750.2 61.9 750.2 51.8Q750.2 44.4 747.9 38.3Q745.7 32.2 741.4 27.7Q737.1 23.2 731.3 20'
    '.8Q725.5 18.4 718.2 18.4Q708.8 18.4 701.6 22.6Q694.5 26.8 690.4 34.3Q686.3 41.8 686.3 51.8Q686.3 59.3 688.7 65.6Q691 71.8 695.2 76'
    '.3Q699.4 80.7 705.3 83.1Q711.2 85.5 718.2 85.5ZM813.9 102 781.5 2H800.6L824.6 79H818.2L841.8 2H856.2L879.8 79H873.3L897.4 2H916.5L'
    '883.9 102H869.6L845.8 25.2H852.1L828.4 102Z'
)
OPEN_A = "M413.1 -4L464.2 102H443.2L413.1 39.6L383.0 102H362.0Z"
ARROW = "M-78 -8L-28 104L-78 78ZM-86 -8V78L-136 104Z"
ARROW_GREEN = "#12b76a"


def logo(c):
    """An arrowhead and the name. Small icons, such as the browser tab's, show only the arrowhead: tab_icon.png."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1056" height="118" viewBox="-136 -11 1056 118">'
        f'<path fill="{ARROW_GREEN}" d="{ARROW}"/><path fill="{c["ink"]}" d="{LETTERS}{OPEN_A}"/></svg>'
    )


def style(c):
    """The styles every page shares. A page's own styles live in its own file."""
    logo_url = "data:image/svg+xml;base64," + base64.b64encode(logo(c).encode()).decode()
    return f"""
<style>
:root {{--bar-full: 4rem; --bar: var(--bar-full);}} /* the height of the top bar, and what shows of it right now */
/* Text sizes, the only ones to use. Nothing goes below --small. All text is Inter, and only the logo, a drawing, is not. */
:root {{
  --page-title: 1.75rem;    /* 28px, bold: one per page */
  --number: 1.75rem;        /* the same: the one main number of a block, such as a price */
  --block-title: 1.125rem;  /* 18px, semi-bold (600): titles of blocks, and numbers that stand alone */
  --bar-text: .9375rem;     /* 15px, medium (500): the top bar and its menus */
  --text: .9375rem;         /* 15px: normal text, buttons, labels and boxes to type in */
  --table: .9375rem;        /* 15px, on phones too: tables, lists of numbers and the labels beside them */
  --small: .8125rem;        /* 13px: notes, dates, units and sources */
}}
@media (max-width: 640px) {{
  /* 16px for text, because an iPhone zooms in on a box with smaller text */
  :root {{--page-title: 1.625rem; --number: 1.625rem; --bar-text: 1rem; --text: 1rem;}}
}}
.block-container {{max-width: 1240px; padding: calc(var(--bar-full) + 1.4rem) 2.5rem 4rem;}}
/* Parts that show nothing in the page itself must not leave a gap */
[data-testid="stLayoutWrapper"]:is(:has(> .st-key-top_bar), :has(> [class*="st-key-browser-store"])) {{position: absolute;}}
h2, h3 {{letter-spacing: -.01em;}}

/* Text that sets no size of its own. Text inside buttons, labels and the like follows its part. */
[data-testid="stMain"] :is([data-testid="stMarkdown"] [data-testid="stMarkdownContainer"], [data-testid="stHtml"], [data-testid="stAlert"] p) {{font-size: var(--text);}}
.stApp :where([data-testid="stMain"] [data-testid="stHtml"]) :where(p, li, dl, dt, dd) {{font-size: inherit;}} /* weak, so that any class wins */

[data-testid="stMain"] strong {{font-weight: 500;}} /* bold is for titles and main numbers */
[data-testid="stMarkdownContainer"] th {{font-weight: 500;}}

/* Streamlit gives the names, choices and values of its controls a size of their own */
.stApp :is([data-testid="stWidgetLabel"], [data-testid="stRadioOption"], [data-testid="stCheckbox"], [data-testid="stSliderThumbValue"], [data-testid="stButtonGroup"]) p,
.stApp [data-testid="stMultiSelectTagsContainer"] span, [data-testid="stMain"] [data-testid="stSelectbox"] [data-baseweb="select"] *,
[data-testid="stSelectboxVirtualDropdown"] *, [data-testid="stTooltipContent"] * {{font-size: var(--text);}}
.st-key-country * {{font-size: var(--bar-text);}}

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
.st-key-logo a {{padding: 0; background: none;}}
.st-key-logo a::before {{content: ""; width: 154px; height: 21.8px; background: url("{logo_url}") center / contain no-repeat;}}
/* The logo shows the name, and the text stays for screen readers */
.st-key-logo a p {{position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);}}
.st-key-country {{width: 6.6rem;}}
.st-key-country [data-baseweb="select"] > div {{border-radius: 12px; font-weight: 500; cursor: pointer;}}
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
.page-title {{font-size: var(--page-title); font-weight: 700; letter-spacing: -.02em; line-height: 1.15;
  margin: 0 0 .45rem; padding: 0;}}
.page-lead {{color: {c["muted"]}; font-size: var(--text); line-height: 1.5; margin: 0; max-width: 46em;}}
.result-title {{font-size: var(--number); font-weight: 700; letter-spacing: -.02em; line-height: 1.2; margin-bottom: .4rem;}}

/* The dark panel: one per page at most, for the thing that page is about */
.hero {{background: {c["hero"]}; color: {c["hero_text"]}; border-radius: 22px; padding: 1.6rem 1.8rem;
  display: flex; flex-wrap: wrap; align-items: center; gap: 1.5rem 2.5rem;}}
.hero-text {{flex: 1 1 380px; min-width: 0;}}
.finding {{color: {c["hero_text"]}; font-size: var(--page-title); font-weight: 700; line-height: 1.15;
  letter-spacing: -.02em; margin: 0 0 .7rem; padding: 0; text-wrap: balance;}}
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
  .st-key-logo a::before {{width: clamp(92px, 52vw - 76px, 142px);}}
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
  .st-key-full_menu a p {{font-size: var(--table); font-weight: 500; line-height: 1.3;}}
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

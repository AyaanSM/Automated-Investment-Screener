"""The look every page shares: one accent color, the logo and the styles.

White, ink and gray carry the app, and green is the only highlight. The dark panel is the only large
dark area, and "glow" is the same green made readable on it.
"""

import base64
import html

LIGHT = {
    "accent": "#0b6b4f", "heat": "#0b6b4f", "zone": "rgba(11, 107, 79, 0.06)", "surface": "#ffffff",
    "panel": "#f3f5f4", "ink": "#202124", "muted": "#5f6670", "line": "#e3e6e8", "faded": "#c3c8cc",
    "hero": "#0a2b21", "tint": "#e9f4ef",
}
DARK = {
    "accent": "#4cc79b", "heat": "#1c7d5d", "zone": "rgba(76, 199, 155, 0.10)", "surface": "#16181a",
    "panel": "#212427", "ink": "#eceeee", "muted": "#a0a6ab", "line": "#34383b", "faded": "#5b6166",
    "hero": "#0f3529", "tint": "#1b2f28",
}
ON_HERO = {"glow": "#5fe0ad", "hero_text": "#ffffff", "hero_muted": "#b9cfc6", "herd": "#46695c"}


def colors(dark):
    return {**(DARK if dark else LIGHT), **ON_HERO}


def svg_image(svg, alt, size=""):
    """Wrap a drawing as an image, because Streamlit strips inline SVG from HTML."""
    data = base64.b64encode(svg.encode()).decode()
    return f'<img src="data:image/svg+xml;base64,{data}" alt="{html.escape(alt)}" {size}>'


def logo(c):
    """A small herd, and one dot that has left it. The styles add the name, in the app's own font."""
    herd = "".join(
        f'<circle cx="{x}" cy="{y}" r="3.4"/>' for x, y in ((6, 15), (14, 11), (6, 24), (14, 20), (14, 29), (22, 25))
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 36 36">'
        f'<g fill="{c["ink"]}">{herd}</g><circle cx="29" cy="8" r="5" fill="{c["accent"]}"/></svg>'
    )


def style(c, brand):
    """The styles every page shares. A page's own styles live in its own file."""
    return f"""
<style>
.block-container {{max-width: 1240px; padding: 5.6rem 2.5rem 5rem;}}
h1, h2, h3, .finding {{font-family: "Bricolage Grotesque", sans-serif;}}

/* One bar on every page: logo, pages, and a search that opens any stock */
[data-testid="stHeader"] {{background: {c["surface"]}; border-bottom: 1px solid {c["line"]};}}
[data-testid="stLogoLink"] {{display: flex; align-items: center; gap: .45rem;}}
/* On the home page the logo isn't a link, so the name hangs on its frame instead */
[data-testid="stHeaderLogoContainer"] {{display: flex; align-items: center; gap: .45rem;}}
:is([data-testid="stLogoLink"], [data-testid="stHeaderLogoContainer"]:not(:has([data-testid="stLogoLink"])))::after {{content: "{brand}"; font-family: "Bricolage Grotesque", sans-serif;
  font-size: 1.35rem; font-weight: 700; letter-spacing: -.03em; color: {c["ink"]};}}
[data-testid="stTopNav"] {{margin-left: 1rem;}}
.st-key-find_stock {{position: fixed; top: .62rem; right: 3.6rem; width: 230px; z-index: 1000000;}}

/* Titles */
.page-title {{font-size: clamp(1.9rem, 3vw, 2.4rem); font-weight: 700; letter-spacing: -.035em; line-height: 1.05;
  margin: 0 0 .45rem; padding: 0;}}
.page-lead {{color: {c["muted"]}; font-size: 1.05rem; line-height: 1.5; margin: 0; max-width: 40em;}}
.result-title {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.75rem; font-weight: 700;
  letter-spacing: -.03em; line-height: 1.15; margin-bottom: .4rem;}}

/* The dark panel: one per page at most, for the thing that page is about */
.hero {{background: {c["hero"]}; color: {c["hero_text"]}; border-radius: 22px; padding: 2.2rem 2.4rem;
  display: flex; flex-wrap: wrap; align-items: center; gap: 1.5rem 2.5rem;}}
.hero-text {{flex: 1 1 380px; min-width: 0;}}
.finding {{color: {c["hero_text"]}; font-size: clamp(1.9rem, 3.4vw, 2.7rem); font-weight: 700; line-height: 1.06;
  letter-spacing: -.035em; margin: 0 0 1rem; padding: 0; text-wrap: balance;}}
.finding span {{display: block;}}
.hero p {{color: {c["hero_muted"]}; font-size: 1.05rem; line-height: 1.55; margin: 0; max-width: 34em;}}
.hero p b {{color: {c["hero_text"]}; font-weight: 600;}}
.hero figure {{flex: 1 1 400px; min-width: 0; margin: 0;}}
.hero img {{display: block; width: 100%; height: auto;}}
.hero figcaption {{color: {c["hero_muted"]}; font-size: .85rem; line-height: 1.45; margin-top: .5rem;}}

[data-testid="stMarkdownContainer"] a {{color: {c["accent"]};}}

/* Neutral notice, so that warnings don't bring in a second color */
.notice {{background: {c["tint"]}; border-radius: 14px; padding: 1rem 1.2rem; line-height: 1.5;}}
.pixel {{position: absolute; width: 1px; height: 1px; opacity: 0;}}

[data-testid="stMetricLabel"] {{color: {c["muted"]};}}
[data-testid="stMetricValue"] {{font-family: "Bricolage Grotesque", sans-serif; font-size: 1.9rem;
  font-weight: 700; letter-spacing: -.02em;}}
[data-testid="stVerticalBlock"].st-key-kpis {{padding: 1.1rem 1.5rem;}}

/* Tabs as plain words with a line under the open one */
[data-testid="stTabs"] [role="tablist"] {{gap: 1.7rem; border-bottom: 1px solid {c["line"]};}}
[data-testid="stTab"] {{padding: .6rem 0 .7rem; height: auto; color: {c["muted"]};
  border-bottom: 2px solid transparent; margin-bottom: -1px;}}
[data-testid="stTab"] p {{font-size: 1rem; font-weight: 500;}}
[data-testid="stTab"][aria-selected="true"] {{color: {c["ink"]}; border-bottom-color: {c["accent"]};}}
[data-testid="stTab"][aria-selected="true"] p {{font-weight: 600;}}
[data-testid="stTabs"] :is(.react-aria-SelectionIndicator, [data-baseweb="tab-highlight"],
  [data-baseweb="tab-border"]) {{display: none;}}

@media (max-width: 900px) {{
  .st-key-find_stock {{width: min(200px, 44vw);}}
}}
@media (max-width: 640px) {{
  .block-container {{padding: 5rem 1.1rem 3rem;}}
  .st-key-kpis [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap;}}
  .st-key-kpis [data-testid="stColumn"] {{flex: 1 1 40%; min-width: 40%;}}
  .hero {{padding: 1.5rem 1.3rem; border-radius: 18px;}}
  [data-testid="stTabs"] [role="tablist"] {{gap: 1.2rem;}}
}}
</style>
"""

"""Finds a company's Wikipedia article and shortens its opening to a few sentences. No network and no Streamlit.

Wikipedia may be shown on any site, a paid one too, if the page names it, links to the article and keeps the same
license (CC BY-SA 4.0). Yahoo's descriptions can't be copied, because they are under copyright.

Limits: articles are written by volunteers and can be out of date, so sentences with yearly figures or rankings
are left out. A company without an article, or whose article can't be matched safely, gets no text.
"""

import difflib
import re

SHORTEST, LONGEST, ENOUGH = 40, 520, 260  # characters. Sentences are added until there is enough, and never past the longest. A shorter text says too little
MATCHES = 0.72  # how alike the names must be, from 0 to 1
ENDINGS = re.compile(
    r"\b(incorporated|inc|corporation|corp|company|co|companies|limited|ltd|llc|plc|lp|l\.p|nv|n\.v|sa|holdings?|group|the|class [a-c]|"
    r"common stock|trust|reit|international|technologies|technology|pharmaceuticals?|therapeutics|and)\b\.?", re.I)
BUSINESS = re.compile(
    r"\b(company|corporation|conglomerate|bank|banking|trust|firm|manufacturer|provider|retailer|insurer|utility|chain|airline|producer|operator|"
    r"maker|developer|business|partnership|brand|platform|supplier|distributor|broker|exchange|contractor|franchis\w+|subsidiary|enterprise|"
    r"organization|group|cooperative|restaurant|service|lender|publisher|railroad|railway|team|website|software)\b", re.I)
GONE = re.compile(r"^[^.]{0,160}?\b(was|were) (an?|the|one of)\b", re.I)
DATED = re.compile(
    r"\bas of\b|\bin (january|february|march|april|may|june|july|august|september|october|november|december)\b|\bin (its )?(fiscal )?(year )?20\d\d\b|"
    r"\b(fiscal|calendar) (year )?20\d\d|fortune (global )?\d|\brank(ed|s|ing)?\b|\b\d+(st|nd|rd|th)[- ]largest|market cap|revenues? (of|in excess)|"
    r"stock exchange|\bnyse\b|nasdaq|s&p 500|\blisted on|ticker|publicly traded|chapter 11|reorganization|\bfined?\b|agreed to|settle(d|ment)|expected to|year-end|announced|regulatory|component of|criticism|controvers|lawsuit|bankrupt|scandal|investigat", re.I)
SHORT = re.compile(r"(\b(Inc|Corp|Co|Bros|Ltd|L\.P|LP|No|U\.S|St|Mr|Ms|Dr|vs|N\.A|S\.A|N\.V|plc|Jr|Sr|e\.g|i\.e|est|c)|\b[A-Z])\.$")


def plain(name):
    """A company's name without its legal endings, for comparing."""
    name = re.sub(r"\([^)]*\)", " ", name.replace("’", "'").replace("_", " "))
    words = re.sub(r"[^\w&' ]", " ", name.lower()).split()
    core = ENDINGS.sub(" ", " ".join(words)).split()
    return " ".join(core or words)


def likeness(company, title):
    a, b = plain(company), plain(title)
    if a and a == b:
        return 1.0
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    shorter, longer = sorted((a.split(), b.split()), key=len)
    # Skyworks and Skyworks Solutions are one company. United and United Rentals are not, so one short word isn't enough.
    if shorter and longer[:len(shorter)] == shorter and len(" ".join(shorter)) >= 6:
        ratio = max(ratio, 0.8)
    return ratio


def fits(company, title, extract, known=False):
    """How well an article fits a company, or 0 if it shouldn't be used. known means that Wikidata links them."""
    opening = extract[:400]
    if not extract or "may refer to" in opening or GONE.match(extract) or not BUSINESS.search(opening):
        return 0
    score = max(likeness(company, title), 0.9 * (plain(company) in plain(opening) and len(plain(company)) > 4))
    # Without that link only the same name will do, because Apple is also a fruit and Chime also a bell.
    return score + known if score >= (0.55 if known else MATCHES + 0.2) else 0


def sentences(text):
    out, start = [], 0
    for match in re.finditer(r"[.!?][”\"']?(\s+)(?=[A-Z“\"0-9])", text):
        piece = text[start:match.end()].strip()
        if not SHORT.search(piece):
            out.append(piece)
            start = match.end()
    return [*out, text[start:].strip()]


def _without_asides(text):
    """Without brackets, which hold pronunciations, symbols and former names."""
    before = None
    while before != text:
        before, text = text, re.sub(r"\s*\([^()]*\)", "", text)
    return re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s+", " ", text)).replace(",,", ",").strip()


def shorten(extract):
    """The first sentences that say what the company is, without figures that go out of date."""
    found = []
    for sentence in sentences(_without_asides(extract)):
        if len(" ".join([*found, sentence])) > LONGEST:
            break
        if not sentence.endswith((".", "!", '"', "”")) or (DATED.search(sentence) and found):
            continue
        found.append(sentence)
        if len(" ".join(found)) >= ENOUGH:
            break
    text = re.sub(r"\b(publicly[- ]traded,? )?Fortune \d+,? ", "", " ".join(found)).replace(" a American", " an American")
    return text if len(text) >= SHORTEST else ""

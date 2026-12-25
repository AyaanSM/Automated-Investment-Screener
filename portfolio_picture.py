"""Turns the words read from a screenshot of a broker's page or app into purchases for the portfolio.

No Streamlit, no network and no file access, so Stage 2 can import it as is. picture_reader.py supplies the words.

    lots, problems, notes = read_pictures(pictures, names, prices, suffix)

Every broker lays its list out differently, so nothing here knows a broker by name:
1. Tickers and company names we cover mark the holdings, and the empty space between them divides the picture into
   one block for each.
2. In a block, a number gets its meaning from the column heading above it, or from words beside it ("12 shares").
3. What is still missing follows from quantity x price = value, which also checks what was read.

Limits: a reader can mistake a digit, so nothing is saved before the visitor has checked it. A quantity that can't be
found is left empty and never guessed. One worked out from our own latest price, because the picture shows only a
value, is named in the notes. Numbers are read in the US and the Indian style, 1,234,567.89 and 12,34,567.89.
"""

import math
import re
from collections import namedtuple

import portfolio_book as book

Word = namedtuple("Word", "text left top right bottom sure")

CLOSE = 0.012  # quantity x price may differ this much from the value shown, because prices are rounded
NEAR_PRICE = 0.25  # a picture can be weeks old, so its price may differ this much from ours
MOST_SHOWN = 6

_HEADINGS = {
    **book.COLUMNS,
    "shares": (*book.COLUMNS["shares"], "sharesowned", "noofshares", "holding", "pos"),
    "cost": (*book.COLUMNS["cost"], "avgcostshare", "averagecostshare", "avgpricepaid", "avg", "avgcostpershare", "averagepricepaid", "unitprice"),
    "value": ("marketvalue", "mktvalue", "mktval", "currentvalue", "totalvalue", "value", "equity", "marketval", "currentbalance", "balance", "amount"),
}
_EITHER_COST = {"cost", "costbasis"}  # headings that some brokers use for one share and others for all of them
_NUMBER = re.compile(r"[~≈]?[+\-(]*[$₹]?[+-]?(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)?(?:\.\d+)?%?\)?")
_AMOUNT = r"[$₹]?((?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)(?:\.\d+)?|\.\d+)"
_SHARES = (
    re.compile(_AMOUNT + r"\s*(?:shares?|shrs?|shs?|units?|qty)\b", re.I), re.compile(r"\b(?:qty|quantity|shares|units)\b[\s:.]*" + _AMOUNT + r"(?!\S*%)", re.I),
)
_AT = re.compile(_AMOUNT + r"\s*(?:@|\bat\b|x|×)\s*" + _AMOUNT, re.I)
_COST = re.compile(r"\b(?:avg|average|cost|paid|bought at)\b[^\d$%]{0,24}" + _AMOUNT, re.I)
_BEFORE_COST = re.compile(r"(?:^|\s)" + _AMOUNT + r"\s*[^\w\s$₹%]{0,3}\s*\b(?:avg|average)\b", re.I)  # "25 • AVG 100.50"
_LATEST = re.compile(r"\b(?:ltp|cmp|last price|market price)\b[^\d%]{0,4}" + _AMOUNT, re.I)
_GLUED = re.compile(r"([$₹]?[\d,]*\d\.\d+)(\([+-]?[\d.]+%\))")  # a price and its change, read as one word
_INDIAN = re.compile(r"\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?|\d{1,2},\d{2},\d{3}(?:\.\d+)?")
_LABELS = {"INVESTED", "TOTAL", "CASH", "HOME", "STOCKS", "ETFS", "FUNDS", "OPTIONS", "CRYPTO", "VALUE", "PRICE", "SHARES", "QTY", "AVG", "LTP"}
_OPTION = re.compile(r"\b(?:call|put|calls|puts)\b|\d{1,2}/\d{1,2}(?:/\d{2,4})?\s+\$?[\d.]+\s*[CP]\b", re.I)
_SUMMARY = re.compile(r"\b(?:total|subtotal|stocks|etfs|funds|equities|account|options|crypto)\b", re.I)
_ENDINGS = {"inc", "corp", "corporation", "co", "company", "ltd", "plc", "incorporated", "limited", "the", "com", "nv", "sa", "ag", "group", "holdings"}
_ALIKE = str.maketrans("0158|!", "OISBII")


class NothingFound(ValueError):
    """No holdings in the pictures. The message is written for the visitor."""


# ---------------------------------------------------------------- numbers and names

def _number(word):
    """(value, signed, percent), or None if the word isn't a number."""
    text = word.text.strip("*;:•·").rstrip("+=-").replace("\u2212", "-").replace("\u2013", "-")
    if not re.search(r"\d", text) or not _NUMBER.fullmatch(text):
        return None
    signed = text.lstrip("~≈$₹")[:1] in ("+", "-", "(")
    return float(re.sub(r"[^\d.]", "", text)), signed, "%" in text


def _plain(text):
    words = re.sub(r"[^a-z0-9& ]", "", text.lower().replace("-", " ").replace("/", " ")).split()
    while len(words) > 1 and words[-1] in _ENDINGS:
        words.pop()
    return tuple(words[1:] if len(words) > 1 and words[0] == "the" else words)


class _Names:
    """Finds the ticker that a piece of text stands for."""

    def __init__(self, names, suffix=""):
        self.names, self.suffix, self.whole, self.starts = names, suffix, {}, {}
        for ticker, name in names.items():
            words = _plain(str(name))
            self.whole.setdefault(words, set()).add(ticker)
            for count in range(2, len(words)):
                self.starts.setdefault(words[:count], set()).add(ticker)

    def ticker(self, text):
        """A ticker we cover, allowing for the letters and digits that readers mix up."""
        text = text.strip("*.,:;()[]®™").replace("\u2212", "-")
        tries = [text]
        capitals = len(re.findall("[A-Z]", text))
        if not capitals or text[-1].islower() and (capitals < 2 or text[-1] != "l"):
            return None
        if re.fullmatch("[A-Zcklopsuvwxz.-]{2,6}", text):  # "UsB" and "vZ", where the small letters only look like that
            tries.append(text.replace("l", "I").upper())
        if text[0].islower() and text[1:2] == text[0].upper():  # "vVOO"
            tries.append(text[1:])
        for written in tries:
            for spelled in (written, written.translate(_ALIKE)):
                ticker = book.clean_ticker(spelled) if spelled == spelled.upper() and re.search("[A-Z]", spelled) else None
                if self.suffix and spelled + self.suffix in self.names:
                    return spelled + self.suffix
                if ticker in self.names:
                    return ticker
        return None

    def company(self, text):
        """The one company or fund that has this name, or whose longer name starts with it."""
        words = _plain(text)
        if not words or len("".join(words)) < 3:
            return None
        for found in (self.whole.get(words), self.starts.get(words)):
            if found and len(found) == 1:
                return next(iter(found))
        return None

    def misread(self, text):
        """A ticker from letters that can only be a mistake: Cl for CI and JN) for JNJ. For a row that is sure to be a holding."""
        text = text.replace("l", "I").replace(")", "J").replace("]", "J")
        return self.ticker(text.upper() if re.fullmatch("[A-Z][A-Zckopsuvwxz.-]{1,5}", text) else text) if len(text) <= 6 else None

    def company_like(self, text):
        """The one company whose name starts with a longer word of the text, such as Occidental."""
        for word in re.findall(r"[A-Za-z]{6,}", text):
            found = [ticker for words, tickers in self.whole.items() if words[:1] == (word.lower(),) for ticker in tickers]
            if len(found) == 1:
                return found[0]
        return None


# ---------------------------------------------------------------- the layout

def _middle(word):
    return (word.top + word.bottom) / 2


def _median(values, default=0.0):
    values = sorted(values)
    return values[len(values) // 2] if values else default


def _lines(words, height, slack=0.55):
    """The words as lines of text, each from left to right."""
    lines = []
    for word in sorted(words, key=_middle):
        if lines and _middle(word) - _median([_middle(other) for other in lines[-1]]) < slack * height:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda word: word.left) for line in lines]


def _pieces(line, height):
    """Splits a line where the gap is wider than a space."""
    pieces = [[line[0]]]
    for word in line[1:]:
        if word.left - pieces[-1][-1].right > 0.9 * height:
            pieces.append([])
        pieces[-1].append(word)
    return pieces


def _text(words):
    return " ".join(word.text for word in words)


def _heading(words):
    """The fields that a column heading names, from top to bottom, with the spelling that matched."""
    parts = [re.sub(r"[^a-z]", "", _text(words).lower())]
    if "/" in _text(words):
        parts += [re.sub(r"[^a-z]", "", part.lower()) for part in _text(words).split("/")]
    fields = [next(((field, part) for field, options in _HEADINGS.items() if part in options), None) for part in parts]
    return [fields[0]] if fields[0] else [field or ("", "") for field in fields[1:]] if any(fields[1:]) else []


def _find_columns(words, height):
    """(columns, bottom of the headings). A column is (left, right, fields). Headings can take two or three lines."""
    best = ([], 0.0)
    for line in _lines(words, height):
        if not any(re.search(r"symbol|ticker|qty|quantity|shares|name|position", word.text, re.I) for word in line):
            continue
        middle = _median([_middle(word) for word in line])
        band = [word for word in words if abs(_middle(word) - middle) < 1.7 * height and not re.search(r"\d", word.text)]
        columns = []
        for word in sorted(band, key=lambda word: word.left):
            if columns and word.left - max(other.right for other in columns[-1]) < 0.75 * height:
                columns[-1].append(word)
            else:
                columns.append([word])
        found = []
        for column in columns:
            fields = _heading([word for row in _lines(column, height) for word in row])
            if fields:
                found.append((min(word.left for word in column), max(word.right for word in column), fields))
        names = {field for *_, fields in found for field, _ in fields}
        if len(names) >= 3 and names & {"shares", "value"} and len(found) > len(best[0]):
            best = found, max(word.bottom for word in band)
    return best


def _marks(words, height, find):
    """Every ticker and company name we cover, as (word, ticker, whether it is a ticker)."""
    symbols, companies = [], []
    for line in _lines(words, height, 0.35):  # a small name can stand close below its ticker
        for piece in _pieces(line, height):
            text = [word for word in piece if not _number(word) or word is piece[0]]
            for count in range(len(piece), 0, -1):
                if company := find.company(_text(piece[:count])):
                    companies.append((piece[0], company, False))
                    break
            if ticker := find.ticker(piece[0].text):
                symbols.append((piece[0], ticker, True))
            elif len(text) > 1 and re.fullmatch(r"\(.+\)", text[-1].text) and (ticker := find.ticker(text[-1].text)):  # "Apple (AAPL)"
                companies.append((piece[0], ticker, False))
    # Tickers stand below each other. A lone letter elsewhere is a logo or part of a small chart.
    groups = [[mark for mark in symbols if abs(mark[0].left - left) < 1.2 * height] for left in {mark[0].left for mark in symbols}]
    symbols = max(groups, key=lambda group: (len({ticker for _, ticker, _ in group}), len(group)), default=[])
    return symbols + companies


def _spans(words):
    """The heights that hold any text, joined where they touch."""
    spans = []
    for word in sorted(words, key=lambda word: word.top):
        if spans and word.top <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], word.bottom)
        else:
            spans.append([word.top, word.bottom])
    return spans


def _blocks(words, marks, height):
    """One group of words for each holding, divided at the empty space between neighbors."""
    # Small charts are often read as stray letters, which would fill the space between two rows
    left = [word.left for word, *_ in marks]
    spans = _spans([word for word in words if _number(word) or any(abs(word.left - other) < 1.2 * height for other in left)])
    gaps = [(below[0] - above[1], (below[0] + above[1]) / 2) for above, below in zip(spans, spans[1:])]
    marks = sorted(marks, key=lambda mark: _middle(mark[0]))
    between = []
    for above, below in zip(marks, marks[1:]):
        if above[1] != below[1]:
            inside = [gap for gap, at in gaps if _middle(above[0]) < at < _middle(below[0])]
            if inside:
                between.append(max(inside))
    # The usual gap sets the measure. A smaller one is found when two marks in one holding disagree.
    enough = 0.7 * _median(between, 1.4 * height)
    edges = [at for gap, at in gaps if gap >= enough]
    blocks = [[] for _ in range(len(edges) + 1)]
    for word in words:
        blocks[sum(_middle(word) > edge for edge in edges)].append(word)
    return [block for block in blocks if block]


# ---------------------------------------------------------------- one holding

def _by_heading(block, columns, height):
    """Maps a field to (word, heading) for the numbers that stand under a known heading."""
    under = {}
    for word in block:
        if not re.search(r"\d", word.text):
            continue
        apart = [max(left - word.right, word.left - right, 0) for left, right, _ in columns]
        nearest = min(range(len(columns)), key=lambda at: (apart[at], abs(sum(columns[at][:2]) - word.left - word.right)))
        if apart[nearest] < 1.5 * height:
            under.setdefault(nearest, []).append(word)
    found = {}
    for at, words in under.items():
        fields = columns[at][2]
        words.sort(key=_middle)
        if len(fields) > 1 and len(words) < len(fields):
            if any(field == "value" for field, _ in fields):
                found["value or not"] = (words[0], "")
            continue  # one of two stacked numbers is missing, and it isn't known which
        if len(fields) > 1:
            words = [*words[:len(fields) - 1], words[-1]]  # a number that was read in two parts adds one too many
        for (field, heading), word in zip(fields, words):
            if field:
                found.setdefault(field, (word, heading))
    return found


def _amount(text):
    return float(text.replace(",", ""))


def _whole(shares, price):
    """3.0002 shares is 3, when the value and price are only known to the cent."""
    return float(round(shares)) if round(shares) and abs(shares - round(shares)) <= 0.006 * (1 + shares) / price else round(shares, 4)


def _each(total, shares):
    """The cost of one share, in whole cents if that gives the same total."""
    cents = round(total / shares, 2)
    return cents if abs(cents * shares - total) <= 0.011 else round(total / shares, 4)


def _same(one, other, within=CLOSE):
    return abs(one - other) <= within * max(abs(one), abs(other))


def _read_block(block, columns, height, ours):
    """What the picture says about one holding, as a dict with shares, cost, date and how the quantity was found.

    ours is our own latest price or None.
    """
    lines = _lines(block, height)
    text = "\n".join(_text(line) for line in lines)
    known = _by_heading(block, columns, height) if columns else {}
    number = lambda field: _number(known[field][0]) if field in known else None
    out = {"shares": None, "cost": None, "date": book.read_date(known["date"][0].text) if "date" in known else None, "how": None, "short": False, "either": None, "price": None}

    if read := number("shares"):
        out["shares"], out["short"] = read[0], known["shares"][0].text.lstrip()[:1] in ("-", "(", "\u2212", "\u2013")
    for style in _SHARES:
        if not out["shares"] and (match := style.search(text)):
            out["shares"] = _amount(match[1])
    if match := _AT.search(text):
        out["shares"] = out["shares"] or _amount(match[1])
        if _same(out["shares"], _amount(match[1])) and not (ours and _same(_amount(match[2]), ours, 0.03)):
            out["cost"] = _amount(match[2])
    if read := number("cost"):
        out["cost"] = read[0]
    elif not columns and (match := _COST.search(text)):
        out["cost"] = _amount(match[1])

    spare = [read[0] for word in block if (read := _number(word)) and not read[1] and not read[2] and read[0]]
    for used in (out["shares"], out["cost"]):
        if used in spare:
            spare.remove(used)
    price, value = number("price"), number("value")
    price, value = price and price[0], value and value[0]
    if not price and (match := _LATEST.search(text)):
        price = _amount(match[1])
    if not out["shares"] and out["cost"]:
        # Quantity x cost = what was invested
        others = [other for other in spare if other != price]
        out["shares"] = next((one for one in others for two in others if one != two and _same(one * out["cost"], two)), None)
        if not out["shares"] and (match := _BEFORE_COST.search(text)):
            out["shares"], out["how"] = _amount(match[1]), "check"
        if out["shares"] in spare:
            spare.remove(out["shares"])
    out["price"] = price
    if not price and ours:
        # The day's gain can lose its sign and look like a price. It is a percentage of the value that is shown too.
        shares_of = [read[0] / 100 for word in block if (read := _number(word)) and read[2] and read[0]]
        gains = [other for other in spare for whole in spare if any(_same(whole * part, other, 0.03) for part in shares_of)]
        near = [other for other in spare if _same(other, ours, NEAR_PRICE) and other not in gains]
        price = min(near, key=lambda other: abs(other - ours), default=None)
    paired = bool(price)
    price = price or ours
    total = number("total_cost")
    sure = bool(out["shares"] and out["cost"] and total and _same(out["shares"] * out["cost"], total[0]))  # cost x quantity adds up

    if price and not value and not out["shares"] and (read := number("value or not")):
        times = read[0] / price
        value = read[0] if times > 0.99 and _whole(times, price) == round(times) else None
    if price:
        if not value and out["shares"]:
            value = next((other for other in spare if _same(other, out["shares"] * price)), None)
        elif not value:
            pairs = [(one, two) for one in spare for two in spare if one != two and price not in (one, two) and _same(one * price, two)]
            if pairs:
                out["shares"], value = pairs[0]
            else:
                dollars = [
                    read[0] for word in block if "$" in word.text and (read := _number(word)) and not read[1] and not read[2] and read[0] not in (price, out["cost"])
                ]
                value = max(dollars, default=None)
        if value and not out["shares"]:
            out["shares"], out["how"] = _whole(value / price, price), None if paired else "worked out"
        elif value and paired and not sure and not _same(out["shares"] * price, value, 0.02):
            real = value / price
            # The reader can miss a decimal point
            slips = [out["shares"] / 10 ** power for power in range(1, 7)] if out["shares"] >= 10 and out["shares"] == round(out["shares"]) and ours and _same(price, ours, NEAR_PRICE) else []
            fixed = next((slip for slip in slips if _same(slip, real)), None)
            out["shares"], out["how"] = fixed or out["shares"], "check"

    if out["shares"] and total and not out["cost"]:
        out["cost"] = _each(total[0], out["shares"])
    heading = next((known[field][1] for field in ("cost", "total_cost") if field in known), None)
    if out["shares"] and price and heading in _EITHER_COST:
        if written := _number(known["cost" if "cost" in known else "total_cost"][0]):
            out["either"] = written[0], _each(written[0], out["shares"]), price
    return out


def _pick(marks, block, prices):
    """The ticker of a block whose ticker and company name disagree: the one whose price is in the block, then the name."""
    tickers = list(dict.fromkeys(ticker for _, ticker, symbol in sorted(marks, key=lambda mark: mark[2])))
    if len(tickers) == 1:
        return tickers[0]
    numbers = [read[0] for word in block if (read := _number(word)) and not read[1] and not read[2]]
    fits = [ticker for ticker in tickers if prices.get(ticker) and any(_same(number, prices[ticker], NEAR_PRICE) for number in numbers)]
    return (fits or tickers)[0]


def _unglued(words):
    out = []
    for word in words:
        if match := _GLUED.fullmatch(word.text):
            middle = word.left + (word.right - word.left) * len(match[1]) / len(word.text)
            out += [word._replace(text=match[1], right=middle), word._replace(text=match[2], left=middle)]
        else:
            out.append(word)
    return out


def _settle_costs(found):
    """A column named only "Cost" holds the cost of one share or of all of them. Over all rows, the truth is closer to the prices."""
    unsure = [read for _, read in found if read["either"] and all(read["either"])]
    far = [sum(abs(math.log(read["either"][way] / read["either"][2])) for read in unsure) for way in (0, 1)]
    for read in unsure:
        read["cost"] = read["either"][far[1] < far[0]]


def _stranger(block, edge, height, repeated):
    """The ticker of a row that looks like the others but isn't in our data. A word that many rows share is a label."""
    for word in block:
        text = word.text.rstrip("*")
        if abs(word.left - edge) < 1.2 * height and re.fullmatch(r"[A-Z][A-Z0-9.&-]{1,11}|Cash", text) and text not in repeated:
            return word
    return None


def _read_picture(words, find, prices):
    """(holdings, left out) of one picture. holdings are (ticker, what _read_block found)."""
    words = _unglued([Word(*word) for word in words])
    words = [word for word in words if word.sure >= 20 and word.right > word.left and word.bottom > word.top]
    height = _median([word.bottom - word.top for word in words], 1.0) * 1.25  # a line, with room for letters that hang below it
    columns, top = _find_columns(words, height)
    body = [word for word in words if _middle(word) > top] if columns else words
    marks = _marks(body, height, find)
    if not marks:
        return [], []
    symbols = [word.left for word, _, symbol in marks if symbol] or [word.left for word, *_ in marks]
    edge, first = _median(symbols), min(_middle(word) for word, *_ in marks)
    middles = sorted(_middle(word) for word, *_ in marks)
    last = middles[-1]
    row = _median([below - above for above, below in zip(middles, middles[1:]) if below - above > height], 3 * height)
    written = [word.text for word in body]
    repeated = _LABELS - {"CASH"} | {text for text in set(written) if text.isupper() and written.count(text) > 2}
    found, left_out, above = [], [], None
    for block in _blocks(body, marks, height):
        own = [mark for mark in marks if mark[0] in block]
        text = _text([word for line in _lines(block, height) for word in line])
        if not own:
            # A row that looks like the others and has a ticker of its own is a holding we don't know
            stranger = _stranger(block, edge, height, repeated)
            read = _read_block(block, columns, height, None) if stranger else None
            whole = read and read["shares"] and read["price"] and not read["short"] and not _OPTION.search(text)
            if whole and not (find.misread(stranger.text) or find.company_like(text)) and stranger.text.lower() != "cash":
                above = stranger.text.rstrip("*")
                found.append((above, {**read, "custom": True}))
                continue
            if stranger and not find.company_like(text) and _middle(stranger) > first and any(_number(word) for word in block):
                cash = stranger.text.lower() == "cash"
                left_out.append((stranger.text, "you can add it under Custom holdings" if cash else "not in our data"))
                continue
            middle = _median([_middle(word) for word in block])
            dollars = any("$" in word.text and abs(other.left - edge) < 1.2 * height for word in block for other in block if other is not word)
            listed = first < middle < last or first - 1.5 * row < middle < last + 1.5 * row and (
                columns or any(style.search(text) for style in _SHARES) or middle > last and dollars
            )
            if not listed or not any(_number(word) for word in block) or _SUMMARY.search(text):
                continue
            # A row of the list whose ticker was misread. Its name may still tell, on a second and more generous look.
            named = [word for line in _lines(block, height) for word in line if word.left > edge - 1.2 * height and re.search("[A-Za-z]{2}", word.text)]
            ticker = find.misread(named[0].text) or find.company_like(_text(named)) if named else None
            if not ticker:
                place = f"the row below {above}" if above else "the first row"
                left_out.append((named[0].text if named and abs(named[0].left - edge) < 1.2 * height else place, "we couldn't tell which stock this is"))
                continue
        else:
            ticker = _pick(own, block, prices)
        above = ticker
        if _OPTION.search(text):
            left_out.append((ticker, "an option, which isn't supported"))
            continue
        read = _read_block(block, columns, height, prices.get(ticker))
        if read["short"]:
            left_out.append((ticker, "a short position, which isn't supported"))
        elif read["shares"] or len({mark[1] for mark in marks}) > 1:
            found.append((ticker, read))
    _settle_costs(found)
    return found, left_out


# ---------------------------------------------------------------- all pictures

def _listed(tickers):
    tickers = list(dict.fromkeys(tickers))
    more = len(tickers) - MOST_SHOWN
    return ", ".join(tickers[:MOST_SHOWN]) + (f" and {more} more" if more > 0 else "")


def _is_indian(pictures):
    text = [word[0] for words in pictures for word in words]
    return sum(bool(_INDIAN.fullmatch(word.lstrip("+-₹("))) for word in text) >= 2 or bool({"NIFTY", "SENSEX"} & set(text))


def read_pictures(pictures, names, prices, suffix=""):
    """(lots, problems, notes), like portfolio_book.read_csv, but a lot's shares are None where none could be read.

    pictures holds the words of each picture as (text, left, top, right, bottom, confidence). names maps every known
    ticker to its name, and prices to its latest price. suffix is what our tickers end in and pictures leave out, such as
    .NS for India. A holding that isn't in our data becomes a custom one if the picture shows its price. Raises NothingFound
    if there are no holdings.
    """
    if not suffix and _is_indian(pictures):  # some tickers mean another company in the USA, and rupees aren't dollars
        raise NothingFound("This looks like an Indian portfolio. We only cover stocks and funds listed in the USA, so we can't add it.")
    find = _Names(names, suffix)
    prices = {ticker: float(price) for ticker, price in prices.items() if price and price > 0}
    found, problems, before = [], [], []
    for words in pictures:
        holdings, left_out = _read_picture(words, find, prices)
        # Pictures of one long list overlap, so what an earlier one showed isn't counted twice
        new = [(ticker, read) for ticker, read in holdings if (ticker, read["shares"]) not in before]
        before += [(ticker, read["shares"]) for ticker, read in holdings]
        found += new
        problems += [problem for problem in left_out if problem not in problems]
    counted = {ticker for ticker, read in found if read["shares"]}
    # A row cut off at the edge of one picture is often whole in the next
    found = [(ticker, read) for at, (ticker, read) in enumerate(found) if read["shares"] or ticker not in {*counted, *(other for other, _ in found[:at])}]
    if not found and not problems:
        raise NothingFound(
            "We couldn't find any holdings in this picture. It should show your list of holdings, with tickers or company names and the number of shares."
        )
    lots = []
    for ticker, read in found:
        lot = {"ticker": ticker, "shares": book.amount(read["shares"]), "cost": book.amount(read["cost"]), "date": read["date"]}
        lots.append({**lot, "price": read["price"], "name": ticker, "kind": "Stock"} if read.get("custom") else lot)
    short = lambda ticker: ticker.removesuffix(suffix) if suffix else ticker
    problems = [(short(what), reason) for what, reason in problems]
    found = [(short(ticker), read) for ticker, read in found]
    notes = []
    if custom := [ticker for ticker, read in found if read.get("custom")]:
        notes.append(
            f"We have no prices for {_listed(custom)}, so {'it' if len(custom) == 1 else 'they'} will be added as custom, at the price in your picture. "
            "That price won't update by itself. If a ticker was misread, remove the line and add the right one."
        )
    if empty := [ticker for ticker, read in found if not read["shares"]]:
        notes.append(f"We couldn't read how many shares you have of {_listed(empty)}. You can type that in the next step.")
    if odd := [ticker for ticker, read in found if read["how"] == "check"]:
        notes.append(f"Check the quantity of {_listed(odd)}. The numbers in your picture don't add up.")
    if guessed := [ticker for ticker, read in found if read["how"] == "worked out"]:
        notes.append(f"Your picture shows no quantity for {_listed(guessed)}, so we worked it out from the value and our latest price. It can be slightly off.")
    if len(lots) > book.MOST_LOTS:
        notes.append(f"Only the first {book.MOST_LOTS} lines were kept, and {len(lots) - book.MOST_LOTS} more were left out.")
    return lots[:book.MOST_LOTS], problems, notes

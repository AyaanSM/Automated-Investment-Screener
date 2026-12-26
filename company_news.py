"""Picks the headlines that are about a company. No Streamlit and no network, except read_remote().

The headlines come from the GDELT Project (gdeltproject.org), which lists news articles from around the world
every 15 minutes and lets anyone use the list, on a paid site too, as long as it is credited with a link. Only
the headline, the publisher and a link are shown, never the article. fetch_news.py collects them.

A headline counts when it names the company and comes from a publisher in OUTLETS. Those are news sites only. Sites that
sell stock research or stock picks, such as Motley Fool, Seeking Alpha, Morningstar and Yahoo Finance, compete with this
one, so they stay out. So does AOL, which republishes their articles. Names that are also everyday
words, such as Target or Gap, need a word about business right next to them.

Limits: some large publishers (Reuters, Bloomberg, the Wall Street Journal) keep their articles out of GDELT. BNN Bloomberg,
Bloomberg's Canadian news channel, is in it, and newspapers such as The Star and The Business Times print stories from
Reuters, Bloomberg and AP.
Small companies are often not in the news for weeks. Headlines are picked by rules, so now and then one is only
loosely about the company, and none of them is a reason for a price move.
"""

import gzip
import json
import re
import time
import urllib.request
from pathlib import Path

LOCAL_FILE = Path(__file__).resolve().parent / "data" / "company_news.json.gz"
REMOTE_FILE = "https://github.com/AyaanSM/Automated-Investment-Screener/releases/download/market-data/company_news.json.gz"
TIMEOUT = 6
SHOWN = 5  # headlines on a stock's page
KEPT = 20  # headlines saved for each stock, so that newer ones can replace them
DAYS = 45  # older headlines are dropped
PER_OUTLET = 2  # of the headlines shown
MAX_SHARE = 0.4  # of a list about many stocks can come from one publisher
SAME = 0.75  # share of the shorter headline's words found in the other one
ALIKE, SHARED = 0.55, 4  # a smaller share is enough when this many words are the same, such as "Dutch court bans Meta glasses"
COMMON = set("the and for with from that this its are was has have how why what who will can after over into amid says say said new now more than not but you your they their his her about could may".split())
PRESS_RELEASES = "PR Newswire"

BUSINESS = {  # publishers that mostly write about companies
    "cnbc.com": "CNBC", "forbes.com": "Forbes", "fortune.com": "Fortune", "businessinsider.com": "Business Insider",
    "prnewswire.com": PRESS_RELEASES, "rttnews.com": "RTTNews",
    "foxbusiness.com": "Fox Business", "financialpost.com": "Financial Post",
    "kiplinger.com": "Kiplinger", "techcrunch.com": "TechCrunch", "siliconangle.com": "SiliconANGLE", "crn.com": "CRN", "theregister.com": "The Register",
    "retaildive.com": "Retail Dive", "biopharmadive.com": "BioPharma Dive", "utilitydive.com": "Utility Dive", "constructiondive.com": "Construction Dive",
    "healthcaredive.com": "Healthcare Dive", "statnews.com": "STAT", "medcitynews.com": "MedCity News", "oilprice.com": "Oilprice.com",
    "worldoil.com": "World Oil", "rigzone.com": "Rigzone", "mining.com": "Mining.com", "flightglobal.com": "FlightGlobal",
    "breakingdefense.com": "Breaking Defense", "defensenews.com": "Defense News", "cruiseindustrynews.com": "Cruise Industry News",
    "adweek.com": "Adweek", "housingwire.com": "HousingWire", "datacenterknowledge.com": "Data Center Knowledge", "pymnts.com": "PYMNTS",
    "americanbanker.com": "American Banker", "insurancejournal.com": "Insurance Journal", "nrn.com": "Nation's Restaurant News",
    "supermarketnews.com": "Supermarket News", "powermag.com": "POWER", "infoworld.com": "InfoWorld", "computerworld.com": "Computerworld",
    "siliconvalley.com": "SiliconValley.com", "bnnbloomberg.ca": "BNN Bloomberg", "businesstimes.com.sg": "The Business Times",
    "afr.com": "Australian Financial Review", "nikkei.com": "Nikkei Asia",
    "digitimes.com": "DIGITIMES", "law360.com": "Law360", "wwd.com": "WWD", "thewrap.com": "TheWrap", "tvnewscheck.com": "TVNewsCheck", "telecompaper.com": "Telecompaper",
    "investmentnews.com": "InvestmentNews", "commercialobserver.com": "Commercial Observer", "insurancebusinessmag.com": "Insurance Business", "esmmagazine.com": "ESM Magazine",
    "hellenicshippingnews.com": "Hellenic Shipping News", "dealstreetasia.com": "DealStreetAsia", "insideindianabusiness.com": "Inside INdiana Business",
    "barrons.com": "Barron's", "wsj.com": "Wall Street Journal", "reuters.com": "Reuters", "bloomberg.com": "Bloomberg", "ft.com": "Financial Times",
}
GENERAL = {  # publishers that write about everything, or mostly about another country
    "business-standard.com": "Business Standard", "livemint.com": "Mint",
    "foxnews.com": "Fox News", "nbcnews.com": "NBC News",
    "cbsnews.com": "CBS News", "npr.org": "NPR", "latimes.com": "Los Angeles Times", "nypost.com": "New York Post", "chicagotribune.com": "Chicago Tribune",
    "bostonglobe.com": "Boston Globe", "mercurynews.com": "Mercury News", "theverge.com": "The Verge", "engadget.com": "Engadget",
    "arstechnica.com": "Ars Technica", "wired.com": "Wired", "zdnet.com": "ZDNET", "cnet.com": "CNET", "tomshardware.com": "Tom's Hardware",
    "9to5mac.com": "9to5Mac", "insideevs.com": "InsideEVs", "variety.com": "Variety", "hollywoodreporter.com": "Hollywood Reporter",
    "deadline.com": "Deadline", "time.com": "Time", "denverpost.com": "Denver Post", "inquirer.com": "Philadelphia Inquirer",
    "ajc.com": "Atlanta Journal-Constitution", "sfgate.com": "SFGATE", "cnn.com": "CNN", "apnews.com": "AP News", "nytimes.com": "New York Times",
    "washingtonpost.com": "Washington Post", "usatoday.com": "USA Today", "axios.com": "Axios",
}
# Newspapers and technology sites with much else in them. Their headlines count only with a word about business in them,
# or a cricketer called Cummins would be news about the engine maker.
MIXED = {
    "theguardian.com": "The Guardian", "bbc.com": "BBC", "bbc.co.uk": "BBC", "thehindubusinessline.com": "The Hindu BusinessLine",
    "thestar.com.my": "The Star", "straitstimes.com": "The Straits Times", "channelnewsasia.com": "CNA", "koreaherald.com": "The Korea Herald", "koreatimes.co.kr": "The Korea Times",
    "smh.com.au": "Sydney Morning Herald", "irishtimes.com": "The Irish Times", "independent.co.uk": "The Independent", "euronews.com": "Euronews", "cbc.ca": "CBC",
    "winnipegfreepress.com": "Winnipeg Free Press", "abcnews.com": "ABC News", "newsweek.com": "Newsweek", "newsday.com": "Newsday", "courant.com": "Hartford Courant",
    "sun-sentinel.com": "Sun Sentinel", "ocregister.com": "Orange County Register", "sandiegouniontribune.com": "San Diego Union-Tribune", "spokesman.com": "The Spokesman-Review",
    "arkansasonline.com": "Arkansas Democrat-Gazette", "postandcourier.com": "The Post and Courier", "pcmag.com": "PCMag", "techradar.com": "TechRadar",
    "thenextweb.com": "The Next Web", "digitaltrends.com": "Digital Trends", "gizmodo.com": "Gizmodo", "itwire.com": "iTWire",
}
OUTLETS = BUSINESS | GENERAL | MIXED
# The names readers look for first. Their headlines go before others that are up to HEAD_START newer.
LEADING = {"CNBC", "BNN Bloomberg", "Bloomberg", "Reuters", "Wall Street Journal", "Financial Times", "Barron's", "Fortune", "Forbes", "Business Insider"}
HEAD_START = 2 * 86400

# What headlines call a company, where that isn't its name or the first word of it.
NICKNAMES = {
    "GOOGL": ["Alphabet", "Google"], "GOOG": ["Alphabet", "Google"], "UNH": ["UnitedHealth"], "BRK-B": ["Berkshire Hathaway", "Berkshire"],
    "BRK-A": ["Berkshire Hathaway", "Berkshire"], "BAC": ["Bank of America", "BofA"], "DAL": ["Delta Air Lines", "Delta Airlines"], "GM": ["General Motors", "GM"],
    "GE": ["GE Aerospace"], "MS": ["Morgan Stanley"], "GS": ["Goldman Sachs", "Goldman"], "DIS": ["Disney"], "LLY": ["Eli Lilly", "Lilly"], "JNJ": ["Johnson & Johnson", "J&J"],
    "KO": ["Coca-Cola", "Coke"], "PG": ["Procter & Gamble", "P&G"], "HD": ["Home Depot"], "IBM": ["IBM"], "T": ["AT&T"], "AMD": ["AMD"], "HPE": ["HPE", "Hewlett Packard Enterprise"],
    "HPQ": ["HP Inc", "HP"], "TSM": ["TSMC"], "UPS": ["UPS"], "FDX": ["FedEx"], "PM": ["Philip Morris"], "MO": ["Altria"], "BMY": ["Bristol Myers", "Bristol-Myers"],
    "TMUS": ["T-Mobile"], "CMG": ["Chipotle"], "YUM": ["Yum Brands", "Yum! Brands"], "EL": ["Estee Lauder", "Estée Lauder"], "AXP": ["American Express", "Amex"], "MMM": ["3M"],
    "LUV": ["Southwest Airlines"], "UAL": ["United Airlines"], "AAL": ["American Airlines"], "PSKY": ["Paramount"], "WBD": ["Warner Bros"], "FOXA": ["Fox Corp"],
    "SPGI": ["S&P Global"], "BNY": ["BNY"], "BK": ["BNY", "Bank of New York"], "HIG": ["The Hartford"], "ICE": ["Intercontinental Exchange"], "NDAQ": ["Nasdaq Inc"], "LYV": ["Live Nation"],
    "BLK": ["BlackRock"], "ALL": ["Allstate"], "COF": ["Capital One"], "MAR": ["Marriott"], "NKE": ["Nike"], "DECK": ["Deckers", "Hoka"],
    "CVX": ["Chevron"], "XOM": ["Exxon Mobil", "ExxonMobil", "Exxon"], "COP": ["ConocoPhillips"], "OXY": ["Occidental"], "FCX": ["Freeport-McMoRan", "Freeport"], "WMT": ["Walmart"],
    "JPM": ["JPMorgan", "JPMorganChase", "JP Morgan"], "PLTR": ["Palantir"], "HOOD": ["Robinhood"], "CRM": ["Salesforce"], "NOW": ["ServiceNow"], "SHW": ["Sherwin-Williams"], "KHC": ["Kraft Heinz"],
    "EXE": ["Expand Energy"], "PCG": ["PG&E"], "ED": ["Con Edison", "ConEd", "Consolidated Edison"], "TRV": ["Travelers Companies"], "SO": ["Southern Company"], "PGR": ["Progressive Corp", "Progressive Insurance"], "MRVL": ["Marvell"], "ABT": ["Abbott"],
    "BURL": ["Burlington Stores"], "DOV": ["Dover Corp"], "DOW": ["Dow Inc"], "CB": ["Chubb"], "FITB": ["Fifth Third"], "DTE": ["DTE Energy"], "JXN": ["Jackson Financial"], "STT": ["State Street Corp", "State Street"],
    "TAP": ["Molson Coors"], "CART": ["Instacart"], "BBWI": ["Bath & Body Works"], "TPR": ["Tapestry", "Coach"], "LEVI": ["Levi's", "Levi Strauss"],
}
# For these the name itself would match too much, so only these phrases count
PHRASES = {
    "QUBT": ["Quantum Computing Inc"],
    "NWSA": ["News Corp"], "NWS": ["News Corp"], "GAP": ["Gap Inc", "Gap stock", "Gap Stock", "Old Navy", "Banana Republic"], "SLM": ["Sallie Mae"],
    "TGT": ["Target Corp", "Target stock", "Target Stock", "Target shares", "Target Shares", "Target CEO", "Target stores", "Target Stores", "Target earnings", "Target sales"],
    "XYZ": ["Block Inc", "Block stock", "Block Stock", "Block shares", "Block Shares", "Cash App", "Jack Dorsey"],
    "MSTR": ["MicroStrategy", "Strategy Inc", "Strategy (MSTR)", "Michael Saylor", "Saylor"], "ARM": ["Arm Holdings", "Arm stock", "Arm Stock", "Arm shares", "Arm's"],
    "BILL": ["BILL Holdings", "Bill Holdings"], "DAVE": ["Dave Inc", "Dave stock", "Dave Stock"], "BOX": ["Box Inc", "Box stock", "Box Stock"], "POST": ["Post Holdings"],
    "ALLY": ["Ally Financial", "Ally Bank"], "COO": ["CooperCompanies", "Cooper Companies"], "KEY": ["KeyCorp", "KeyBank"], "TPR": ["Tapestry"], "HIG": ["The Hartford"],
    "CFG": ["Citizens Financial"], "BKNG": ["Booking Holdings", "Booking.com"], "TSN": ["Tyson Foods"], "CRS": ["Carpenter Technology"], "DVN": ["Devon Energy"],
    "SO": ["Southern Company", "Georgia Power", "Alabama Power"], "AFG": ["American Financial Group"], "AIG": ["AIG", "American International Group"], "UTHR": ["United Therapeutics"],
    "DUK": ["Duke Energy"], "CINF": ["Cincinnati Financial"], "RS": ["Reliance Steel", "Reliance Inc"], "SLAB": ["Silicon Labs", "Silicon Laboratories"], "CRGY": ["Crescent Energy"],
    "AEIS": ["Advanced Energy Industries"], "PL": ["Planet Labs"], "BC": ["Brunswick Corp"], "EXP": ["Eagle Materials"], "ATO": ["Atmos Energy"], "FOXA": ["Fox Corp", "Fox Corporation"],
    "FOX": ["Fox Corp", "Fox Corporation"], "MTCH": ["Match Group"], "SMMT": ["Summit Therapeutics"], "CCK": ["Crown Holdings"], "RPRX": ["Royalty Pharma"], "VKTX": ["Viking Therapeutics"],
    "VIK": ["Viking Holdings", "Viking Cruises"], "CEG": ["Constellation Energy"], "STZ": ["Constellation Brands"], "PRU": ["Prudential Financial"],
}
LEGAL = re.compile(r"\s*(,?\s*\b(Inc|Incorporated|Corporation|Corp|Company|Co|plc|N\.V|S\.A|Ltd|Limited|L\.P|LP|LLC|PBC|Holdings?|REIT)\b\.?|\((The|Class [A-C]|Eli)\)|& Co\.?)$", re.I)
# Words at the end of a name that headlines leave out
TAIL = set("""technologies technology pharmaceuticals pharmaceutical pharma therapeutics biosciences biopharma biotherapeutics motors motor platforms systems semiconductor
semiconductors communications resources solutions products laboratories labs foods materials industries international enterprises brands stores worldwide networks software robotics
sciences lifesciences group markets medical oncology biotech automotive companies restaurants energy entertainment financial interactive""".split())
# Company names that are also everyday words, first names or places. They need a word about business next to them.
EVERYDAY = set("""apple target gap block visa match box popular crane grail intel mosaic strategy ouster pool reliance snap snowflake toast chime progressive southern delta dover
dow ally global western eastern northern national general american united first capital home life public royal core five best live old new texas west north energy
affirm agility align ashland astera belden brunswick cabot carlisle celsius chord cincinnati citizens cleveland cogent cooper dave dominion donaldson edwards equitable expeditors exponent
ferguson freeport gartner globus graco hartford jazz krystal lear loews marzetti morningstar motorola navan nebius occidental oshkosh penske powell primoris protagonist recursion relay rhythm riot royalty
samsara stifel strive stryker talen targa trex tyson valmont vertex weatherford westlake wintrust wing arista arrowhead atmos caesars coach goldman guidewire illumina insulet madrigal matador merck microchip mohawk patterson
element carrier corning ball crown sun olympic avalon crescent phillips baxter harley murphy jackson lincoln morgan stanley williams johnson howard allegiant summit pinnacle
vulcan domino genuine advance advanced applied alliance ares atlas aurora axis bloom blue boot bright builders burlington cadence camden cardinal carter
caterpillar centene charter chart choice church cloud coherent columbia comfort commerce compass concentrix confluent constellation copper corsair coupang credo crocs cross
cummins curtiss dana darling datadog definium dillard discover diamond digital dream duke dutch eagle eastman edison elastic emerson encompass ensign entegris equity ethos
everest evergy extra federal fidelity figma flex flow fluence fluor ford formula fortune fox franklin frontier genius glacier globe gold golden graham granite greif guardian hamilton hancock
hanover hasbro hershey hertz hess hilton hub hubbell humana huntington hyatt impinj independence insight installed ingles invitation iron jacobs janus kemper kent keysight kimberly
kinetic kirby knight kodiak koppers lamb landmark lantern lattice leggett lennar levi liberty light linde lumen lyft madison magnolia manhattan marathon markel marsh masco masimo mastec matador mattel maximus
medline merit meta meridian micron middleby mobility monarch monday monster moody moog mueller murphy natera nasdaq newmont newmark noble nordson northwest nova novanta nucor
oceaneering onto open oracle origin oscar otis paccar pacific packaging paramount parsons patrick pegasystems penguin penumbra permian perrigo pilgrim pinterest planet plains plexus polaris post primo primerica
principal prologis prosperity prudential ptc pulte pure qualys quanta radian ralliant range raymond reddit redwood regal regency regions repligen republic ring robert rocket rogers roku rollins roper ross rush ryan ryder
sabre sage sanmina schneider science seaboard select selective sempra service shake shoals signet silicon simmons simply sirius sitime skyline sleep smith somnigroup sonoco southwest spectrum sphere
spire sprouts square stag standard stanley star steel sterling stride stripe summit sunrun super sylvamo synaptics tango tapestry teleflex tempus tenable tennant terex tesla textron thor tidewater timken toll toro
trade trane transcend travelers trex trimble trinity truist twist tyler uber unity universal upstart upwork urban valley veeva ventas veralto verisign viking viper vistra vital vontier wabash warrior waters watts wayfair
welltower wendy werner whirlpool wolverine woodward workday xcel xylem yeti york zebra zoom zoetis""".split()) - set("""goldman merck trex illumina arista stryker nebius stifel motorola samsara guidewire insulet mohawk caesars gartner intel datadog caterpillar centene corning cummins concentrix confluent coupang crocs emerson entegris everest-re
fluor hasbro hershey hilton humana huntington keysight lennar lyft masimo mastec mattel meta micron moody nasdaq newmont nordson nucor oracle paccar pegasystems penumbra perrigo pinterest prologis pulte qualys reddit
repligen roku sempra sirius sitime sunrun tesla textron timken trex uber upwork veeva ventas verisign vistra wayfair welltower whirlpool workday xylem zoetis figma snowflake primerica synaptics impinj middleby sanmina sylvamo teleflex
terex truist vontier evergy invitation oceaneering""".split())
CONTEXT = (r"stocks?|shares?|earnings|ceo|cfo|inc|corp|investors?|shareholders?|revenue|sales|profits?|quarter|q[1-4]|dividends?|analysts?|results|guidance|outlook|"
           r"stores?|buyback|valuation|price target|upgrades?|downgrades?|raises|cuts|beats|misses|acquires?|to acquire|to buy|forecasts?|layoffs|chips?|deal")
SPAM = re.compile(
    r"class action|lead plaintiff|securities (fraud|litigation|class)|shareholder alert|investor alert|deadline alert|law (firm|offices)|investors? (who|with|have|are|face|should contact)|rosen|"
    r"levi & korsinsky|pomerantz|encouraged to|reminds investors|\bllp\b|\d+% off|\$\d+ off|\bdeals?:|best .* deals|black friday|cyber monday|promo code|coupon|on sale|save \$|lowest price|"
    r"investigation (alert|notice)|suewallst|law group|sued for securities|fiduciary dut|stock price, news|class [a-c] analysis$|earnings call transcript|^[^:?!]{3,60} \([A-Z.-]{1,6}\)$|\binvestigates\b.*(merger|breach)|horoscope|crossword|wordle|breakfast news|stock market (today|live)|\blive updates\b|gift guide|obituary|arrested|shooting|murder|killed|crash(es)? (on|near|in)|"
    r"best (cd|savings|mortgage|credit card)|review:|release date|gifts? under|christmas gifts|hands-on|how to watch", re.I)

# Stories that name a company but tell its owners nothing: what to watch, buy or cook, and people's own stories.
OFF_TOPIC = re.compile(
    r"\b(best|top|greatest|worst) ((?!at |in )[\w']+ ){0,3}(movies?|films?|shows?|series|songs|albums|games|gifts?|recipes|toys|books|documentaries)\b|\bwhat to (watch|stream|read|cook|wear)\b|"
    r"\b(movies?|shows?|films?) (to watch|on (netflix|hulu|disney|prime|max|peacock))|^(my|i|i'm|i've) |\bmy (life|job|career|daily)\b|\btold through photos\b|"
    r"\b(boxing day|cyber week|holiday|early) (sales? are|deals)|\bjust got \$?\d+.* cheaper|\bcheaper thanks to\b|\bways? (you|to) .*(search|phone|battery)|\blets you\b|\bsneakers?\b.*\bfirst look\b|"
    r"\b(volunteers|chamber members|practice exam|seminar)\b|\bcelebrat(e|es|ing)\b.*\btips\b|\b(red carpet|box office predictions|trailer|recap|spoilers?)\b", re.I)
SCREEN_AND_STYLE = {"TheWrap", "Variety", "Hollywood Reporter", "Deadline", "WWD"}  # their headlines need a word about business


def trimmed(company):
    """The name without its legal ending: Nike for Nike, Inc., and Kroger for Kroger Co. (The)."""
    name = re.sub(r"^The ", "", company).strip()
    before = None
    while before != name:
        before, name = name, LEGAL.sub("", name).strip(" ,.")
    return name or company


def names_of(ticker, company, little_known=False):
    """What headlines call a company, as (name, whether it could also mean something else).

    That is an everyday word, and for a little-known company any single word: a headline with Crawford or Orion
    in it is rarely about the small company of that name. For the same reason its name isn't shortened, or Next
    Technology Holding would be found wherever a headline says Next.
    """
    if ticker in PHRASES:
        return [(name, False) for name in PHRASES[ticker]]
    full = trimmed(company)
    names = [full, *NICKNAMES.get(ticker, [])]
    words = full.split()
    while len(words) > 1 and words[-1].lower() in TAIL and not little_known:
        words = words[:-1]
    if len(words) == 1 and len(words[0]) >= 4 and ticker not in NICKNAMES:
        names.append(words[0])
    everyday = lambda name: " " not in name and (little_known or name.lower() in EVERYDAY or len(name) < 3)
    return [(name, everyday(name)) for name in dict.fromkeys(names)]


def pattern(ticker, company, little_known=False):
    """(a pattern that finds the company in a headline, the first words of its names)."""
    parts, starts = [rf"\((?:NYSE|NASDAQ|Nasdaq)?:? ?{re.escape(ticker)}\)"], {ticker}
    for name, everyday in names_of(ticker, company, little_known):
        found = rf"(?<![\w&-]){re.escape(name)}(?:['’]s?)?(?![\w&-])(?! (?:India|Creamery)\b)"  # Cummins India and Hershey Creamery are other companies
        if everyday:
            near = rf"(?:\W+\w+)?\W+(?:{CONTEXT})\b"
            found = rf"(?:{found}(?i:{near})|(?i:\b(?:buy|sell|own)\W+){found})"
        parts.append(found)
        starts.add(re.split(r"[^\w&]", name)[0])
    return re.compile("|".join(parts)), starts - {""}


class Finder:
    """Finds the companies that a headline names. companies maps tickers to names, and little_known has the tickers
    whose one-word names need more proof."""

    def __init__(self, companies, little_known=()):
        self._patterns, self._by_word = {}, {}
        for ticker, company in companies.items():
            self._patterns[ticker], starts = pattern(ticker, company, ticker in little_known)
            for word in starts:
                self._by_word.setdefault(word, set()).add(ticker)

    def find(self, title):
        words = set(re.findall(r"[\w&]+", title))
        candidates = set().union(*(self._by_word.get(word, ()) for word in words)) if words else set()
        return {ticker for ticker in candidates if self._patterns[ticker].search(title)}


    def says_little(self, title, ticker):
        """Whether nothing is left of a headline without the company's name, as in Spyre Therapeutics Inc. (SYRE)."""
        return len(re.sub(r"\W+|Inc|Corp", "", self._patterns[ticker].sub("", title))) < 12


def tidy_title(title):
    """The headline without the names of the site and its section around it."""
    title = re.sub(r"\s+", " ", title).strip()
    title = max(title.split(" | "), key=len)
    title = re.sub(r"\s+[–—-]\s+(The )?[\w.'&/ ]{2,40}$", lambda end: "" if _is_site(end[0]) else end[0], title)
    return title.strip(" |-–—")


def _is_site(text):
    text = re.sub(r"[^\w]", "", text.lower())
    return any(re.sub(r"[^\w]", "", name.lower()) in text for name in (*OUTLETS.values(), *(domain.split(".")[0] for domain in OUTLETS)))


def usable(title):
    return 25 <= len(title) <= 220 and " " in title and not SPAM.search(title) and not OFF_TOPIC.search(title) and title.upper() != title


def _key(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())[:60]


def add(news, items, finder, now):
    """news with new items added. news maps a ticker to its headlines, newest first, and items are dicts with
    title, domain, link and time in seconds."""
    for item in items:
        if item["domain"] not in OUTLETS or item["time"] < now - DAYS * 86400:
            continue
        title = tidy_title(item["title"])
        if not usable(title):
            continue
        for ticker in finder.find(title):
            if finder.says_little(title, ticker):
                continue
            found = {"title": title, "publisher": OUTLETS[item["domain"]], "link": item["link"], "time": item["time"]}
            if item["domain"] not in MIXED or about_business(found):
                news.setdefault(ticker, []).append(found)
    return {ticker: kept for ticker, listed in news.items() if (kept := _keep(listed, now))}


def _keep(listed, now):
    """The headlines to save, newest first and each story once. An article is listed again when it is updated, and its first time counts."""
    first = {}
    for item in sorted(listed, key=lambda item: item["time"]):
        first.setdefault(_key(item["title"]), item)
    recent = [item for item in first.values() if item["time"] >= now - DAYS * 86400]
    return sorted(sorted(recent, key=_rank)[:KEPT], key=lambda item: -item["time"])


def _rank(item):
    """Sorts business news before other stories, then newest first with a head start for the leading publishers."""
    return not about_business(item), -item["time"] - (HEAD_START if item["publisher"] in LEADING else 0)


def about_business(item):
    """Whether a headline is likely to be of interest to a shareholder, rather than a story that names the company."""
    advice = re.search(r"\b(JP ?Morgan|Goldman|Morgan Stanley|BofA|Bank of America|Citi|Jefferies|Wells Fargo)\b.*\b(up|down)grade|\b(up|down)graded? (by|at)\b", item["title"])
    return not advice and (item["publisher"] in BUSINESS.values() and item["publisher"] not in SCREEN_AND_STYLE or bool(re.search(rf"\b({CONTEXT})\b", item["title"], re.I)))


def same_story(one, other):
    """Whether two headlines share most of their words, as when one event is written up twice."""
    a, b = (_words(item["title"]) for item in (one, other))
    shared, shorter = len(a & b), min(len(a), len(b))
    return shared >= SAME * shorter or shared >= SHARED and shared >= ALIKE * shorter


def _words(title):
    """What a headline is about, without endings: ban for bans and banned."""
    found = re.findall(r"[a-z0-9]{3,}", re.sub(r"['’]s?\b", "", title.lower()))
    return {re.sub(r"(?<=\w{3})(ing|ed|es|s)$", "", word) for word in found if word not in COMMON}


def top(listed, count=SHOWN):
    """The headlines to show, newest first. Business news goes before other stories, and variety before more of the same."""
    chosen, seen = [], {}
    for item in sorted(listed, key=_rank):
        if seen.get(item["publisher"], 0) < PER_OUTLET and not any(same_story(item, other) for other in chosen):
            chosen.append(item)
            seen[item["publisher"]] = seen.get(item["publisher"], 0) + 1
    rest = [item for item in listed if item not in chosen and not any(same_story(item, other) for other in chosen)]
    return sorted((chosen + rest)[:count], key=lambda item: -item["time"])


def across(news, tickers, now, count, days=3, besides=()):
    """The newest business headlines about any of these stocks, as (ticker, headline) pairs. One for each stock, each story once.

    besides holds headlines that are already on the page, whose stories are left out."""
    business = set(BUSINESS.values())
    pairs = [(ticker, item) for ticker in tickers for item in news.get(ticker, []) if item["time"] >= now - days * 86400 and item["publisher"] in business and about_business(item)]
    chosen, used = [], {}
    for ticker, item in sorted(pairs, key=lambda pair: -pair[1]["time"]):
        if ticker in used or list(used.values()).count(item["publisher"]) >= MAX_SHARE * count or any(same_story(item, other) for other in (*besides, *(item for _, item in chosen))):
            continue
        chosen.append((ticker, item))
        used[ticker] = item["publisher"]
        if len(chosen) == count:
            break
    return chosen


def ago(then, now):
    """How long ago, in plain words. Both are in seconds."""
    hours = max(now - then, 0) // 3600
    if hours < 1:
        return "less than an hour ago"
    if hours < 24:
        return f"{hours} hour{'s' if hours > 1 else ''} ago"
    days = hours // 24
    if days < 7:
        return f"{days} day{'s' if days > 1 else ''} ago"
    when = time.gmtime(then)
    return f"{time.strftime('%B', when)} {when.tm_mday}"


# ---------------------------------------------------------------- the saved file


def pack(saved):
    return gzip.compress(json.dumps(saved, separators=(",", ":"), ensure_ascii=False).encode(), mtime=0)


def unpack(raw):
    saved = json.loads(gzip.decompress(raw))
    if not {"until", "news"} <= saved.keys():
        raise ValueError("The news file is incomplete")
    # A file saved earlier can hold publishers and kinds of stories that have been left out since
    allowed = set(OUTLETS.values())
    kept = {ticker: [item for item in listed if item["publisher"] in allowed and not OFF_TOPIC.search(item["title"])] for ticker, listed in saved["news"].items()}
    return saved | {"news": {ticker: listed for ticker, listed in kept.items() if listed}}


def read_local(path=LOCAL_FILE):
    try:
        return unpack(Path(path).read_bytes())
    except (OSError, ValueError, EOFError):
        return None


def read_remote(url=REMOTE_FILE):
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as answer:
            return unpack(answer.read())
    except (OSError, ValueError, EOFError):  # URLError and timeouts are OSErrors
        return None


def newest(*copies):
    """The copy that was collected last, or None."""
    return max((copy for copy in copies if copy), key=lambda copy: copy["until"], default=None)

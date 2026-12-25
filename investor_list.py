"""The well-known investors on the Smart Money page. Those of the USA have the numbers they report to the SEC under.

Each number was looked up at the SEC on December 25, 2026. An investor who moved to a new company has both numbers, the
newest first. To add one, look up its CIK at sec.gov, add a line here and run fetch_smart_money.py.
"""

from typing import NamedTuple


class Investor(NamedTuple):
    key: str  # in the address, as in ?investor=druckenmiller
    person: str  # empty for a firm that isn't known by one name
    firm: str
    style: str  # a few words
    ciks: tuple
    also: str = ""  # other names people may type

    @property
    def name(self):
        return self.person or self.firm


VALUE, GROWTH, ACTIVIST, MACRO, HEALTH, TECH, QUANT, MULTI = (
    "Buys good companies below what they are worth", "Buys fast-growing companies", "Buys stakes and pushes for change",
    "Bets on the economy, rates and markets", "Specializes in health care", "Specializes in technology",
    "Computers pick the stocks", "Many teams with separate bets")
MIXED, QUALITY, OWN = "Buys some stocks and bets against others", "Holds a few high-quality companies for years", "A company's own stakes in others"

_ROWS = [
    ("buffett", "Warren Buffett", "Berkshire Hathaway", QUALITY + ". Greg Abel has run it since 2026", 1067983, "Greg Abel, Charlie Munger, Oracle of Omaha"),
    ("druckenmiller", "Stanley Druckenmiller", "Duquesne Family Office", MACRO, 1536411, "Stan"),
    ("ackman", "Bill Ackman", "Pershing Square", ACTIVIST, (2026053, 1336528), "William"),
    ("tepper", "David Tepper", "Appaloosa", MIXED, 1656456, ""),
    ("cohen", "Steve Cohen", "Point72", MULTI, 1603466, "Steven, SAC Capital"),
    ("dalio", "Ray Dalio", "Bridgewater Associates", MACRO + ". Its founder no longer runs it", 1350694, "Raymond"),
    ("coleman", "Chase Coleman", "Tiger Global", TECH, 1167483, "Charles, Tiger cub"),
    ("mandel", "Stephen Mandel", "Lone Pine Capital", GROWTH, 1061165, "Steve"),
    ("klarman", "Seth Klarman", "Baupost Group", VALUE, 1061768, ""),
    ("burry", "Michael Burry", "Scion Asset Management", VALUE, 1649339, "The Big Short"),
    ("einhorn", "David Einhorn", "Greenlight Capital", VALUE, 1489933, "DME Capital"),
    ("loeb", "Dan Loeb", "Third Point", ACTIVIST, 1040273, "Daniel"),
    ("icahn", "Carl Icahn", "Icahn Enterprises", ACTIVIST, 921669, ""),
    ("soros", "George Soros", "Soros Fund Management", MACRO, 1029160, ""),
    ("simons", "Jim Simons", "Renaissance Technologies", QUANT + ". Its founder died in 2024", 1037389, "James, RenTech, Medallion"),
    ("griffin", "Ken Griffin", "Citadel Advisors", MULTI, 1423053, "Kenneth"),
    ("englander", "Izzy Englander", "Millennium Management", MULTI, 1273087, "Israel"),
    ("two-sigma", "", "Two Sigma", QUANT, 1179392, "David Siegel, John Overdeck"),
    ("shaw", "David Shaw", "D. E. Shaw", QUANT, 1009207, "DE Shaw"),
    ("laffont", "Philippe Laffont", "Coatue Management", TECH, 1135730, ""),
    ("halvorsen", "Andreas Halvorsen", "Viking Global", GROWTH, 1103804, "Ole"),
    ("ainslie", "Lee Ainslie", "Maverick Capital", MIXED, 934639, ""),
    ("singer", "Paul Singer", "Elliott Management", ACTIVIST, 1791786, ""),
    ("valueact", "Mason Morfit", "ValueAct Capital", ACTIVIST, 1418814, "Jeffrey Ubben"),
    ("peltz", "Nelson Peltz", "Trian Fund Management", ACTIVIST, 1345471, ""),
    ("smith-starboard", "Jeff Smith", "Starboard Value", ACTIVIST, 1517137, "Jeffrey"),
    ("rosenstein", "Barry Rosenstein", "JANA Partners", ACTIVIST, 1998597, ""),
    ("paulson", "John Paulson", "Paulson & Co.", MIXED, 1035674, ""),
    ("marks", "Howard Marks", "Oaktree Capital", VALUE, 949509, ""),
    ("li-lu", "Li Lu", "Himalaya Capital", QUALITY, 1709323, ""),
    ("berkowitz", "Bruce Berkowitz", "Fairholme Capital", VALUE, 1056831, ""),
    ("pabrai", "Mohnish Pabrai", "Dalal Street", VALUE, 1549575, "Pabrai Funds"),
    ("akre", "Chuck Akre", "Akre Capital", QUALITY, 1112520, "Charles"),
    ("greenblatt", "Joel Greenblatt", "Gotham Asset Management", QUANT, 1510387, "Magic Formula"),
    ("tudor-jones", "Paul Tudor Jones", "Tudor Investment", MACRO, 923093, "PTJ"),
    ("hohn", "Chris Hohn", "TCI Fund Management", QUALITY, 1647251, "Christopher, The Children's Investment Fund"),
    ("egerton", "", "Egerton Capital", GROWTH, 1581811, "John Armitage"),
    ("sundheim", "Dan Sundheim", "D1 Capital", GROWTH, 1747057, "Daniel"),
    ("whale-rock", "Alex Sacerdote", "Whale Rock Capital", TECH, 1387322, "Alexander"),
    ("gerstner", "Brad Gerstner", "Altimeter Capital", TECH, 1541617, ""),
    ("stad", "Marc Stad", "Dragoneer", TECH, 1602189, ""),
    ("robbins", "Larry Robbins", "Glenview Capital", MIXED, 1138995, ""),
    ("cooperman", "Leon Cooperman", "Omega Family Office", VALUE, 898382, "Lee, Omega Advisors"),
    ("hawkins", "Mason Hawkins", "Southeastern Asset Management", VALUE, 807985, "Longleaf"),
    ("first-eagle", "", "First Eagle", VALUE, 1325447, ""),
    ("gayner", "Tom Gayner", "Markel", QUALITY, 1096343, "Thomas"),
    ("gates", "Bill Gates", "Gates Foundation Trust", QUALITY, 1166559, "Bill and Melinda Gates, William"),
    ("wood", "Cathie Wood", "ARK Invest", TECH, 1697748, "Catherine, Cathy"),
    ("polen", "", "Polen Capital", QUALITY, 1034524, ""),
    ("rolfe", "David Rolfe", "Wedgewood Partners", QUALITY, 859804, ""),
    ("terry-smith", "Terry Smith", "Fundsmith", QUALITY, 1569205, ""),
    ("baillie-gifford", "", "Baillie Gifford", GROWTH, 1088875, ""),
    ("ruane", "", "Ruane Cunniff", QUALITY, 1720792, "Sequoia Fund"),
    ("nygren", "Bill Nygren", "Harris Associates", VALUE, 813917, "Oakmark, William"),
    ("dodge-cox", "", "Dodge & Cox", VALUE, 200217, ""),
    ("davis", "Chris Davis", "Davis Selected Advisers", VALUE, 1036325, "Christopher"),
    ("rogers", "John Rogers", "Ariel Investments", VALUE, 936753, "Mellody Hobson"),
    ("yacktman", "", "Yacktman Asset Management", VALUE, 905567, "Don Yacktman"),
    ("gabelli", "Mario Gabelli", "GAMCO Investors", VALUE, 807249, ""),
    ("bacon", "Louis Bacon", "Moore Capital", MACRO, 1448574, ""),
    ("asness", "Cliff Asness", "AQR Capital", QUANT, 1167557, "Clifford"),
    ("balyasny", "Dmitry Balyasny", "Balyasny Asset Management", MULTI, 1218710, ""),
    ("marshall-wace", "", "Marshall Wace", MULTI, 1318757, "Paul Marshall, Ian Wace"),
    ("sculptor", "", "Sculptor Capital", MULTI, 1054587, "Och-Ziff, Dan Och"),
    ("farallon", "", "Farallon Capital", MIXED, 909661, "Tom Steyer"),
    ("king-street", "", "King Street Capital", MIXED, 1218199, ""),
    ("cevian", "", "Cevian Capital", ACTIVIST, 1365341, "Christer Gardell"),
    ("meister", "Keith Meister", "Corvex Management", ACTIVIST, 1535472, ""),
    ("ferguson", "Scott Ferguson", "Sachem Head", ACTIVIST, 1582090, ""),
    ("engaged", "Glenn Welling", "Engaged Capital", ACTIVIST, 1559771, ""),
    ("light-street", "Glen Kacher", "Light Street Capital", TECH, 1569049, ""),
    ("hound", "", "Hound Partners", GROWTH, 1353316, "Jonathan Auerbach"),
    ("abrams", "David Abrams", "Abrams Capital", VALUE, 1358706, ""),
    ("rochon", "François Rochon", "Giverny Capital", QUALITY, 1641864, "Francois"),
    ("triple-frond", "", "Triple Frond Partners", QUALITY, 1454502, ""),
    ("matrix", "", "Matrix Asset Advisors", VALUE, 1016287, "David Katz"),
    ("greenhaven", "", "Greenhaven Associates", VALUE, 846222, "Edgar Wachenheim"),
    ("miller", "Bill Miller", "Miller Value Partners", VALUE, 1135778, "William"),
    ("tweedy", "", "Tweedy, Browne", VALUE, 732905, ""),
    ("weitz", "Wally Weitz", "Weitz Investment Management", VALUE, 883965, "Wallace"),
    ("aschenbrenner", "Leopold Aschenbrenner", "Situational Awareness", TECH, 2045724, "AI fund"),
    ("rokos", "Chris Rokos", "Rokos Capital", MACRO, 1666335, ""),
    ("gavin-baker", "Gavin Baker", "Atreides Management", TECH, 1777813, ""),
    ("ellenbogen", "Henry Ellenbogen", "Durable Capital", GROWTH, 1798849, ""),
    ("sands", "Frank Sands", "Sands Capital", GROWTH, 1020066, ""),
    ("srs", "Karthik Sarma", "SRS Investment Management", MIXED, 1503174, ""),
    ("perceptive", "Joseph Edelman", "Perceptive Advisors", HEALTH, 1224962, ""),
    ("baker-bros", "Julian and Felix Baker", "Baker Bros. Advisors", HEALTH, 1263508, "Baker Brothers"),
    ("ra-capital", "Peter Kolchinsky", "RA Capital", HEALTH, 1346824, ""),
    ("avoro", "", "Avoro Capital", HEALTH, 1633313, "Behzad Aghazadeh"),
    ("magnetar", "", "Magnetar", MIXED, 1352851, ""),
    ("primecap", "", "PRIMECAP Management", GROWTH, 763212, ""),
    ("greenberg", "Glenn Greenberg", "Brave Warrior Advisors", QUALITY, 1553733, ""),
    ("fisher", "Ken Fisher", "Fisher Asset Management", GROWTH, 850529, "Kenneth, Fisher Investments"),
    ("gardner-russo", "Tom Russo", "Gardner Russo & Quinn", QUALITY, 860643, "Thomas"),
    ("kahn", "", "Kahn Brothers", VALUE, 1039565, "Irving Kahn"),
    ("bloomstran", "Chris Bloomstran", "Semper Augustus", VALUE, 1115373, "Christopher"),
    ("oakcliff", "Bryan Lawrence", "Oakcliff Capital", QUALITY, 1657335, ""),
    ("altarock", "", "AltaRock Partners", QUALITY, 1631014, "Mark Massey"),
    ("sandler", "Ricky Sandler", "Eminence Capital", MIXED, 1107310, ""),
    ("senator", "", "Senator Investment Group", MIXED, 1443689, ""),
    ("soma", "", "Soma Equity Partners", TECH, 1680964, "Gil Simon"),
    ("anchorage", "", "Anchorage Capital", MIXED, 1300714, ""),
    ("canyon", "", "Canyon Capital", MIXED, 1074034, "Josh Friedman, Mitchell Julis"),
    ("punch-card", "", "Punch Card Management", QUALITY, 1631664, "Norbert Lou"),
    ("zhang-lei", "Zhang Lei", "Hillhouse (HHLR)", GROWTH, 1762304, "Lei Zhang"),
    ("dorsey", "Pat Dorsey", "Dorsey Asset Management", QUALITY, 1671657, ""),
    ("alta-park", "", "Alta Park Capital", TECH, 1621855, ""),
    ("jericho", "", "Jericho Capital", TECH, 1525234, "Josh Resnick"),
    ("valley-forge", "Dev Kantesaria", "Valley Forge Capital", QUALITY, 1697868, ""),
    ("greg-alexander", "Greg Alexander", "Conifer Management", QUALITY, 1773994, ""),
    ("chou", "Francis Chou", "Chou Associates", VALUE, 1389403, ""),
    ("watsa", "Prem Watsa", "Fairfax Financial", VALUE, 915191, ""),
    ("diamond-hill", "", "Diamond Hill Capital", VALUE, 1217541, ""),
    ("thiel", "Peter Thiel", "Thiel Macro", MACRO, 1562087, ""),
    ("southpoint", "", "Southpoint Capital", MIXED, 1319998, "John Clark"),
    ("platt", "Michael Platt", "BlueCrest Capital", MACRO, 1610880, "Mike"),
    ("brevan-howard", "Alan Howard", "Brevan Howard", MACRO, 1512857, ""),
    ("kensico", "", "Kensico Capital", MIXED, 1113000, ""),
    ("abrams-bison", "Gavin Abrams", "Abrams Bison", QUALITY, 1317588, ""),
    ("pointstate", "Zach Schreiber", "PointState Capital", MACRO, 1509842, "Zachary"),
    ("h-partners", "", "H Partners", ACTIVIST, 1364412, "Rehan Jaffer"),
    ("hosking", "Jeremy Hosking", "Hosking Partners", VALUE, 1650135, ""),
    ("cantillon", "William von Mueffling", "Cantillon Capital", QUALITY, 1279936, ""),
    ("nvidia", "", "Nvidia", OWN, 1045810, "Jensen Huang"),
    ("alphabet", "", "Alphabet", OWN, 1652044, "Google"),
]
INVESTORS = {row[0]: Investor(*row[:4], row[4] if isinstance(row[4], tuple) else (row[4],), row[5]) for row in _ROWS}
FAMOUS = ("buffett", "druckenmiller", "ackman", "tepper", "cohen", "dalio", "coleman", "mandel", "burry", "wood", "klarman", "icahn")

# India has no such reports. Companies there name whoever holds 1% or more of them, and the news reports on the known names.
# data/in/smart_money.csv has what dated news articles said, copied by hand. fetch_smart_money.py doesn't touch it.
_INDIAN_ROWS = [
    ("jhunjhunwala", "Rekha Jhunjhunwala", "Rare Enterprises", "The family of the late Rakesh Jhunjhunwala", "Rakesh, Big Bull, and family"),
    ("damani", "Radhakishan Damani", "Bright Star Investments", "Founder of DMart, holds for decades", "RK Damani, Radhakrishna, DMart"),
    ("agrawal", "Mukul Agrawal", "Param Capital", "Buys many smaller companies", "Mukul Mahavir Agarwal, Aggarwal"),
    ("kacholia", "Ashish Kacholia", "Lucky Investment Managers", "Buys small, growing companies", "Kacholiya"),
    ("kedia", "Vijay Kedia", "Kedia Securities", "Holds a few small companies for years", "Vijay Kishanlal"),
    ("kela", "Madhusudan Kela", "MK Ventures", "Buys turnarounds and growing companies", "MKVentures, Madhu, Madhusudhan"),
    ("singhania", "Sunil Singhania", "Abakkus", "Buys mid-size and small companies at fair prices", "Abakus Asset Management"),
    ("dhawan", "Ashish Dhawan", "ChrysCapital founder", "Holds a few stocks, many of them lenders", "Chrys Capital, Ashoka University"),
    ("bhanshali", "Akash Bhanshali", "Enam", "Buys growing companies and holds them", "Bhansali"),
    ("shah", "Nemish Shah", "Enam founder", "Holds a handful of companies for years", "Nemish S Shah"),
    ("khanna", "Dolly Khanna", "Managed by Rajiv Khanna", "Buys little-known small companies", "Rajiv"),
]
INDIAN_INVESTORS = {key: Investor(key, person, firm, style, (), also) for key, person, firm, style, also in _INDIAN_ROWS}


def of_country(code):
    return INDIAN_INVESTORS if code == "in" else INVESTORS


def country_of(key):
    """The code of the country an investor is listed under, or None if nobody has that key."""
    return "us" if key in INVESTORS else "in" if key in INDIAN_INVESTORS else None


def labels(code):
    """{key: name and firm} of every investor, those of one country first. The others also say where they are."""
    def named(item):
        return f"{item.person}, {item.firm}" if item.person else item.firm

    other, place = ("us", "USA") if code == "in" else ("in", "India")
    return {**{key: named(item) for key, item in of_country(code).items()},
            **{key: f"{named(item)} ({place})" for key, item in of_country(other).items()}}


def other_names():
    """{key: more words that find this investor}, for both countries."""
    return {key: item.also for key, item in {**INVESTORS, **INDIAN_INVESTORS}.items()}

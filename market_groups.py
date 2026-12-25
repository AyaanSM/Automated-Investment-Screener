"""What the Market Dashboard lists: every market by group, with a plain name and a few plain words about it.

GROUPS are on the first view and on Home. MORE holds the longer lists behind the other views, by the same rules.

Only a list, so the job that collects prices, the charts and the pages can share it. A fund stands in for a
market when the market itself has no single price: XLE is a fund that holds the large energy companies.
"""

from typing import NamedTuple


class Market(NamedTuple):
    symbol: str  # at Yahoo Finance
    name: str
    about: str
    icon: str  # a Material symbol, or "flag:" and a country code for a file in flags/
    kind: str = "dollars"  # how the price is written: dollars, cents, number, rate or yield


class Group(NamedTuple):
    title: str
    about: str
    markets: tuple
    funds: bool = False  # measured with funds


GROUPS = {
    "us": Group("US stock market", "Many companies added up into one number.", (
        Market("^GSPC", "S&P 500", "500 of the biggest US companies", "groups", "number"),
        Market("^DJI", "Dow 30", "30 famous US companies", "star", "number"),
        Market("^NDX", "Nasdaq 100", "100 big ones, mostly tech", "memory", "number"),
        Market("^RUT", "Small companies", "About 2,000 smaller ones", "storefront", "number"),
        Market("^VIX", "Fear gauge (VIX)", "Up when people worry", "speed", "number"),
    )),
    "sectors": Group("Sectors", "The kinds of companies that went up or down.", (
        Market("XLK", "Technology", "Computers, chips and software", "computer"),
        Market("XLF", "Financials", "Banks, cards and insurance", "account_balance"),
        Market("XLV", "Health care", "Medicine and hospitals", "medical_services"),
        Market("XLE", "Energy", "Oil and gas", "local_gas_station"),
        Market("XLI", "Industrials", "Planes, trains and machines", "factory"),
        Market("XLY", "Consumer discretionary", "Things people like to have", "shopping_bag"),
        Market("XLP", "Consumer staples", "Food, soap and other basics", "shopping_cart"),
        Market("XLU", "Utilities", "Electricity, gas and water", "bolt"),
        Market("XLC", "Communication", "Social media and phones", "smartphone"),
        Market("XLB", "Materials", "Metals, chemicals and packaging", "layers"),
        Market("XLRE", "Real estate", "Offices, shops, warehouses", "apartment"),
    ), True),
    "bonds": Group("Bonds", "A bond is a loan that pays interest.", (
        Market("GOVT", "US government", "Loans to the US government", "account_balance"),
        Market("TIP", "Inflation-protected", "Grows with prices", "shield"),
        Market("MUB", "Cities and states", "Loans to US cities and states", "location_city"),
        Market("LQD", "Strong companies", "Likely to pay back", "verified"),
        Market("HYG", "Riskier companies", "More can go wrong", "warning"),
        Market("CWB", "Convertible", "Can turn into shares", "sync_alt"),
    ), True),
    "world": Group("Around the world", "Stock markets in other countries.", (
        Market("EFA", "Rich countries", "Europe, Japan and more", "public"),
        Market("EEM", "Growing countries", "China, India and more", "trending_up"),
        Market("EWQ", "France", "", "flag:fr"), Market("EWG", "Germany", "", "flag:de"),
        Market("EWU", "United Kingdom", "", "flag:gb"), Market("EWA", "Australia", "", "flag:au"),
        Market("EWJ", "Japan", "", "flag:jp"), Market("MCHI", "China", "", "flag:cn"),
        Market("INDA", "India", "", "flag:in"), Market("EWY", "South Korea", "", "flag:kr"),
        Market("EWZ", "Brazil", "", "flag:br"), Market("EWW", "Mexico", "", "flag:mx"),
        Market("EZA", "South Africa", "", "flag:za"),
    ), True),
    "currencies": Group("Currencies", "What the money of other countries is worth.", (
        Market("EURUSD=X", "Euro", "Dollars for 1 euro", "euro", "rate"),
        Market("GBPUSD=X", "British pound", "Dollars for 1 pound", "currency_pound", "rate"),
        Market("JPY=X", "Japanese yen", "Yen for 1 dollar", "currency_yen", "rate"),
        Market("BTC-USD", "Bitcoin", "Dollars for 1 bitcoin", "currency_bitcoin"),
    )),
    "commodities": Group("Gold, oil and gas", "What metals and fuels cost.", (
        Market("GC=F", "Gold", "Dollars for one ounce", "diamond"),
        Market("CL=F", "US oil", "Dollars for one barrel", "oil_barrel"),
        Market("BZ=F", "World oil (Brent)", "Dollars for one barrel", "oil_barrel"),
        Market("NG=F", "Natural gas", "For heating and electricity", "local_fire_department"),
    )),
    "yields": Group("US interest rates", "What the US government pays each year to borrow.", (
        Market("^IRX", "3 months", "", "calendar_month", "yield"),
        Market("^FVX", "5 years", "", "calendar_month", "yield"),
        Market("^TNX", "10 years", "", "calendar_month", "yield"),
        Market("^TYX", "30 years", "", "calendar_month", "yield"),
    )),
    "styles": Group("Company size and style", "Did big or small companies do better? Value means cheaper stocks, growth means faster-growing ones.", (
        Market("IVE", "Large value", "", ""), Market("IVV", "Large", "", ""), Market("IVW", "Large growth", "", ""),
        Market("IJJ", "Medium value", "", ""), Market("IJH", "Medium", "", ""), Market("IJK", "Medium growth", "", ""),
        Market("IJS", "Small value", "", ""), Market("IJR", "Small", "", ""), Market("IJT", "Small growth", "", ""),
    ), True),
}


def _countries(*rows, kind="dollars"):
    return tuple(Market(symbol, name, about, f"flag:{flag}", kind) for symbol, name, about, flag in rows)


MORE = {
    "wi_americas": Group("Americas", "", _countries(
        ("^GSPC", "United States", "S&P 500", "us"), ("^IXIC", "US technology", "Nasdaq Composite", "us"), ("^GSPTSE", "Canada", "S&P/TSX", "ca"),
        ("^BVSP", "Brazil", "Ibovespa", "br"), ("^MXX", "Mexico", "S&P/BMV IPC", "mx"), kind="number")),
    "wi_europe": Group("Europe", "", _countries(
        ("^STOXX50E", "Eurozone", "Euro Stoxx 50", "eu"), ("^FTSE", "United Kingdom", "FTSE 100", "gb"), ("^GDAXI", "Germany", "DAX", "de"),
        ("^FCHI", "France", "CAC 40", "fr"), ("FTSEMIB.MI", "Italy", "FTSE MIB", "it"), ("^IBEX", "Spain", "IBEX 35", "es"),
        ("^AEX", "Netherlands", "AEX", "nl"), ("^SSMI", "Switzerland", "SMI", "ch"), ("^OMX", "Sweden", "OMX Stockholm 30", "se"),
        ("^BFX", "Belgium", "BEL 20", "be"), ("^ATX", "Austria", "ATX", "at"), ("XU100.IS", "Turkey", "BIST 100", "tr"), kind="number")),
    "wi_asia": Group("Asia and Pacific", "", _countries(
        ("^N225", "Japan", "Nikkei 225", "jp"), ("^NSEI", "India", "Nifty 50", "in"), ("^BSESN", "India, Mumbai", "Sensex", "in"),
        ("000001.SS", "China", "Shanghai Composite", "cn"), ("^HSI", "Hong Kong", "Hang Seng", "hk"), ("^KS11", "South Korea", "KOSPI", "kr"),
        ("^TWII", "Taiwan", "TAIEX", "tw"), ("^AXJO", "Australia", "S&P/ASX 200", "au"), ("^NZ50", "New Zealand", "S&P/NZX 50", "nz"),
        ("^STI", "Singapore", "Straits Times", "sg"), ("^JKSE", "Indonesia", "IDX Composite", "id"), ("^KLSE", "Malaysia", "KLCI", "my"), kind="number")),
    "wi_africa": Group("Middle East and Africa", "", _countries(
        ("^TA125.TA", "Israel", "TA-125", "il"), ("^TASI.SR", "Saudi Arabia", "Tadawul", "sa"), ("^J203.JO", "South Africa", "JSE All Share", "za"),
        ("^CASE30", "Egypt", "EGX 30", "eg"), kind="number")),
    "ct_americas": Group("Americas", "", _countries(
        ("SPY", "United States", "", "us"), ("EWC", "Canada", "", "ca"), ("EWZ", "Brazil", "", "br"), ("EWW", "Mexico", "", "mx"), ("ARGT", "Argentina", "", "ar"),
        ("ECH", "Chile", "", "cl"), ("EPU", "Peru", "", "pe")), True),
    "ct_europe": Group("Europe", "", _countries(
        ("EWU", "United Kingdom", "", "gb"), ("EWG", "Germany", "", "de"), ("EWQ", "France", "", "fr"), ("EWI", "Italy", "", "it"), ("EWP", "Spain", "", "es"),
        ("EWN", "Netherlands", "", "nl"), ("EWL", "Switzerland", "", "ch"), ("EWD", "Sweden", "", "se"), ("NORW", "Norway", "", "no"), ("EDEN", "Denmark", "", "dk"),
        ("EPOL", "Poland", "", "pl"), ("GREK", "Greece", "", "gr"), ("TUR", "Turkey", "", "tr")), True),
    "ct_asia": Group("Asia and Pacific", "", _countries(
        ("EWJ", "Japan", "", "jp"), ("INDA", "India", "", "in"), ("MCHI", "China", "", "cn"), ("EWH", "Hong Kong", "", "hk"), ("EWY", "South Korea", "", "kr"),
        ("EWT", "Taiwan", "", "tw"), ("EWA", "Australia", "", "au"), ("ENZL", "New Zealand", "", "nz"), ("EWS", "Singapore", "", "sg"), ("EIDO", "Indonesia", "", "id"),
        ("EWM", "Malaysia", "", "my"), ("THD", "Thailand", "", "th"), ("EPHE", "Philippines", "", "ph"), ("VNM", "Vietnam", "", "vn")), True),
    "ct_africa": Group("Middle East and Africa", "", _countries(
        ("EIS", "Israel", "", "il"), ("KSA", "Saudi Arabia", "", "sa"), ("EZA", "South Africa", "", "za")), True),
    "fx_dollars": Group("Dollars for one", "", (
        Market("EURUSD=X", "Euro", "", "flag:eu", "rate"), Market("GBPUSD=X", "British pound", "", "flag:gb", "rate"),
        Market("AUDUSD=X", "Australian dollar", "", "flag:au", "rate"), Market("NZDUSD=X", "New Zealand dollar", "", "flag:nz", "rate"))),
    "fx_per_dollar": Group("One dollar buys", "", _countries(
        ("INR=X", "Indian rupee", "", "in"), ("JPY=X", "Japanese yen", "", "jp"), ("CNY=X", "Chinese yuan", "", "cn"), ("CAD=X", "Canadian dollar", "", "ca"),
        ("CHF=X", "Swiss franc", "", "ch"), ("KRW=X", "South Korean won", "", "kr"), ("MXN=X", "Mexican peso", "", "mx"), ("BRL=X", "Brazilian real", "", "br"),
        ("SGD=X", "Singapore dollar", "", "sg"), ("SEK=X", "Swedish krona", "", "se"), ("TRY=X", "Turkish lira", "", "tr"), ("ZAR=X", "South African rand", "", "za"), kind="rate")),
    "fx_other": Group("Dollar index and crypto", "", (
        Market("DX-Y.NYB", "US dollar index", "Against six currencies", "attach_money", "number"),
        Market("BTC-USD", "Bitcoin", "Dollars for 1 bitcoin", "currency_bitcoin"), Market("ETH-USD", "Ethereum", "Dollars for 1 ether", "token"))),
    "cm_energy": Group("Energy", "", (
        Market("CL=F", "US oil", "One barrel", "oil_barrel"), Market("BZ=F", "World oil (Brent)", "One barrel", "oil_barrel"),
        Market("NG=F", "Natural gas", "One million BTU", "local_fire_department"), Market("RB=F", "Gasoline", "One gallon", "local_gas_station"),
        Market("HO=F", "Heating oil", "One gallon", "mode_heat"))),
    "cm_metals": Group("Metals", "", (
        Market("GC=F", "Gold", "One ounce", "diamond"), Market("SI=F", "Silver", "One ounce", "diamond"), Market("PL=F", "Platinum", "One ounce", "diamond"),
        Market("PA=F", "Palladium", "One ounce", "diamond"), Market("HG=F", "Copper", "One pound", "cable"), Market("ALI=F", "Aluminum", "One ton", "layers"))),
    "cm_farm": Group("Farming", "", (
        Market("ZC=F", "Corn", "One bushel", "grass", "cents"), Market("ZW=F", "Wheat", "One bushel", "bakery_dining", "cents"),
        Market("ZS=F", "Soybeans", "One bushel", "eco", "cents"), Market("KC=F", "Coffee", "One pound", "coffee", "cents"),
        Market("SB=F", "Sugar", "One pound", "icecream", "cents"), Market("CC=F", "Cocoa", "One ton", "cookie"),
        Market("CT=F", "Cotton", "One pound", "checkroom", "cents"), Market("OJ=F", "Orange juice", "One pound", "nutrition", "cents"),
        Market("LE=F", "Cattle", "One pound", "lunch_dining", "cents"), Market("HE=F", "Hogs", "One pound", "savings", "cents"))),
    "cb_grade": Group("By how safe", "", (
        Market("QLTA", "Safest companies", "Rated AAA to A", "verified"), Market("LQD", "Strong companies", "Rated BBB or better", "verified"),
        Market("LQDB", "Just strong enough", "Rated BBB", "thumb_up"), Market("ANGL", "Fallen angels", "Used to be strong", "trending_down"),
        Market("HYG", "Riskier companies", "Rated BB or lower", "warning"), Market("BKLN", "Risky bank loans", "The rate moves with the Fed's", "account_balance"),
        Market("EMB", "Growing countries", "Governments, in dollars", "public"), Market("CWB", "Convertible", "Can turn into shares", "sync_alt"),
        Market("PFF", "Preferred shares", "Between a bond and a share", "star")), True),
    "cb_length": Group("By how long", "", (
        Market("VCSH", "Short loans", "1 to 5 years", "hourglass_top"), Market("VCIT", "Medium loans", "5 to 10 years", "hourglass_bottom"),
        Market("VCLT", "Long loans", "10 years or more", "hourglass_full"), Market("SHYG", "Short and risky", "Up to 5 years", "warning"),
        Market("FLOT", "Changing rate", "Up to 5 years", "waves")), True),
    "gb_length": Group("US government", "", (
        Market("BIL", "Up to 3 months", "", "hourglass_top"), Market("SHY", "1 to 3 years", "", "hourglass_top"), Market("IEI", "3 to 7 years", "", "hourglass_bottom"),
        Market("IEF", "7 to 10 years", "", "hourglass_bottom"), Market("TLT", "20 years or more", "", "hourglass_full"),
        Market("TIP", "Inflation-protected", "Grows with prices", "shield")), True),
    "factors": Group("Kinds of stocks", "", (
        Market("SPY", "The whole market", "S&P 500", "groups"), Market("MTUM", "Recent winners", "Momentum", "rocket_launch"),
        Market("QUAL", "Strong businesses", "Quality", "workspace_premium"), Market("VLUE", "Cheap stocks", "Value", "sell"),
        Market("VUG", "Fast growers", "Growth", "trending_up"), Market("USMV", "Calm stocks", "Low volatility", "spa"),
        Market("SPHB", "Wild stocks", "High beta", "speed"), Market("SIZE", "Smaller giants", "Size", "compress"),
        Market("VYM", "Dividend payers", "High dividend", "payments"), Market("RSP", "Every company equal", "Equal weight", "balance")), True),
}
MARKETS = {market.symbol: market for group in [*MORE.values(), *GROUPS.values()] for market in group.markets}


def markets(group):
    return (GROUPS.get(group) or MORE[group]).markets


def title(group):
    return (GROUPS.get(group) or MORE[group]).title

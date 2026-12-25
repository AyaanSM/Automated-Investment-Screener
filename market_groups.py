"""What the Market Dashboard lists: every market by group, with a plain name and a few plain words about it.

Only a list, so the job that collects prices, the charts and the pages can share it. A fund stands in for a
market when the market itself has no single price: XLE is a fund that holds the large energy companies.
"""

from typing import NamedTuple


class Market(NamedTuple):
    symbol: str  # at Yahoo Finance
    name: str
    about: str
    icon: str  # a Material symbol, or "flag:" and a country code for a file in flags/
    kind: str = "dollars"  # how the price is written: dollars, number, rate or yield


class Group(NamedTuple):
    title: str
    about: str
    markets: tuple
    funds: bool = False  # measured with funds


GROUPS = {
    "us": Group("US stock market", "Many companies added up into one number.", (
        Market("^GSPC", "S&P 500", "500 of the biggest US companies", "groups", "number"),
        Market("^DJI", "Dow 30", "30 famous US companies", "star", "number"),
        Market("^NDX", "Nasdaq 100", "100 big companies, many in technology", "memory", "number"),
        Market("^RUT", "Small companies", "About 2,000 smaller US companies", "storefront", "number"),
        Market("^VIX", "Fear gauge (VIX)", "Goes up when people are nervous", "speed", "number"),
    )),
    "sectors": Group("Sectors", "The kinds of companies that went up or down.", (
        Market("XLK", "Technology", "Computers, chips and software", "computer"),
        Market("XLF", "Financials", "Banks, cards and insurance", "account_balance"),
        Market("XLV", "Health care", "Medicine, hospitals and health plans", "medical_services"),
        Market("XLE", "Energy", "Oil and gas", "local_gas_station"),
        Market("XLI", "Industrials", "Planes, trains and machines", "factory"),
        Market("XLY", "Consumer discretionary", "Things people like to have", "shopping_bag"),
        Market("XLP", "Consumer staples", "Food, soap and other basics", "shopping_cart"),
        Market("XLU", "Utilities", "Electricity, gas and water", "bolt"),
        Market("XLC", "Communication", "Search, social media and phone service", "smartphone"),
        Market("XLB", "Materials", "Metals, chemicals and packaging", "layers"),
        Market("XLRE", "Real estate", "Owners of buildings, towers and warehouses", "apartment"),
    ), True),
    "bonds": Group("Bonds", "A bond is a loan that pays interest.", (
        Market("GOVT", "US government", "Loans to the US government", "account_balance"),
        Market("TIP", "Inflation-protected", "Government loans that grow with prices", "shield"),
        Market("MUB", "Cities and states", "Loans to US cities and states", "location_city"),
        Market("LQD", "Strong companies", "Loans to companies likely to pay back", "verified"),
        Market("HYG", "Riskier companies", "They pay more interest, because more can go wrong", "warning"),
        Market("CWB", "Convertible", "Loans that can turn into shares", "sync_alt"),
    ), True),
    "world": Group("Around the world", "Stock markets in other countries.", (
        Market("EFA", "Rich countries", "Europe, Japan, Australia and more", "public"),
        Market("EEM", "Growing countries", "China, India, Brazil and more", "trending_up"),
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
        Market("JPY=X", "Japanese yen", "Yen for 1 dollar. Up means a weaker yen", "currency_yen", "rate"),
        Market("BTC-USD", "Bitcoin", "Dollars for 1 bitcoin, day and night", "currency_bitcoin"),
    )),
    "commodities": Group("Gold, oil and gas", "What metals and fuels cost.", (
        Market("GC=F", "Gold", "Dollars for one ounce", "diamond"),
        Market("CL=F", "US oil", "Dollars for one barrel", "oil_barrel"),
        Market("BZ=F", "World oil (Brent)", "Dollars for one barrel", "oil_barrel"),
        Market("NG=F", "Natural gas", "For heating and electricity", "local_fire_department"),
    )),
    "yields": Group("US interest rates", "What the US government pays each year to borrow.", (
        Market("^IRX", "For 3 months", "", "calendar_month", "yield"),
        Market("^FVX", "For 5 years", "", "calendar_month", "yield"),
        Market("^TNX", "For 10 years", "", "calendar_month", "yield"),
        Market("^TYX", "For 30 years", "", "calendar_month", "yield"),
    )),
    "styles": Group("Size and style", "Did big or small companies do better? Value means cheaper stocks, growth means faster-growing ones.", (
        Market("IVE", "Large, value", "", ""), Market("IVV", "Large, all", "", ""), Market("IVW", "Large, growth", "", ""),
        Market("IJJ", "Medium, value", "", ""), Market("IJH", "Medium, all", "", ""), Market("IJK", "Medium, growth", "", ""),
        Market("IJS", "Small, value", "", ""), Market("IJR", "Small, all", "", ""), Market("IJT", "Small, growth", "", ""),
    ), True),
}
MARKETS = {market.symbol: market for group in GROUPS.values() for market in group.markets}

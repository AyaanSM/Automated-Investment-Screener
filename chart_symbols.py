"""The indexes, funds, currencies and commodities that have price bars, besides the stocks. No Streamlit and no Yahoo.

fetch_bars.py collects them and any chart can show them. To add one, add its Yahoo symbol and a plain name here
or in market_groups.py, then run
the "Update price bars" workflow.
"""

import market_groups

INDEXES = {
    "^GSPC": "S&P 500 index", "^DJI": "Dow Jones index", "^IXIC": "Nasdaq Composite index", "^NDX": "Nasdaq 100 index",
    "^RUT": "Russell 2000 index, small companies", "^VIX": "Fear gauge (VIX)", "^TNX": "10-year Treasury yield, percent",
    "^FVX": "5-year Treasury yield, percent", "^TYX": "30-year Treasury yield, percent", "^IRX": "3-month Treasury yield, percent",
}
FUNDS = {"SPY": "S&P 500 (SPDR fund)", "QQQ": "Nasdaq 100 (Invesco fund)", "DIA": "Dow 30 (SPDR fund)", "IWM": "Russell 2000, small companies (iShares fund)"}
SECTORS = {
    "XLK": "Technology (sector fund)", "XLF": "Financials (sector fund)", "XLV": "Health care (sector fund)", "XLE": "Energy (sector fund)",
    "XLI": "Industrials (sector fund)", "XLY": "Consumer discretionary (sector fund)", "XLP": "Consumer staples (sector fund)",
    "XLU": "Utilities (sector fund)", "XLC": "Communications (sector fund)", "XLB": "Materials (sector fund)", "XLRE": "Real estate (sector fund)",
}
STYLES = {
    "IVE": "Large value companies (fund)", "IVW": "Large growth companies (fund)", "IVV": "Large companies (fund)",
    "IJJ": "Mid-size value companies (fund)", "IJH": "Mid-size companies (fund)",
    "IJK": "Mid-size growth companies (fund)", "IJS": "Small value companies (fund)", "IJR": "Small companies (fund)", "IJT": "Small growth companies (fund)",
}
BONDS = {
    "AGG": "US bonds (fund)", "GOVT": "US Treasuries (fund)", "TLT": "Long US Treasuries (fund)", "TIP": "Inflation-protected Treasuries (fund)",
    "MUB": "City and state bonds (fund)", "LQD": "High-grade company bonds (fund)", "HYG": "High-yield company bonds (fund)", "CWB": "Convertible bonds (fund)",
}
WORLD = {
    "VT": "Whole world (fund)", "EFA": "Developed markets (fund)", "VEA": "Developed markets, wider (fund)", "EEM": "Emerging markets (fund)",
    "EWQ": "France (fund)", "EWG": "Germany (fund)", "EWU": "United Kingdom (fund)", "EWA": "Australia (fund)", "EWJ": "Japan (fund)",
    "MCHI": "China (fund)", "EZA": "South Africa (fund)", "EWZ": "Brazil (fund)", "EWW": "Mexico (fund)", "INDA": "India (fund)", "EWY": "South Korea (fund)",
}
CURRENCIES = {
    "DX-Y.NYB": "US dollar index", "EURUSD=X": "Euro in US dollars", "GBPUSD=X": "British pound in US dollars", "JPY=X": "Japanese yen for one US dollar",
    "BTC-USD": "Bitcoin",
}
COMMODITIES = {
    "GC=F": "Gold", "SI=F": "Silver", "HG=F": "Copper", "CL=F": "Crude oil (WTI)", "BZ=F": "Crude oil (Brent)", "NG=F": "Natural gas",
}
# Everything else the Market Dashboard lists, named as it is there. A number that isn't in dollars is an index.
MORE = {
    market.symbol: f"{market.name} (fund)" if group.funds else f"{market.name}, {market.about}" if market.kind == "number" else market.name
    for group in market_groups.MORE.values() for market in group.markets
}
NAMES = {**MORE, **FUNDS, **INDEXES, **SECTORS, **STYLES, **BONDS, **WORLD, **CURRENCIES, **COMMODITIES}


def decimals(symbol):
    """Currencies move in the fourth decimal."""
    return 4 if symbol.endswith("USD=X") or symbol in ("CNY=X", "CAD=X", "CHF=X", "SGD=X", "BRL=X") else 2

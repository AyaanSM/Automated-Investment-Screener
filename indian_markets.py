"""India's indexes and funds that have price bars, with plain names. No Streamlit and no Yahoo.

The counterpart of chart_symbols.py. Every symbol was checked to have daily prices at Yahoo on 2026-12-25.
"""

INDEXES = {
    "^NSEI": "Nifty 50 index", "^BSESN": "Sensex index", "^CRSLDX": "Nifty 500 index", "NIFTYMIDCAP150.NS": "Nifty Midcap 150 index, medium companies",
    "^INDIAVIX": "Fear gauge (India VIX)",
}
SECTORS = {
    "^NSEBANK": "Banks (Nifty Bank index)", "NIFTY_FIN_SERVICE.NS": "Financial services (Nifty index)", "^CNXIT": "Technology (Nifty IT index)",
    "^CNXPHARMA": "Medicines (Nifty Pharma index)", "^CNXAUTO": "Cars and motorbikes (Nifty Auto index)", "^CNXFMCG": "Everyday goods (Nifty FMCG index)",
    "^CNXMETAL": "Metals (Nifty Metal index)", "^CNXENERGY": "Energy (Nifty Energy index)", "^CNXREALTY": "Property (Nifty Realty index)",
    "^CNXINFRA": "Infrastructure (Nifty index)", "^CNXPSUBANK": "Government-owned banks (Nifty PSU Bank index)",
}
FUNDS = {"NIFTYBEES.NS": "Nifty 50 (Nippon India fund)", "GOLDBEES.NS": "Gold in rupees (Nippon India fund)"}
CURRENCIES = {"INR=X": "Indian rupees for one US dollar"}
NAMES = {**INDEXES, **SECTORS, **FUNDS, **CURRENCIES}

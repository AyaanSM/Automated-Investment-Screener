"""Downloads what the Portfolio X-ray and the Funds page need to know about popular funds. Takes about two minutes.

Usage:  python fetch_funds.py

Many people own index funds next to single stocks, so the X-ray looks inside them.

Writes  data/funds.csv          one row per fund: name, share held in stocks, and sector weights
        data/fund_holdings.csv  the largest holdings of each fund (Yahoo lists at most ten)
        data/fund_prices.csv    one year of daily adjusted closes, one column per fund
        data/fund_monthly.csv   ten years of month-end adjusted closes, for the Funds and Returns pages

All weights are decimals (0.15 = 15%). Sector weights are shares of the fund's stocks.
"""

import sys
import time

import pandas as pd
import yfinance as yf

import fetch_data as source

# Leveraged and inverse funds are left out: their holdings are swaps, which say nothing about sectors.
FUNDS = {
    "SPY": "SPDR S&P 500", "VOO": "Vanguard S&P 500", "IVV": "iShares Core S&P 500",
    "SPYM": "State Street SPDR Portfolio S&P 500",
    "RSP": "Invesco S&P 500 Equal Weight", "VTI": "Vanguard Total Stock Market",
    "ITOT": "iShares Core S&P Total US Market", "SCHB": "Schwab US Broad Market",
    "SCHX": "Schwab US Large-Cap", "VV": "Vanguard Large-Cap", "DIA": "SPDR Dow Jones Industrial Average",
    "QQQ": "Invesco QQQ (Nasdaq-100)", "QQQM": "Invesco Nasdaq-100",
    "VUG": "Vanguard Growth", "IWF": "iShares Russell 1000 Growth", "SCHG": "Schwab US Large-Cap Growth",
    "MGK": "Vanguard Mega Cap Growth", "VTV": "Vanguard Value", "IWD": "iShares Russell 1000 Value",
    "IWM": "iShares Russell 2000", "IJR": "iShares Core S&P Small-Cap", "IJH": "iShares Core S&P Mid-Cap",
    "VB": "Vanguard Small-Cap", "VO": "Vanguard Mid-Cap", "AVUV": "Avantis US Small Cap Value",
    "SCHD": "Schwab US Dividend Equity", "VYM": "Vanguard High Dividend Yield",
    "VIG": "Vanguard Dividend Appreciation", "DGRO": "iShares Core Dividend Growth",
    "JEPI": "JPMorgan Equity Premium Income", "JEPQ": "JPMorgan Nasdaq Equity Premium Income",
    "USMV": "iShares MSCI USA Min Vol Factor", "QUAL": "iShares MSCI USA Quality Factor",
    "MTUM": "iShares MSCI USA Momentum Factor",
    "XLK": "Technology Select Sector SPDR", "XLF": "Financial Select Sector SPDR",
    "XLV": "Health Care Select Sector SPDR", "XLE": "Energy Select Sector SPDR",
    "XLI": "Industrial Select Sector SPDR", "XLY": "Consumer Discretionary Select Sector SPDR",
    "XLP": "Consumer Staples Select Sector SPDR", "XLU": "Utilities Select Sector SPDR",
    "XLC": "Communication Services Select Sector SPDR", "XLB": "Materials Select Sector SPDR",
    "XLRE": "Real Estate Select Sector SPDR", "VGT": "Vanguard Information Technology",
    "SMH": "VanEck Semiconductor", "SOXX": "iShares Semiconductor", "ARKK": "ARK Innovation",
    "VNQ": "Vanguard Real Estate", "VXUS": "Vanguard Total International Stock",
    "VEA": "Vanguard FTSE Developed Markets", "VWO": "Vanguard FTSE Emerging Markets",
    "IEFA": "iShares Core MSCI EAFE", "IEMG": "iShares Core MSCI Emerging Markets",
    "VT": "Vanguard Total World Stock", "BND": "Vanguard Total Bond Market",
    "AGG": "iShares Core US Aggregate Bond", "TLT": "iShares 20+ Year Treasury Bond",
    "SGOV": "iShares 0-3 Month Treasury Bond", "BNDX": "Vanguard Total International Bond",
    "GLD": "SPDR Gold Shares", "IAU": "iShares Gold Trust", "SLV": "iShares Silver Trust",
    "IBIT": "iShares Bitcoin Trust",
}
# The largest mutual funds, which are what most workplace retirement plans offer. Priced once a day.
MUTUAL_FUNDS = {
    "VFIAX": "Vanguard 500 Index", "FXAIX": "Fidelity 500 Index", "SWPPX": "Schwab S&P 500 Index",
    "VTSAX": "Vanguard Total Stock Market Index", "FSKAX": "Fidelity Total Market Index",
    "SWTSX": "Schwab Total Stock Market Index", "VIGAX": "Vanguard Growth Index", "VIMAX": "Vanguard Mid-Cap Index",
    "VSMAX": "Vanguard Small-Cap Index", "VTIAX": "Vanguard Total International Stock Index",
    "VBTLX": "Vanguard Total Bond Market Index", "FXNAX": "Fidelity US Bond Index",
    "FCNTX": "Fidelity Contrafund", "FBGRX": "Fidelity Blue Chip Growth", "FDGRX": "Fidelity Growth Company",
    "FMAGX": "Fidelity Magellan", "FLPSX": "Fidelity Low-Priced Stock", "FBALX": "Fidelity Balanced",
    "AGTHX": "American Funds Growth Fund of America", "AIVSX": "American Funds Investment Company of America",
    "ANCFX": "American Funds Fundamental Investors", "AWSHX": "American Funds Washington Mutual",
    "ANWPX": "American Funds New Perspective", "ABALX": "American Funds American Balanced",
    "DODGX": "Dodge & Cox Stock", "DODIX": "Dodge & Cox Income", "VPMAX": "Vanguard PRIMECAP",
    "VWENX": "Vanguard Wellington", "VWIAX": "Vanguard Wellesley Income", "VWUAX": "Vanguard US Growth",
    "VDIGX": "Vanguard Dividend Growth", "TRBCX": "T. Rowe Price Blue Chip Growth",
    "PRWCX": "T. Rowe Price Capital Appreciation", "PRGFX": "T. Rowe Price Growth Stock",
    "PRNHX": "T. Rowe Price New Horizons", "PIMIX": "PIMCO Income", "MADVX": "BlackRock Equity Dividend",
    "JLGMX": "JPMorgan Large Cap Growth", "OAKMX": "Oakmark", "PARNX": "Parnassus Mid Cap Growth",
}
FUNDS |= MUTUAL_FUNDS
# Yahoo spells sectors differently for funds than for stocks.
FUND_SECTORS = {
    "technology": "Information Technology", "communication_services": "Communication Services",
    "consumer_cyclical": "Consumer Discretionary", "consumer_defensive": "Consumer Staples",
    "healthcare": "Health Care", "financial_services": "Financials", "industrials": "Industrials",
    "energy": "Energy", "utilities": "Utilities", "realestate": "Real Estate",
    "basic_materials": "Materials",
}
MIN_FUND_COVERAGE = 0.9
TRIES = 3


def describe(ticker, assets):
    """Cost, size and kind of a fund. Anything Yahoo leaves out stays blank."""
    info = yf.Ticker(ticker).info or {}
    # netExpenseRatio is in percent and the annual report's figure is a decimal.
    cost = source.to_number(info.get("netExpenseRatio"))
    return {
        "kind": "Mutual fund" if ticker in MUTUAL_FUNDS else "ETF", "category": info.get("category"),
        "expenseRatio": cost / 100 if cost is not None else source.to_number(info.get("annualReportExpenseRatio")),
        "yield": source.to_number(info.get("yield")), "assets": source.to_number(info.get("totalAssets") or info.get("netAssets")),
        "bondShare": assets.get("bondPosition"), "started": source.to_date(info.get("fundInceptionDate")),
    }


def fetch_fund(ticker):
    """Return (row, holdings) for one fund, or None if Yahoo has nothing usable."""
    for attempt in range(TRIES):
        try:
            data = yf.Ticker(ticker).funds_data
            sectors, assets, top = data.sector_weightings, data.asset_classes, data.top_holdings
            if not assets:
                return None
            row = {"ticker": ticker, "name": FUNDS[ticker], "stockShare": assets.get("stockPosition") or 0.0}
            row.update(describe(ticker, assets))
            row.update({name: sectors.get(key, 0.0) for key, name in FUND_SECTORS.items()})
            holdings = [
                {"fund": ticker, "ticker": symbol, "weight": weight}
                for symbol, weight in top["Holding Percent"].items()
            ]
            return row, holdings
        except Exception as exc:
            print(f"    {ticker}: {type(exc).__name__}")
            time.sleep(5 * (attempt + 1))
    return None


def main():
    rows, holdings = [], []
    for ticker in FUNDS:
        print(ticker, flush=True)
        result = fetch_fund(ticker)
        if result:
            rows.append(result[0])
            holdings.extend(result[1])
        time.sleep(source.REQUEST_DELAY)
    prices = source.fetch_prices([row["ticker"] for row in rows]) if rows else pd.DataFrame()

    needed = MIN_FUND_COVERAGE * len(FUNDS)
    if len(rows) < needed or prices.shape[1] < needed or "SPY" not in prices:
        print(f"NOT SAVED: got {len(rows)} funds and {prices.shape[1]} price histories of {len(FUNDS)}. "
              "Any existing files were left untouched. Try again in an hour.")
        return 1

    source.DATA_DIR.mkdir(exist_ok=True)
    source.save_csv(pd.DataFrame(rows), source.DATA_DIR / "funds.csv", index=False)
    source.save_csv(pd.DataFrame(holdings), source.DATA_DIR / "fund_holdings.csv", index=False)
    source.save_csv(prices, source.DATA_DIR / "fund_prices.csv", index=True)
    monthly = source.fetch_monthly([ticker for ticker in prices if ticker != "SPY"])
    if monthly.shape[1] >= needed:
        source.save_csv(monthly, source.DATA_DIR / "fund_monthly.csv", index=True)
    else:
        print("Kept the old monthly fund prices: too few answered")
    print(f"Saved {len(rows)} funds. Missing: {sorted(set(FUNDS) - set(prices.columns)) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

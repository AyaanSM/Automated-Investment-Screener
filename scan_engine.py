"""Stock scans: the metrics, the query language and the ready-made scans.

Pure logic: no Streamlit, no network and no file access. A scan is a line of text such as

    Return on equity > 15 AND Forward P/E < 20 AND Total debt < 2 * EBITDA

Every ready-made scan is written in the same language, so anyone can read exactly what it asks for and
change it. Text typed by a visitor is parsed here and never handed to eval().

A blank number fails every comparison it appears in, including behind NOT, because it can't be checked.
"""

import re
from typing import NamedTuple

import numpy as np
import pandas as pd

PERCENT, TIMES, NUMBER, BILLIONS, DAYS, COUNT = "%", "x", "", "$B", "days", "count"
MAX_LENGTH = 1000
MAX_DEPTH = 10  # an opening bracket is read two ways, so deep nesting would get slow


class Field(NamedTuple):
    column: str
    unit: str
    group: str
    about: str
    aliases: tuple = ()


PRICE, TREND, VALUE, PROFIT, GROWTH, BALANCE, OWNERS, EVENTS, RISK = (
    "Price and returns", "Trend", "Valuation", "Profitability", "Growth", "Balance sheet", "Owners",
    "Results and events", "Risk",
)

FIELDS = {
    "Price": Field("price", NUMBER, PRICE, "Latest share price in dollars"),
    "Market cap": Field("marketCap", BILLIONS, PRICE, "Value of the whole company, in billions of dollars"),
    "1-day return": Field("return1d", PERCENT, PRICE, "Change on the last trading day"),
    "1-week return": Field("return1w", PERCENT, PRICE, "Change over 5 trading days"),
    "1-month return": Field("return1m", PERCENT, PRICE, "Change over 21 trading days"),
    "3-month return": Field("return3m", PERCENT, PRICE, "Change over 63 trading days"),
    "6-month return": Field("return6m", PERCENT, PRICE, "Change over 126 trading days"),
    "1-year return": Field("return1y", PERCENT, PRICE, "Change over a year, dividends included"),
    "3-year return": Field("return3y", PERCENT, PRICE, "Average yearly return over 3 years, dividends included"),
    "5-year return": Field("return5y", PERCENT, PRICE, "Average yearly return over 5 years, dividends included"),
    "10-year return": Field("return10y", PERCENT, PRICE, "Average yearly return over 10 years, dividends included"),
    "Below 52-week high": Field("belowHigh", PERCENT, PRICE, "How far under the highest close of the past year"),
    "Above 52-week low": Field("aboveLow", PERCENT, PRICE, "How far over the lowest close of the past year"),
    "Below all-time high": Field("belowAllTimeHigh", PERCENT, PRICE, "How far under the highest price ever"),
    "Upside to analyst target": Field("analystUpside", PERCENT, PRICE, "Gap between the price and the average analyst target"),
    "Dollar volume": Field("dollarVolume", BILLIONS, PRICE, "Average value of shares traded a day, in billions"),

    "RSI": Field("rsi", NUMBER, TREND, "14-day momentum from 0 to 100. Under 30 is called oversold and over 70 overbought"),
    "Strength": Field("strength", NUMBER, TREND, "Rank of the stock's returns from 0 to 100. The last 3 months count double", ("Relative strength",)),
    "Above 50-day average": Field("overAverage50", PERCENT, TREND, "Price against its 50-day average. Negative means below"),
    "Above 200-day average": Field("overAverage200", PERCENT, TREND, "Price against its 200-day average. Negative means below"),
    "50-day over 200-day average": Field("average50Over200", PERCENT, TREND, "Gap between the two averages. Positive in an uptrend"),
    "200-day average slope": Field("average200Slope", PERCENT, TREND, "Change of the 200-day average over the last month"),
    "Days since golden cross": Field("sinceGoldenCross", DAYS, TREND, "Trading days since the 50-day average rose above the 200-day"),
    "Days since death cross": Field("sinceDeathCross", DAYS, TREND, "Trading days since the 50-day average fell below the 200-day"),
    "Days since 52-week high": Field("sinceHigh", DAYS, TREND, "Trading days since the highest close of the past year"),
    "Days since 52-week low": Field("sinceLow", DAYS, TREND, "Trading days since the lowest close of the past year"),
    "Above old 3-year high": Field("overOldHigh", PERCENT, TREND, "Price against the best month-end of the 3 years before the last quarter"),
    "Volume surge": Field("volumeSurge", TIMES, TREND, "Shares traded a day over 10 days, against the 3-month average"),
    "3-month return vs SPY": Field("vsMarket3m", PERCENT, TREND, "Points ahead of SPY over 3 months"),
    "1-year return vs SPY": Field("vsMarket1y", PERCENT, TREND, "Points ahead of SPY over a year"),
    "3-month return vs sector": Field("vsSector3m", PERCENT, TREND, "Points ahead of the sector's median stock over 3 months"),
    "1-year return vs sector": Field("vsSector1y", PERCENT, TREND, "Points ahead of the sector's median stock over a year"),

    "Forward P/E": Field("forwardPE", NUMBER, VALUE, "Price against next year's expected earnings", ("Forward PE",)),
    "P/E": Field("trailingPE", NUMBER, VALUE, "Price against the last twelve months' earnings", ("PE", "Trailing P/E")),
    "PEG": Field("pegRatio", NUMBER, VALUE, "P/E divided by expected growth"),
    "Price to book": Field("priceToBook", NUMBER, VALUE, "Price against the net assets in the accounts", ("P/B", "PB")),
    "Price to sales": Field("priceToSales", NUMBER, VALUE, "Price against yearly sales", ("P/S", "PS")),
    "EV to EBITDA": Field("evToEbitda", NUMBER, VALUE, "Company value with debt, against earnings before interest, tax and depreciation", ("EV/EBITDA",)),
    "Free cash flow yield": Field("fcfYield", PERCENT, VALUE, "Free cash flow against market cap", ("FCF yield",)),
    "Earnings yield": Field("earningsYield", PERCENT, VALUE, "Operating income against company value with debt"),
    "Dividend yield": Field("dividendYield", PERCENT, VALUE, "Yearly dividend against the price"),
    "Payout ratio": Field("payoutRatio", PERCENT, VALUE, "Share of earnings paid out as dividends"),
    "Magic formula rank": Field("magicRank", COUNT, VALUE, "Joint rank on earnings yield and return on capital. 1 is best. Leaves out financials and utilities"),

    "Return on equity": Field("returnOnEquity", PERCENT, PROFIT, "Profit against shareholders' equity", ("ROE",)),
    "Return on assets": Field("returnOnAssets", PERCENT, PROFIT, "Profit against everything the company owns", ("ROA",)),
    "ROCE": Field("roce", PERCENT, PROFIT, "Operating income against equity plus debt", ("Return on capital employed",)),
    "Gross margin": Field("grossMargins", PERCENT, PROFIT, "Share of sales left after direct costs"),
    "Operating margin": Field("operatingMargins", PERCENT, PROFIT, "Share of sales left after running costs, latest quarter", ("OPM",)),
    "Net margin": Field("profitMargins", PERCENT, PROFIT, "Share of sales left as profit"),
    "Piotroski score": Field("piotroski", COUNT, PROFIT, "Nine yes or no tests of improving finances. 9 is best", ("F-score",)),
    "Weakest yearly ROE": Field("weakestRoe", PERCENT, PROFIT, "Worst return on equity in up to 10 years, 5 at least"),
    "Years of positive free cash flow": Field("positiveFcfYears", COUNT, PROFIT, "Out of the last 11 years on file"),

    "Revenue growth": Field("revenueGrowth", PERCENT, GROWTH, "Latest quarter against a year earlier, from Yahoo", ("Sales growth",)),
    "Profit growth": Field("quarterIncomeGrowth", PERCENT, GROWTH, "Latest quarter's net income against a year earlier. Blank if either was a loss"),
    "3-year sales growth": Field("revenueGrowth3y", PERCENT, GROWTH, "Average per year"),
    "5-year sales growth": Field("revenueGrowth5y", PERCENT, GROWTH, "Average per year"),
    "10-year sales growth": Field("revenueGrowth10y", PERCENT, GROWTH, "Average per year"),
    "5-year profit growth": Field("incomeGrowth5y", PERCENT, GROWTH, "Average per year"),
    "Weakest yearly sales growth": Field("weakestSalesGrowth", PERCENT, GROWTH, "Worst year in up to 10, 5 at least"),
    "Sales speed-up": Field("salesSpeedup", PERCENT, GROWTH, "Points by which the latest quarter grew faster than the year as a whole"),
    "Operating margin change": Field("quarterMarginChange", PERCENT, GROWTH, "Points gained since the same quarter a year earlier"),
    "Quarterly profit": Field("quarterIncomeB", BILLIONS, GROWTH, "Latest quarter's net income, in billions"),
    "Quarterly profit a year ago": Field("quarterIncomeYearAgoB", BILLIONS, GROWTH, "In billions"),

    "Debt to equity": Field("debtToEquity", TIMES, BALANCE, "Total debt against shareholders' equity", ("D/E",)),
    "Current ratio": Field("currentRatio", TIMES, BALANCE, "Assets due within a year against bills due within a year"),
    "Cash": Field("totalCashB", BILLIONS, BALANCE, "Cash and short-term investments, in billions"),
    "Total debt": Field("totalDebtB", BILLIONS, BALANCE, "In billions", ("Debt",)),
    "Free cash flow": Field("freeCashflowB", BILLIONS, BALANCE, "Past twelve months, in billions", ("FCF",)),
    "Sales": Field("totalRevenueB", BILLIONS, BALANCE, "Past twelve months, in billions", ("Revenue",)),
    "EBITDA": Field("ebitdaB", BILLIONS, BALANCE, "Earnings before interest, tax and depreciation, in billions"),
    "1-year debt change": Field("debtChange1y", PERCENT, BALANCE, "Negative means debt was paid down"),
    "3-year debt change": Field("debtChange3y", PERCENT, BALANCE, "Negative means debt was paid down"),
    "1-year plant growth": Field("fixedAssetGrowth1y", PERCENT, BALANCE, "Growth of property, plant and equipment"),
    "3-year plant growth": Field("fixedAssetGrowth3y", PERCENT, BALANCE, "Total growth of property, plant and equipment"),
    "1-year share change": Field("shareChange1y", PERCENT, BALANCE, "Negative means the company bought back shares"),
    "3-year share change": Field("shareChange3y", PERCENT, BALANCE, "Negative means the company bought back shares"),

    "Insider ownership": Field("insiderShare", PERCENT, OWNERS, "Share of the company held by its executives, directors and largest private owners"),
    "Institutional ownership": Field("institutionShare", PERCENT, OWNERS, "Share held by funds. Can pass 100% when shares are lent out"),
    "Insider buyers": Field("insiderBuyers", COUNT, OWNERS, "Insiders who bought on the open market in the past 90 days"),
    "Insider sellers": Field("insiderSellers", COUNT, OWNERS, "Insiders who sold on the open market in the past 90 days"),
    "Insider buying": Field("insiderBoughtM", "$M", OWNERS, "Open-market purchases in the past 90 days, in millions"),
    "Insider selling": Field("insiderSoldM", "$M", OWNERS, "Open-market sales in the past 90 days, in millions"),
    "Large owners adding": Field("institutionsAdding", COUNT, OWNERS, "Of the ten largest institutions, how many raised their stake by over 1%"),
    "Large owners cutting": Field("institutionsCutting", COUNT, OWNERS, "Of the ten largest institutions, how many cut their stake by over 1%"),
    "Short interest": Field("shortShare", PERCENT, OWNERS, "Share of the traded stock sold short, a bet that it falls"),

    "Days to results": Field("daysToResults", DAYS, EVENTS, "Calendar days until the next quarterly report. Often an estimate"),
    "Days since results": Field("daysSinceResults", DAYS, EVENTS, "Calendar days since the last quarterly report"),
    "Return since results": Field("returnSinceResults", PERCENT, EVENTS, "Change since the close before the last quarterly report"),
    "Years listed": Field("yearsListed", NUMBER, EVENTS, "Years since the first trade that Yahoo has on record"),

    "Beta": Field("beta", NUMBER, RISK, "How strongly the stock swings with the market. 1 is average"),
    "Volatility": Field("volatility", PERCENT, RISK, "Size of the price swings over the past year, per year"),
    "Red flags": Field("redFlags", COUNT, RISK, "Warning signs found in the SEC filings. Blank when nothing could be checked"),
}


class Scan(NamedTuple):
    name: str
    group: str
    about: str
    query: str
    columns: tuple
    sort: str
    ascending: bool = False
    warning: bool = False  # a list of trouble, so it doesn't count as a point in a stock's favor


MOMENTUM, FAST, QUALITY, CHEAP, FINANCES, OWNERSHIP, RESULTS, WARNINGS = (
    "Trend", "Growth", "Quality", "Value", "Balance sheet", "Owners", "Results", "Warnings",
)

SCANS = {
    "yearly-highs": Scan(
        "Fresh yearly highs", MOMENTUM, "Closed at a new 52-week high this week.",
        "Days since 52-week high <= 4", ("1-month return", "3-month return vs SPY", "Volume surge", "Strength"), "Strength",
    ),
    "steady-uptrend": Scan(
        "Steady uptrend", MOMENTUM, "Price over its 50-day average, that average over the 200-day, and all of it rising.",
        "Above 50-day average > 0 AND 50-day over 200-day average > 0 AND 200-day average slope > 0 "
        "AND Below 52-week high < 25 AND Above 52-week low > 30 AND Strength > 70",
        ("Strength", "3-month return", "1-year return", "Below 52-week high"), "Strength",
    ),
    "early-uptrend": Scan(
        "Golden cross", MOMENTUM, "The 50-day average just rose above the 200-day, a classic sign that a trend is turning up.",
        "Days since golden cross <= 10 AND Above 200-day average > 0",
        ("Days since golden cross", "Above 200-day average", "3-month return", "Strength"), "Days since golden cross", True,
    ),
    "multi-year-breakout": Scan(
        "Multi-year breakout", MOMENTUM, "Back above a ceiling that held for three years, and not yet far past it.",
        "Above old 3-year high > 0 AND Above old 3-year high < 15 AND 3-month return > 0",
        ("Above old 3-year high", "3-month return", "Volume surge", "3-year return"), "Above old 3-year high",
    ),
    "volume-surge": Scan(
        "Rising on heavy trading", MOMENTUM, "Up over the month while far more shares than usual changed hands.",
        "Volume surge > 1.4 AND 1-month return > 5", ("Volume surge", "1-month return", "3-month return vs SPY", "Strength"), "Volume surge",
    ),
    "beating-market": Scan(
        "Beating the market", MOMENTUM, "At least 10 points ahead of SPY over both three months and a year.",
        "3-month return vs SPY > 10 AND 1-year return vs SPY > 10",
        ("3-month return vs SPY", "1-year return vs SPY", "Strength", "Volatility"), "1-year return vs SPY",
    ),
    "beating-sector": Scan(
        "Beating its sector", MOMENTUM, "At least 10 points ahead of the sector's median stock over both three months and a year.",
        "3-month return vs sector > 10 AND 1-year return vs sector > 10",
        ("3-month return vs sector", "1-year return vs sector", "Strength", "Volatility"), "1-year return vs sector",
    ),
    "going-sideways": Scan(
        "Quiet and going sideways", MOMENTUM, "Barely moved for six months while staying above its long-term average.",
        "6-month return > -5 AND 6-month return < 5 AND Above 200-day average > -3 AND Volatility < 30 AND Below 52-week high < 12",
        ("6-month return", "Volatility", "Below 52-week high", "Forward P/E"), "Volatility", True,
    ),
    "oversold": Scan(
        "Oversold but profitable", MOMENTUM, "Fell fast lately, although the business still earns a decent return.",
        "RSI < 30 AND Return on equity > 10 AND Free cash flow > 0", ("RSI", "1-month return", "Forward P/E", "Return on equity"), "RSI", True,
    ),

    "fast-growers": Scan(
        "Fast growers", FAST, "Sales and profit both up at least 20% on the year, at a profit.",
        "Revenue growth > 20 AND Profit growth > 20 AND Net margin > 5",
        ("Revenue growth", "Profit growth", "Net margin", "Forward P/E"), "Revenue growth",
    ),
    "speeding-up": Scan(
        "Growth is speeding up", FAST, "The latest quarter grew faster than the year as a whole, and margins widened.",
        "Sales speed-up > 3 AND Revenue growth > 10 AND Operating margin change > 0 AND Operating margin > 0 AND Sales > 0.25",
        ("Sales speed-up", "Revenue growth", "Operating margin change", "Forward P/E"), "Sales speed-up",
    ),
    "wider-margins": Scan(
        "Margins are widening", FAST, "Keeps at least 3 more cents of every sales dollar than a year ago, with sales still growing.",
        "Operating margin change > 3 AND Revenue growth > 5 AND Operating margin > 10 AND Sales > 0.25",
        ("Operating margin change", "Operating margin", "Revenue growth", "Forward P/E"), "Operating margin change",
    ),
    "turned-profitable": Scan(
        "Turned profitable", FAST, "Made money in the latest quarter after a loss in the same quarter a year earlier.",
        "Quarterly profit > 0 AND Quarterly profit a year ago < 0",
        ("Quarterly profit", "Quarterly profit a year ago", "Revenue growth", "3-month return"), "Quarterly profit",
    ),
    "growth-without-dilution": Scan(
        "Growth without new shares", FAST, "Sales up at least 10% a year for five years, with no more shares than three years ago.",
        "5-year sales growth > 10 AND 3-year share change <= 0 AND Return on equity > 10",
        ("5-year sales growth", "3-year share change", "Return on equity", "Forward P/E"), "5-year sales growth",
    ),

    "strong-finances": Scan(
        "Finances improving across the board", QUALITY, "Scores 8 or 9 out of 9 on Joseph Piotroski's checklist of improving finances.",
        "Piotroski score >= 8", ("Piotroski score", "ROCE", "Operating margin change", "Forward P/E"), "Piotroski score",
    ),
    "steady-decade": Scan(
        "Ten good years", QUALITY, "Never had a year of falling sales or a return on equity under 12%, over 5 to 10 years on file.",
        "Weakest yearly sales growth > 0 AND Weakest yearly ROE > 12",
        ("Weakest yearly sales growth", "Weakest yearly ROE", "5-year sales growth", "Forward P/E"), "Weakest yearly ROE",
    ),
    "high-returns": Scan(
        "High returns on capital", QUALITY, "Earns over 20% on the money invested in it, without heavy debt or red flags.",
        "ROCE > 20 AND Total debt < 2 * EBITDA AND Free cash flow > 0 AND Red flags = 0",
        ("ROCE", "Gross margin", "Free cash flow yield", "Forward P/E"), "ROCE",
    ),
    "magic-formula": Scan(
        "Magic formula", QUALITY, "Joel Greenblatt's ranking: good businesses at low prices, judged by operating income.",
        "Magic formula rank <= 30 AND Market cap > 1", ("Magic formula rank", "Earnings yield", "ROCE", "Forward P/E"), "Magic formula rank", True,
    ),

    "cash-machines": Scan(
        "High free cash flow yield", CHEAP, "Produces at least 8% of its market value in free cash each year, and has done so reliably.",
        "Free cash flow yield > 8 AND Years of positive free cash flow >= 5 AND Total debt < 4 * EBITDA AND ROCE > 5",
        ("Free cash flow yield", "Years of positive free cash flow", "Forward P/E", "Revenue growth"), "Free cash flow yield",
    ),
    "classic-value": Scan(
        "Classic value", CHEAP, "Benjamin Graham's limit: P/E times price to book under 22.5, with bills well covered.",
        "P/E > 0 AND Price to book > 0 AND P/E * Price to book < 22.5 AND Current ratio > 1.5 AND Debt to equity < 1",
        ("P/E", "Price to book", "Current ratio", "Debt to equity"), "P/E", True,
    ),
    "covered-dividends": Scan(
        "Well-covered dividends", CHEAP, "Yields at least 3% and pays out under 70% of earnings.",
        "Dividend yield > 3 AND Payout ratio > 0 AND Payout ratio < 70 AND Return on equity > 8",
        ("Dividend yield", "Payout ratio", "Return on equity", "Debt to equity"), "Dividend yield",
    ),
    "reasonable-growth": Scan(
        "Growth at a fair price", CHEAP, "PEG between 0.2 and 1.5, with real growth and profitability behind it.",
        "PEG > 0.2 AND PEG < 1.5 AND Revenue growth > 8 AND Return on equity > 15 AND Forward P/E < 30",
        ("PEG", "Forward P/E", "Revenue growth", "Return on equity"), "PEG", True,
    ),

    "paying-down-debt": Scan(
        "Paying down debt", FINANCES, "Cut its debt by at least a fifth in a year, out of its own cash flow.",
        "1-year debt change < -20 AND Free cash flow > 0 AND 1-year share change < 2 AND Total debt > 0.1",
        ("1-year debt change", "3-year debt change", "Debt to equity", "Free cash flow yield"), "1-year debt change", True,
    ),
    "building-capacity": Scan(
        "Building capacity", FINANCES, "Plants, stores and equipment up at least 25% in a year, while sales are growing.",
        "1-year plant growth > 25 AND Revenue growth > 10 AND ROCE > 8",
        ("1-year plant growth", "3-year plant growth", "Revenue growth", "ROCE"), "1-year plant growth",
    ),
    "net-cash": Scan(
        "More cash than debt", FINANCES, "Could repay all its debt today and still have cash worth 10% of its market value. Leaves out banks and insurers.",
        "Cash - Total debt > 0.1 * Market cap AND Free cash flow > 0 AND ROCE > 5",
        ("Cash", "Total debt", "Market cap", "Free cash flow yield"), "Cash",
    ),
    "buybacks": Scan(
        "Shrinking share count", FINANCES, "Bought back at least 8% of its shares in three years, paid for with free cash.",
        "3-year share change < -8 AND Free cash flow > 0", ("3-year share change", "Free cash flow yield", "Forward P/E", "Debt to equity"), "3-year share change", True,
    ),

    "insider-buying": Scan(
        "Insiders are buying", OWNERSHIP, "At least two insiders bought on the open market in the past 90 days, and bought more than was sold.",
        "Insider buyers >= 2 AND Insider buying > Insider selling AND Insider buying > 0.1",
        ("Insider buyers", "Insider buying", "Insider selling", "3-month return"), "Insider buying",
    ),
    "large-owners-adding": Scan(
        "Large owners are adding", OWNERSHIP, "At least seven of the ten largest institutions raised their stake last quarter.",
        "Large owners adding >= 7", ("Large owners adding", "Large owners cutting", "Institutional ownership", "3-month return"), "Large owners adding",
    ),
    "owner-run": Scan(
        "Insiders own a big stake", OWNERSHIP, "Insiders hold over 15% of a profitable company.",
        "Insider ownership > 15 AND Return on equity > 12 AND Free cash flow > 0",
        ("Insider ownership", "Return on equity", "Revenue growth", "Forward P/E"), "Insider ownership",
    ),

    "reporting-soon": Scan(
        "Reporting soon", RESULTS, "Quarterly results expected within three weeks. Dates are often estimates.",
        "Days to results >= 0 AND Days to results <= 21", ("Days to results", "Revenue growth", "Profit growth", "Forward P/E"), "Days to results", True,
    ),
    "results-momentum": Scan(
        "Still climbing after good results", RESULTS, "Rose at least 5% since a strong report. Good surprises tend to be absorbed slowly.",
        "Days since results <= 60 AND Return since results > 5 AND Profit growth > 15 AND Revenue growth > 8",
        ("Days since results", "Return since results", "Profit growth", "Revenue growth"), "Return since results",
    ),

    "heavily-shorted": Scan(
        "Heavily shorted", WARNINGS, "Over 15% of the traded shares are sold short, a bet that the price will fall.",
        "Short interest > 15", ("Short interest", "3-month return", "Debt to equity", "Red flags"), "Short interest", warning=True,
    ),
    "insider-selling": Scan(
        "Insiders are selling", WARNINGS, "At least four insiders sold, and nobody bought. Many sales are planned long ahead, so read them with care.",
        "Insider sellers >= 4 AND Insider buyers = 0", ("Insider sellers", "Insider selling", "3-month return", "Forward P/E"), "Insider selling", warning=True,
    ),
    "death-cross": Scan(
        "Death cross", WARNINGS, "The 50-day average just fell below the 200-day, a classic sign that a trend is turning down.",
        "Days since death cross <= 10 AND Above 200-day average < 0",
        ("Days since death cross", "Above 200-day average", "3-month return", "Strength"), "Days since death cross", True, True,
    ),
    "fallen-newcomers": Scan(
        "Newcomers that fell hard", WARNINGS, "Listed within three years and at least 40% under its high.",
        "Years listed < 3 AND Below all-time high > 40", ("Years listed", "Below all-time high", "Revenue growth", "Free cash flow"), "Below all-time high", warning=True,
    ),
    "expensive-and-flagged": Scan(
        "Expensive with red flags", WARNINGS, "Priced over 35 times expected earnings, with at least one warning sign in its filings.",
        "Forward P/E > 35 AND Red flags >= 1", ("Forward P/E", "Red flags", "Revenue growth", "Free cash flow yield"), "Forward P/E", warning=True,
    ),
}


# ---------------------------------------------------------------- one table with every metric


# Columns the derived ones are made from, or that a page shows as they are.
SOURCE_COLUMNS = {
    "allTimeHigh", "analystTarget", "averageVolume", "averageVolume10d", "operatingIncome", "enterpriseValue",
    "returnOnCapital", "totalCash", "totalDebt", "totalRevenue", "ebitda", "quarterIncome", "quarterIncomeYearAgo",
    "quarterSalesGrowth", "industry", "trailingEps", "nextEarnings", "nextEarningsIsEstimate", "lastEarnings",
    "listedSince", "insiderBought", "insiderSold",
}


def build_table(stocks, signals, long_term, flags, insiders, institutions, today):
    """Join everything on ticker and add the derived columns. Missing tables may be empty frames."""
    out = stocks.set_index("ticker", drop=False)
    out.index.name = None
    for extra in (signals, long_term, insiders, institutions):
        out = out.join(extra[[column for column in extra if column not in out]])
    absent = sorted((SOURCE_COLUMNS | {field.column for field in FIELDS.values()}) - set(out))
    out = out.join(pd.DataFrame(np.nan, index=out.index, columns=absent))
    today = pd.Timestamp(today)

    def ratio(top, bottom):
        return out[top] / out[bottom].where(out[bottom] > 0)

    out["fcfYield"] = ratio("freeCashflow", "marketCap")
    out["belowAllTimeHigh"] = (1 - ratio("price", "allTimeHigh")).clip(lower=0)
    out["analystUpside"] = ratio("analystTarget", "price") - 1
    out["volumeSurge"] = ratio("averageVolume10d", "averageVolume")
    out["dollarVolume"] = out["averageVolume"] * out["price"]
    out["earningsYield"] = ratio("operatingIncome", "enterpriseValue")
    for name in ("freeCashflow", "totalCash", "totalDebt", "totalRevenue", "ebitda", "quarterIncome", "quarterIncomeYearAgo"):
        out[f"{name}B"] = out[name] / 1e9
    dates = {name: pd.to_datetime(out[name], errors="coerce") for name in ("nextEarnings", "lastEarnings", "listedSince")}
    ahead, behind = (dates["nextEarnings"] - today).dt.days, (today - dates["lastEarnings"]).dt.days
    out["daysToResults"], out["daysSinceResults"] = ahead.where(ahead >= 0), behind.where(behind >= 0)
    out["yearsListed"] = (today - dates["listedSince"]).dt.days / 365.25

    # Nobody trading is a real zero here, as long as the file with the trades exists.
    if len(insiders):
        out["insiderBoughtM"], out["insiderSoldM"] = (out[c].fillna(0) / 1e6 for c in ("insiderBought", "insiderSold"))
        out[["insiderBuyers", "insiderSellers"]] = out[["insiderBuyers", "insiderSellers"]].fillna(0)
    if len(flags):
        checked = flags[flags["status"] != "unavailable"]
        out["redFlags"] = checked["flags"].reindex(out.index).astype(float)

    # Greenblatt leaves out financials and utilities, whose capital means something different.
    eligible = ~out["sector"].isin(["Financials", "Utilities"])
    pair = out.loc[eligible, ["earningsYield", "returnOnCapital"]].dropna().astype(float)
    if len(pair):
        out["magicRank"] = pair.rank(ascending=False).sum(axis=1).rank(method="min")
    return out


def in_units(table, name):
    """One metric as people write it: 15 for 15%, billions for company-sized amounts."""
    field = FIELDS[name]
    values = pd.to_numeric(table[field.column], errors="coerce").astype(float)
    if field.unit == PERCENT:
        return values * 100
    if field.column in ("marketCap", "dollarVolume"):
        return values / 1e9
    return values


# ---------------------------------------------------------------- the query language


class QueryError(ValueError):
    """The message is written for the person who typed the query."""


NAMES = {
    alias.lower(): name for name, field in FIELDS.items() for alias in (name, *field.aliases)
}
# Longest first, so that "Total debt" isn't read as "Debt". A name must not run on into another word.
_NAME = re.compile(
    "(?:" + "|".join(
        re.escape(name).replace(r"\ ", r"\s+") for name in sorted(NAMES, key=len, reverse=True)
    ) + r")(?![\w])", re.IGNORECASE,
)
_NUMBER = re.compile(r"(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)%?")
_SYMBOL = re.compile(r">=|<=|!=|==|[<>=()+\-*/]")
_WORD = re.compile(r"(AND|OR|NOT)\b", re.IGNORECASE)
COMPARE = {
    ">": lambda a, b: a > b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b,
    "=": lambda a, b: a == b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
}


def _tokens(text):
    if len(text) > MAX_LENGTH:
        raise QueryError(f"That's longer than {MAX_LENGTH:,} characters. Try fewer rules.")
    found, at = [], 0
    while at < len(text):
        if text[at].isspace():
            at += 1
            continue
        for kind, pattern in (("word", _WORD), ("field", _NAME), ("number", _NUMBER), ("symbol", _SYMBOL)):
            match = pattern.match(text, at)
            if match:
                found.append((kind, match[0]))
                at = match.end()
                break
        else:
            rest = re.match(r"[^<>=()+*]{1,40}", text[at:])
            raise QueryError(f'"{(rest[0] if rest else text[at]).strip()}" isn\'t a metric or number this can read.')
    return found


class _Parser:
    """Reads a query and works it out over a whole table at once.

    Each condition gives two columns: whether it holds, and whether it could be checked at all.
    """

    def __init__(self, text, table):
        self.tokens, self.at, self.depth = _tokens(text), 0, 0
        self.table = table
        self.used = []

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else (None, "")

    def take(self, *wanted):
        kind, text = self.peek()
        if kind in ("symbol", "word") and text.upper() in wanted:
            self.at += 1
            return text.upper()
        return None

    def deeper(self):
        if self.depth >= MAX_DEPTH:
            raise QueryError("That has too many brackets inside each other.")
        self.depth += 1

    def finish(self):
        if self.at < len(self.tokens):
            raise QueryError(f'Add AND or OR before "{self.peek()[1]}".')

    def any_of(self):
        holds, known = self.all_of()
        while self.take("OR"):
            other, other_known = self.all_of()
            holds, known = holds | other, known & other_known
        return holds, known

    def all_of(self):
        holds, known = self.condition()
        while self.take("AND"):
            other, other_known = self.condition()
            holds, known = holds & other, known & other_known
        return holds, known

    def condition(self):
        self.deeper()
        try:
            if self.take("NOT"):
                holds, known = self.condition()
                return ~holds & known, known
            start, problem = self.at, None
            if self.take("("):
                # The bracket may hold conditions, or only the start of some arithmetic.
                try:
                    result = self.any_of()
                    if self.take(")") and self.peek()[1] not in (*COMPARE, "+", "-", "*", "/"):
                        return result
                except QueryError as error:
                    problem = error
                self.at = start
            left = self.total()
            sign = self.take(*COMPARE)
            if not sign:
                raise problem or QueryError("Each rule needs a comparison, such as Return on equity > 15.")
            right = self.total()
            known = np.isfinite(left) & np.isfinite(right)
            return COMPARE[sign](left, right) & known, known
        finally:
            self.depth -= 1

    def total(self):
        value = self.product()
        while sign := self.take("+", "-"):
            other = self.product()
            value = value + other if sign == "+" else value - other
        return value

    def product(self):
        value = self.single()
        while sign := self.take("*", "/"):
            other = self.single()
            value = value * other if sign == "*" else value / other.where(other != 0)
        return value

    def single(self):
        self.deeper()
        try:
            if self.take("-"):
                return -self.single()
            if self.take("("):
                value = self.total()
                if not self.take(")"):
                    raise QueryError("A closing bracket is missing.")
                return value
            kind, text = self.peek()
            self.at += 1
            if kind == "number":
                return pd.Series(float(text.rstrip("%").replace(",", "")), index=self.table.index)
            if kind == "field":
                name = NAMES[" ".join(text.lower().split())]
                self.used.append(name)
                return in_units(self.table, name)
            raise QueryError(f'Expected a metric or a number{f" before {text!r}" if text else " at the end"}.')
        finally:
            self.depth -= 1


def run_query(table, text):
    """(matching rows, names of the metrics used, rows that couldn't be fully checked)."""
    if not text.strip():
        raise QueryError("Write at least one rule, such as Return on equity > 15.")
    parser = _Parser(text, table)
    holds, known = parser.any_of()
    parser.finish()
    return table[holds], list(dict.fromkeys(parser.used)), int((~known).sum())


def compute_ratio(table, text):
    """A custom column, such as Cash / Market cap."""
    if not text.strip():
        raise QueryError("Write a formula, such as Cash / Market cap.")
    parser = _Parser(text, table)
    value = parser.total()
    if parser.at < len(parser.tokens):
        raise QueryError(f'Can\'t use "{parser.peek()[1]}" in a formula. Use + - * / and brackets.')
    if not parser.used:
        raise QueryError("A formula needs at least one metric.")
    return value.replace([np.inf, -np.inf], np.nan)


def match_all(table):
    """True or False per stock (rows) and ready-made scan (columns)."""
    return pd.DataFrame({
        key: table.index.isin(run_query(table, scan.query)[0].index) for key, scan in SCANS.items()
    }, index=table.index)


def best_matches(matches):
    """Stocks by the number of ready-made scans they appear in, with the warnings counted apart."""
    warnings = [key for key, scan in SCANS.items() if scan.warning]
    out = pd.DataFrame({
        "scans": matches.drop(columns=warnings).sum(axis=1), "warnings": matches[warnings].sum(axis=1),
    })
    return out[out["scans"] > 0].sort_values(["scans", "warnings"], ascending=[False, True], kind="stable")

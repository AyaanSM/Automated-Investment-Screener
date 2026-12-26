"""The ready-made screens: what each one looks for, in words and in the query language of scan_engine.py.

Pure data: no Streamlit, no network and no file access. To add a screen, add an entry to SCANS and its key to KINDS. Its
query, columns and sort order must use metric names from scan_engine.FIELDS, which the tests check.

Every limit here is a judgment. docs/screen-tests.md shows how the screens did on past prices, with what that test can't tell.
"""

import functools
import re
from typing import NamedTuple

import countries


class Scan(NamedTuple):
    name: str
    group: str  # a key of COLLECTIONS
    about: str
    query: str
    columns: tuple
    sort: str
    ascending: bool = False
    warning: bool = False  # a list of trouble, so it doesn't count as a point in a stock's favor


class Collection(NamedTuple):
    question: str  # the question a visitor has in mind
    caution: str   # what the screens in it can't tell


class Kind(NamedTuple):
    slug: str  # how the address names it, as in ?kind=technical
    about: str
    caution: str  # what its screens can't tell
    screens: tuple  # keys of SCANS, best first. The opening page shows the first FIRST_SHOWN
    collections: tuple  # where a retired screen of these collections leads back to


AHEAD, MOMENTUM, VOLUME, TURNS, FAST, QUALITY, CHEAP, INCOME, STEADY, SPREAD, INSIDERS, FUNDS, CLEAN, WARNINGS = (
    "Beating the market", "Trends and breakouts", "Trading volume", "Pullbacks and turns", "Growth and results",
    "Strong businesses", "Bargains", "Income", "Steadier stocks", "Spreading your risk", "Company insiders",
    "Institutions and short sellers", "Clean accounts", "Warnings",
)

COLLECTIONS = {
    AHEAD: Collection(
        "How did they get ahead?",
        "Past winners often don't keep winning. Use these to find companies worth a look, then check why they rose.",
    ),
    MOMENTUM: Collection(
        "What is already rising?",
        "Price patterns have a weak record at predicting returns, and they can reverse without warning.",
    ),
    VOLUME: Collection(
        "Where is trading unusually heavy?",
        "Heavy trading shows interest, not direction. Index changes and share sales cause it too.",
    ),
    TURNS: Collection(
        "What may be about to turn?",
        "Many stocks that fall keep falling, and a turn is only clear afterwards.",
    ),
    FAST: Collection(
        "Which businesses are growing quickly?",
        "Fast growth tends to slow, and the price often assumes that it won't.",
    ),
    QUALITY: Collection(
        "Which companies are financially strong?",
        "A strong company can still be a poor investment if you pay too much for it.",
    ),
    CHEAP: Collection(
        "What looks cheap for what you get?",
        "Stocks are often cheap for a reason. Look for the reason before you buy.",
    ),
    INCOME: Collection(
        "Which stocks pay you to own them?",
        "Dividends can be cut, and a very high yield often means that the price has fallen.",
    ),
    STEADY: Collection(
        "What has held up when the market fell?",
        "Calm is measured over the past, and a calm stock can still fall hard on bad news of its own.",
    ),
    SPREAD: Collection(
        "What could balance what you already own?",
        "Links between stocks change, and in a crash most of them fall together.",
    ),
    INSIDERS: Collection(
        "What are the people who run the company doing?",
        "Insiders are often early or wrong. Only trades on the open market are counted.",
    ),
    FUNDS: Collection(
        "What are the largest owners and the short sellers doing?",
        "Funds report their holdings weeks after each quarter. The ten largest owners include index funds, which buy without an opinion.",
    ),
    CLEAN: Collection(
        "Whose numbers hold up?",
        "Clean filings lower the odds of a nasty surprise. They don't rule one out.",
    ),
    WARNINGS: Collection(
        "What deserves a closer look before buying?",
        "A warning is a reason to read further, not proof that something is wrong.",
    ),
}

FIRST_SHOWN = 4
# What the Screener page is divided into, and every screen it lists. Samir cut the list from 90 to 17 on 2026-12-25, because the
# screens found mostly the same stocks. docs/screen-tests.md says how they were chosen.
# The other entries of SCANS are retired: no page lists them, but saved screens and old links still open them. To bring one
# back, add its key here.
KINDS = {
    "Fundamental": Kind(
        "fundamental", "Judge the business: its growth, profits, debt and price.",
        "A good company can still be a poor investment at too high a price, and a cheap one is often cheap for a reason.",
        ("fast-growers", "reasonable-growth", "high-returns", "covered-dividends", "steady-decade", "cash-machines", "classic-value",
         "magic-formula", "cheap-decade", "turned-profitable", "forecasts-raised"),
        (FAST, QUALITY, CHEAP, INCOME, CLEAN),
    ),
    "Technical": Kind(
        "technical", "Judge the price: what is rising, what is resting, and what stays calm.",
        "Prices can turn without warning, and what a stock did in the past doesn't say what comes next.",
        ("strongest-stocks", "yearly-highs", "volume-surge", "pullback", "smaller-falls"),
        (MOMENTUM, VOLUME, TURNS, STEADY, SPREAD, AHEAD),
    ),
    "Warnings": Kind(
        "warnings", "Companies that deserve a closer look before you buy.", COLLECTIONS[WARNINGS].caution,
        ("share-printing", "cash-running-out", "heavily-shorted", "stretched-dividends", "forecasts-cut"),
        (WARNINGS,),
    ),
}
INVESTOR_TAB = "smart-investors"  # the tab with well-known investors, which smart_money_view.py draws
INVESTOR_SCREENS = ("insider-buying",)  # listed there, below the investors
LISTED = (*(key for kind in KINDS.values() for key in kind.screens), *INVESTOR_SCREENS)
# Tabs that are gone, in links that people may have kept
OLD_TABS = {"market": "technical", "risk": "technical", "smart-money": INVESTOR_TAB, "quality": "warnings"}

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
        "Golden cross", TURNS, "The 50-day average just rose above the 200-day, a classic sign that a trend is turning up.",
        "Days since golden cross <= 10 AND Above 200-day average > 0",
        ("Days since golden cross", "Above 200-day average", "3-month return", "Strength"), "Days since golden cross", True,
    ),
    "multi-year-breakout": Scan(
        "Multi-year breakout", MOMENTUM, "Back above a ceiling that held for three years, and not yet far past it.",
        "Above old 3-year high > 0 AND Above old 3-year high < 15 AND 3-month return > 0",
        ("Above old 3-year high", "3-month return", "Volume surge", "3-year return"), "Above old 3-year high",
    ),
    "volume-surge": Scan(
        "Rising on heavy trading", VOLUME, "Up over the month while far more shares than usual changed hands.",
        "Volume surge > 1.4 AND 1-month return > 5", ("Volume surge", "1-month return", "3-month return vs SPY", "Strength"), "Volume surge",
    ),
    "beating-market": Scan(
        "Ahead by ten points", AHEAD, "At least 10 points ahead of SPY over both three months and a year.",
        "3-month return vs SPY > 10 AND 1-year return vs SPY > 10",
        ("3-month return vs SPY", "1-year return vs SPY", "Strength", "Volatility"), "1-year return vs SPY",
    ),
    "beating-sector": Scan(
        "Beating its sector", AHEAD, "At least 10 points ahead of the sector's median stock over both three months and a year.",
        "3-month return vs sector > 10 AND 1-year return vs sector > 10",
        ("3-month return vs sector", "1-year return vs sector", "Strength", "Volatility"), "1-year return vs sector",
    ),
    "going-sideways": Scan(
        "Quiet and going sideways", STEADY, "Barely moved for six months while staying above its long-term average.",
        "6-month return > -5 AND 6-month return < 5 AND Above 200-day average > -3 AND Volatility < 30 AND Below 52-week high < 12",
        ("6-month return", "Volatility", "Below 52-week high", "Forward P/E"), "Volatility", True,
    ),
    "oversold": Scan(
        "Oversold but profitable", TURNS, "Fell fast lately, although the business still earns a decent return.",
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
    "forecasts-raised": Scan(
        "Forecasts going up", FAST, "Analysts now expect at least 5% more profit over the next 12 months than they did 90 days ago.",
        "Forecast change > 5 AND Analysts raising > Analysts cutting AND Analysts forecasting >= 5",
        ("Forecast change", "Analysts raising", "Analysts cutting", "3-month return"), "Forecast change",
    ),
    "forecasts-cut": Scan(
        "Forecasts cut", WARNINGS, "Analysts now expect at least 5% less profit over the next 12 months than they did 90 days ago.",
        "Forecast change < -5 AND Analysts cutting > Analysts raising AND Analysts forecasting >= 5",
        ("Forecast change", "Analysts cutting", "Analysts raising", "3-month return"), "Forecast change", True, True,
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
    "cheap-decade": Scan(
        "Cheap for its ten-year profits", CHEAP, "Worth under 12 times its average yearly profit of the past ten years, and still profitable today.",
        "Price to 10-year earnings < 12 AND P/E > 0", ("Price to 10-year earnings", "P/E", "10-year sales growth", "Debt to equity"),
        "Price to 10-year earnings", True,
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
        "Well-covered dividends", INCOME, "Pays shareholders at least 3% of its price each year, from less than 70% of its profit.",
        "Dividend yield > 3 AND Payout ratio > 0 AND Payout ratio < 70 AND Return on equity > 8",
        ("Dividend yield", "Payout ratio", "Return on equity", "Debt to equity"), "Dividend yield",
    ),
    "reasonable-growth": Scan(
        "Growth at a fair price", CHEAP, "Profitable companies whose price is low compared with how fast they are growing.",
        "PEG > 0.2 AND PEG < 1.5 AND Revenue growth > 8 AND Return on equity > 15 AND Forward P/E < 30",
        ("PEG", "Forward P/E", "Revenue growth", "Return on equity"), "PEG", True,
    ),

    "paying-down-debt": Scan(
        "Paying down debt", QUALITY, "Cut its debt by at least a fifth in a year, out of its own cash flow.",
        "1-year debt change < -20 AND Free cash flow > 0 AND 1-year share change < 2 AND Total debt > 0.1",
        ("1-year debt change", "3-year debt change", "Debt to equity", "Free cash flow yield"), "1-year debt change", True,
    ),
    "building-capacity": Scan(
        "Building capacity", QUALITY, "Plants, stores and equipment up at least 25% in a year, while sales are growing.",
        "1-year plant growth > 25 AND Revenue growth > 10 AND ROCE > 8",
        ("1-year plant growth", "3-year plant growth", "Revenue growth", "ROCE"), "1-year plant growth",
    ),
    "net-cash": Scan(
        "More cash than debt", QUALITY, "Could repay all its debt today and still have cash worth 10% of its market value. Leaves out banks and insurers.",
        "Cash - Total debt > 0.1 * Market cap AND Free cash flow > 0 AND ROCE > 5",
        ("Cash", "Total debt", "Market cap", "Free cash flow yield"), "Cash",
    ),
    "buybacks": Scan(
        "Shrinking share count", QUALITY, "Bought back at least 8% of its shares in three years, paid for with free cash.",
        "3-year share change < -8 AND Free cash flow > 0", ("3-year share change", "Free cash flow yield", "Forward P/E", "Debt to equity"), "3-year share change", True,
    ),

    "insider-buying": Scan(
        "Insiders are buying", INSIDERS, "At least two insiders bought on the open market in the past 90 days, and bought more than was sold.",
        "Insider buyers >= 2 AND Insider buying > Insider selling AND Insider buying > 0.1",
        ("Insider buyers", "Insider buying", "Insider selling", "3-month return"), "Insider buying",
    ),
    "large-owners-adding": Scan(
        "Large owners are adding", FUNDS, "At least seven of the ten largest institutions raised their stake last quarter.",
        "Large owners adding >= 7", ("Large owners adding", "Large owners cutting", "Institutional ownership", "3-month return"), "Large owners adding",
    ),
    "owner-run": Scan(
        "Insiders own a big stake", INSIDERS, "Insiders hold over 15% of a profitable company.",
        "Insider ownership > 15 AND Return on equity > 12 AND Free cash flow > 0",
        ("Insider ownership", "Return on equity", "Revenue growth", "Forward P/E"), "Insider ownership",
    ),

    "reporting-soon": Scan(
        "Reporting soon", FAST, "Quarterly results expected within three weeks. Dates are often estimates.",
        "Days to results >= 0 AND Days to results <= 21", ("Days to results", "Revenue growth", "Profit growth", "Forward P/E"), "Days to results", True,
    ),
    "results-momentum": Scan(
        "Still climbing after good results", FAST, "Rose at least 5% since a strong report. Good surprises tend to be absorbed slowly.",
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

    "every-period": Scan(
        "Ahead over every period", AHEAD, "Beat SPY over 1, 3 and 6 months, and over 1, 3 and 5 years.",
        "1-month return vs SPY > 0 AND 3-month return vs SPY > 0 AND 6-month return vs SPY > 0 "
        "AND 1-year return vs SPY > 0 AND 3-year return vs SPY > 0 AND 5-year return vs SPY > 0",
        ("3-month return vs SPY", "1-year return vs SPY", "5-year return vs SPY", "Forward P/E"), "5-year return vs SPY",
    ),
    "years-running": Scan(
        "Ahead year after year", AHEAD, "Beat SPY in at least four of the last five stretches of 12 months.",
        "Years ahead of SPY >= 4",
        ("Years ahead of SPY", "5-year return vs SPY", "5-year worst fall", "Forward P/E"), "5-year return vs SPY",
    ),
    "calm-winners": Scan(
        "Ahead without the drama", AHEAD, "Beat SPY over one and three years, with a beta under 1 and modest price swings.",
        "1-year return vs SPY > 0 AND 3-year return vs SPY > 0 AND Beta < 1 AND Volatility < 28",
        ("3-year return vs SPY", "1-year return vs SPY", "Volatility", "Beta"), "3-year return vs SPY",
    ),
    "earned-its-lead": Scan(
        "Ahead because the business grew", AHEAD, "Beat SPY over three years while profit grew quickly, and still isn't priced at an extreme.",
        "3-year return vs SPY > 0 AND 5-year profit growth > 12 AND 3-year sales growth > 8 AND Forward P/E > 0 AND Forward P/E < 30",
        ("3-year return vs SPY", "5-year profit growth", "3-year sales growth", "Forward P/E"), "3-year return vs SPY",
    ),
    "catching-up": Scan(
        "Behind, but catching up", AHEAD, "Trailed SPY over the year, then moved ahead over both the last three months and the last month.",
        "1-year return vs SPY < -5 AND 3-month return vs SPY > 5 AND 1-month return vs SPY > 0 AND Free cash flow > 0",
        ("1-year return vs SPY", "3-month return vs SPY", "1-month return vs SPY", "Forward P/E"), "3-month return vs SPY",
    ),
    "leaders-in-a-slump": Scan(
        "Long-run winners in a slump", AHEAD, "Beat SPY over ten years, but now sit at least 25% under their yearly high. The business still earns a good return.",
        "10-year return vs SPY > 0 AND Below 52-week high > 25 AND Return on equity > 12 AND Free cash flow > 0",
        ("10-year return vs SPY", "Below 52-week high", "Return on equity", "Forward P/E"), "10-year return vs SPY",
    ),

    "busiest-week": Scan(
        "Busiest week in five years", VOLUME, "More shares changed hands over the last five days than in any earlier week for five years.",
        "Weekly volume record >= 1", ("Weekly volume record", "1-week return", "1-month return", "Days since results"), "Weekly volume record",
    ),
    "busiest-month": Scan(
        "Busiest month in five years", VOLUME, "More shares changed hands over the last 21 days than in any earlier month for five years.",
        "Monthly volume record >= 1", ("Monthly volume record", "1-month return", "3-month return", "Market cap"), "Monthly volume record",
    ),
    "gap-up": Scan(
        "Opened sharply higher", VOLUME, "Opened at least 4% above the previous close on the last trading day in the data.",
        "Opening gap >= 4", ("Opening gap", "1-day return", "Last day's volume", "Days since results"), "Opening gap",
    ),
    "heavy-buying": Scan(
        "Jumped on heavy trading", VOLUME, "Rose at least 4% in a day on far more volume than usual, twice or more in ten days.",
        "Big up days >= 2 AND Big up days > Big down days", ("Big up days", "Big down days", "1-month return", "Volume trend"), "Big up days",
    ),
    "quiet-buying": Scan(
        "Volume is building quietly", VOLUME, "Trading picked up, mostly on rising days, while the price has barely moved yet.",
        "Volume trend > 1.15 AND Volume on rising days > 55 AND 1-month return > -3 AND 1-month return < 8 AND Above 200-day average > 0",
        ("Volume trend", "Volume on rising days", "1-month return", "Below 52-week high"), "Volume trend",
    ),
    "long-wait": Scan(
        "Highest price in over a year", MOMENTUM, "Last closed this high more than a year ago, so few holders are waiting to break even.",
        "Days since a higher close > 252", ("Days since a higher close", "3-month return", "Volume trend", "Forward P/E"), "Days since a higher close",
    ),

    "growth-and-strength": Scan(
        "Growth is picking up, and so is the price", FAST, "Sales are speeding up, profit is rising and the stock is among the strongest of the market.",
        "Sales speed-up > 0 AND Profit growth > 20 AND Revenue growth > 10 AND Strength > 75 AND Below 52-week high < 15",
        ("Sales speed-up", "Profit growth", "Strength", "Below 52-week high"), "Strength",
    ),
    "rule-of-40": Scan(
        "Growing and generating cash", FAST, "Sales growth plus free cash flow margin comes to over 40, a common test for software companies. Also asks for growth over 15% and high margins.",
        "Revenue growth + 100 * Free cash flow / Sales > 40 AND Revenue growth > 15 AND Operating margin > 10 AND Gross margin > 50 AND Sales > 0.25",
        ("Revenue growth", "Free cash flow", "Sales", "Forward P/E"), "Revenue growth",
    ),
    "small-and-growing": Scan(
        "Smaller companies on the rise", FAST, "Worth under $5 billion, with sales up at least 10% and a real profit.",
        "Market cap < 5 AND Revenue growth > 10 AND Net margin > 5 AND Return on equity > 10 AND Free cash flow > 0",
        ("Market cap", "Revenue growth", "Return on equity", "Forward P/E"), "Revenue growth",
    ),

    "quality-on-sale": Scan(
        "Good businesses marked down", CHEAP, "High returns, free cash flow and no red flags, at least 20% under the yearly high.",
        "ROCE > 15 AND Below 52-week high > 20 AND Free cash flow > 0 AND Red flags = 0 AND Revenue growth > 0",
        ("Below 52-week high", "ROCE", "Forward P/E", "Revenue growth"), "Below 52-week high",
    ),
    "giants-fair-price": Scan(
        "Giants at a modest price", CHEAP, "Worth over $100 billion and priced under 18 times expected earnings.",
        "Market cap > 100 AND Forward P/E > 0 AND Forward P/E < 18",
        ("Market cap", "Forward P/E", "Free cash flow yield", "Return on equity"), "Forward P/E", True,
    ),
    "analyst-upside": Scan(
        "Analysts see room to rise", CHEAP, "The average target is at least 30% above the price, and the company makes money. Analysts lean optimistic.",
        "Upside to analyst target > 30 AND Forward P/E > 0 AND Free cash flow > 0 AND Return on equity > 10",
        ("Upside to analyst target", "Forward P/E", "3-month return", "Revenue growth"), "Upside to analyst target",
    ),

    "growing-payers": Scan(
        "Dividends with growth behind them", INCOME, "Yields at least 1.5%, pays out under 60% of earnings, and sales have grown for five years.",
        "Dividend yield > 1.5 AND Payout ratio > 0 AND Payout ratio < 60 AND 5-year sales growth > 5 AND Free cash flow > 0",
        ("Dividend yield", "Payout ratio", "5-year sales growth", "5-year return vs SPY"), "Dividend yield",
    ),
    "calm-income": Scan(
        "Calm dividend payers", INCOME, "Yields at least 2.5% with smaller price swings than most stocks.",
        "Dividend yield > 2.5 AND Volatility < 25 AND Beta < 0.8 AND Payout ratio < 90",
        ("Dividend yield", "Payout ratio", "Volatility", "Beta"), "Dividend yield",
    ),
    "paid-twice": Scan(
        "Dividends and buybacks together", INCOME, "Yields at least 1.5% and has cut its share count by over 5% in three years, out of free cash.",
        "Dividend yield > 1.5 AND 3-year share change < -5 AND Free cash flow > 0 AND Payout ratio < 70",
        ("Dividend yield", "3-year share change", "Payout ratio", "Forward P/E"), "Dividend yield",
    ),

    "held-up": Scan(
        "Rose while the market fell", STEADY, "Gained at least 10% during SPY's deepest fall of the past year.",
        "Return in SPY's last big fall > 10",
        ("Return in SPY's last big fall", "1-year return", "Beta", "Forward P/E"), "Return in SPY's last big fall",
    ),
    "smaller-falls": Scan(
        "Falls less, keeps most of the gains", STEADY, "On an average down day it lost under 40% of what SPY did, yet it gained over the year.",
        "Downside capture < 40 AND Upside capture > Downside capture AND 1-year return > 0 AND Volatility < 30",
        ("Downside capture", "Upside capture", "1-year return", "Volatility"), "Downside capture", True,
    ),
    "own-path": Scan(
        "Goes its own way", SPREAD, "Barely moves with SPY, so it may spread your risk. It has also returned over 5% a year for five years.",
        "Correlation with SPY < 0.15 AND 5-year return > 5 AND Volatility < 40",
        ("Correlation with SPY", "5-year return", "Volatility", "Dividend yield"), "Correlation with SPY", True,
    ),
    "steady-climb": Scan(
        "Steady five-year climb", STEADY, "Returned over 8% a year for five years without ever falling more than 25% from a month-end high.",
        "5-year return > 8 AND 5-year worst fall < 25",
        ("5-year return", "5-year worst fall", "Volatility", "Forward P/E"), "5-year return",
    ),

    "gap-down": Scan(
        "Opened sharply lower", WARNINGS, "Opened at least 4% under the previous close on the last trading day in the data.",
        "Opening gap <= -4", ("Opening gap", "1-day return", "Last day's volume", "Days since results"), "Opening gap", True, True,
    ),
    "heavy-selling": Scan(
        "Dropped on heavy trading", WARNINGS, "Fell at least 4% in a day on far more volume than usual, at least once in ten days.",
        "Big down days >= 1 AND Big down days > Big up days", ("Big down days", "1-month return", "Volume trend", "Below 52-week high"), "Big down days", warning=True,
    ),
    "losing-its-lead": Scan(
        "Leaders losing steam", WARNINGS, "At least 20 points ahead of SPY over the year, but at least 10 behind over the last three months.",
        "1-year return vs SPY > 20 AND 3-month return vs SPY < -10",
        ("1-year return vs SPY", "3-month return vs SPY", "Below 52-week high", "Forward P/E"), "3-month return vs SPY", True, True,
    ),
    "stretched-dividends": Scan(
        "Dividends under strain", WARNINGS, "Yields at least 4% while paying out more than it earns. Real estate trusts often look like this without being in trouble.",
        "Dividend yield > 4 AND Payout ratio > 100",
        ("Dividend yield", "Payout ratio", "Free cash flow", "Debt to equity"), "Dividend yield", warning=True,
    ),

    "large-compounders": Scan(
        "Large compounders", QUALITY, "Worth over $10 billion, growing at least 8% a year for five years, with high returns in every year on file.",
        "Market cap > 10 AND 5-year sales growth > 8 AND ROCE > 15 AND Weakest yearly ROE > 10 AND Free cash flow > 0",
        ("5-year sales growth", "ROCE", "Weakest yearly ROE", "Forward P/E"), "ROCE",
    ),
    "profit-outpacing-sales": Scan(
        "Profit outpacing sales", FAST, "Profit grew more than twice as fast as sales, because margins widened.",
        "Profit growth > 2 * Revenue growth AND Revenue growth > 8 AND Operating margin change > 2 AND Net margin > 5 AND Sales > 0.25",
        ("Profit growth", "Revenue growth", "Operating margin change", "Forward P/E"), "Operating margin change",
    ),
    "profit-jump": Scan(
        "Profit expected to jump", FAST, "Analysts expect earnings high enough to cut the P/E by over 30%, and sales are already growing. Forecasts can miss.",
        "Forward P/E > 0 AND P/E > 0 AND Forward P/E < 0.7 * P/E AND Forward P/E < 25 AND Revenue growth > 15 AND Free cash flow > 0",
        ("P/E", "Forward P/E", "Revenue growth", "3-month return"), "Revenue growth",
    ),
    "cheap-and-improving": Scan(
        "Cheap and getting better", CHEAP, "Under 15 times expected earnings, while sales are speeding up and margins are widening.",
        "Forward P/E > 0 AND Forward P/E < 15 AND Sales speed-up > 0 AND Operating margin change > 0 AND Revenue growth > 5 AND Free cash flow > 0",
        ("Forward P/E", "Sales speed-up", "Operating margin change", "3-month return"), "Forward P/E", True,
    ),

    "strongest-stocks": Scan(
        "The strongest tenth", MOMENTUM, "Outpaced over 90% of the stocks here, and still close to the yearly high.",
        "Strength > 90 AND Above 200-day average > 0 AND Below 52-week high < 10",
        ("Strength", "3-month return", "1-year return", "Below 52-week high"), "Strength",
    ),
    "high-on-volume": Scan(
        "New high on rising volume", VOLUME, "At a new 52-week high this week, with more trading over the month than in the three before.",
        "Days since 52-week high <= 4 AND Volume trend > 1.15",
        ("Volume trend", "Volume on rising days", "1-month return", "Strength"), "Volume trend",
    ),
    "big-movers": Scan(
        "Big, busy movers", VOLUME, "Moved over 5% in a week, up or down, with over $500 million traded a day.",
        "Dollar volume > 0.5 AND (1-week return > 5 OR 1-week return < -5)",
        ("Dollar volume", "1-week return", "1-month return", "Days to results"), "Dollar volume",
    ),
    "pullback": Scan(
        "Pullback in an uptrend", TURNS, "Up over 15% on the year and still above its long-term average, but weak lately.",
        "1-year return > 15 AND 200-day average slope > 0 AND Above 200-day average > 0 AND Above 50-day average < 0 AND RSI < 45",
        ("RSI", "Above 50-day average", "Above 200-day average", "1-year return"), "RSI", True,
    ),
    "resting-near-high": Scan(
        "Resting near its high", TURNS, "Flat for a month within 5% of the yearly high, as trading quiets down.",
        "Below 52-week high < 5 AND 1-month return > -3 AND 1-month return < 3 AND Volume trend < 0.9 AND Strength > 60 AND 200-day average slope > 0",
        ("Below 52-week high", "1-month return", "Volume trend", "Strength"), "Strength",
    ),
    "reclaimed-average": Scan(
        "Back above its long-term average", TURNS, "Down over six months, but it gained over 5% in the last one and is just above its 200-day average.",
        "Above 200-day average > 0 AND Above 200-day average < 5 AND 1-month return > 5 AND 6-month return < 0",
        ("Above 200-day average", "1-month return", "6-month return", "Revenue growth"), "1-month return",
    ),

    "sturdy": Scan(
        "Sturdy in every way", STEADY, "Small price swings, a worst fall under 30% in five years, and little debt.",
        "Volatility < 28 AND 5-year worst fall < 30 AND Total debt < 2 * EBITDA AND Current ratio > 1 AND Free cash flow > 0",
        ("Volatility", "5-year worst fall", "Current ratio", "5-year return"), "Volatility", True,
    ),
    "large-own-path": Scan(
        "Giants that go their own way", SPREAD, "Worth over $25 billion, barely moving with SPY, and up over 5% a year for five years.",
        "Market cap > 25 AND Correlation with SPY < 0.15 AND 5-year return > 5",
        ("Correlation with SPY", "Market cap", "5-year return", "Volatility"), "Correlation with SPY", True,
    ),
    "low-beta-growth": Scan(
        "Growth without the swings", SPREAD, "Sales up at least 7% a year for five years, with a beta under 0.7.",
        "Beta < 0.7 AND Volatility < 35 AND 5-year sales growth > 7 AND Return on equity > 12 AND Free cash flow > 0",
        ("Beta", "5-year sales growth", "Return on equity", "Forward P/E"), "5-year sales growth",
    ),
    "easy-to-trade": Scan(
        "Calm and easy to trade", SPREAD, "Over $500 million changes hands a day, so a large order moves the price less. Price swings are modest too.",
        "Dollar volume > 0.5 AND Volatility < 28 AND Beta < 1.1",
        ("Dollar volume", "Market cap", "Volatility", "Beta"), "Dollar volume",
    ),

    "buying-the-dip": Scan(
        "Insiders buying after a fall", INSIDERS, "Down over 15% in six months, and insiders bought more on the open market than they sold.",
        "Insider buyers >= 1 AND Insider buying > Insider selling AND 6-month return < -15",
        ("Insider buyers", "Insider buying", "6-month return", "Forward P/E"), "Insider buying",
    ),
    "several-insiders": Scan(
        "Several buy, nobody sells", INSIDERS, "At least three insiders bought on the open market in the past 90 days, and none sold.",
        "Insider buyers >= 3 AND Insider sellers = 0",
        ("Insider buyers", "Insider buying", "3-month return", "Forward P/E"), "Insider buyers",
    ),
    "funds-back-leaders": Scan(
        "Funds adding to leaders", FUNDS, "At least seven of the ten largest owners added to a stock that is already ahead of SPY.",
        "Large owners adding >= 7 AND 6-month return vs SPY > 0 AND Strength > 70 AND Free cash flow > 0",
        ("Large owners adding", "Large owners cutting", "6-month return vs SPY", "Strength"), "Strength",
    ),
    "funds-buy-the-fall": Scan(
        "Funds adding to fallen stocks", FUNDS, "At least 25% under the yearly high, while six or more of the ten largest owners added.",
        "Large owners adding >= 6 AND Below 52-week high > 25 AND Free cash flow > 0 AND Return on equity > 8",
        ("Large owners adding", "Below 52-week high", "Return on equity", "Forward P/E"), "Large owners adding",
    ),
    "short-squeeze": Scan(
        "Rising against the short sellers", FUNDS, "Up over 10% in a month with at least 10% of its shares sold short. Closing those bets means buying, which can push it further.",
        "Short interest > 10 AND 1-month return > 10 AND Above 50-day average > 0",
        ("Short interest", "1-month return", "Volume trend", "Volatility"), "Short interest",
    ),

    "cash-backed": Scan(
        "Profits backed by cash", CLEAN, "Free cash flow is higher than reported profit, with no red flags in its filings.",
        "Free cash flow > Net margin * Sales / 100 AND Net margin > 8 AND Red flags = 0 AND Years of positive free cash flow >= 8",
        ("Free cash flow", "Net margin", "Years of positive free cash flow", "Free cash flow yield"), "Free cash flow yield",
    ),
    "clean-growth": Scan(
        "Clean and growing", CLEAN, "No red flags and hardly any new shares, with sales up over 10% and cash to show for it.",
        "Red flags = 0 AND Revenue growth > 10 AND Free cash flow yield > 3 AND 1-year share change <= 1 AND ROCE > 10",
        ("Revenue growth", "Free cash flow yield", "1-year share change", "Forward P/E"), "Revenue growth",
    ),
    "low-debt-high-return": Scan(
        "High returns, little debt", CLEAN, "Could repay all its debt from a year of operating earnings, and has no red flags.",
        "Red flags = 0 AND Total debt < EBITDA AND Current ratio > 1.5 AND ROCE > 15 AND Free cash flow > 0",
        ("ROCE", "Total debt", "EBITDA", "Forward P/E"), "ROCE",
    ),
    "reliable-cash": Scan(
        "Cash in every year on file", CLEAN, "Positive free cash flow in at least ten years, no more shares than three years ago, and no red flags.",
        "Years of positive free cash flow >= 10 AND 3-year share change <= 0 AND Red flags = 0 AND ROCE > 12",
        ("Years of positive free cash flow", "3-year share change", "ROCE", "Free cash flow yield"), "Free cash flow yield",
    ),
    "share-printing": Scan(
        "Printing new shares", WARNINGS, "The share count grew over 8% in a year, so each share owns less. A merger can cause it too.",
        "1-year share change > 8", ("1-year share change", "3-year share change", "Free cash flow", "Revenue growth"), "1-year share change", warning=True,
    ),
    "cash-running-out": Scan(
        "Under two years of cash", WARNINGS, "Losing money, and at last year's pace its cash would be gone within two years.",
        "Free cash flow < 0 AND Cash < -2 * Free cash flow AND Net margin < 0",
        ("Cash", "Free cash flow", "Total debt", "1-year share change"), "Free cash flow", True, True,
    ),
}


# Sets of columns that a visitor can switch to on any result. "Overview" is the screen's own columns.
OVERVIEW = "Overview"
COLUMN_SETS = {
    "Returns": ("1-day return", "1-week return", "1-month return", "3-month return", "1-year return", "5-year return"),
    "Against SPY": ("1-month return vs SPY", "3-month return vs SPY", "1-year return vs SPY", "5-year return vs SPY",
                    "Years ahead of SPY", "Strength"),
    "Technical": ("Below 52-week high", "Above 50-day average", "Above 200-day average", "RSI", "Volume trend", "Volatility"),
    "Valuation": ("Market cap", "Forward P/E", "P/E", "PEG", "Price to sales", "EV to EBITDA"),
    "Growth": ("Revenue growth", "Profit growth", "3-year sales growth", "5-year sales growth", "5-year profit growth", "Sales speed-up", "Forecast change"),
    "Profit": ("Sales", "EBITDA", "Quarterly profit", "Gross margin", "Operating margin", "Net margin"),
    "Balance sheet": ("Cash", "Total debt", "Debt to equity", "Current ratio", "1-year debt change", "3-year share change"),
    "Cash flow": ("Free cash flow", "Free cash flow yield", "Years of positive free cash flow", "Dividend yield", "Payout ratio"),
    "Ratios": ("Return on equity", "ROCE", "Return on assets", "Piotroski score", "Price to book", "Red flags"),
    "Owners": ("Insider ownership", "Institutional ownership", "Insider buyers", "Insider sellers", "Large owners adding", "Short interest"),
}


# What a company worth $1 billion, or trading $1 billion a day, compares with in another country, in its own unit. By rank
# rather than by exchange rate: India's companies are smaller, and its shares change hands less.
SCALES = {"in": {"Market cap": 5000, "Dollar volume": 500}}  # crores of rupees
# Screens that find too many companies in another country to be of use get stricter rules there.
STRICTER = {"in": {
    "fast-growers": {
        "about": "Sales and profit both up at least 30% on the year, with at least 10% of sales left as profit.",
        "query": "Revenue growth > 30 AND Profit growth > 30 AND Net margin > 10",
    },
    "classic-value": {
        "about": "Benjamin Graham's limit: P/E times price to book under 22.5, with bills well covered. Worth over \u20b92,500 crore.",
        "query": SCANS["classic-value"].query + " AND Market cap > 0.5",
    },
    "magic-formula": {  # the ranking covers many tiny companies there, so the best of the larger ones sit further down
        "about": "Joel Greenblatt's ranking: good businesses at low prices, judged by operating income. Worth over \u20b95,000 crore.",
        "query": "Magic formula rank <= 100 AND Market cap > 1",
    },
}}


@functools.lru_cache(maxsize=None)
def for_country(country):
    """SCANS with the names, texts and size limits that fit a country."""
    scales = SCALES.get(country.code)
    if not scales:
        return SCANS
    size = re.compile(rf"({'|'.join(scales)}) ([<>]=?) ([\d.]+)")

    def rescale(found):
        return f"{found[1]} {found[2]} {float(found[3]) * scales[found[1]]:g}"

    stricter = STRICTER.get(country.code, {})
    return {
        key: scan._replace(**{name: countries.words(getattr(scan, name), country) for name in ("name", "about")},
                           query=countries.words(size.sub(rescale, scan.query), country))
        for key, scan in ((key, scan._replace(**stricter.get(key, {}))) for key, scan in SCANS.items())
    }


def tab_of(key):
    """The tab that a screen is on, as in ?kind=technical. A retired one leads to the tab that comes closest."""
    group = SCANS[key].group
    return next((kind.slug for kind in KINDS.values() if group in kind.collections), INVESTOR_TAB)

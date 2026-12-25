"""Presets and limits used by the app. No Streamlit, no network and no file access."""

BRAND = "Offherd"
TAGLINE = "Find the stocks that stand apart"

# The pages, by their names in app.py, that stay open to visitors without an account once lock_pages is switched on in the
# app's secret settings (see account.py): all market information, and what explains the site. Everything else asks for one.
OPEN_PAGES = {
    "Home", "Market", "Results and filings", "New listings", "Owners", "How it works", "Privacy", "Account",
}

CORRELATION_LIMIT = 0.75
CORRELATION_STOCKS = 10

# Slider ranges. The loosest end of each slider switches that filter off.
PE_OFF, DE_OFF, ROE_OFF, GROWTH_OFF = 80, 5.0, -10, -20

FUNDAMENTAL, TECHNICAL, MIXED = "Fundamental", "Technical", "Mixed"
KINDS = {
    FUNDAMENTAL: "Chooses by the company's figures, such as profit, cash and debt. The share price only tells whether it is cheap.",
    TECHNICAL: "Chooses by the share price alone, such as what has been rising. It never looks at the business.",
}

_ANY = {
    "max_pe": PE_OFF, "max_de": DE_OFF, "min_roe": ROE_OFF, "min_growth": GROWTH_OFF, "fcf": False, "sp500": True, "small": False,
    "w_val": 25, "w_qual": 25, "w_growth": 25, "w_risk": 25,
}
# What the app offers. docs/strategy-test-rules-2.md decides which are here: for each kind those that passed every check, then
# the best of the rest until there are four, then those asked for by name. The first of each kind is its best.
# "sp500" keeps a strategy to the S&P 500, the companies it was tested on. "small" lets in the thousands of companies outside
# the core of tickers.csv, which no strategy was tested on. "rank_by" is one of screener_engine.FIGURES, and
# a strategy that has it ignores the weights.
PRESETS = {
    "Quality Leaders": {  # called Quality only in the rules
        "about": "The most profitable companies in the S&P 500, by return on equity and operating margin.",
        "kind": FUNDAMENTAL, "rank_by": None, **_ANY, "fcf": True, "w_val": 0, "w_qual": 100, "w_growth": 0, "w_risk": 0,
    },
    "Cash Machines": {
        "about": "Companies that produce the most spare cash for each dollar the stock market values them at.",
        "kind": FUNDAMENTAL, "rank_by": "fcfYield", **_ANY, "fcf": True,
    },
    "Fast Growers": {
        "about": "Companies whose sales are growing fastest, as long as they have cash left over.",
        "kind": FUNDAMENTAL, "rank_by": "revenueGrowth", **_ANY, "fcf": True,
    },
    "Low-Debt Quality": {
        "about": "Highly profitable companies that owe little: debt of at most half of what the owners have in it.",
        "kind": FUNDAMENTAL, "rank_by": None, **_ANY, "fcf": True, "max_de": 0.5, "min_roe": 15,
        "w_val": 0, "w_qual": 100, "w_growth": 0, "w_risk": 0,
    },
    "Balanced GARP": {
        "about": "Growth at a reasonable price: solid growth and quality without overpaying.",
        "kind": FUNDAMENTAL, "rank_by": None,
        "max_pe": 25, "max_de": 1.0, "min_roe": 15, "min_growth": 5, "fcf": True, "sp500": False, "small": False,
        "w_val": 35, "w_qual": 35, "w_growth": 20, "w_risk": 10,
    },
    "Deep Value": {
        "about": "Low prices relative to earnings, book value and cash flow.",
        "kind": FUNDAMENTAL, "rank_by": None,
        "max_pe": 18, "max_de": 2.5, "min_roe": 5, "min_growth": GROWTH_OFF, "fcf": True, "sp500": False, "small": False,
        "w_val": 60, "w_qual": 20, "w_growth": 5, "w_risk": 15,
    },
    "Quality Compounder": {
        "about": "Highly profitable businesses that keep growing, even at a higher price.",
        "kind": FUNDAMENTAL, "rank_by": None,
        "max_pe": 50, "max_de": 1.5, "min_roe": 20, "min_growth": 5, "fcf": True, "sp500": False, "small": False,
        "w_val": 10, "w_qual": 50, "w_growth": 30, "w_risk": 10,
    },
    "Defensive / Low Beta": {
        "about": "Steadier stocks that tend to move less than the market.",
        "kind": FUNDAMENTAL, "rank_by": None,
        "max_pe": 30, "max_de": 2.0, "min_roe": 8, "min_growth": 0, "fcf": False, "sp500": False, "small": False,
        "w_val": 15, "w_qual": 15, "w_growth": 0, "w_risk": 70,
    },
    "Six-Month Trend": {
        "about": "The stocks that rose most over six months, leaving out the latest month.",
        "kind": TECHNICAL, "rank_by": "halfTrend", **_ANY,
    },
    "Trend": {
        "about": "The stocks that rose most over twelve months, leaving out the latest month.",
        "kind": TECHNICAL, "rank_by": "yearTrend", **_ANY,
    },
    "Smooth Trend": {
        "about": "Stocks that rose a lot over twelve months without big swings on the way.",
        "kind": TECHNICAL, "rank_by": "smoothTrend", **_ANY,
    },
    "Calm Stocks": {
        "about": "The stocks whose prices moved around the least over the past year.",
        "kind": TECHNICAL, "rank_by": "volatility", **_ANY,
    },
}
DEFAULT_PRESET = "Quality Leaders"
# The home page has room for a few: those that beat the S&P 500, and the well-known styles.
HOME_PRESETS = ["Quality Leaders", "Six-Month Trend", "Balanced GARP", "Deep Value", "Quality Compounder", "Defensive / Low Beta"]


def _rules(value=0, quality=0, growth=0, risk=0, trend=0, roe=ROE_OFF, debt=DE_OFF, sales=GROWTH_OFF, fcf=True):
    return {
        "max_pe": PE_OFF, "max_de": debt, "min_roe": roe, "min_growth": sales, "fcf": fcf, "sp500": True, "small": False,
        "w_val": value, "w_qual": quality, "w_growth": growth, "w_risk": risk, "w_trend": trend,
    }


# Tested, but not offered in the app because others did better. The rules are in docs/strategy-test-rules.md and
# docs/strategy-test-rules-2.md, and were fixed before the tests. Don't tune them to the results.
CANDIDATES = {
    "Quality and trend": _rules(quality=50, trend=50),
    "Value and trend": _rules(value=50, trend=50),
    "Quality and value": _rules(quality=50, value=50),
    "Steady trend": _rules(risk=50, trend=50, fcf=False),
    "All five": _rules(20, 20, 20, 20, 20, fcf=False),
    "Growing winners": _rules(trend=100, roe=15, sales=10),
    "Low P/E": {**_rules(fcf=False), "rank_by": "trailingPE"},
}
# One line on each strategy that isn't in the app, for the Backtest page.
ABOUT_TESTED = {
    "Quality and trend": "Half quality score, half twelve-month trend, with positive free cash flow",
    "Value and trend": "Half value score, half twelve-month trend, with positive free cash flow",
    "Quality and value": "Half quality score, half value score, with positive free cash flow",
    "Steady trend": "Half low-risk score, half twelve-month trend",
    "All five": "A fifth each of value, quality, growth, low risk and trend",
    "Growing winners": "The strongest twelve-month trend among companies with a return on equity of 15% or more and sales growth of 10% or more",
    "Low P/E": "The lowest price for each dollar of profit",
    "Near the High": "The 20 stocks closest to their highest price in a year",
    "Golden Cross": "Every stock whose average price over 50 days is above its average over 200 days",
    "Trend with a Brake": "The Trend stocks, sold for Treasury bills while the S&P 500 is below its ten-month average. Checked monthly",
    "Market Switch": "The S&P 500 itself while it is above its ten-month average, and Treasury bills otherwise. Checked monthly",
    "Sector Leaders": "The three industry funds that rose most over twelve months, out of nine",
    "Strongest Market": "US shares or shares abroad, whichever rose more over twelve months, or bonds when US shares trailed Treasury bills. "
                        "Checked monthly",
}


def tested_rules():
    """The rules of every tested strategy that goes by company figures. The technical ones are in technical_engine.RULES."""
    found = preset_rules({**CANDIDATES, **{name: rules for name, rules in PRESETS.items() if rules["kind"] != TECHNICAL}})
    for rules in found.values():
        del rules["filters"]["core_only"]  # the tests only ever held members of the S&P 500
    return found


def preset_rules(presets=None):
    """Presets in the form the engines expect: filters as decimals, None for switched off."""
    return {
        name: {
            "filters": {
                "max_pe": None if rules["max_pe"] == PE_OFF else rules["max_pe"],
                "max_de": None if rules["max_de"] == DE_OFF else rules["max_de"],
                "min_roe": None if rules["min_roe"] == ROE_OFF else rules["min_roe"] / 100,
                "min_rev_growth": None if rules["min_growth"] == GROWTH_OFF else rules["min_growth"] / 100,
                "require_positive_fcf": rules["fcf"],
                "sp500_only": rules["sp500"], "core_only": not rules["small"],
            },
            "weights": tuple(rules.get(key, 0) for key in ("w_val", "w_qual", "w_growth", "w_risk", "w_trend")),
            **({"rank_by": rules["rank_by"]} if rules.get("rank_by") else {}),
        }
        for name, rules in (PRESETS if presets is None else presets).items()
    }

"""Presets and limits used by the app. No Streamlit, no network and no file access."""

BRAND = "Offherd"
TAGLINE = "Find the stocks that stand apart"

CORRELATION_LIMIT = 0.75
CORRELATION_STOCKS = 10

# Slider ranges. The loosest end of each slider switches that filter off.
PE_OFF, DE_OFF, ROE_OFF, GROWTH_OFF = 80, 5.0, -10, -20

# "sp500" keeps a strategy to the S&P 500, the companies it was tested on.
PRESETS = {
    # The one strategy of twelve that passed every check in docs/strategy-test-rules.md, where it is called Quality only.
    "Quality Leaders": {
        "about": "The most profitable companies in the S&P 500, by return on equity and operating margin.",
        "max_pe": PE_OFF, "max_de": DE_OFF, "min_roe": ROE_OFF, "min_growth": GROWTH_OFF, "fcf": True, "sp500": True,
        "w_val": 0, "w_qual": 100, "w_growth": 0, "w_risk": 0,
    },
    "Balanced GARP (Default)": {
        "about": "Growth at a reasonable price: solid growth and quality without overpaying.",
        "max_pe": 25, "max_de": 1.0, "min_roe": 15, "min_growth": 5, "fcf": True, "sp500": False,
        "w_val": 35, "w_qual": 35, "w_growth": 20, "w_risk": 10,
    },
    "Deep Value": {
        "about": "Low prices relative to earnings, book value and cash flow.",
        "max_pe": 18, "max_de": 2.5, "min_roe": 5, "min_growth": GROWTH_OFF, "fcf": True, "sp500": False,
        "w_val": 60, "w_qual": 20, "w_growth": 5, "w_risk": 15,
    },
    "Quality Compounder": {
        "about": "Highly profitable businesses that keep growing, even at a higher price.",
        "max_pe": 50, "max_de": 1.5, "min_roe": 20, "min_growth": 5, "fcf": True, "sp500": False,
        "w_val": 10, "w_qual": 50, "w_growth": 30, "w_risk": 10,
    },
    "Defensive / Low Beta": {
        "about": "Steadier stocks that tend to move less than the market.",
        "max_pe": 30, "max_de": 2.0, "min_roe": 8, "min_growth": 0, "fcf": False, "sp500": False,
        "w_val": 15, "w_qual": 15, "w_growth": 0, "w_risk": 70,
    },
}
DEFAULT_PRESET = "Balanced GARP (Default)"


def _rules(value=0, quality=0, growth=0, risk=0, trend=0, roe=ROE_OFF, sales=GROWTH_OFF, fcf=True):
    return {
        "max_pe": PE_OFF, "max_de": DE_OFF, "min_roe": roe, "min_growth": sales, "fcf": fcf, "sp500": True,
        "w_val": value, "w_qual": quality, "w_growth": growth, "w_risk": risk, "w_trend": trend,
    }


# The new strategies in docs/strategy-test-rules.md, fixed before they were tested. Don't tune them to the results.
CANDIDATES = {
    "Trend": _rules(trend=100, fcf=False),
    "Quality and trend": _rules(quality=50, trend=50),
    "Value and trend": _rules(value=50, trend=50),
    "Quality and value": _rules(quality=50, value=50),
    "Steady trend": _rules(risk=50, trend=50, fcf=False),
    "All five": _rules(20, 20, 20, 20, 20, fcf=False),
    "Growing winners": _rules(trend=100, roe=15, sales=10),
    "Quality Leaders": _rules(quality=100),  # Quality only in the rules, and now one of the presets
}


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
                "sp500_only": rules["sp500"],
            },
            "weights": tuple(rules.get(key, 0) for key in ("w_val", "w_qual", "w_growth", "w_risk", "w_trend")),
        }
        for name, rules in (PRESETS if presets is None else presets).items()
    }

"""Choices shared by the app and the weekly report. No Streamlit, no network and no file access."""

BRAND = "Offherd"
TAGLINE = "Find the stocks that stand apart"
APP_URL = "https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/"

CORRELATION_LIMIT = 0.75
CORRELATION_STOCKS = 10

# Slider ranges. The loosest end of each slider switches that filter off.
PE_OFF, DE_OFF, ROE_OFF, GROWTH_OFF = 80, 5.0, -10, -20

PRESETS = {
    "Balanced GARP (Default)": {
        "about": "Growth at a reasonable price: solid growth and quality without overpaying.",
        "max_pe": 25, "max_de": 1.0, "min_roe": 15, "min_growth": 5, "fcf": True,
        "w_val": 35, "w_qual": 35, "w_growth": 20, "w_risk": 10,
    },
    "Deep Value": {
        "about": "Low prices relative to earnings, book value and cash flow.",
        "max_pe": 18, "max_de": 2.5, "min_roe": 5, "min_growth": GROWTH_OFF, "fcf": True,
        "w_val": 60, "w_qual": 20, "w_growth": 5, "w_risk": 15,
    },
    "Quality Compounder": {
        "about": "Highly profitable businesses that keep growing, even at a higher price.",
        "max_pe": 50, "max_de": 1.5, "min_roe": 20, "min_growth": 5, "fcf": True,
        "w_val": 10, "w_qual": 50, "w_growth": 30, "w_risk": 10,
    },
    "Defensive / Low Beta": {
        "about": "Steadier stocks that tend to move less than the market.",
        "max_pe": 30, "max_de": 2.0, "min_roe": 8, "min_growth": 0, "fcf": False,
        "w_val": 15, "w_qual": 15, "w_growth": 0, "w_risk": 70,
    },
}
DEFAULT_PRESET = next(iter(PRESETS))


def preset_rules():
    """The presets in the form the engines expect: filters as decimals, None for switched off."""
    return {
        name: {
            "filters": {
                "max_pe": None if rules["max_pe"] == PE_OFF else rules["max_pe"],
                "max_de": None if rules["max_de"] == DE_OFF else rules["max_de"],
                "min_roe": None if rules["min_roe"] == ROE_OFF else rules["min_roe"] / 100,
                "min_rev_growth": None if rules["min_growth"] == GROWTH_OFF else rules["min_growth"] / 100,
                "require_positive_fcf": rules["fcf"],
            },
            "weights": (rules["w_val"], rules["w_qual"], rules["w_growth"], rules["w_risk"]),
        }
        for name, rules in PRESETS.items()
    }

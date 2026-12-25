"""Interest rates and economies: the saved figures and the math on them. No Streamlit and no web requests.

fetch_macro.py saves two files. data/us_rates.csv has a row per day with what the US government pays to borrow, and data/world_economy.csv.gz
has one row per country, measure and month. A figure is only ever shown with the month it is for, as countries
publish at different speeds and older figures get revised.
"""

from pathlib import Path
from typing import NamedTuple

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"
US_RATES, COMPANY_RATES = DATA_DIR / "us_rates.csv", DATA_DIR / "company_rates.csv"
ECONOMY = DATA_DIR / "world_economy.csv.gz"

# Column in us_rates.csv, its name, and how many years the loan runs
MATURITIES = {
    "m1": ("1 month", 1 / 12), "m3": ("3 months", .25), "m6": ("6 months", .5), "y1": ("1 year", 1), "y2": ("2 years", 2), "y3": ("3 years", 3),
    "y5": ("5 years", 5), "y7": ("7 years", 7), "y10": ("10 years", 10), "y20": ("20 years", 20), "y30": ("30 years", 30),
}
REAL = {"r5": "5 years", "r10": "10 years", "r30": "30 years"}  # loans that also pay for inflation


class Country(NamedTuple):
    name: str
    flag: str
    region: str


AMERICAS, EUROPE, ASIA, AFRICA = "Americas", "Europe", "Asia and Pacific", "Middle East and Africa"
COUNTRIES = {
    "USA": Country("United States", "us", AMERICAS), "CAN": Country("Canada", "ca", AMERICAS), "MEX": Country("Mexico", "mx", AMERICAS),
    "BRA": Country("Brazil", "br", AMERICAS), "CHL": Country("Chile", "cl", AMERICAS), "COL": Country("Colombia", "co", AMERICAS),
    "ARG": Country("Argentina", "ar", AMERICAS),
    "GBR": Country("United Kingdom", "gb", EUROPE), "DEU": Country("Germany", "de", EUROPE), "FRA": Country("France", "fr", EUROPE),
    "ITA": Country("Italy", "it", EUROPE), "ESP": Country("Spain", "es", EUROPE), "NLD": Country("Netherlands", "nl", EUROPE),
    "CHE": Country("Switzerland", "ch", EUROPE), "SWE": Country("Sweden", "se", EUROPE), "NOR": Country("Norway", "no", EUROPE),
    "DNK": Country("Denmark", "dk", EUROPE), "FIN": Country("Finland", "fi", EUROPE), "BEL": Country("Belgium", "be", EUROPE),
    "AUT": Country("Austria", "at", EUROPE), "IRL": Country("Ireland", "ie", EUROPE), "PRT": Country("Portugal", "pt", EUROPE),
    "GRC": Country("Greece", "gr", EUROPE), "POL": Country("Poland", "pl", EUROPE), "CZE": Country("Czechia", "cz", EUROPE),
    "HUN": Country("Hungary", "hu", EUROPE), "TUR": Country("Turkey", "tr", EUROPE),
    "JPN": Country("Japan", "jp", ASIA), "CHN": Country("China", "cn", ASIA), "IND": Country("India", "in", ASIA), "KOR": Country("South Korea", "kr", ASIA),
    "AUS": Country("Australia", "au", ASIA), "NZL": Country("New Zealand", "nz", ASIA), "IDN": Country("Indonesia", "id", ASIA),
    "ISR": Country("Israel", "il", AFRICA), "SAU": Country("Saudi Arabia", "sa", AFRICA), "ZAF": Country("South Africa", "za", AFRICA),
}


class Measure(NamedTuple):
    title: str
    about: str
    oldest: int  # months after which a figure is too old to stand next to the others


MEASURES = {
    "growth": Measure("Growth", "How much more the country made than a year before, after inflation", 9),
    "inflation": Measure("Inflation", "How much prices rose in a year", 6),
    "unemployment": Measure("Unemployment", "The share of people who want work and can't find it", 6),
    "short": Measure("Overnight rate", "What banks pay to borrow for one day, close to the central bank's own rate", 6),
    "long": Measure("10-year rate", "What the government pays a year to borrow for about ten years", 6),
    "size": Measure("Size", "Everything made in a year, in trillions of US dollars", 36),
}


class Gap(NamedTuple):
    name: str
    about: str
    long: str
    short: str


# The difference between two columns of the table that gaps() builds
GAPS = {
    "10y2y": Gap("10 years minus 2 years", "The best-known one. Below zero has often come before a recession, but not always, and the wait has been anywhere from months to two years", "y10", "y2"),
    "10y3m": Gap("10 years minus 3 months", "The one the New York Fed uses to estimate the chance of a recession", "y10", "m3"),
    "30y5y": Gap("30 years minus 5 years", "What lenders ask for waiting very long", "y30", "y5"),
    "inflation10": Gap("Expected inflation", "What lenders expect a year over the next 10 years: a normal 10-year loan minus one that also pays for inflation", "y10", "r10"),
    "company10": Gap("Companies minus government", "The extra that companies rated A or better pay for 10 years. It jumps when lenders get nervous", "c10", "y10"),
}


def read_rates(path=US_RATES):
    return pd.read_csv(path, index_col="date", parse_dates=["date"]) if Path(path).exists() else pd.DataFrame()


def read_economy(path=ECONOMY):
    """country, measure, month (the first day of the month or quarter) and value."""
    return pd.read_csv(path, parse_dates=["month"]) if Path(path).exists() else pd.DataFrame(columns=["country", "measure", "month", "value"])


def thin_out(rates, days=3 * 366):
    """Every day of the past three years, and one day a week before that, which is all a long chart can show."""
    recent = rates.index >= rates.index.max() - pd.Timedelta(days=days)
    week = rates.index.to_period("W-FRI")
    last_of_week = ~pd.Series(week).duplicated(keep="last").to_numpy()
    return rates[recent | last_of_week]


def on_or_before(rates, day):
    """The row of the last day on file up to then, or None."""
    earlier = rates[rates.index <= day]
    return None if earlier.empty else earlier.iloc[-1]


def curves(rates):
    """The latest yield curve and the ones a month and a year before, as {label: row}."""
    last = rates.index[-1]
    wanted = {"Now": last, "A month ago": last - pd.DateOffset(months=1), "A year ago": last - pd.DateOffset(years=1)}
    return {name: row for name, day in wanted.items() if (row := on_or_before(rates, day)) is not None}


def curve_words(row):
    """What the shape of a curve says, in a title and a sentence. The gap between 10 years and 3 months decides."""
    gap = row["y10"] - row["m3"]
    detail = f"The US government pays {row['y10']:.2f}% a year to borrow for 10 years and {row['m3']:.2f}% for 3 months."
    if gap > .25:
        return "Longer loans pay more", f"{detail} That is the normal shape: lenders want more for waiting longer."
    if gap < -.25:
        return "Short loans pay more than long ones", f"{detail} That is unusual. Lenders expect rates to fall, which often happens when the economy slows down."
    return "Short and long loans pay about the same", f"{detail} Lenders usually want clearly more for waiting longer."


def with_companies(rates, companies):
    """Adds c2, c5, c10 and c30, the monthly averages for strong companies, at the last day of each month.

    The government's rates next to them have to be averages of the same month, so gaps() handles those itself.
    """
    if companies.empty or rates.empty:
        return pd.DataFrame()
    monthly = rates[["y2", "y5", "y10", "y30"]].resample("ME").mean()
    own = companies.set_axis(companies.index + pd.offsets.MonthEnd(0))
    return own.join(monthly, how="inner")


def gaps(rates, companies):
    """One series per key of GAPS, in percentage points."""
    both, out = with_companies(rates, companies), {}
    for key, gap in GAPS.items():
        table = both if gap.long.startswith("c") else rates
        if gap.long in table and gap.short in table:
            out[key] = (table[gap.long] - table[gap.short]).dropna().round(3)
    return {key: series for key, series in out.items() if len(series)}


def latest(economy, now):
    """The newest figure of every country, as {(country, measure): (value, month)}. Figures that are too old are left out."""
    if economy.empty:
        return {}
    rows = economy.sort_values("month").groupby(["country", "measure"]).last()
    return {
        key: (row.value, row.month) for key, row in zip(rows.index, rows.itertuples())
        if key[1] in MEASURES and row.month >= pd.Timestamp(now).tz_localize(None) - pd.DateOffset(months=MEASURES[key[1]].oldest)
    }


def over_time(economy, measure, countries, since=None):
    """A measure with one column per country, for a chart."""
    found = economy[economy["measure"].eq(measure) & economy["country"].isin(countries)]
    table = found.pivot(index="month", columns="country", values="value")
    table = table.reindex(columns=[country for country in countries if country in table])
    return table if since is None else table[table.index >= since]


def change_since(series, months):
    """How far a rate moved, in percentage points, against the last figure from at least that many months before, or None."""
    series = series.dropna()
    before = on_or_before(series.to_frame("value"), series.index[-1] - pd.DateOffset(months=months)) if len(series) else None
    return None if before is None else round(float(series.iloc[-1] - before["value"]), 2)

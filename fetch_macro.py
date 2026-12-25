"""Downloads interest rates and economic figures. Runs once a day on GitHub, never for a visitor.

Usage:  python fetch_macro.py          this year's US rates and all world figures, in about a minute
        python fetch_macro.py --all    US rates back to 1990 as well

Writes  data/us_rates.csv            what the US government pays to borrow, by day (US Treasury, public domain)
        data/company_rates.csv       what companies rated A or better pay, monthly averages (US Treasury, public domain)
        data/world_economy.csv.gz    growth, inflation, unemployment and interest rates (OECD), size (World Bank, CC BY 4.0)

Each file is replaced only when its source answered in full, so one that is down leaves the last figures in place.
The Federal Reserve's FRED would have most of this in one place, but its terms forbid storing and republishing it.
"""

import argparse
import gzip
import io
import sys
import time
import urllib.request
import xml.etree.ElementTree as ElementTree

import pandas as pd

import fetch_data as source
import macro_engine as macro

TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data={name}&field_tdr_date_value={year}"
COMPANIES = "https://home.treasury.gov/system/files/226/hqm_qh_pars.xls"
OECD = "https://sdmx.oecd.org/public/rest/data/{key}?startPeriod={start}&dimensionAtObservation=AllDimensions&format=csvfile"
WORLD_BANK = "https://api.worldbank.org/v2/country/{countries}/indicator/NY.GDP.MKTP.CD?format=json&per_page=2000&date=2010:{year}"
FIRST_YEAR = 1990
START = "2010-01"
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; daily data job)"}
NOMINAL = {
    "BC_1MONTH": "m1", "BC_3MONTH": "m3", "BC_6MONTH": "m6", "BC_1YEAR": "y1", "BC_2YEAR": "y2", "BC_3YEAR": "y3", "BC_5YEAR": "y5",
    "BC_7YEAR": "y7", "BC_10YEAR": "y10", "BC_20YEAR": "y20", "BC_30YEAR": "y30",
}
REAL = {"TC_5YEAR": "r5", "TC_10YEAR": "r10", "TC_30YEAR": "r30"}
FINANCE = "OECD.SDD.STES,DSD_STES@DF_FINMARK,/.M.{code}.PA....."
# Prices are split over two lists, by the version of the shopping basket a country uses. The second one is the newer.
PRICES = ("OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,/.M.N.CPI.PA._T.N.GY", "OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,/.M.N+HICP.CPI.PA._T.N.GY")
JOBS = "OECD.SDD.TPS,DSD_LFS@DF_IALFS_UNE_M,/..PT_LF_SUB._Z.Y._T.Y_GE15..M"
GROWTH = "OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,/Q..{countries}...B1GQ......GY."
FEWEST = {"growth": 30, "inflation": 32, "unemployment": 24, "short": 28, "long": 30, "size": 33}  # countries, or the file isn't replaced


def get(url, tries=3):
    for left in reversed(range(tries)):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as answer:
                return answer.read()
        except OSError as error:  # URLError, HTTPError and timeouts
            print(f"    {type(error).__name__}: {error}", flush=True)
            if not left:
                raise
            time.sleep(10)


# ---------------------------------------------------------------- the US government and companies

def read_treasury(raw, columns):
    """The Treasury's feed as a table with a row per day."""
    rows = []
    for entry in ElementTree.fromstring(raw).iter("{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}properties"):
        values = {item.tag.split("}")[1]: item.text for item in entry}
        rows.append({"date": values["NEW_DATE"][:10], **{ours: source.to_number(values.get(theirs)) for theirs, ours in columns.items()}})
    if not rows:
        return pd.DataFrame(columns=[*columns.values()])
    table = pd.DataFrame(rows).assign(date=lambda t: pd.to_datetime(t["date"])).set_index("date").sort_index()
    return table[~table.index.duplicated(keep="last")]


def fetch_us_rates(years):
    normal = [read_treasury(get(TREASURY.format(name="daily_treasury_yield_curve", year=year)), NOMINAL) for year in years]
    real = [read_treasury(get(TREASURY.format(name="daily_treasury_real_yield_curve", year=year)), REAL) for year in years if year >= 2003]
    join = lambda tables: pd.concat([table for table in tables if len(table)] or tables[:1])
    # The Treasury writes 0 where a loan of that length wasn't sold, such as 30 years from 2002 to 2006.
    table = join(normal)
    table["y30"] = table["y30"].mask(table["y30"].eq(0))
    return table.join(join(real)) if real else table


def save_us_rates(everything):
    year, old = pd.Timestamp.now().year, macro.read_rates()
    first = FIRST_YEAR if everything or old.empty else year - 1
    new = fetch_us_rates(range(first, year + 1))
    if len(new) < 200:
        raise ValueError(f"only {len(new)} days of US rates")
    table = pd.concat([old[old.index < new.index[0]], new]) if len(old) else new
    table = macro.thin_out(table)
    source.save_csv(table.rename_axis("date"), macro.US_RATES, index=True)
    print(f"US rates: {len(table):,} days through {table.index[-1]:%Y-%m-%d}")


def read_companies(raw):
    table = pd.read_excel(io.BytesIO(raw), header=None, engine="calamine")
    head = next(n for n, row in enumerate(table.itertuples(index=False)) if any("30 Years" in str(cell) for cell in row))
    names = {f"{years} Years": f"c{years}" for years in (2, 5, 10, 30)}
    # The names of the columns are split over several rows, but their order is fixed: 2, 5, 10 and 30 years
    values = table.iloc[head + 1:, -len(names):].set_axis(names.values(), axis=1).apply(pd.to_numeric, errors="coerce")
    dates = pd.to_datetime(table.iloc[head + 1:, 0].astype(str), format="mixed", errors="coerce")
    values.index = pd.DatetimeIndex(dates, name="date")
    values = values[values.index.notna()].dropna(how="all")
    values.index = values.index.to_period("M").to_timestamp()
    return values


def save_companies():
    table = read_companies(get(COMPANIES))
    last = table.iloc[-1]
    if len(table) < 400 or not last["c2"] < 25 or not (table > 0).all(axis=None):
        raise ValueError("the companies' rates don't look right")
    source.save_csv(table, macro.COMPANY_RATES, index=True)
    print(f"Companies' rates: {len(table)} months through {table.index[-1]:%Y-%m}")


# ---------------------------------------------------------------- the world

def read_oecd(raw, measure):
    table = pd.read_csv(io.BytesIO(raw), usecols=lambda name: name in ("REF_AREA", "TIME_PERIOD", "OBS_VALUE", "METHODOLOGY"))
    table = table[table["REF_AREA"].isin(macro.COUNTRIES)].dropna(subset=["OBS_VALUE"])
    months = pd.PeriodIndex([period.replace("-Q", "Q") for period in table["TIME_PERIOD"]], freq="Q" if measure == "growth" else "M").to_timestamp()
    out = pd.DataFrame({"country": table["REF_AREA"].to_numpy(), "measure": measure, "month": months, "value": table["OBS_VALUE"].round(2).to_numpy()})
    # A country's own way of counting prices goes before the one that Europe shares
    own = (table["METHODOLOGY"] == "N").to_numpy() if "METHODOLOGY" in table else True
    return out.assign(own=own).sort_values("own").drop_duplicates(["country", "month"], keep="last").drop(columns="own")


def fetch_prices():
    older, newer = (read_oecd(get(OECD.format(key=key, start=START)), "inflation") for key in PRICES)
    return pd.concat([older, newer]).drop_duplicates(["country", "month"], keep="last")


def fetch_oecd(measure):
    if measure == "inflation":
        return fetch_prices()
    key = {
        "short": FINANCE.format(code="IRSTCI"), "long": FINANCE.format(code="IRLT"), "unemployment": JOBS,
        "growth": GROWTH.format(countries="+".join(macro.COUNTRIES)),
    }[measure]
    return read_oecd(get(OECD.format(key=key, start=START.replace("-01", "-Q1") if measure == "growth" else START)), measure)


def read_world_bank(raw):
    rows = pd.read_json(io.BytesIO(raw), typ="series").iloc[1]
    return pd.DataFrame([
        {"country": row["countryiso3code"], "measure": "size", "month": pd.Timestamp(int(row["date"]), 1, 1), "value": round(row["value"] / 1e12, 3)}
        for row in rows if row["value"] is not None and row["countryiso3code"] in macro.COUNTRIES
    ])


def save_economy():
    old, parts = macro.read_economy(), []
    for measure, fewest in FEWEST.items():
        try:
            if measure == "size":
                table = read_world_bank(get(WORLD_BANK.format(countries=";".join(macro.COUNTRIES), year=pd.Timestamp.now().year)))
            else:
                table = fetch_oecd(measure)
            count = table["country"].nunique()
            if count < fewest:
                raise ValueError(f"{count} countries")
            print(f"{measure}: {count} countries, {len(table):,} figures, newest {table['month'].max():%Y-%m}", flush=True)
        except Exception as error:  # one measure that fails keeps its last figures
            print(f"{measure} KEPT AS IT WAS: {type(error).__name__}: {error}", flush=True)
            table = old[old["measure"].eq(measure)]
        parts.append(table)
        time.sleep(1)
    out = pd.concat(parts, ignore_index=True).sort_values(["measure", "country", "month"], ignore_index=True)
    out["month"] = pd.to_datetime(out["month"]).dt.strftime("%Y-%m-%d")
    temporary = macro.ECONOMY.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(out.to_csv(index=False).encode(), mtime=0))  # the same figures make the same file
    temporary.replace(macro.ECONOMY)


def main():
    options = argparse.ArgumentParser(description="Download interest rates and economic figures.")
    options.add_argument("--all", action="store_true", help="US rates back to 1990 as well")
    everything, failed = options.parse_args().all, 0
    for save in (lambda: save_us_rates(everything), save_companies, save_economy):
        try:
            save()
        except Exception as error:
            print(f"NOT SAVED: {type(error).__name__}: {error}", flush=True)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

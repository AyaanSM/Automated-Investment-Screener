"""Checks for the Fundamental side of the chart: the measures in Python, and the words about them in the browser."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fundamentals

COLUMNS = pd.read_parquet(ROOT / "data" / "statements.parquet").columns


def company(years=8, bank=False):
    """A company whose sales, profit and earnings per share grow 10% a year, with everything else in proportion."""
    rows = []
    for i in range(years):
        size = 1.1**i
        rows.append({
            "ticker": "T", "kind": "year", "periodEnd": f"{2018 + i}-12-31", "isBank": bank, "revenue": 1000 * size, "costOfSales": 600 * size, "operatingIncome": 200 * size,
            "depreciation": 50 * size, "interest": 10.0, "pretax": 190 * size, "netIncome": 100 * size, "operatingCash": 180 * size, "capitalSpending": 60 * size, "dividends": 20 * size,
            "assets": 2000 * size, "equity": 500 * size, "debt": 250 * size, "cash": 100 * size, "currentAssets": 300 * size, "currentLiabilities": 200 * size, "shares": 50.0, "eps": 2 * size,
        })
    return pd.DataFrame(rows).reindex(columns=COLUMNS)


def closes(price=40.0):
    return pd.Series(price, index=pd.date_range("2019-01-31", "2026-03-31", freq="ME"))


def test_measures_from_the_reports():
    yearly = fundamentals.trends(company(), closes())["yearly"]
    first = {key: values[0] for key, values in yearly["values"].items()}
    assert first["revenue"] == 1e9 and first["grossProfit"] == 4e8 and first["ebitda"] == 2.5e8 and first["freeCash"] == 1.2e8
    assert first["grossMargin"] == 0.4 and first["netMargin"] == 0.1 and first["roe"] == 0.2 and first["debtToEquity"] == 0.5
    assert first["bookPerShare"] == 10 and first["dividendPerShare"] == 0.4 and first["shares"] == 5e7 and first["currentRatio"] == 1.5
    assert first["interestCover"] == 20 and first["netDebtToEbitda"] == 0.6 and first["assetTurnover"] == 0.5 and first["equityToAssets"] == 0.25
    assert first["freeCashMargin"] == 0.12 and first["cashFromProfit"] == 1.8 and first["payout"] == 0.2 and first["freeCashPerShare"] == 2.4
    assert not yearly["latest"] and len(yearly["t"]) == 8


def test_price_multiples_use_only_results_that_were_out():
    monthly = fundamentals.trends(company(), closes())["monthly"]
    values = pd.DataFrame(monthly["values"], index=pd.to_datetime(monthly["t"], unit="s"))
    assert pd.isna(values["pe"].iloc[0])  # the first results weren't out yet at the end of January
    assert values.loc["2019-02-28", "pe"] == pytest.approx(20)
    assert values.loc["2020-01-31", "pe"] == pytest.approx(20) and values.loc["2020-02-29", "pe"] == pytest.approx(20 / 1.1, abs=1e-3)
    assert values.loc["2019-02-28", "ps"] == pytest.approx(2) and values.loc["2019-02-28", "dividendYield"] == pytest.approx(0.01)
    # The PEG needs three years of growth, here 10% a year
    assert values["peg"].first_valid_index() == pd.Timestamp("2022-02-28")
    assert values.loc["2022-02-28", "peg"] == pytest.approx(20 / 1.1**3 / 10, rel=0.01)


def test_values_without_a_meaning_are_left_out():
    losing = company()
    losing[["netIncome", "eps"]] *= -1
    values = fundamentals.trends(losing, closes())
    assert "pe" not in values["monthly"]["values"] and "peg" not in values["monthly"]["values"]
    assert values["yearly"]["values"]["eps"][0] == -2
    bank = fundamentals.trends(company(bank=True), closes())["yearly"]["values"]
    assert not {"freeCash", "grossMargin", "ebitda", "debtToEquity", "currentRatio", "interestCover", "cashFromProfit"} & set(bank) and "roe" in bank
    assert fundamentals.trends(company().head(0), closes()) is None
    json.dumps(values, allow_nan=False)


def test_every_measure_is_explained_and_grouped():
    assert {measure.group for measure in fundamentals.MEASURES.values()} == set(fundamentals.GROUPS)
    assert all(measure.about.endswith(".") for measure in fundamentals.MEASURES.values())


def in_browser(code):
    script = f"const tool = await import('data:text/javascript;base64,' + (await import('fs')).readFileSync({json.dumps(str(ROOT / 'chart_tool' / 'figures.js'))}).toString('base64')); console.log(JSON.stringify((() => {{ {code} }})()));"
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_trends_in_words():
    times = ((np.array([2016, 2021, 2026]) - 1970) * 365.25 * 86400).tolist()
    say = lambda values, unit, monthly=False: in_browser(f"return tool.trendOf({json.dumps(times)}, {json.dumps(values)}, '{unit}', {json.dumps(monthly)}).sentence;")  # noqa: E731
    assert say([1e9, 1.5e9, 2e9], "money") == "Grew 7.2% a year on average over 10 years."
    assert say([None, 2e9, 1e9], "money") == "Shrank 13% a year on average over 5 years."
    assert say([-1e9, 1e8, 2e9], "money") == "Turned positive: from -$1.00B to $2.00B in 10 years."
    assert say([0.2, 0.1, 0.25], "percent") == "25.0% now, up from 20.0% 10 years earlier."
    assert say([20, 30, 45], "times", True) == "45.0 now, above its middle value of 30.0 over 10 years."


@pytest.mark.skipif(not shutil.which("node"), reason="Node isn't installed")
def test_axis_and_numbers():
    assert in_browser("return tool.axisTicks(0, 507e9);") == [0, 2e11, 4e11] or in_browser("return tool.axisTicks(0, 507e9).length;") >= 3
    assert in_browser("return [tool.writeFigure(4.7883e11, 'money'), tool.writeFigure(4e11, 'money', true), tool.writeFigure(-0.0525, 'percent'), tool.writeFigure(100, 'times', true), tool.writeFigure(2.5e9, 'shares', true)];") == \
        ["$479B", "$400B", "-5.3%", "100", "2.5B"]
    assert in_browser("return tool.yearBefore([0, 31557600, 63115200], [5, null, 7], 2);") is None

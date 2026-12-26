"""Checks the key numbers, descriptions and headlines on a stock's page. No network needed."""

import io
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import company_news as news
import company_panels as panels
import company_text
import fetch_about
import fetch_estimates
import fetch_news
import relative_returns as relative
import stock_facts as facts

TODAY = pd.Timestamp("2026-12-31")
NOW = 1_800_000_000


def expected(**changes):
    return pd.Series({
        "lastSales": 80.0, "lastEps": 4.0, "thisEnd": "2027-12-31", "thisSales": 100.0, "thisEps": 5.0,
        "nextEnd": "2028-12-31", "nextSales": 120.0, "nextEps": 10.0, **changes,
    })


def stock(**changes):
    return pd.Series({
        "sector": "Energy", "price": 50.0, "marketCap": 1000.0, "totalDebt": 300.0, "totalCash": 100.0, "enterpriseValue": 1200.0,
        "totalRevenue": 90.0, "ebitda": 60.0, "trailingPE": 12.0, "priceToBook": -2.0, **changes,
    })


# ---------------------------------------------------------------- key numbers

def test_shares_count_every_kind():
    nike = stock(price=33.29, marketCap=49.45e9, sharesOutstanding=1.2036e9)  # class B trades, class A doesn't
    assert facts.all_shares(nike) == pytest.approx(1.4854e9, rel=1e-3)
    assert facts.listed_part(nike) == pytest.approx(0.81, abs=0.005)
    one_kind = stock(sharesOutstanding=20.0)
    assert facts.all_shares(one_kind) == 20.0 and facts.listed_part(one_kind) == 1.0


def test_shares_without_a_market_value():
    unknown = stock(marketCap=np.nan, sharesOutstanding=20.0)
    assert facts.all_shares(unknown) == 20.0 and facts.listed_part(unknown) == 1.0
    assert np.isnan(facts.all_shares(stock(marketCap=np.nan))) and facts.listed_part(stock()) == 1.0



def test_next_twelve_months_mixes_the_two_years():
    assert facts.next_twelve_months(100, 120, "2027-12-31", TODAY) == pytest.approx(100, abs=0.1)
    assert facts.next_twelve_months(100, 120, "2027-07-01", TODAY) == pytest.approx(110, abs=0.2)
    assert facts.next_twelve_months(100, 120, "2026-12-01", TODAY) == 120  # that year is over, so only the next one counts
    assert np.isnan(facts.next_twelve_months(100, np.nan, "2027-07-01", TODAY))


def test_valuation():
    out = facts.valuation(stock(), expected(), TODAY)
    assert out["P/E"] == (12, pytest.approx(10, abs=0.1))
    assert out["EV / Sales"] == (pytest.approx(1200 / 90), pytest.approx(12, abs=0.1))
    assert out["EV / EBITDA"][0] == 20 and np.isnan(out["EV / EBITDA"][1])
    assert np.isnan(out["Price / Book"][0])  # more debts than assets


def test_multiples_that_would_mislead_are_left_out():
    assert np.isnan(facts.valuation(stock(), expected(thisEps=-1.0, nextEps=-1.0), TODAY)["P/E"][1])
    # Analysts count sales here that Yahoo doesn't.
    assert np.isnan(facts.valuation(stock(), expected(lastSales=200.0), TODAY)["EV / Sales"][1])
    assert np.isnan(facts.enterprise_value(stock(sector="Financials", ebitda=np.nan)))
    assert facts.enterprise_value(stock(sector="Financials")) == 1200  # such as a card network
    assert facts.valuation(stock(), None, TODAY)["P/E"][0] == 12


def test_a_company_value_that_missed_a_kind_of_shares_is_worked_out_again():
    assert facts.enterprise_value(stock(enterpriseValue=400.0)) == 1200
    assert facts.enterprise_value(stock(enterpriseValue=1900.0)) == 1900  # minority owners can add a lot


def test_estimates_and_their_growth():
    last, this, following = facts.estimates(expected())
    assert (last.name, this.name, following.name) == ("FY 2026", "FY 2027", "FY 2028")
    assert not last.forecast and np.isnan(last.sales_growth)
    assert this.sales_growth == pytest.approx(0.25) and following.eps_growth == pytest.approx(1.0)
    assert np.isnan(facts.estimates(expected(lastEps=-1.0))[1].eps_growth)  # a percentage after a loss means nothing
    assert facts.fiscal_year("2027-01-02") == "FY 2026"
    assert facts.estimates(None) == [] and facts.estimates(expected(thisEnd=np.nan)) == []


def test_new_company_without_a_past_year():
    years = facts.estimates(expected(lastSales=np.nan, lastEps=np.nan))
    assert [year.name for year in years] == ["FY 2027", "FY 2028"] and np.isnan(years[0].sales_growth)


def test_price_only_uses_the_same_days_as_the_other_returns():
    index = pd.bdate_range(end="2026-12-23", periods=270)
    closes = pd.DataFrame({"A": np.linspace(100, 200, 270), "NEW": [np.nan] * 218 + [10.0] * 52}, index=index)
    out = relative.price_only(closes)
    whole, _ = relative.against_market(closes, pd.DataFrame(), closes["A"])
    for own, total in (("price1m", "return1m"), ("price3m", "return3m"), ("priceYtd", "returnYtd"), ("price1y", "return1y")):
        assert out.at["A", own] == pytest.approx(whole.at["A", total])
    assert np.isnan(out.at["NEW", "price1y"]) and out.at["NEW", "price1m"] == 0


def test_returns_over_time_and_by_year():
    ends = pd.date_range("2022-12-31", "2026-11-30", freq="ME")
    closes = pd.Series(100.0, index=ends)
    row = pd.Series({"price": 133.1, "return1m": 0.02, "return3y": 0.11})
    out = facts.returns(row, pd.Series({"price1m": 0.01}), closes, {"1m": 0.03, "3y": 0.12}, TODAY)
    assert out["1M"] == (0.01, 0.02, 0.03)
    assert out["3Y"][0] == pytest.approx(0.1, abs=1e-3) and out["3Y"][1:] == (0.11, 0.12)
    assert np.isnan(out["5Y"]).all()  # no prices that far back
    monthly = pd.DataFrame({"A": np.arange(1.0, 49), "SPY": 10.0}, index=ends)
    years = facts.calendar_years(monthly, "A", "SPY")
    assert list(years.index) == [2023, 2024, 2025] and years.at[2023, "stock"] == 12 and years.at[2025, "market"] == 0
    assert facts.calendar_years(monthly, "NEW", "SPY").empty


def test_what_an_investment_became():
    found = {"1Y": (0.1, 0.12, 0.08), "3Y": (0.1, 0.2, 0.1), "5Y": (0.1, 0.2, np.nan), "10Y": (np.nan, np.nan, 0.1)}
    assert facts.longest(found) == (3, 0.2, 0.1)
    assert facts.grown(0.2, 3, 10_000) == pytest.approx(17_280)
    assert facts.longest(dict.fromkeys(found, (np.nan,) * 3)) is None


def test_deepest_fall():
    ends = pd.date_range("2024-01-31", periods=6, freq="ME")
    fall, high, low = facts.deepest_fall(pd.Series([100.0, 120, 90, 130, 91, 140], index=ends))
    assert fall == pytest.approx(-0.3) and (high, low) == (ends[3], ends[4])
    assert facts.deepest_fall(pd.Series([1.0, 2, 3], index=ends[:3])) is None
    assert facts.deepest_fall(pd.Series([np.nan], index=ends[:1])) is None


def rows_of(table):
    return [re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row) for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table)]


def test_the_table_of_estimates():
    row = expected(lastSales=80e9, thisSales=100e9, nextSales=120e9, thisSalesLow=90e9, thisSalesHigh=110e9)
    _, head, last, this, _ = rows_of(panels._estimate_table(facts.estimates(row), []))
    assert [re.sub("<.*>", "", name) for name in head] == ["Period", "Average", "Change", "Lowest", "Highest", "Average", "Change"]
    assert last[1:] == ["80.00", "", "", "", "4.00", ""]
    assert this[1:] == ["100.00", "+25.0%", "90.00", "110.00", "5.00", "+25.0%"]
    nothing = expected(lastSales=0.0, thisSales=0.0, nextSales=0.0)
    assert "Sales" not in panels._estimate_table(facts.estimates(nothing), [])


def test_price_targets_and_ratings():
    row = expected(targetLow=40.0, targetMean=60.0, targetHigh=75.0, targetAnalysts=12, buys=3, sells=1)
    lines = rows_of(panels._targets(stock(), row))
    assert lines[2:6] == [["Highest", "$75.00", "+50.0%"], ["Average", "$60.00", "+20.0%"], ["Lowest", "$40.00", "-20.0%"], ["Price today", "$50.00", ""]]
    assert lines[8:] == [["Buy", "3", "75%"], ["Hold", "0", "0%"], ["Sell", "1", "25%"]]
    assert panels._targets(stock(), expected()) == ""


def test_reading_estimates():
    row = fetch_estimates.parse("X", {
        "assetProfile": {"companyOfficers": [{"name": "Mr. Old  Boss", "title": "Former CEO"}, {"name": "Ms. Ann  Lee", "title": "President & CEO"}]},
        "earningsTrend": {"trend": [
            {"period": "0q", "endDate": "2026-12-31"},
            {"period": "0y", "endDate": "2027-01-31", "revenueEstimate": {"avg": 5, "yearAgoRevenue": {"raw": 4}}, "earningsEstimate": {"avg": 1.5, "numberOfAnalysts": 7}},
            {"period": "+1y", "endDate": "2028-01-31", "revenueEstimate": {"avg": 6, "revenueCurrency": "EUR"}, "earningsEstimate": {"avg": 2}},
        ]},
    })
    assert row["chief"] == "Ann Lee" and row["lastSales"] == 4 and row["thisAnalysts"] == 7
    assert "nextSales" not in row and row["nextEps"] == 2


# ---------------------------------------------------------------- descriptions


def test_wikipedia_article_has_to_be_about_the_company():
    text = "Apple Inc. is an American technology company based in Cupertino."
    assert company_text.fits("Apple Inc.", "Apple Inc.", text)
    assert not company_text.fits("Apple Inc.", "Apple", "An apple is the round, edible fruit of an apple tree.")
    assert not company_text.fits("United Rentals", "United Airlines", "United Airlines is an American airline.")
    assert not company_text.fits("Linear Corp", "Linear Corp", "Linear Corp was an American company that made chips.")


def test_description_leaves_out_what_goes_out_of_date():
    text = company_text.shorten(
        "Acme Inc. (NYSE: ACM) is an American company that makes tools for homes and factories in many countries. "
        "In 2023, it had revenue of $5 billion. It sells saws, drills and ladders through hardware stores and on its own website."
    )
    assert text.startswith("Acme Inc. is an American company") and "2023" not in text and "NYSE" not in text


def test_best_article_wins_and_a_missing_one_gives_nothing():
    pages = {"Acme": ("Acme", "Acme is an American company that makes tools for homes and factories. " * 4)}
    row = fetch_about.describe("Acme Inc.", {"Acme"}, set(), pages)
    assert row["title"] == "Acme" and row["url"] == "https://en.wikipedia.org/wiki/Acme"
    assert fetch_about.describe("Acme Inc.", {"Other"}, set(), pages) is None


# ---------------------------------------------------------------- headlines

COMPANIES = {
    "NKE": "Nike, Inc.", "AAPL": "Apple Inc.", "TGT": "Target Corporation", "TSN": "Tyson Foods", "GOOGL": "Alphabet Inc. (Class A)",
    "NWSA": "News Corp (Class A)", "LUV": "Southwest Airlines", "SYRE": "Spyre Therapeutics",
}


@pytest.mark.parametrize("title, found", [
    ("Nike's comeback plan is starting to show results", {"NKE"}),
    ("Apple stock climbs to a record after strong holiday sales", {"AAPL"}),
    ("How to bake the best apple pie this winter", set()),
    ("Apple picking season starts early in Vermont", set()),
    ("Analysts lift their price target on Google and Nike", {"GOOGL", "NKE"}),
    ("Target Stock Is Up About 66% in 2026", {"TGT"}),
    ("Tyson Fury announces his next opponent", set()),
    ("Good news for savers as rates stay high", set()),
    ("The southwest is getting drier, a new study says", set()),
    ("Why shares of this shoe maker (NKE) fell on Tuesday", {"NKE"}),
])
def test_which_companies_a_headline_names(title, found):
    assert news.Finder(COMPANIES).find(title) == found


def article(title, domain="cnbc.com", hours=1, link="https://www.cnbc.com/a"):
    return {"title": title, "domain": domain, "link": link, "time": NOW - hours * 3600}


def test_headlines_are_cleaned_and_kept_once():
    out = news.add({}, [
        article("Nike raises its outlook for the year | CNBC", hours=5),
        article("Nike raises its outlook for the year", "bbc.com", hours=1),  # the same story on another site
        article("Nike investors have opportunity to lead class action lawsuit", "prnewswire.com"),
        article("Nike opens a store in a place nobody expected", "unknown.example"),
        article("Nike signs a new sponsorship deal with a league", hours=24 * 60),
        article("Spyre Therapeutics Inc. (SYRE)", "rttnews.com"),
    ], news.Finder(COMPANIES), NOW)
    assert list(out) == ["NKE"]
    assert [(item["title"], item["publisher"]) for item in out["NKE"]] == [("Nike raises its outlook for the year", "CNBC")]


def test_top_prefers_business_news_and_several_publishers():
    names = ["sneakers", "running", "profit", "outlook", "factory", "lawyers", "history"]
    listed = [{"title": f"Nike {names[i]}", "publisher": publisher, "link": "", "time": NOW - i} for i, publisher in
              enumerate(["Fox News", "CNBC", "CNBC", "CNBC", "Forbes", "Fortune", "Kiplinger"])]
    shown = news.top(listed)
    assert len(shown) == 5 and "Fox News" not in {item["publisher"] for item in shown}
    assert [item["publisher"] for item in shown].count("CNBC") == 2
    assert shown == sorted(shown, key=lambda item: -item["time"])
    assert len(news.top(listed[1:4])) == 3  # one publisher is better than an empty list
    twice = [{**listed[1], "title": "Trump Accounts Top Apple's App Store"}, {**listed[4], "title": "Trump Accounts top Apple's App Store as shares are dispersed"}]
    assert len(news.top(twice)) == 1


def test_stock_research_sites_are_left_out():
    """Samir's rule: visitors are never sent to a site that competes with this one."""
    rivals = ("fool.com", "seekingalpha.com", "morningstar.com", "yahoo.com", "investors.com", "insidermonkey.com", "247wallst.com", "moneycontrol.com", "marketwatch.com", "thestreet.com", "aol.com")
    assert not set(rivals) & set(news.OUTLETS)
    kept = {"title": "Nike", "publisher": "CNBC", "link": "", "time": NOW}
    saved = {"until": NOW, "news": {"NKE": [kept, {**kept, "publisher": "Motley Fool"}], "AAPL": [{**kept, "publisher": "Seeking Alpha"}]}}
    assert news.unpack(news.pack(saved))["news"] == {"NKE": [kept]}


def test_newspapers_count_only_with_business_news():
    finder = news.Finder({"CMI": "Cummins Inc."})
    out = news.add({}, [
        article("Pat Cummins and Alex Carey dig in for the first Test draw", "bbc.com"),
        article("Cummins shares rise as data centers order more engines", "straitstimes.com"),
        article("Cummins India shares rise after strong results", "thehindubusinessline.com"),  # another listed company
    ], finder, NOW)
    assert [item["publisher"] for item in out["CMI"]] == ["The Straits Times"]


def test_leading_publishers_get_a_head_start():
    item = lambda title, publisher, hours: {"title": title, "publisher": publisher, "link": "", "time": NOW - hours * 3600}
    others = [item(f"Nike {word}", name, 1) for word, name in zip(["sneakers", "running", "profit", "outlook", "factory"], ["Kiplinger", "PYMNTS", "Retail Dive", "Adweek", "Law360"])]
    assert "BNN Bloomberg" in {shown["publisher"] for shown in news.top([*others, item("Nike lawyers", "BNN Bloomberg", 40)])}
    assert "BNN Bloomberg" not in {shown["publisher"] for shown in news.top([*others, item("Nike lawyers", "BNN Bloomberg", 60)])}
    assert news.LEADING <= set(news.OUTLETS.values())


def test_news_about_many_stocks():
    item = lambda title, publisher, hours: {"title": title, "publisher": publisher, "link": "", "time": NOW - hours * 3600}
    listed = {
        "NKE": [item("Nike lifts its outlook", "CNBC", 1), item("Nike opens a factory", "CNBC", 2)], "AAPL": [item("Apple sued over patents", "Fortune", 3)],
        "TGT": [item("Target profit falls", "Forbes", 90)], "DIS": [item("Nike lifts its outlook again", "Forbes", 4)], "KO": [item("Coke earnings rise", "Forbes", 5)],
    }
    assert [ticker for ticker, _ in news.across(listed, ["NKE", "AAPL", "TGT", "DIS"], NOW, 5)] == ["NKE", "AAPL"]
    assert len(news.across(listed, list(listed), NOW, 1)) == 1


def test_off_topic_stories_are_left_out():
    for title in ("The 10 Best Christmas Movies on Netflix in December 2026", "My 26 Years at Microsoft, Told Through Photos of My Office", "Amazon's Tablet Just Got $100 Cheaper Thanks to This Deal"):
        assert not news.usable(title), title
    for title in ("Netflix Announces World Cup Deal; Tournaments To Stream On All Tiers In U.S.", "Meta Is Paying $100M a Year to License News for AI", "Angel Studios says it is best at faith movies"):
        assert news.usable(title), title
    show = {"title": "Netflix picks a new host for its comedy hour", "publisher": "TheWrap", "link": "", "time": NOW}
    assert not news.about_business(show) and news.about_business({**show, "title": "Netflix shares rise as its comedy hour returns"})
    old = {"until": NOW, "news": {"NFLX": [{**show, "title": "The 10 Best Christmas Movies on Netflix"}, show]}}
    assert news.unpack(news.pack(old))["news"] == {"NFLX": [show]}


def test_one_event_in_other_words_is_one_story():
    same = lambda one, other: news.same_story({"title": one}, {"title": other})
    assert same("Dutch court bans sales of Meta smart glasses", "The Netherlands Bans Sales Of Meta's Smart Glasses Over Privacy Concerns")
    assert same("Michael Burry Is Betting on Broadcom As He Sees Nvidia's Reign Fading", "Michael Burry buys Broadcom, says it is 'natural winner as Nvidia's reign fades'")
    assert not same("Nvidia credit rating cut by S&P", "Nvidia's $70 billion investment spree deepens AI exposure")


def test_the_second_list_skips_the_stories_of_the_first():
    item = lambda title: {"title": title, "publisher": "CNBC", "link": title, "time": NOW}
    listed = {"NKE": [item("Nike lifts its outlook for the year")], "AAPL": [item("Apple opens a chip factory in Texas")]}
    first = [found for _, found in news.across(listed, ["NKE"], NOW, 5)]
    assert [ticker for ticker, _ in news.across(listed, ["NKE", "AAPL"], NOW, 5, besides=first)] == ["AAPL"]


def test_ago():
    assert news.ago(NOW - 60, NOW) == "less than an hour ago"
    assert news.ago(NOW - 3600, NOW) == "1 hour ago" and news.ago(NOW - 86400 * 3, NOW) == "3 days ago"
    assert news.ago(NOW - 86400 * 10, NOW) == "January 5"


def test_saved_news_survives_a_round_trip(tmp_path):
    saved = {"until": NOW, "news": {"NKE": [{"title": "Nike", "publisher": "CNBC", "link": "", "time": NOW}]}}
    (tmp_path / "news.gz").write_bytes(news.pack(saved))
    assert news.read_local(tmp_path / "news.gz") == saved
    (tmp_path / "news.gz").write_bytes(b"broken")
    assert news.read_local(tmp_path / "news.gz") is None
    assert news.newest(None, {"until": 1}, {"until": 2}) == {"until": 2} and news.newest(None) is None


def test_reading_a_gdelt_file():
    def line(domain, link, title):
        cells = [""] * 27
        cells[1], cells[3], cells[4], cells[26] = "20261224103000", domain, link, f"<PAGE_TITLE>{title}</PAGE_TITLE>"
        return "\t".join(cells)

    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as folder:
        folder.writestr("a.csv", "\n".join([
            line("cnbc.com", "https://www.cnbc.com/a", "Levi&amp;#x2019;s profit rises"), line("other.example", "https://other.example", "x"),
            line("cnbc.com", "javascript:alert(1)", "Bad link"), "short line",
        ]))
    [item] = fetch_news.parse(raw.getvalue())
    assert item["title"] == "Levi’s profit rises" and pd.Timestamp(item["time"], unit="s") == pd.Timestamp("2026-12-24 10:30")


def test_a_little_known_company_needs_more_proof_in_a_headline():
    finder = news.Finder({"NXTT": "Next Technology Holding", "ALLT": "Allot"}, {"NXTT", "ALLT"})
    assert not finder.find("Netflix Could Be the Next Big Winner in 2027") and not finder.find("Allot more time for tax season")
    assert finder.find("Next Technology Holding Buys More Bitcoin") == {"NXTT"} and finder.find("Allot's Q3 Call: 3 Takeaways") == {"ALLT"}

"""Sorts SEC filings into plain topics. No Streamlit, no network and no file access.

An 8-K is the notice a US company must file within four business days of a major event. The SEC gives
each kind of event an item number, which is what the topics below are based on. Nothing here reads the
text of a filing, so a topic says what kind of event was reported, not whether it is good or bad.
"""

import pandas as pd

COLUMNS = ["ticker", "filed", "form", "topic", "alsoAbout", "serious", "url"]
KEEP_DAYS = 120  # how much history the list holds
REPORT_COLUMNS = ["ticker", "kind", "filed", "period", "url"]
ANNUAL, QUARTERLY, RELEASE = "annual", "quarterly", "release"
KEEP_REPORTS = {ANNUAL: 12, QUARTERLY: 12, RELEASE: 12}  # newest of each kind, for the stock page

RESULTS, INVESTORS, OTHER = "Quarterly results", "Investor update", "Other news"
# Most important first: a filing with several items is listed under the first one.
ITEMS = {
    "1.03": ("Bankruptcy", True),
    "4.02": ("Past accounts can't be relied on", True),
    "2.04": ("Debt called in early", True),
    "3.01": ("Risk of being delisted", True),
    "4.01": ("Change of auditor", True),
    "1.05": ("Cyberattack", True),
    "2.06": ("Write-down of assets", True),
    "5.01": ("Change of control", False),
    "2.01": ("Purchase or sale of a business", False),
    "2.05": ("Restructuring or layoffs", False),
    "1.02": ("Major contract ended", False),
    "1.01": ("Major contract signed", False),
    "2.03": ("New debt", False),
    "3.02": ("New shares sold privately", False),
    "2.02": (RESULTS, False),
    "5.02": ("Leadership change", False),
    "5.07": ("Shareholder vote", False),
    "3.03": ("Change to shareholder rights", False),
    "5.03": ("Change to company rules", False),
    "7.01": (INVESTORS, False),
    "8.01": (OTHER, False),
}
FORMS = {
    "NT 10-K": ("Annual report is late", True),
    "NT 10-Q": ("Quarterly report is late", True),
    "10-K/A": ("Annual report corrected", False),
    "10-Q/A": ("Quarterly report corrected", False),
    "10-K": ("Annual report", False),
    "10-Q": ("Quarterly report", False),
    "SCHEDULE 13D": ("Investor took a 5%+ stake to seek influence", False),
    "SC 13D": ("Investor took a 5%+ stake to seek influence", False),
    "SC TO-T": ("Offer to buy the company's shares", False),
    "SC TO-I": ("Company offers to buy back shares", False),
    "S-4": ("Merger paperwork", False),
    "DEFM14A": ("Merger vote", False),
}
TOPICS = list(dict.fromkeys(topic for topic, _ in (*ITEMS.values(), *FORMS.values())))
SERIOUS = {topic for topic, serious in (*ITEMS.values(), *FORMS.values()) if serious}


def classify(form, items):
    """(main topic, other topics) for one filing, or (None, []) when it isn't worth listing."""
    if form in FORMS:
        return FORMS[form][0], []
    if form not in ("8-K", "8-K/A"):
        return None, []
    found = {item.strip() for item in str(items).split(",")}
    topics = [topic for item, (topic, _) in ITEMS.items() if item in found]
    return (topics[0], topics[1:]) if topics else (OTHER, [])


def _address(cik, number, document):
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{number.replace('-', '')}/"
    return folder + (document or f"{number}-index.htm")


def tidy_filings(ticker, cik, record, today):
    """Rows for one company from the SEC's submissions JSON, newest first.

    The latest annual and quarterly reports are always kept, however old they are.
    """
    recent = (record or {}).get("filings", {}).get("recent", {})
    since = f"{pd.Timestamp(today) - pd.Timedelta(days=KEEP_DAYS):%Y-%m-%d}"
    rows, seen = [], set()
    fields = ("filingDate", "form", "items", "accessionNumber", "primaryDocument")
    for filed, form, items, number, document in zip(*(recent.get(field, []) for field in fields)):
        topic, others = classify(form, items)
        latest_report = form in ("10-K", "10-Q") and form not in seen
        seen.add(form)
        if topic is None or (filed < since and not latest_report):
            continue
        rows.append({
            "ticker": ticker, "filed": filed, "form": form, "topic": topic, "alsoAbout": "; ".join(others),
            "serious": topic in SERIOUS or any(other in SERIOUS for other in others),
            "url": _address(cik, number, document),
        })
    return rows


def tidy_reports(ticker, cik, record):
    """One company's annual reports, quarterly reports and results announcements, newest first.

    The SEC lists at least the latest year or 1,000 filings here, so a company that files a lot, such as a
    large bank, has fewer of them.
    """
    recent = (record or {}).get("filings", {}).get("recent", {})
    rows, left = [], dict(KEEP_REPORTS)
    fields = ("filingDate", "reportDate", "form", "items", "accessionNumber", "primaryDocument")
    for filed, period, form, items, number, document in zip(*(recent.get(field, []) for field in fields)):
        kind = {"10-K": ANNUAL, "10-Q": QUARTERLY}.get(form)
        if form == "8-K" and "2.02" in str(items).split(","):
            kind = RELEASE
        if kind and left[kind]:
            left[kind] -= 1
            rows.append({"ticker": ticker, "kind": kind, "filed": filed, "period": period, "url": _address(cik, number, document)})
    return rows

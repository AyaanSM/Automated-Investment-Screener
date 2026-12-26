"""Adds the reports that the SEC's data service leaves out.

Pure logic: no Streamlit, no network and no file access. sec_filings.py downloads what is asked for here.

The SEC publishes every company's reported numbers as one JSON file, "companyfacts". For some companies, many of them
utilities, banks and property companies, that file stops being updated while they keep filing. The numbers are still in the
filed reports themselves, so those reports are read and added in the shape of companyfacts. Everything after this,
from the statements to the red flags, then works as if the SEC's file had been complete.

Only totals of the whole company are read. A figure for one segment, share class or subsidiary is left out, as the SEC does.
"""

import io
import xml.etree.ElementTree as ElementTree
from typing import NamedTuple

import pandas as pd

FORMS = ("10-Q", "10-K")
LOOK_BACK = 460  # days; enough for the latest five quarters
TAXONOMIES = ("us-gaap", "dei")
XBRL = "{http://www.xbrl.org/2003/instance}"


class Report(NamedTuple):
    cik: int
    number: str  # the SEC's number for the filing
    form: str
    filed: str
    url: str  # of the report's figures as XML


def missing(companyfacts, record, today):
    """The recent annual and quarterly reports that companyfacts has nothing from, oldest first.

    record is the SEC's submissions JSON, which lists every filing of the company.
    """
    known = {
        entry.get("accn") for tags in companyfacts.get("facts", {}).values() for body in tags.values()
        for entries in body.get("units", {}).values() for entry in entries
    }
    recent = (record or {}).get("filings", {}).get("recent", {})
    since = f"{pd.Timestamp(today) - pd.Timedelta(days=LOOK_BACK):%Y-%m-%d}"
    fields = ("accessionNumber", "form", "filingDate", "primaryDocument", "isXBRL")
    found = []
    for number, form, filed, document, has_figures in zip(*(recent.get(field, []) for field in fields)):
        if form in FORMS and filed >= since and has_figures and number not in known and document.endswith(".htm"):
            folder = f"https://www.sec.gov/Archives/edgar/data/{int(record['cik'])}/{number.replace('-', '')}/"
            found.append(Report(int(record["cik"]), number, form, filed, folder + document.removesuffix(".htm") + "_htm.xml"))
    return sorted(found, key=lambda report: report.filed)


def _name(tag):
    """("us-gaap", "Revenues") from the full name of an element."""
    space, _, name = tag.rpartition("}")
    return next((taxonomy for taxonomy in TAXONOMIES if f"/{taxonomy}/" in space), None), name


def _periods(root, cik):
    """{context: its start and end} for the contexts about the whole company. A balance has no start.

    A parent and its subsidiaries can file one report together. Its totals are the parent's, so they are only read for the parent.
    """
    periods = {}
    for context in root.iter(f"{XBRL}context"):
        if context.find(f"{XBRL}entity/{XBRL}segment") is not None or context.find(f"{XBRL}scenario") is not None:
            continue
        if int(context.findtext(f"{XBRL}entity/{XBRL}identifier", "0").strip()) != cik:
            continue
        period = {part.tag.removeprefix(XBRL): (part.text or "").strip()[:10] for part in context.find(f"{XBRL}period")}
        if "instant" in period:
            periods[context.get("id")] = {"end": period["instant"]}
        elif "startDate" in period and "endDate" in period:
            periods[context.get("id")] = {"start": period["startDate"], "end": period["endDate"]}
    return periods


def _units(root):
    """{unit: its name in companyfacts}, such as USD or USD/shares."""
    names = {}
    for unit in root.iter(f"{XBRL}unit"):
        names[unit.get("id")] = "/".join((measure.text or "").strip().rpartition(":")[2] for measure in unit.iter(f"{XBRL}measure"))
    return names


def _precision(fact):
    decimals = fact.get("decimals", "")
    return float("inf") if decimals == "INF" else int(decimals) if decimals.lstrip("-").isdigit() else float("-inf")


def add(companyfacts, xml, report):
    """Put one report's figures into companyfacts. Returns how many there were."""
    root = ElementTree.parse(io.BytesIO(xml)).getroot()
    periods, units = _periods(root, report.cik), _units(root)
    best = {}  # a figure can stand in a report twice, once rounded, and then the exact one counts
    for fact in root:
        taxonomy, tag = _name(fact.tag)
        period, unit = periods.get(fact.get("contextRef")), units.get(fact.get("unitRef"))
        if not (taxonomy and period and unit):
            continue
        try:
            value = float((fact.text or "").strip())
        except ValueError:
            continue  # left empty in the report
        key = taxonomy, tag, unit, period.get("start"), period["end"]
        if key not in best or _precision(fact) > best[key][0]:
            best[key] = _precision(fact), value, period
    facts = companyfacts.setdefault("facts", {})
    for (taxonomy, tag, unit, *_), (_, value, period) in best.items():
        entries = facts.setdefault(taxonomy, {}).setdefault(tag, {"units": {}})["units"].setdefault(unit, [])
        entries.append({**period, "val": value, "accn": report.number, "form": report.form, "filed": report.filed})
    return len(best)

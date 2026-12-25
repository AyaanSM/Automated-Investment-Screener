"""What happened at each earnings call: the results, the forecast, the stock's reaction and where to read more.

Pure logic: no Streamlit, no network and no file access. calls_view.py draws it.

Limits. The transcripts themselves are owned by whoever wrote them down, so the page links to them and never copies them.
A company that reports results nearly always holds a call the same day or the next, but not every small one does, so the
dates here are those of the results. The questions come from fixed rules on the reported figures. Nobody has read the call for them.
"""

import re
from typing import NamedTuple

import numpy as np
import pandas as pd

from countries import INDIA
from statements import QUARTER

MOST = 12  # calls listed
UNDATED = 4  # quarters listed when nothing says when any results came out, as for many smaller Indian companies
NEAR = pd.Timedelta(days=35)  # two sources can end the same quarter weeks apart: Yahoo puts Costco's of May 10 at May 31
LONGEST_BREAK = pd.Timedelta(days=10)  # without a price around the results, after which they can't be compared
LATEST_RELEASE = pd.Timedelta(days=120)  # after the quarter's end; later ones belong to another quarter
SAME_EVENT = pd.Timedelta(days=5)  # between Yahoo's date for the results and the notice at the SEC
IN_LINE = 0.01  # a gap to the forecast below this share is neither a beat nor a miss
AGREES = 0.01  # how closely Yahoo's sales must match the filed ones before the two are compared with each other
MILLION = 1e6
BEAT, MISSED, MET = "Beat", "Missed", "Met"


class Call(NamedTuple):
    day: pd.Timestamp  # when the results came out, or NaT
    end: pd.Timestamp  # the quarter's last day
    eps: float
    forecast: float
    verdict: str  # BEAT, MISSED, MET or empty
    currency: str  # of the EPS and its forecast
    sales_growth: float  # against the same quarter a year before
    margin: float  # net profit as a share of sales
    margin_before: float  # the same quarter a year before
    move: float  # the share price from the close before the results to the close on the day after
    results: str  # address of the announcement and its attachments
    report: str  # address of the quarterly or annual report


# ---------------------------------------------------------------- one call


def verdict(eps, forecast):
    if not (np.isfinite(eps) and np.isfinite(forecast)):
        return ""
    if abs(eps - forecast) <= max(IN_LINE * abs(forecast), 0.0051):  # half a cent, because EPS is reported in whole cents
        return MET
    return BEAT if eps > forecast else MISSED


def reaction(closes, day):
    """The move from the last close before the results to the first close after that day.

    Two days, because results come out before the open at some companies and after the close at others.
    """
    before, after = closes[closes.index < day], closes[closes.index > day]
    if before.empty or after.empty or after.index[0] - before.index[-1] > LONGEST_BREAK or not before.iloc[-1] > 0:
        return np.nan
    return after.iloc[0] / before.iloc[-1] - 1


def with_attachments(url):
    """The SEC's page with everything in a filing: the press release, and the slides if the company filed them."""
    found = re.fullmatch(r"(https://www\.sec\.gov/Archives/edgar/data/\d+/)(\d{10})(\d{2})(\d{6})/[^/]*", url)
    return f"{found[1]}{found[2]}{found[3]}{found[4]}/{found[2]}-{found[3]}-{found[4]}-index.htm" if found else url


def _nearest(frame, column, day, within):
    """The row whose date is closest to day, or None if all are further away than within."""
    gaps = (frame[column] - day).abs()
    return frame.loc[gaps.idxmin()] if len(frame) and gaps.min() <= within else None


def _announcement(releases, end, day, report):
    """The notice that came with a quarter's results. A company can file others, such as an early warning before them."""
    if day is not None:
        return _nearest(releases, "period", day, SAME_EVENT)
    known = releases[(releases["period"] > end) & (releases["period"] <= end + LATEST_RELEASE)]
    if report is not None:
        known = known[known["filed"] <= report["filed"]]
    if known.empty:
        return None
    return known.loc[known["period"].idxmax() if report is not None else known["period"].idxmin()]


# ---------------------------------------------------------------- all of a company's calls


def _figures(results, quarters):
    """Sales and profit in millions by quarter. Filed figures come first, and Yahoo's fill in a quarter whose report isn't out."""
    filed = quarters[["periodEnd", "revenue", "netIncome"]].rename(columns={"netIncome": "profit"})
    if results.empty or results["revenue"].isna().all():
        return filed
    quick = pd.DataFrame({"periodEnd": results["periodEnd"], "revenue": results["revenue"] / MILLION, "profit": results["profit"] / MILLION})
    quick = quick.dropna(subset=["revenue"])
    missing, same = [], []
    for row in quick.itertuples():
        match = _nearest(filed, "periodEnd", row.periodEnd, NEAR)
        if match is None:
            missing.append(row.Index)
        elif match["revenue"] > 0:
            same.append(abs(row.revenue / match["revenue"] - 1) <= AGREES)
    # Yahoo can count sales another way or in another currency, which would show up as growth.
    if len(filed) and not (same and all(same)):
        return filed
    return pd.concat([filed, quick.loc[missing]], ignore_index=True)


def _margin(row):
    return row["profit"] / row["revenue"] if row is not None and row["revenue"] > 0 else np.nan


def history(results, periods, reports, closes, country):
    """A company's calls, newest first.

    results     its rows in calls.csv, from Yahoo
    periods     its filed statements, or an empty table
    reports     its reports and results announcements at the SEC, or an empty table
    closes      daily closing prices by date
    """
    results = results.assign(periodEnd=pd.to_datetime(results["periodEnd"]))
    results["day"] = pd.to_datetime(results["reported"], unit="s", utc=True).dt.tz_convert(country.zone).dt.tz_localize(None).dt.normalize()
    if len(periods):
        quarters = periods[periods["kind"].eq(QUARTER)]
        quarters = quarters.assign(periodEnd=pd.to_datetime(quarters["periodEnd"]))
    else:
        quarters = pd.DataFrame({"periodEnd": pd.DatetimeIndex([]), "revenue": [], "netIncome": [], "eps": []})
    reports = reports.assign(filed=pd.to_datetime(reports["filed"]), period=pd.to_datetime(reports["period"]))
    releases, filings = reports[reports["kind"].eq("release")], reports[reports["kind"].isin(["annual", "quarterly"])]
    figures = _figures(results, quarters)

    ends = list(results["periodEnd"])
    ends += [end for end in quarters["periodEnd"] if all(abs(end - other) > NEAR for other in ends)]
    dated, undated, used = [], [], []
    for end in sorted(ends, reverse=True):
        known = _nearest(results, "periodEnd", end, NEAR)
        report = _nearest(filings, "period", end, NEAR)
        # A notice belongs to one quarter. The SEC's list can lack an older one, and the next quarter's would then stand in.
        release = _announcement(releases[~releases["period"].isin(used)], end, None if known is None else known["day"], report)
        day = known["day"] if known is not None else release["period"] if release is not None else pd.NaT
        if release is not None:
            used.append(release["period"])
        filed = _nearest(quarters, "periodEnd", end, NEAR)
        end = end if filed is None else filed["periodEnd"]
        now, before = _nearest(figures, "periodEnd", end, NEAR), _nearest(figures, "periodEnd", end - pd.DateOffset(years=1), NEAR)
        eps = known["eps"] if known is not None else filed["eps"] if filed is not None else np.nan
        forecast = known["forecast"] if known is not None else np.nan
        grown = now is not None and before is not None and before["revenue"] > 0
        (undated if pd.isna(day) else dated).append(Call(
            day, end, eps, forecast, verdict(eps, forecast), (known["currency"] if known is not None and isinstance(known["currency"], str) else "") or country.currency,
            now["revenue"] / before["revenue"] - 1 if grown else np.nan, _margin(now), _margin(before), np.nan if pd.isna(day) else reaction(closes, day),
            with_attachments(release["url"]) if release is not None else "", report["url"] if report is not None else "",
        ))
    return sorted(dated, key=lambda call: call.day, reverse=True)[:MOST] or undated[:UNDATED]


# ---------------------------------------------------------------- what they add up to


def record(calls):
    """(quarters that beat the forecast, quarters with a forecast)."""
    judged = [call.verdict for call in calls if call.verdict]
    return judged.count(BEAT), len(judged)


def usual_move(calls):
    """How far the price typically moves around results, up or down. None with fewer than three."""
    moves = [abs(call.move) for call in calls if np.isfinite(call.move)]
    return float(np.median(moves)) if len(moves) >= 3 else None


def questions(calls):
    """Up to three things to look for in the latest call, each as (what the figures show, what to find out)."""
    if not calls:
        return []
    last, before = calls[0], calls[1] if len(calls) > 1 else None
    out, growth = [], last.sales_growth
    earlier = before.sales_growth if before else np.nan
    if growth <= -0.02:
        out.append((f"Sales fell {-growth:.0%} from a year earlier.", "When does management expect growth to return, and what has to change first?"))
    elif growth - earlier <= -0.05 and earlier <= 1:  # after a jump of more than that, slower growth is no news
        out.append((f"Sales growth slowed to {growth:.0%}, from {earlier:.0%} the quarter before.", "Is demand weaker, or is it only timing?"))
    elif growth - earlier >= 0.05 and growth > 0:
        out.append((f"Sales growth picked up to {growth:.0%}, from {earlier:.0%} the quarter before.", "What drove it, and will it last?"))
    if abs(last.margin) <= 1 and abs(last.margin_before) <= 1:  # beyond that, a one-time gain or tiny sales distort it
        change = last.margin - last.margin_before
        if abs(change) >= 0.01:
            what = f"Net profit was {last.margin:.1%} of sales, {'up' if change > 0 else 'down'} from {last.margin_before:.1%} a year earlier."
            out.append((what, "Which costs fell, and can they stay down?" if change > 0 else "Which costs rose, and is any of it a one-time item?"))
    if abs(last.move) >= 0.05:
        way = "rose" if last.move > 0 else "fell"
        odd = (last.verdict == BEAT and last.move < 0) or (last.verdict == MISSED and last.move > 0)
        what = f"The stock {way} {abs(last.move):.0%} around the results" + (f" although profit {'beat' if last.verdict == BEAT else 'missed'} the forecast." if odd else ".")
        out.append((what, "What did management say about the coming quarters?"))
    elif last.verdict == MISSED:
        out.append(("Profit per share missed the forecast.", "Does management still stand by its goals for the year?"))
    return out[:3]


# ---------------------------------------------------------------- where to read and hear them


def source(ticker, country):
    """(site, address of the company's list of calls, what is there). Only linked to, never copied."""
    if country is INDIA:
        return "Screener.in", f"https://www.screener.in/company/{ticker.removesuffix(INDIA.suffix).replace('&', '%26')}/#documents", "Transcripts, slides and recordings"
    return "StockAnalysis", f"https://stockanalysis.com/stocks/{ticker.lower().replace('-', '.')}/transcripts/", "Transcripts and recordings"

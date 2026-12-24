"""Builds the weekly report from the saved data and hands it to the email service.

  python send_weekly_report.py            write a preview to weekly_report.html and send nothing
  python send_weekly_report.py --draft    also save it in Kit as a draft
  python send_weekly_report.py --send     schedule it for the next Sunday, 13:00 UTC

--draft and --send need the KIT_API_KEY environment variable.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import email_service
import weekly_report

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
PREVIEW_FILE = ROOT / "weekly_report.html"
HISTORY_FILE = DATA_DIR / "weekly_report_history.json"

SEND_WEEKDAY, SEND_HOUR = 6, 13  # Sunday, 13:00 UTC, which is 8 or 9 AM in New York
MIN_NOTICE = timedelta(hours=2)  # time to look at an issue in Kit and cancel it
MAX_DATA_AGE = timedelta(days=6)  # older prices mean the weekly refresh failed
KEEP_ISSUES = 12


def read_table(name, **kwargs):
    # "NA" is a real ticker, so only an empty cell counts as missing.
    path = DATA_DIR / name
    return pd.read_csv(path, keep_default_na=False, na_values=[""], **kwargs) if path.exists() else None


def next_send_time(now):
    earliest = now + MIN_NOTICE
    day = earliest.replace(hour=SEND_HOUR, minute=0, second=0, microsecond=0)
    day += timedelta(days=(SEND_WEEKDAY - day.weekday()) % 7)
    return day if day >= earliest else day + timedelta(days=7)


def read_history():
    return json.loads(HISTORY_FILE.read_text()) if HISTORY_FILE.exists() else []


def save_history(history, record):
    kept = [issue for issue in history if issue["date"] != record["date"]] + [record]
    kept = sorted(kept, key=lambda issue: issue["date"])[-KEEP_ISSUES:]
    HISTORY_FILE.write_text(json.dumps(kept, indent=1) + "\n")


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Build and send the weekly report.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--draft", action="store_true", help="save it in Kit without sending")
    mode.add_argument("--send", action="store_true", help="schedule it for the next Sunday")
    options = parser.parse_args(arguments)
    now = datetime.now(timezone.utc)

    stocks = read_table("stock_data.csv")
    prices = pd.read_csv(DATA_DIR / "prices.csv", index_col="date", parse_dates=["date"]).sort_index()
    data_date = f"{prices.index.max():%Y-%m-%d}"

    # Compare with the last issue built on older data, so that a rerun gives the same report.
    history = read_history()
    earlier = [issue for issue in history if issue["date"] < data_date]
    report = weekly_report.build_report(
        stocks, prices, read_table("forensic_flags.csv"), read_table("forensic_summary.csv"),
        previous=earlier[-1] if earlier else None,
    )
    subject = weekly_report.subject_line(report)
    PREVIEW_FILE.write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"<title>{subject}</title>{weekly_report.render_email(report)}",
        encoding="utf-8",
    )
    print(f"Subject: {subject}\nPreview: {PREVIEW_FILE.name}")
    if not (options.draft or options.send):
        return

    key = os.environ.get("KIT_API_KEY", "").strip()
    if not key:
        sys.exit("KIT_API_KEY is not set, so nothing was sent.")
    if options.send and now - prices.index.max().tz_localize("UTC") > MAX_DATA_AGE:
        sys.exit(f"The prices end on {data_date}. The weekly refresh must have failed, so nothing was sent.")
    if options.send and report["top"].empty:
        sys.exit("No stock passed the screen, which suggests a data problem. Nothing was sent.")

    # Drafts get their own name, so a test never blocks the real issue.
    name = f"Weekly report {data_date}{' (draft)' if options.draft else ''}"
    try:
        if options.send and email_service.find_issue(key, name):
            print(f"{name} is already in Kit, so it wasn't made again.")
        else:
            template, footer = email_service.pick_template(key)
            send_at = next_send_time(now) if options.send else None
            email_service.create_issue(
                key, name, subject, weekly_report.preview_text(report),
                weekly_report.render_email(report, footer), template, send_at,
            )
            print(f"{name}: " + (f"scheduled for {send_at:%A %B %d, %H:%M} UTC" if send_at else "saved as a draft"))
    except email_service.EmailServiceError as error:
        sys.exit(str(error))
    if options.send:
        save_history(history, weekly_report.issue_record(report))


if __name__ == "__main__":
    main()

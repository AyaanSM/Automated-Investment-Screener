"""Checks the weekly report's content and that no issue is sent twice. No network needed."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import email_service
import send_weekly_report as sender
import weekly_report as wr

TICKERS = [f"T{i:02d}" for i in range(12)]


@pytest.fixture
def stocks():
    n = len(TICKERS)
    return pd.DataFrame({
        "ticker": TICKERS, "company": ["A & B <Co>"] + [f"Company {i}" for i in range(1, n)],
        "sector": ["Energy"] * 5 + ["Utilities"] * (n - 5), "marketCap": np.arange(n, 0, -1) * 1e10,
        "forwardPE": np.arange(10.0, 10 + n), "trailingPE": 15.0, "pegRatio": 1.0, "priceToBook": 2.0,
        "debtToEquity": 0.5, "returnOnEquity": 0.2, "operatingMargins": 0.2, "revenueGrowth": 0.1,
        "freeCashflow": 1e9, "beta": 1.0, "dividendYield": 0.01,
    })


@pytest.fixture
def prices():
    rng = np.random.default_rng(0)
    moves = rng.normal(0, 0.01, (120, len(TICKERS)))
    moves[:, 1] = moves[:, 0] + rng.normal(0, 0.001, 120)  # T00 and T01 move together
    dates = pd.bdate_range(end="2026-12-18", periods=120, name="date")
    return pd.DataFrame(100 * np.cumprod(1 + moves, axis=0), index=dates, columns=TICKERS)


def make_flags(*rows):
    return pd.DataFrame(rows, columns=["ticker", "severity", "since"]).assign(
        flag="cash_gap", title="Profit isn't turning into cash", detail="Cash was 40% of profit.",
    )


def make_checks(**status):
    return pd.DataFrame({"ticker": TICKERS, "status": [status.get(t, "checked") for t in TICKERS]})


def test_report_names_changes_overlap_and_crowded_sectors(stocks, prices):
    report = wr.build_report(stocks, prices, previous={"date": "2026-12-11", "top": TICKERS[1:11]})
    assert report["top"]["ticker"].tolist() == TICKERS[:10]
    assert (report["added"], report["dropped"]) == (["T00"], ["T10"])
    assert report["pairs"][["ticker_a", "ticker_b"]].to_numpy().tolist() == [["T00", "T01"]]
    assert report["crowded"] == [("Energy", 5), ("Utilities", 5)]
    assert wr.subject_line(report) == "T00 leads this week, and 1 pair moves together"
    email = wr.render_email(report)
    assert "A &amp; B &lt;Co&gt;" in email and "Red flags" not in email


def test_only_flags_raised_since_the_last_issue_are_new(stocks, prices):
    flags = make_flags(
        ("T00", "high", "2026-12-15"), ("T01", "watch", "2026-08-01"),
        ("T11", "high", "2026-12-11"), ("T10", "watch", "2026-12-12"), ("GONE", "high", "2026-12-15"),
    )
    report = wr.build_report(
        stocks, prices, flags, make_checks(T02="unavailable", T03="partial"),
        previous={"date": "2026-12-11", "top": TICKERS[:10]},
    )
    found = report["flags"]
    assert found["top"][["ticker", "isNew"]].to_numpy().tolist() == [["T00", True], ["T01", False]]
    assert found["others"]["ticker"].tolist() == ["T10"]  # T11 was already flagged by the last issue
    assert (found["unchecked"], found["partial"]) == (["T02"], ["T03"])
    email = wr.render_email(report)
    assert email.count("<b>New:</b>") == 1 and "not proof" in email and "Not checked" in email


def test_first_issue_and_empty_screen_still_render(stocks, prices):
    first = wr.build_report(stocks, prices)
    assert first["is_first"] and "since the last" not in wr.render_email(first)
    empty = wr.build_report(stocks.assign(forwardPE=-1.0), prices)
    assert "No stock passed" in wr.render_email(empty)
    assert wr.subject_line(empty) == "No stocks passed the screen this week"


@pytest.mark.parametrize("now, expected", [
    ("2026-12-26T14:50", "2026-12-27T13:00"),  # Saturday's run goes out on Sunday
    ("2026-12-27T10:59", "2026-12-27T13:00"),
    ("2026-12-27T11:30", "2027-01-03T13:00"),  # too close to leave time for a check
    ("2026-12-28T09:00", "2027-01-03T13:00"),
])
def test_next_send_time(now, expected):
    moment = datetime.fromisoformat(now).replace(tzinfo=timezone.utc)
    assert sender.next_send_time(moment) == datetime.fromisoformat(expected).replace(tzinfo=timezone.utc)


class FakeKit:
    """Stands in for Kit's API and keeps the broadcasts it is given."""

    def __init__(self):
        self.broadcasts = []

    def __call__(self, method, path, key, params=None, json=None):
        if path == "/email_templates":
            return {"email_templates": [
                {"id": 12, "name": "Story", "is_default": True, "category": "Starting point"},
                {"id": 6, "name": "Text Only", "is_default": False, "category": "HTML"},
            ]}
        if method == "POST":
            self.broadcasts.append(json | {"status": "scheduled" if json["send_at"] else "draft"})
            return {"broadcast": self.broadcasts[-1]}
        return {"broadcasts": self.broadcasts, "pagination": {"has_next_page": False}}


@pytest.fixture
def kit(monkeypatch, tmp_path, stocks, prices):
    fake = FakeKit()
    monkeypatch.setattr(email_service, "_call", fake)
    monkeypatch.setenv("KIT_API_KEY", "test")
    monkeypatch.setattr(sender, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sender, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(sender, "PREVIEW_FILE", tmp_path / "preview.html")
    prices.index = prices.index + (pd.Timestamp.now().normalize() - prices.index.max())
    stocks.to_csv(tmp_path / "stock_data.csv", index=False)
    prices.to_csv(tmp_path / "prices.csv")
    return fake


def test_an_issue_is_scheduled_once_and_remembered(kit):
    sender.main(["--draft"])
    assert not sender.HISTORY_FILE.exists()  # a draft isn't an issue
    sender.main(["--send"])
    sender.main(["--send"])
    assert [b["status"] for b in kit.broadcasts] == ["draft", "scheduled"]
    assert kit.broadcasts[1]["email_template_id"] == 6 and kit.broadcasts[1]["public"] is False
    assert [issue["top"] for issue in json.loads(sender.HISTORY_FILE.read_text())] == [TICKERS[:10]]


def test_stale_prices_or_a_missing_key_stop_the_send(kit, monkeypatch, tmp_path):
    prices = pd.read_csv(tmp_path / "prices.csv", index_col="date", parse_dates=["date"])
    prices.index = prices.index - pd.Timedelta(days=8)
    prices.to_csv(tmp_path / "prices.csv")
    with pytest.raises(SystemExit, match="refresh must have failed"):
        sender.main(["--send"])
    monkeypatch.delenv("KIT_API_KEY")
    with pytest.raises(SystemExit, match="KIT_API_KEY is not set"):
        sender.main(["--send"])
    assert kit.broadcasts == []


def test_unsubscribe_link_is_added_when_the_template_lacks_one(monkeypatch):
    story = {"id": 12, "name": "Story", "is_default": True, "category": "Starting point"}
    monkeypatch.setattr(email_service, "_call", lambda *a, **k: {"email_templates": [story]})
    template, footer = email_service.pick_template("key")
    assert template == 12 and "{{ unsubscribe_url }}" in footer and "{{ address }}" in footer


def test_halves_round_up_like_the_app_table():
    assert (wr._whole(86.5), wr._whole(104.46, "%"), wr._whole(np.nan)) == ("87", "105%", "n/a")

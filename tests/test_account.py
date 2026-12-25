import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import account
import account_service
from settings import OPEN_PAGES
from test_navigation import page_names

KEYS = {"client_id": "id", "client_secret": "secret", "server_metadata_url": "https://x.us.auth0.com/.well-known/openid-configuration"}
AUTH = {"redirect_uri": "https://app/oauth2callback", "cookie_secret": "c" * 40, "email": KEYS, "google": KEYS}


@pytest.fixture
def app(monkeypatch):
    def set_up(secrets, user=None):
        monkeypatch.setattr(account, "st", SimpleNamespace(secrets=secrets, user=user or {}))
    return set_up


def test_open_pages_exist():
    assert OPEN_PAGES <= page_names()
    assert {"Home", "Market", "Account", "Privacy"} <= OPEN_PAGES  # without the last two nobody could sign in or read the terms


def test_nothing_is_locked_until_sign_in_is_set_up(app):
    lock = {"lock_pages": True}
    broken = [{}, {"accounts": lock}, {"accounts": lock, "auth": {}}, {"accounts": lock, "auth": {**AUTH, "cookie_secret": ""}},
              {"accounts": lock, "auth": {**AUTH, "email": {"client_id": "id"}, "google": {}}}]
    for secrets in broken:
        app(secrets)
        assert not account.is_set_up() and not account.needs_account("Portfolio")


def test_nothing_is_locked_without_a_settings_file(app):
    class NoFile:
        def get(self, section):
            raise FileNotFoundError
    app(NoFile())
    assert not account.is_set_up() and not account.needs_account("Portfolio")


def test_locking_is_off_unless_switched_on(app):
    for setting in ({}, {"lock_pages": False}, {"lock_pages": "true"}):
        app({"auth": AUTH, "accounts": setting})
        assert account.is_set_up() and not account.needs_account("Portfolio")


def test_locked_pages(app):
    secrets = {"auth": AUTH, "accounts": {"lock_pages": True}}
    app(secrets)
    assert {name for name in page_names() if not account.needs_account(name)} == OPEN_PAGES
    app(secrets, {"is_logged_in": True})
    assert not any(account.needs_account(name) for name in page_names())


def test_deleting_needs_its_own_keys(app):
    app({"auth": AUTH, "accounts": {"contact": "a@b.c"}})
    assert not all(account._delete_keys())  # the sign-in keys are never used for it
    app({"auth": AUTH, "accounts": {"delete_client_id": "d", "delete_client_secret": "s"}})
    assert account._delete_keys() == ("d", "s")


def test_one_button_for_each_way_that_is_set_up(app):
    app({"auth": AUTH})
    assert account.ways() == ["google", "email"]
    app({"auth": {**AUTH, "apple": KEYS}})
    assert account.ways() == ["google", "apple", "email"]


def test_return_target_checks_what_the_browser_held():
    names = {"Stock", "Portfolio"}
    saved = {"page": "Stock", "params": {"stock": "NVDA", "odd": 3}, "at": 1000}
    assert account.return_target(saved, names, 1010) == ("Stock", {"stock": "NVDA"})
    assert account.return_target({**saved, "params": "x"}, names, 1010) == ("Stock", {})
    for wrong in (None, "x", {}, {**saved, "page": "https://elsewhere"}, {**saved, "at": "now"}, {**saved, "at": 2000}):
        assert account.return_target(wrong, names, 1010) is None
    assert account.return_target(saved, names, 1000 + account.RETURN_WITHIN + 1) is None


class Answers:
    """Stands in for Auth0 and remembers what it was asked."""

    def __init__(self, monkeypatch, token=200, deleted=204):
        self.asked = []
        monkeypatch.setattr(account_service.requests, "post", lambda url, **sent: self.answer(url, token, sent))
        monkeypatch.setattr(account_service.requests, "delete", lambda url, **sent: self.answer(url, deleted, sent))

    def answer(self, url, status, sent):
        self.asked.append((url, sent))
        return SimpleNamespace(status_code=status, json=lambda: {"access_token": "t"})


def test_delete_asks_for_exactly_one_account(monkeypatch):
    auth0 = Answers(monkeypatch)
    account_service.delete_account(KEYS["server_metadata_url"], "id", "secret", "google-oauth2|1/../2")
    (token_url, _), (url, sent) = auth0.asked
    assert token_url == "https://x.us.auth0.com/oauth/token"
    assert url == "https://x.us.auth0.com/api/v2/users/google-oauth2%7C1%2F..%2F2"
    assert sent["headers"] == {"Authorization": "Bearer t"}


def test_delete_never_claims_success_it_did_not_have(monkeypatch):
    auth0 = Answers(monkeypatch)
    for empty in ("", None):
        with pytest.raises(account_service.DeleteFailed):
            account_service.delete_account(KEYS["server_metadata_url"], "id", "secret", empty)
    assert not auth0.asked
    for answers in ({"token": 403}, {"deleted": 403}, {"deleted": 429}):
        Answers(monkeypatch, **answers)
        with pytest.raises(account_service.DeleteFailed):
            account_service.delete_account(KEYS["server_metadata_url"], "id", "secret", "auth0|1")
    with pytest.raises(ValueError):
        account_service.base_address("http://x.us.auth0.com/x")


def test_secrets_stay_out_of_the_repository():
    assert ".streamlit/secrets.toml" in (ROOT / ".gitignore").read_text().split()
    guide = (ROOT / "docs" / "accounts-setup.md").read_text()
    assert re.findall(r'(?m)^client_secret = "([^"]*)"', guide) == ["PASTE_CLIENT_SECRET"] * 3
    assert re.findall(r'delete_client_secret = "([^"]*)"', guide) == ["PASTE_DELETE_CLIENT_SECRET"]

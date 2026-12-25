"""Talks to Auth0, the company that keeps the accounts. The only request the app makes itself is to delete one.

Signing in and out is done by Streamlit (st.login), so passwords never reach this app. No Streamlit here.
"""

from urllib.parse import quote, urlsplit

import requests

WAIT = 15  # seconds


class DeleteFailed(Exception):
    """The account is still there. The message says why, for the app's log, and holds no personal data."""


def base_address(metadata_url):
    """https://name.us.auth0.com from the address of its settings file."""
    parts = urlsplit(metadata_url)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("server_metadata_url must be a full https address")
    return f"https://{parts.netloc}"


def delete_account(metadata_url, client_id, client_secret, user_id):
    """Delete one account for good. The id and secret are those of the Auth0 application that may only delete users."""
    if not user_id:  # an empty id would address the whole list of users
        raise DeleteFailed("no account id")
    base = base_address(metadata_url)
    try:
        answer = requests.post(f"{base}/oauth/token", timeout=WAIT, json={
            "grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret, "audience": f"{base}/api/v2/",
        })
        if answer.status_code != 200:
            raise DeleteFailed(f"no permission to delete accounts (token request answered {answer.status_code})")
        answer = requests.delete(
            f"{base}/api/v2/users/{quote(user_id, safe='')}", timeout=WAIT,
            headers={"Authorization": f"Bearer {answer.json()['access_token']}"},
        )
    except (requests.RequestException, ValueError, KeyError) as error:
        raise DeleteFailed(type(error).__name__) from error
    if answer.status_code != 204:
        raise DeleteFailed(f"delete request answered {answer.status_code}")

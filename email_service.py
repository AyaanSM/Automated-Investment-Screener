"""The only module that talks to the email service, which is Kit (kit.com).

Kit holds the subscriber list and handles signup, confirmation, unsubscribes and the postal address the
law asks for. No email address ever passes through this code. To change service, rewrite this file only.

API reference: https://developers.kit.com/api-reference/overview
"""

import requests

API = "https://api.kit.com/v4"
TIMEOUT = 30

# Kit's older templates add the unsubscribe link and postal address. "Starting point" templates expect
# them in the email itself, and Kit refuses to send without them.
FOOTER = (
    '<p style="font-family:Helvetica,Arial,sans-serif;font-size:12px;color:#5f6670;">'
    '<a href="{{ unsubscribe_url }}" style="color:#5f6670;">Unsubscribe</a><br>{{ address }}</p>'
)


class EmailServiceError(Exception):
    pass


def _call(method, path, key, **kwargs):
    try:
        response = requests.request(
            method, f"{API}{path}", headers={"X-Kit-Api-Key": key}, timeout=TIMEOUT, **kwargs
        )
    except requests.RequestException as error:
        raise EmailServiceError(f"Could not reach Kit: {error}") from error
    if response.status_code == 401:
        raise EmailServiceError("Kit rejected the API key. Check the KIT_API_KEY secret.")
    if not response.ok:
        raise EmailServiceError(f"Kit answered {response.status_code}: {response.text[:300]}")
    return response.json()


def find_issue(key, name):
    """Return the broadcast already made under this name, or None, so that no issue goes out twice."""
    cursor = None
    while True:
        params = {"slim": "true", "per_page": 500} | ({"after": cursor} if cursor else {})
        page = _call("GET", "/broadcasts", key, params=params)
        for broadcast in page["broadcasts"]:
            if broadcast.get("description") == name and broadcast.get("status") != "aborted":
                return broadcast
        if not page["pagination"]["has_next_page"]:
            return None
        cursor = page["pagination"]["end_cursor"]


def pick_template(key):
    """Choose the plainest template, because the report brings its own design. Returns (id, footer)."""
    templates = _call("GET", "/email_templates", key)["email_templates"]
    plain = [t for t in templates if t["category"] != "Starting point"]
    for template in plain:
        if template["name"].lower() == "text only":
            return template["id"], ""
    if plain:
        return next((t for t in plain if t["is_default"]), plain[0])["id"], ""
    return (templates[0]["id"] if templates else None), FOOTER


def create_issue(key, name, subject, preview, content, template_id, send_at=None):
    """Create the email for every subscriber. Without send_at it is only saved as a draft."""
    body = {
        "description": name,
        "subject": subject,
        "preview_text": preview,
        "content": content,
        "public": False,
        "send_at": send_at.isoformat() if send_at else None,
    }
    if template_id is not None:
        body["email_template_id"] = template_id
    return _call("POST", "/broadcasts", key, json=body)["broadcast"]

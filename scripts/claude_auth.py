"""Exchange GitHub's job identity for a short-lived Claude credential."""
import os
import time

import requests

_token = None
_refresh_at = 0


def configured():
    return bool(os.getenv("ANTHROPIC_FEDERATION_RULE_ID") or os.getenv("ANTHROPIC_API_KEY"))


def headers():
    global _token, _refresh_at
    rule = os.getenv("ANTHROPIC_FEDERATION_RULE_ID")
    if not rule:
        return {"x-api-key": os.environ["ANTHROPIC_API_KEY"]}
    if not _token or time.monotonic() >= _refresh_at:
        start = time.monotonic()
        identity = requests.get(
            os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"],
            params={"audience": "https://api.anthropic.com"},
            headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]},
            timeout=15, allow_redirects=False,
        )
        if identity.status_code != 200:
            raise RuntimeError(f"GitHub identity failed ({identity.status_code})")
        exchange = requests.post(
            "https://api.anthropic.com/v1/oauth/token",
            json={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": identity.json()["value"],
                "federation_rule_id": rule,
                "organization_id": os.environ["ANTHROPIC_ORGANIZATION_ID"],
            },
            timeout=20, allow_redirects=False,
        )
        if exchange.status_code != 200:
            raise RuntimeError(f"Claude federation failed ({exchange.status_code})")
        data = exchange.json()
        _refresh_at = start + int(data["expires_in"]) - 120
        _token = data["access_token"]
    return {"Authorization": "Bearer " + _token}

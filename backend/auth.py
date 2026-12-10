"""Single demo account. Credentials come from the environment, never from code:

    DEMO_USERNAME=demo
    DEMO_PASSWORD=...           # unset = auth off (local dev and tests)
    DEMO_NAME=Demo ADashboard
    AUTH_SECRET=...             # random string that signs the tokens

A token is ``<base64 payload>.<HMAC-SHA256>``; the payload holds the user and expiry.
shortcut: one account from env; move to Supabase Auth or a users table for real users.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

TOKEN_TTL = 7 * 24 * 3600


def enabled() -> bool:
    return bool(os.getenv("DEMO_PASSWORD"))


def _secret() -> bytes:
    secret = os.getenv("AUTH_SECRET") or ""
    if len(secret) < 16:
        raise RuntimeError("AUTH_SECRET must be set (16+ characters) when DEMO_PASSWORD is set.")
    return secret.encode()


def demo_user() -> dict:
    return {"username": os.getenv("DEMO_USERNAME") or "demo", "name": os.getenv("DEMO_NAME") or "Demo ADashboard"}


def anonymous() -> dict:
    return {"username": "local", "name": "Local user"}


def check_password(username: str, password: str) -> dict | None:
    user = demo_user()
    ok_user = hmac.compare_digest(username.strip().lower().encode(), user["username"].lower().encode())
    ok_pass = hmac.compare_digest(password.encode(), (os.getenv("DEMO_PASSWORD") or "").encode())
    return user if ok_user and ok_pass else None


def _sign(body: bytes) -> str:
    return base64.urlsafe_b64encode(hmac.new(_secret(), body, hashlib.sha256).digest()).decode().rstrip("=")


def issue_token(user: dict) -> str:
    payload = json.dumps({**user, "exp": int(time.time()) + TOKEN_TTL}, separators=(",", ":")).encode()
    body = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    return f"{body}.{_sign(body.encode())}"


def read_token(token: str) -> dict | None:
    """The user in a valid, unexpired token, else None."""
    body, _, signature = (token or "").partition(".")
    if not body or not hmac.compare_digest(signature, _sign(body.encode())):
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return None
    if payload.get("exp", 0) < time.time():
        return None
    return {"username": payload["username"], "name": payload["name"]}

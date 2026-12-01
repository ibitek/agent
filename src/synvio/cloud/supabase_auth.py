"""Owner-only Supabase Auth; tokens live only in secure server cookies."""
import os
import re

import httpx
from fastapi import HTTPException


def enabled():
    return os.environ.get("SYNVIO_AUTH_PROVIDER") == "supabase"


def configured():
    return bool(os.environ.get("SUPABASE_URL", "").startswith("https://") and os.environ.get("SUPABASE_PUBLISHABLE_KEY") and owners() and owner_email())


def owner_email():
    """The account whose workspace holds the original data. Required once more than one person is invited."""
    explicit = os.environ.get("SYNVIO_OWNER_EMAIL", "").strip().lower()
    if explicit:
        return explicit if explicit in owners() else None
    people = owners()
    return next(iter(people)) if len(people) == 1 else None


def workspace_for(user):
    """Each invited person gets a separate workspace; the owner keeps the original one."""
    from .store import OWNER
    if user.get("email", "").lower() == owner_email():
        return OWNER
    identifier = re.sub(r"[^a-z0-9]", "", str(user.get("id", "")).lower())[:32]
    if len(identifier) < 8:
        raise HTTPException(401, "Sign in to Kaelia.")
    return "u" + identifier


def owners():
    return {email.strip().lower() for email in os.environ.get("SYNVIO_ALLOWED_EMAILS", "").split(",") if email.strip()}


def request(method, path, *, token=None, payload=None):
    headers = {"apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"]}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = httpx.request(method, os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/" + path, headers=headers, json=payload, timeout=10)
        if response.status_code >= 500 or response.status_code == 429:
            raise HTTPException(503, "Sign-in is temporarily unavailable. Please try again later.")
        if not response.is_success:
            return None
        return response.json() if response.content else {}
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Unable to connect to the sign-in service.") from None


def allowed(user):
    return bool(user and user.get("email_confirmed_at") and not user.get("is_anonymous") and user.get("email", "").lower() in owners())


def user(token):
    if not configured() or not token or len(token) > 3800:
        return None
    data = request("GET", "user", token=token)
    return data if allowed(data) else None


def valid(token):
    return bool(user(token))


def login(email, password):
    if email.strip().lower() not in owners():
        raise HTTPException(401, "Incorrect email or password, or access is not allowed.")
    data = request("POST", "token?grant_type=password", payload={"email": email.strip(), "password": password})
    if not data or not allowed(data.get("user")) or not data.get("access_token"):
        raise HTTPException(401, "Incorrect email or password, or access is not allowed.")
    return data["access_token"], min(int(data.get("expires_in", 3600)), 3600)

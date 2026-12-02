"""Encrypted secrets, signed conversation tokens and key hashing for site agents.

One server key (KAELIA_VAULT_KEY, 32+ random bytes; SYNVIO_SESSION_SECRET as a fallback) derives
separate keys for encryption and for signing, so neither is ever stored next to the data.
Secret values are write-only: the API stores them and actions use them, nothing returns them.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from fastapi import HTTPException


def _root():
    value = os.environ.get("KAELIA_VAULT_KEY") or os.environ.get("SYNVIO_SESSION_SECRET") or ""
    if len(value) < 32:
        raise HTTPException(503, "Site agents need KAELIA_VAULT_KEY (32+ random characters) in the server settings.")
    return value.encode()


def _derive(purpose):
    return hmac.new(_root(), b"kaelia-site-agents:" + purpose.encode(), hashlib.sha256).digest()


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def encrypt(plain, context):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    sealed = AESGCM(_derive("encrypt")).encrypt(nonce, plain.encode(), context.encode())
    return "v1." + _b64(nonce + sealed)


def decrypt(token, context):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not isinstance(token, str) or not token.startswith("v1."):
        raise ValueError("Unknown secret format.")
    raw = _unb64(token[3:])
    return AESGCM(_derive("encrypt")).decrypt(raw[:12], raw[12:], context.encode()).decode()


def key_hash(value):
    """Index for a server key: the key itself is never stored."""
    return hmac.new(_derive("key-index"), value.encode(), hashlib.sha256).hexdigest()


def new_public_key():
    return "kpk_" + secrets.token_urlsafe(18)


def new_server_key():
    return "ksk_" + secrets.token_urlsafe(32)


def new_identity_secret():
    return "kid_" + secrets.token_urlsafe(32)


def sign_conversation(workspace, agent_id, conversation_id, ttl=12 * 60 * 60):
    """Bearer token for one conversation; carries the workspace so public requests can be routed without a session."""
    body = _b64(json.dumps({"w": workspace, "a": agent_id, "c": conversation_id, "e": int(time.time()) + ttl},
                           separators=(",", ":")).encode())
    return "kct_" + body + "." + _b64(hmac.new(_derive("conversation"), body.encode(), hashlib.sha256).digest())


def read_conversation(token):
    """(workspace, agent_id, conversation_id) or None for a forged or expired token."""
    if not isinstance(token, str) or not token.startswith("kct_") or "." not in token or len(token) > 600:
        return None
    body, signature = token[4:].rsplit(".", 1)
    expected = _b64(hmac.new(_derive("conversation"), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        data = json.loads(_unb64(body))
    except ValueError:
        return None
    if data.get("e", 0) < time.time():
        return None
    return data["w"], data["a"], data["c"]

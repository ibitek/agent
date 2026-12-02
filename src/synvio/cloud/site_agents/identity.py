"""Who the agent is talking to.

The host site vouches for its signed-in user with a short-lived token signed by the agent's identity
secret (JWT, HS256): {"sub": "...", "email": "...", "aud": "<public key>", "exp": ...}. Its own server
can instead pass the identity directly with the server key. Without either the visitor is anonymous,
and actions that require an identity are refused by the server whatever the model says.
"""
import base64
import hashlib
import hmac
import json
import re
import time

MAX_TTL = 24 * 60 * 60
VALUE = re.compile(r"^[^\x00-\x1f]{1,200}$")


class IdentityError(ValueError):
    pass


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(claims, secret):
    """HS256 token (for tests and for the docs' examples; host sites sign with any JWT library)."""
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    signature = _b64(hmac.new(secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest())
    return f"{header}.{body}.{signature}"


def clean(claims, allowed):
    """Keep sub and the agent's declared claims, as short strings."""
    out = {}
    for key in ["sub", *allowed]:
        value = claims.get(key)
        if value is None:
            continue
        value = str(value).strip()
        if not VALUE.fullmatch(value):
            raise IdentityError(f"Identity claim {key} is not a short text value.")
        out[key] = value.lower() if key == "email" else value
    if "sub" not in out:
        raise IdentityError("The identity needs a sub (the user's id on your site).")
    return out


def verify(token, secret, audience, allowed):
    if not isinstance(token, str) or token.count(".") != 2 or len(token) > 4000:
        raise IdentityError("The identity token is not a JWT.")
    header_b64, body_b64, signature = token.split(".")
    try:
        header = json.loads(_unb64(header_b64))
        claims = json.loads(_unb64(body_b64))
    except ValueError:
        raise IdentityError("The identity token cannot be read.") from None
    if header.get("alg") != "HS256":
        raise IdentityError("The identity token must be signed with HS256.")
    expected = _b64(hmac.new(secret.encode(), f"{header_b64}.{body_b64}".encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        raise IdentityError("The identity token signature is not valid.")
    now = time.time()
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or exp < now or exp > now + MAX_TTL + 60:
        raise IdentityError("The identity token is expired or valid for more than 24 hours.")
    if claims.get("aud") != audience:
        raise IdentityError("The identity token is for another agent (aud).")
    return clean(claims, allowed)

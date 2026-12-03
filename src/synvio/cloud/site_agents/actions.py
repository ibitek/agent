"""HTTP actions: check the model's arguments, bind identity, call the site's API safely, trim the result.

Safety rules that do not depend on the model:
- arguments are checked against the action's inputs (types, enums, lengths, ranges); unknown keys are dropped;
- parameters bound to the identity are always taken from the verified identity, never from the model;
- only https, no redirects, and never private, loopback or link-local addresses (no reaching internal networks);
- secrets are put into headers by the server and never appear in the conversation;
- results are cut to the declared fields and a size the model can read cheaply.
"""
import ipaddress
import json
import os
import re
import socket
from urllib.parse import quote, urlencode, urlsplit

import httpx

from .spec import PLACEHOLDER

TIMEOUT = 15
MAX_RESPONSE = 200_000
MAX_RESULT_CHARS = 4000


class ActionError(ValueError):
    """The call was refused before anything was sent; the reason is safe to show to the model."""


def check_arguments(action, raw):
    if not isinstance(raw, dict):
        raise ActionError("Arguments must be an object.")
    args = {}
    for name, field in action.input.items():
        if name not in raw or raw[name] in (None, ""):
            if name in action.required:
                raise ActionError(f"Missing required input: {name}.")
            continue
        value = raw[name]
        if field.type == "boolean":
            if not isinstance(value, bool):
                raise ActionError(f"{name} must be true or false.")
        elif field.type in {"number", "integer"}:
            if isinstance(value, bool):
                raise ActionError(f"{name} must be a number.")
            try:
                value = int(value) if field.type == "integer" else float(value)
            except (TypeError, ValueError):
                raise ActionError(f"{name} must be a number.") from None
            if field.minimum is not None and value < field.minimum or field.maximum is not None and value > field.maximum:
                raise ActionError(f"{name} is out of the allowed range.")
        else:
            value = str(value).strip()
            if len(value) > (field.max_length or 500):
                raise ActionError(f"{name} is too long.")
            if field.enum and value not in field.enum:
                raise ActionError(f"{name} must be one of: {', '.join(field.enum)}.")
        args[name] = value
    return args


def _fill(template, args, identity, secrets_, encode):
    def replace(match):
        kind, key = match.groups()
        source = {"input": args, "identity": identity, "secret": secrets_}[kind]
        if key not in source:
            raise ActionError(f"{kind}.{key} is not available for this call.")
        value = str(source[key])
        return quote(value, safe="") if encode else value
    return PLACEHOLDER.sub(replace, template)


def _shown(value):
    return format(value, "g") if isinstance(value, float) else str(value)


def preview(action, args):
    """Plain text for the confirmation card (never secrets or identity values)."""
    if not action.preview:
        shown = ", ".join(f"{key}: {_shown(value)}" for key, value in args.items())
        return f"{action.name.replace('_', ' ')}" + (f" ({shown})" if shown else "")
    return PLACEHOLDER.sub(lambda m: _shown(args.get(m.group(2), "")) if m.group(1) == "input" else "", action.preview)[:300]


_MISSING = object()


def render_body(node, args, identity):
    """Fill a JSON body template: exact placeholders keep types, missing optional inputs drop their key."""
    if isinstance(node, dict):
        out = {}
        for key, item in node.items():
            value = render_body(item, args, identity)
            if value is not _MISSING:
                out[key] = value
        return out
    if isinstance(node, list):
        return [value for item in node if (value := render_body(item, args, identity)) is not _MISSING]
    if isinstance(node, str):
        exact = PLACEHOLDER.fullmatch(node)
        if exact:
            kind, key = exact.groups()
            source = args if kind == "input" else identity
            if key not in source:
                if kind == "identity":
                    raise ActionError("This action needs the person to be signed in on the site.")
                return _MISSING
            return source[key]
        return _fill(node, args, identity, {}, encode=False)
    return node


def build(action, args, identity, secrets_):
    """(method, url, headers, json body or None). Raises ActionError when a value is missing."""
    request = action.request
    bound = {}
    for name, source in request.bind.items():
        claim = source.split(".", 1)[1]
        if claim not in identity:
            raise ActionError("This action needs the person to be signed in on the site.")
        bound[name] = identity[claim]
    url = _fill(request.url, args, identity, {}, encode=True)
    headers = {name: _fill(value, args, identity, secrets_, encode=False) for name, value in request.headers.items()}
    if request.body is not None:
        return request.method, url, headers, {**render_body(request.body, args, identity), **bound}
    payload = {**{key: value for key, value in args.items() if "{input." + key + "}" not in request.url}, **bound}
    if request.method == "GET":
        if payload:
            url += ("&" if urlsplit(url).query else "?") + urlencode({key: str(value) for key, value in payload.items()})
        return request.method, url, headers, None
    return request.method, url, headers, payload


def _public_host(host):
    if os.environ.get("SITE_AGENTS_ALLOW_PRIVATE_HOSTS") == "1":
        return True
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(addresses)


def trim(action, data):
    if isinstance(data, dict) and action.result_fields:
        data = {key: data[key] for key in action.result_fields if key in data}
    text = json.dumps(data, ensure_ascii=False, default=str) if not isinstance(data, str) else data
    limit = getattr(action, "result_max_chars", MAX_RESULT_CHARS)
    if len(text) > limit:
        text = text[:limit] + " …[cut]"
    return text


SHOW_TEXT = 200


def shown(data):
    """What the API asks to show the person in the conversation (an image link, a title), or None.

    Only `show` in a JSON object answer: https image URL up to 2000 characters, kind and title as short text."""
    show = data.get("show") if isinstance(data, dict) else None
    if not isinstance(show, dict):
        return None
    value = {}
    image = show.get("image")
    if isinstance(image, str) and len(image) <= 2000 and image.startswith("https://") and not re.search(r"\s", image):
        value["image"] = image
    for key in ("kind", "title"):
        if isinstance(show.get(key), str) and show[key].strip():
            value[key] = show[key].strip()[:SHOW_TEXT]
    return value if value.get("image") else None


def execute(action, args, identity, secrets_, idempotency_key=None, transport=None):
    """{"ok", "status", "result"}; raises ActionError when refused before sending."""
    method, url, headers, payload = build(action, args, identity, secrets_)
    host = urlsplit(url).hostname
    if urlsplit(url).scheme != "https" or not host or not _public_host(host):
        raise ActionError("The action's address is not a public https address.")
    headers = {**headers, "User-Agent": "Kaelia-Site-Agent/1"}
    if idempotency_key and action.effect == "write":
        headers["Idempotency-Key"] = idempotency_key
    try:
        with httpx.Client(timeout=getattr(action, "timeout_seconds", TIMEOUT), follow_redirects=False, transport=transport) as client:
            response = client.request(method, url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        return {"ok": False, "status": None, "result": f"The site's API did not respond ({type(exc).__name__})."}
    body = response.content[:MAX_RESPONSE]
    try:
        data = json.loads(body) if body else {}
    except ValueError:
        data = body.decode("utf-8", "replace")
    ok = 200 <= response.status_code < 300
    outcome = {"ok": ok, "status": response.status_code, "result": trim(action, data) if ok else f"HTTP {response.status_code}: {trim(action, data)[:600]}"}
    if ok and (show := shown(data)):
        outcome["show"] = show
    return outcome


def decide(action, args, identity):
    """("run" | "confirm" | "approve" | "deny", reason). Enforced by the server before every call."""
    if action.policy == "never":
        return "deny", "This action is switched off."
    if action.requires_identity and not identity:
        return "deny", "This action needs the person to be signed in on the site. Ask them to sign in, or offer a person from the team."
    decision = {"auto": "run", "confirm": "confirm", "approve": "approve"}[action.policy]
    if action.limit and action.limit.field in args:
        amount = float(args[action.limit.field])
        if action.limit.max is not None and amount > action.limit.max:
            return "deny", f"{action.limit.field} is above the limit of {action.limit.max:g} for this action. Offer a person from the team."
        if action.limit.auto_max is not None and amount > action.limit.auto_max:
            decision = "approve"
    return decision, ""

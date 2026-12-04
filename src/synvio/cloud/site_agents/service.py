"""HTTP API for site agents.

Owner API (signed in to Kaelia, scoped to the workspace by the session):
  GET/POST /api/site-agents, GET /api/site-agents/template, GET/PUT/DELETE /api/site-agents/{id}
  POST /api/site-agents/{id}/keys            new server key, identity secret and webhook secret (shown once)
  PUT/DELETE /api/site-agents/{id}/secrets/{NAME}   write-only secrets used in action headers
  GET /api/site-agents/{id}/conversations[/{cid}], GET /api/site-agents/{id}/audit
  GET /api/site-agents/approvals/pending, POST /api/site-agents/{id}/conversations/{cid}/decide

Public embed API (no Kaelia session; CORS open, authorised per request):
  GET  /api/embed/v1/agents/{public_key}         widget configuration (allowed origins only)
  POST /api/embed/v1/conversations               start: public key + Origin (+ identity token), or server key + identity
  GET  /api/embed/v1/conversations?identity=     one signed-in person's threads (server key)
  DELETE /api/embed/v1/conversations?identity=   erase one signed-in person's threads (server key)
  GET  /api/embed/v1/conversations/{cid}         new events since ?after= (server key: &identity= checks the owner)
  POST /api/embed/v1/conversations/{cid}/messages
  POST /api/embed/v1/conversations/{cid}/confirm visitor confirms or declines a card
  POST /api/embed/v1/approvals                   the site's server approves or declines (server key)
"""
import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from . import identity as identities
from . import runtime, vault
from .spec import TEMPLATE, Agent, SECRET_NAME, validate

owner = APIRouter(prefix="/api/site-agents")
public = APIRouter(prefix="/api/embed/v1")

KIND, INDEX = "site-agent", "site-agents"
PUBLIC_INDEX, SERVER_INDEX = "site-agent-public", "site-agent-server"  # global: route public requests to a workspace
APPROVALS = "site-agent-approvals"
ID = re.compile(r"^[a-f0-9]{32}$")
IMAGE = re.compile(r"^data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$")
MAX_IMAGE = 2_000_000
MAX_AGENTS = 50


def _store():
    from ..store import Store
    return Store()


# ---------------------------------------------------------------- records

def _record(store, agent_id):
    if not ID.fullmatch(agent_id or ""):
        raise HTTPException(404, "Agent not found.")
    record = store.get_json(KIND, agent_id)
    if not record:
        raise HTTPException(404, "Agent not found.")
    return record


def _save(store, record):
    record["updated_at"] = time.time()
    store.put_json(KIND, record["id"], record, expiry=None)
    store.call("ZADD", store.key(INDEX), record["created_at"], record["id"])


def _owner_view(record):
    spec = record["spec"]
    return {"id": record["id"], "public_key": record["public_key"], "spec": spec, "created_at": record["created_at"],
            "updated_at": record["updated_at"], "keys_created_at": record.get("keys_created_at"),
            "has_server_key": bool(record.get("server_key_hash")), "has_identity_secret": bool(record.get("identity_secret")),
            "secrets": {name: name in record.get("secrets", {}) for name in Agent.model_validate(spec).secret_names()},
            "extra_secrets": sorted(set(record.get("secrets", {})) - set(Agent.model_validate(spec).secret_names())),
            "spent_today_usd": _customer_price(runtime.agent_spent_today(_store(), record["id"])),
            "embed": embed_snippet(record)}


def _customer_price(provider):
    from ..pricing import text_budget_factor
    from decimal import Decimal
    return str((Decimal(str(provider)) * text_budget_factor()).quantize(Decimal("0.0001")))


def embed_snippet(record):
    from ..common import public_origin
    return f'<script src="{public_origin()}/embed/kaelia-agent.js" data-agent="{record["public_key"]}" async></script>'


def _route(kind, value):
    """(workspace, agent_id) for a public or server key."""
    store = _store()  # global kinds work without a workspace
    found = store.get_json(kind, value)
    if not found:
        return None
    return found["w"], found["a"]


@contextmanager
def _in_workspace(workspace):
    from ..store import reset_workspace, use_workspace
    token = use_workspace(workspace)
    try:
        yield
    finally:
        reset_workspace(token)


def _workspace():
    from ..store import OWNER, current_workspace
    return current_workspace() or OWNER


# ---------------------------------------------------------------- owner API

class Body(BaseModel):
    spec: dict


class SecretBody(BaseModel):
    value: str = Field(min_length=1, max_length=4000)


class Decision(BaseModel):
    pending_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    approve: bool


def _validated(raw):
    try:
        return validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first.get("loc", ()))
        raise HTTPException(422, f"{where}: {first.get('msg')}" if where else first.get("msg")) from None


@owner.get("")
def list_agents():
    store = _store()
    ids = store.call("ZREVRANGE", store.key(INDEX), 0, MAX_AGENTS - 1) or []
    return {"agents": [_owner_view(record) for value in ids if (record := store.get_json(KIND, value))]}


@owner.get("/template")
def template():
    return {"spec": TEMPLATE}


@owner.post("")
def create(body: Body):
    store = _store()
    if (store.call("ZCARD", store.key(INDEX)) or 0) >= MAX_AGENTS:
        raise HTTPException(409, f"A workspace can have up to {MAX_AGENTS} agents.")
    spec = _validated(body.spec)
    now = time.time()
    record = {"id": secrets.token_hex(16), "public_key": vault.new_public_key(), "spec": spec, "created_at": now,
              "updated_at": now, "secrets": {}}
    _save(store, record)
    store.put_json(PUBLIC_INDEX, record["public_key"], {"w": _workspace(), "a": record["id"]}, expiry=None)
    return _owner_view(record)


class OpenAPIImport(BaseModel):
    document: dict | None = None
    text: str | None = Field(default=None, max_length=2_000_000)  # pasted JSON or YAML
    url: str | None = Field(default=None, max_length=500)


@owner.post("/openapi")
def import_openapi(body: OpenAPIImport):
    """Draft actions from an OpenAPI 3 description (pasted or fetched from a public https URL)."""
    import yaml
    from . import openapi
    from .actions import _public_host
    from .spec import Action
    document = body.document
    raw = body.text
    if document is None and raw is None and body.url:
        parts = urlsplit(body.url)
        if parts.scheme != "https" or not parts.hostname or not _public_host(parts.hostname):
            raise HTTPException(422, "The OpenAPI address must be a public https:// URL.")
        try:
            response = httpx.get(body.url, timeout=10, follow_redirects=False, headers={"User-Agent": "Kaelia-Site-Agent/1"})
        except httpx.HTTPError:
            raise HTTPException(502, "Could not download the OpenAPI document.") from None
        if response.status_code != 200 or len(response.content) > 2_000_000:
            raise HTTPException(502, f"Could not download the OpenAPI document (HTTP {response.status_code}).")
        raw = response.text
    if document is None:
        if not raw:
            raise HTTPException(422, "Paste an OpenAPI document or give its URL.")
        try:
            document = yaml.safe_load(raw)
        except yaml.YAMLError:
            raise HTTPException(422, "The document is not valid JSON or YAML.") from None
    try:
        drafts, notes = openapi.drafts(document)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    valid = []
    for draft in drafts:
        try:
            valid.append(Action.model_validate(draft).model_dump(mode="json", exclude_none=True))
        except ValidationError as exc:
            notes.append(f"{draft['name']}: {exc.errors()[0].get('msg')}")
    return {"actions": valid, "notes": notes}


@owner.get("/approvals/pending")
def pending_approvals():
    store = _store()
    rows = []
    for item in store.call("ZRANGE", store.key(APPROVALS), 0, 99) or []:
        agent_id, conversation_id = item.split(":", 1)
        conversation = runtime.load(store, conversation_id)
        pending = (conversation or {}).get("pending")
        if not pending or pending["kind"] != "approve":
            store.call("ZREM", store.key(APPROVALS), item)
            continue
        rows.append({"agent_id": agent_id, "conversation_id": conversation_id, "pending": pending,
                     "identity": conversation["identity"], "last_message": next((event.get("text") for event in reversed(conversation["events"])
                                                                                 if event.get("role") == "user"), "")})
    return {"approvals": rows}


@owner.get("/{agent_id}")
def get_agent(agent_id: str):
    return _owner_view(_record(_store(), agent_id))


@owner.put("/{agent_id}")
def update(agent_id: str, body: Body):
    store = _store()
    record = _record(store, agent_id)
    record["spec"] = _validated(body.spec)
    _save(store, record)
    return _owner_view(record)


@owner.delete("/{agent_id}")
def delete(agent_id: str):
    store = _store()
    record = _record(store, agent_id)
    store.call("DEL", store.key(PUBLIC_INDEX, record["public_key"]))
    if record.get("server_key_hash"):
        store.call("DEL", store.key(SERVER_INDEX, record["server_key_hash"]))
    store.call("DEL", store.key(KIND, agent_id))
    store.call("ZREM", store.key(INDEX), agent_id)
    return {"deleted": True}


@owner.post("/{agent_id}/keys")
def rotate_keys(agent_id: str):
    """New server key, identity secret and webhook secret. Old ones stop working now. Shown only in this response."""
    store = _store()
    record = _record(store, agent_id)
    if record.get("server_key_hash"):
        store.call("DEL", store.key(SERVER_INDEX, record["server_key_hash"]))
    server_key, identity_secret, webhook_secret = vault.new_server_key(), vault.new_identity_secret(), "kwh_" + secrets.token_urlsafe(32)
    record["server_key_hash"] = vault.key_hash(server_key)
    record["identity_secret"] = vault.encrypt(identity_secret, f"identity:{agent_id}")
    record["webhook_secret"] = vault.encrypt(webhook_secret, f"webhook:{agent_id}")
    record["keys_created_at"] = time.time()
    _save(store, record)
    store.put_json(SERVER_INDEX, record["server_key_hash"], {"w": _workspace(), "a": agent_id}, expiry=None)
    return {"server_key": server_key, "identity_secret": identity_secret, "webhook_secret": webhook_secret,
            "note": "Store these on your server now. Kaelia keeps only encrypted copies and cannot show them again."}


@owner.put("/{agent_id}/secrets/{name}")
def put_secret(agent_id: str, name: str, body: SecretBody):
    if not SECRET_NAME.fullmatch(name):
        raise HTTPException(422, "Secret names are UPPERCASE_WITH_UNDERSCORES.")
    store = _store()
    record = _record(store, agent_id)
    if len(record.setdefault("secrets", {})) >= 20 and name not in record["secrets"]:
        raise HTTPException(409, "An agent can have up to 20 secrets.")
    record["secrets"][name] = vault.encrypt(body.value, f"secret:{agent_id}:{name}")
    _save(store, record)
    return {"saved": name}


@owner.delete("/{agent_id}/secrets/{name}")
def delete_secret(agent_id: str, name: str):
    store = _store()
    record = _record(store, agent_id)
    record.get("secrets", {}).pop(name, None)
    _save(store, record)
    return {"deleted": name}


@owner.get("/{agent_id}/conversations")
def conversations(agent_id: str):
    store = _store()
    _record(store, agent_id)
    ids = store.call("ZREVRANGE", store.key("site-conversations", agent_id), 0, 49) or []
    rows = []
    for value in ids:
        item = runtime.load(store, value)
        if item:
            first = next((event.get("text") for event in item["events"] if event.get("role") == "user"), "")
            rows.append({"id": item["id"], "status": item["status"], "identity": item["identity"], "origin": item["origin"],
                         "channel": item.get("channel"), "turns": item["turns"], "first_message": first[:200],
                         "pending": item.get("pending"), "cost_usd": _customer_price(item["spent_usd"]),
                         "updated_at": item["updated_at"]})
    return {"conversations": rows}


@owner.get("/{agent_id}/conversations/{conversation_id}")
def conversation_detail(agent_id: str, conversation_id: str):
    store = _store()
    _record(store, agent_id)
    item = runtime.load(store, conversation_id)
    if not item or item["agent_id"] != agent_id:
        raise HTTPException(404, "Conversation not found.")
    return {**runtime.public_view(item), "identity": item["identity"], "costs": item.get("costs", []),
            "cost_usd": _customer_price(item["spent_usd"])}


class ActionTest(BaseModel):
    input: dict = Field(default_factory=dict)
    identity: dict = Field(default_factory=dict)  # a pretend signed-in visitor, e.g. {"sub": "test", "email": "..."}


@owner.post("/{agent_id}/actions/{name}/test")
async def test_action(agent_id: str, name: str, body: ActionTest):
    """Run one action with sample values, without the model and without its policy. Recorded in the audit log."""
    from . import actions as action_runner
    from .identity import IdentityError, clean
    store = _store()
    record = _record(store, agent_id)
    ctx = _context(store, record)
    action = ctx.agent.action(name)
    if not action:
        raise HTTPException(404, "No such action.")
    try:
        who = clean(body.identity, ctx.agent.identity.claims) if body.identity else {}
        args = action_runner.check_arguments(action, body.input)
        method, url, _, payload = action_runner.build(action, args, who, ctx.secrets)
    except (action_runner.ActionError, IdentityError) as exc:
        return {"sent": False, "error": str(exc)}
    try:
        outcome = await asyncio.to_thread(action_runner.execute, action, args, who, ctx.secrets, f"test:{secrets.token_hex(6)}", None)
    except action_runner.ActionError as exc:
        return {"sent": False, "error": str(exc), "request": {"method": method, "url": url, "body": payload}}
    entry = {"at": time.time(), "conversation_id": None, "action": name, "arguments": args, "ok": outcome["ok"],
             "status": outcome["status"], "identity": who.get("sub"), "decided_by": "owner-test"}
    store.call("LPUSH", store.key("site-agent-audit", agent_id), json.dumps(entry, ensure_ascii=False))
    store.call("LTRIM", store.key("site-agent-audit", agent_id), 0, 999)
    # Headers are not echoed: they hold the secrets. The model would see exactly "result".
    return {"sent": True, "request": {"method": method, "url": url, "body": payload}, **outcome}


@owner.get("/{agent_id}/webhooks")
def webhooks(agent_id: str):
    store = _store()
    _record(store, agent_id)
    return {"deliveries": [json.loads(row) for row in store.call("LRANGE", store.key("site-agent-webhooks", agent_id), 0, 49) or []]}


@owner.get("/{agent_id}/audit")
def audit(agent_id: str):
    store = _store()
    _record(store, agent_id)
    rows = store.call("LRANGE", store.key("site-agent-audit", agent_id), 0, 199) or []
    return {"entries": [json.loads(row) for row in rows]}


class StaffMessage(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    author: str = Field(default="Team", max_length=60)
    resume_agent: bool = False  # give the conversation back to the agent after this message


def _staff_message(store, agent_id, conversation_id, body):
    conversation = runtime.load(store, conversation_id)
    if not conversation or conversation["agent_id"] != agent_id:
        raise HTTPException(404, "Conversation not found.")
    conversation["messages"].append({"role": "assistant", "content": f"(Message from {body.author}, a person on the team) {body.text}"})
    runtime._event(conversation, "message", role="staff", author=body.author, text=body.text)
    if body.resume_agent:
        conversation["status"] = "open"
    runtime.save(store, conversation)
    return runtime.public_view(conversation)


@owner.post("/{agent_id}/conversations/{conversation_id}/messages")
def owner_message(agent_id: str, conversation_id: str, body: StaffMessage):
    store = _store()
    _record(store, agent_id)
    return _staff_message(store, agent_id, conversation_id, body)


@owner.post("/{agent_id}/conversations/{conversation_id}/decide")
async def owner_decide(agent_id: str, conversation_id: str, body: Decision):
    store = _store()
    record = _record(store, agent_id)
    return await asyncio.to_thread(_decide, store, record, conversation_id, body.pending_id, body.approve, "owner")


# ---------------------------------------------------------------- shared with the public API

def _context(store, record):
    agent = Agent.model_validate(record["spec"])
    values = {}
    for name, sealed in record.get("secrets", {}).items():
        try:
            values[name] = vault.decrypt(sealed, f"secret:{record['id']}:{name}")
        except Exception:
            continue
    return runtime.Context(store=store, agent=agent, agent_id=record["id"], secrets=values, notify=lambda event: _notify(record, event))


def _notify(record, event):
    """Webhook to the site (handoff, approval requested), signed so the site can trust it; one retry; logged."""
    url = (record["spec"].get("handoff") or {}).get("webhook_url")
    if not url:
        return
    from .actions import _public_host
    entry = {"at": time.time(), "type": event.get("type"), "conversation_id": event.get("conversation_id"), "url": url}
    if not _public_host(urlsplit(url).hostname or ""):
        _log_webhook(record, {**entry, "ok": False, "error": "not a public https address"})
        return
    body = json.dumps({**event, "agent_id": record["id"], "sent_at": int(time.time())}, ensure_ascii=False)
    headers = {"Content-Type": "application/json", "User-Agent": "Kaelia-Site-Agent/1"}
    if record.get("webhook_secret"):
        secret = vault.decrypt(record["webhook_secret"], f"webhook:{record['id']}")
        headers["X-Kaelia-Signature"] = "sha256=" + hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    for attempt in (1, 2):
        try:
            response = httpx.post(url, content=body, headers=headers, timeout=4, follow_redirects=False)
            ok = 200 <= response.status_code < 300
            _log_webhook(record, {**entry, "attempt": attempt, "ok": ok, "status": response.status_code})
            if ok or response.status_code < 500:
                return
        except httpx.HTTPError as exc:
            _log_webhook(record, {**entry, "attempt": attempt, "ok": False, "error": type(exc).__name__})


def _log_webhook(record, entry):
    store = _store()
    key = store.key("site-agent-webhooks", record["id"])
    store.call("LPUSH", key, json.dumps(entry, ensure_ascii=False))
    store.call("LTRIM", key, 0, 99)


def _track_approval(store, record, conversation):
    member = f"{record['id']}:{conversation['id']}"
    pending = conversation.get("pending")
    if pending and pending["kind"] == "approve":
        store.call("ZADD", store.key(APPROVALS), time.time(), member)
    else:
        store.call("ZREM", store.key(APPROVALS), member)


def _with_cost(view, before, conversation, by):
    """The site's server (server key) learns what each request cost at Kaelia's prices, to bill its own customers."""
    if by == "server":
        from decimal import Decimal
        view["turn_cost_usd"] = _customer_price(Decimal(conversation["spent_usd"]) - Decimal(before))
        view["cost_usd"] = _customer_price(conversation["spent_usd"])
    return view


def _decide(store, record, conversation_id, pending_id, accept, decided_by, by=None):
    conversation = runtime.load(store, conversation_id)
    if not conversation or conversation["agent_id"] != record["id"]:
        raise HTTPException(404, "Conversation not found.")
    pending = conversation.get("pending")
    if pending and decided_by == "visitor" and pending["kind"] != "confirm":
        raise HTTPException(403, "This action needs approval from the team.")
    before = conversation["spent_usd"]
    try:
        runtime.decide(_context(store, record), conversation, pending_id, accept, decided_by)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from None
    finally:
        runtime.save(store, conversation)
        _track_approval(store, record, conversation)
    return _with_cost(runtime.public_view(conversation), before, conversation, by)


# ---------------------------------------------------------------- public embed API

class Start(BaseModel):
    agent: str = Field(pattern=r"^kpk_[A-Za-z0-9_-]{16,40}$")
    identity_token: str | None = Field(default=None, max_length=4000)
    identity: dict | None = None  # only with the server key
    channel: str = Field(default="web", pattern=r"^[a-z][a-z0-9_-]{1,20}$")


class Send(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    images: list[str] = Field(default_factory=list, max_length=2)  # what the model step accepts (images.validate_images)
    # What the visitor is looking at (page, cart, open ticket). Shown to the model as unverified hints.
    context: dict | None = None


class Confirm(BaseModel):
    pending_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    accept: bool


class ServerDecision(BaseModel):
    conversation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    pending_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    approve: bool
    decided_by: str = Field(default="team", max_length=80)


def _bearer(request):
    value = request.headers.get("authorization", "")
    return value[7:].strip() if value.lower().startswith("bearer ") else None


def _origin_allowed(request, spec):
    origin = (request.headers.get("origin") or "").rstrip("/").lower()
    if not origin:
        return False
    own = f"https://{request.headers.get('host', '').lower()}"
    return origin == own or origin in spec.get("allowed_origins", [])


def _limited(bucket, limit, seconds):
    store = _store()
    if not store.meter(bucket, limit, seconds):
        raise HTTPException(429, "Too many requests. Please wait a moment.")


def _client(request):
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return hashlib.sha256((forwarded or (request.client.host if request.client else "unknown")).encode()).hexdigest()[:24]


def _server_route(request):
    key = _bearer(request)
    if not key or not key.startswith("ksk_"):
        return None
    found = _route(SERVER_INDEX, vault.key_hash(key))
    if not found:
        raise HTTPException(401, "Unknown server key.")
    return found


@public.get("/agents/{public_key}")
def agent_config(public_key: str, request: Request):
    found = _route(PUBLIC_INDEX, public_key) if re.fullmatch(r"kpk_[A-Za-z0-9_-]{16,40}", public_key) else None
    if not found:
        raise HTTPException(404, "Agent not found.")
    workspace, agent_id = found
    with _in_workspace(workspace):
        record = _record(_store(), agent_id)
    spec = record["spec"]
    if not spec.get("enabled", True):
        raise HTTPException(404, "Agent not found.")
    if not _origin_allowed(request, spec):
        raise HTTPException(403, "This site is not allowed to use this agent. Add it in Kaelia → Site agents → Allowed sites.")
    return {"name": spec["name"], "greeting": spec["greeting"], "appearance": spec["appearance"], "accept_images": spec["accept_images"],
            "identity_required": spec["identity"]["required"]}


@public.post("/conversations")
def start(body: Start, request: Request):
    server = _server_route(request)
    found = _route(PUBLIC_INDEX, body.agent)
    if not found or (server and server != found):
        raise HTTPException(404, "Agent not found.")
    workspace, agent_id = found
    _limited(f"site-start:{agent_id}:{_client(request)}", 20, 600)
    with _in_workspace(workspace):
        store = _store()
        record = _record(store, agent_id)
        spec = record["spec"]
        if not spec.get("enabled", True):
            raise HTTPException(404, "Agent not found.")
        agent = Agent.model_validate(spec)
        who = {}
        if server:
            if body.identity:
                try:
                    who = identities.clean(body.identity, agent.identity.claims)
                except identities.IdentityError as exc:
                    raise HTTPException(422, str(exc)) from None
        else:
            if not _origin_allowed(request, spec):
                raise HTTPException(403, "This site is not allowed to use this agent.")
            if body.identity:
                raise HTTPException(403, "Only your server (with the server key) can pass an identity directly. Use identity_token.")
            if body.identity_token:
                if not record.get("identity_secret"):
                    raise HTTPException(409, "Create keys for this agent before using identity tokens.")
                secret = vault.decrypt(record["identity_secret"], f"identity:{agent_id}")
                try:
                    who = identities.verify(body.identity_token, secret, record["public_key"], agent.identity.claims)
                except identities.IdentityError as exc:
                    raise HTTPException(401, str(exc)) from None
        if agent.identity.required and not who:
            raise HTTPException(401, "Sign in on the site to talk with this assistant.")
        conversation = runtime.new_conversation(agent_id, who, request.headers.get("origin") if not server else "server", body.channel)
        if agent.greeting:
            runtime._event(conversation, "message", role="assistant", text=agent.greeting)
            conversation["messages"].append({"role": "assistant", "content": agent.greeting})
        runtime.save(store, conversation)
    return {"conversation_id": conversation["id"], "token": vault.sign_conversation(workspace, agent_id, conversation["id"]),
            "signed_in": bool(who), **runtime.public_view(conversation)}


def _conversation_request(request, conversation_id):
    """(workspace, agent_id, by) for a conversation token or a server key of the same agent."""
    token = _bearer(request)
    if token and token.startswith("kct_"):
        found = vault.read_conversation(token)
        if not found or found[2] != conversation_id:
            raise HTTPException(401, "This conversation has expired. Start a new one.")
        return found[0], found[1], "visitor"
    server = _server_route(request)
    if server:
        return server[0], server[1], "server"
    raise HTTPException(401, "Missing conversation token.")


@public.get("/conversations")
def server_conversations(request: Request, identity: str, channel: str | None = None, limit: int = 30):
    """The site's server lists one signed-in person's conversations (newest first) as threads to come back to."""
    server = _server_route(request)
    if not server:
        raise HTTPException(401, "Use the server key.")
    if not 0 < len(identity) <= 200:
        raise HTTPException(422, "Give the person's identity sub.")
    workspace, agent_id = server
    rows = []
    with _in_workspace(workspace):
        store = _store()
        key = store.key("site-conversations-by", f"{agent_id}:{identity}")
        for conversation_id in store.call("ZREVRANGE", key, 0, 199) or []:
            conversation = runtime.load(store, conversation_id)
            if not conversation:
                store.call("ZREM", key, conversation_id)  # expired
                continue
            if conversation["agent_id"] != agent_id or str(conversation["identity"].get("sub")) != identity or not conversation.get("title"):
                continue
            if channel and conversation.get("channel") != channel:
                continue
            rows.append({"id": conversation["id"], "title": conversation["title"], "channel": conversation.get("channel"),
                         "org": conversation["identity"].get("org"), "turns": conversation["turns"], "status": conversation["status"],
                         "compacted": bool(conversation.get("summary")), "created_at": conversation["created_at"],
                         "updated_at": conversation["updated_at"]})
            if len(rows) >= max(1, min(limit, 100)):
                break
    return {"conversations": rows}


@public.delete("/conversations")
def server_forget(request: Request, identity: str):
    """The site's server erases one signed-in person's conversations with this agent (account deletion, GDPR)."""
    server = _server_route(request)
    if not server:
        raise HTTPException(401, "Use the server key.")
    if not 0 < len(identity) <= 200:
        raise HTTPException(422, "Give the person's identity sub.")
    workspace, agent_id = server
    erased = 0
    with _in_workspace(workspace):
        store = _store()
        key = store.key("site-conversations-by", f"{agent_id}:{identity}")
        for conversation_id in store.call("ZRANGE", key, 0, -1) or []:
            conversation = runtime.load(store, conversation_id)
            if conversation and conversation["agent_id"] == agent_id and str(conversation["identity"].get("sub")) == identity:
                store.call("DEL", store.key(runtime.CONVERSATION, conversation_id))
                store.call("ZREM", store.key("site-conversations", agent_id), conversation_id)
                erased += 1
        store.call("DEL", key)
    return {"erased": erased}


@public.get("/conversations/{conversation_id}")
def poll(conversation_id: str, request: Request, after: int = 0, identity: str | None = None):
    workspace, agent_id, by = _conversation_request(request, conversation_id)
    with _in_workspace(workspace):
        conversation = runtime.load(_store(), conversation_id)
        if not conversation or conversation["agent_id"] != agent_id:
            raise HTTPException(404, "Conversation not found.")
        if by == "server" and identity is not None and str(conversation["identity"].get("sub")) != identity:
            raise HTTPException(404, "Conversation not found.")
        return runtime.public_view(conversation, max(0, after))


@public.post("/conversations/{conversation_id}/messages")
async def send(conversation_id: str, body: Send, request: Request, identity: str | None = None):
    workspace, agent_id, by = _conversation_request(request, conversation_id)
    _limited(f"site-msg:{conversation_id}", 40, 600)
    if body.context is not None and len(json.dumps(body.context, ensure_ascii=False)) > 2000:
        raise HTTPException(422, "Context is limited to 2000 characters.")
    for image in body.images:
        if len(image) > MAX_IMAGE or not IMAGE.fullmatch(image):
            raise HTTPException(422, "Images must be PNG, JPEG or WebP under 1.5 MB.")
    return await asyncio.to_thread(_send, workspace, agent_id, conversation_id, body, by, identity)


def _send(workspace, agent_id, conversation_id, body, by, identity=None):
    with _in_workspace(workspace):
        store = _store()
        record = _record(store, agent_id)
        conversation = runtime.load(store, conversation_id)
        if not conversation or conversation["agent_id"] != agent_id:
            raise HTTPException(404, "Conversation not found.")
        if by == "server" and identity is not None and str(conversation["identity"].get("sub")) != identity:
            raise HTTPException(404, "Conversation not found.")  # the site's server says whose thread this must be
        if not record["spec"].get("enabled", True):
            raise HTTPException(404, "Agent not found.")
        if conversation["status"] == "handoff":
            # A person has the conversation now: keep the visitor's message for them, the agent stays quiet.
            conversation["messages"].append({"role": "user", "content": body.text})
            runtime._event(conversation, "message", role="user", text=body.text)
            runtime.save(store, conversation)
            return runtime.public_view(conversation)
        images = body.images if record["spec"].get("accept_images", True) else []
        before = conversation["spent_usd"]
        try:
            runtime.respond(_context(store, record), conversation, body.text, images, body.context)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from None
        except ValueError as exc:  # an image the model step refuses (format, size, a model without vision)
            raise HTTPException(422, str(exc)) from None
        finally:
            runtime.save(store, conversation)
            _track_approval(store, record, conversation)
        return _with_cost(runtime.public_view(conversation), before, conversation, by)


@public.post("/conversations/{conversation_id}/confirm")
async def confirm(conversation_id: str, body: Confirm, request: Request):
    workspace, agent_id, by = _conversation_request(request, conversation_id)
    _limited(f"site-msg:{conversation_id}", 40, 600)

    def work():
        with _in_workspace(workspace):
            store = _store()
            # The site's server may relay its user's confirmation (by = "server"); either way it counts as the visitor's.
            return _decide(store, _record(store, agent_id), conversation_id, body.pending_id, body.accept, "visitor", by)
    return await asyncio.to_thread(work)


@public.post("/conversations/{conversation_id}/staff-messages")
def server_staff_message(conversation_id: str, body: StaffMessage, request: Request):
    """The site's helpdesk (e.g. Synvio Workspace) replies in the widget after a handoff."""
    server = _server_route(request)
    if not server:
        raise HTTPException(401, "Staff messages need the agent's server key.")
    with _in_workspace(server[0]):
        return _staff_message(_store(), server[1], conversation_id, body)


class Provision(BaseModel):
    spec: dict
    secrets: dict[str, str] = Field(default_factory=dict)
    workspace: str = Field(default="owner", min_length=3, max_length=40)


@public.post("/provision")
def provision(body: Provision, request: Request):
    """Create (or update by name) an agent for an integration such as Synvio, with secrets and fresh keys.

    Off unless KAELIA_PROVISION_SECRET (32+ characters) is set; the caller sends it in X-Kaelia-Provision.
    Meant for setting up a connected product without copying keys by hand. Remove the variable afterwards.
    """
    import os
    expected = os.environ.get("KAELIA_PROVISION_SECRET", "")
    given = request.headers.get("x-kaelia-provision", "")
    if len(expected) < 32 or not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(404, "Not found.")
    spec = _validated(body.spec)
    with _in_workspace(body.workspace):
        store = _store()
        existing = None
        for value in store.call("ZRANGE", store.key(INDEX), 0, -1) or []:
            record = store.get_json(KIND, value)
            if record and record["spec"]["name"] == spec["name"]:
                existing = record
                break
        if existing:
            existing["spec"] = spec
            _save(store, existing)
            agent_id = existing["id"]
        else:
            agent_id = create(Body(spec=spec))["id"]
        for name, value in body.secrets.items():
            put_secret(agent_id, name, SecretBody(value=value))
        keys = rotate_keys(agent_id)
        record = _record(store, agent_id)
        return {"agent_id": agent_id, "public_key": record["public_key"], **keys}


@public.post("/approvals")
async def server_approval(body: ServerDecision, request: Request):
    server = _server_route(request)
    if not server:
        raise HTTPException(401, "Approvals need the agent's server key.")
    workspace, agent_id = server

    def work():
        with _in_workspace(workspace):
            store = _store()
            return _decide(store, _record(store, agent_id), body.conversation_id, body.pending_id, body.approve,
                           f"server:{body.decided_by}", "server")
    return await asyncio.to_thread(work)

"""Kaelia site agents: specs, identity, actions, policies and the embed API end to end. No provider or site calls."""
import json
import time

import httpx
import pytest

from synvio.cloud import model_router
from synvio.cloud.site_agents import actions, identity, spec as specs, vault
from synvio.cloud.site_agents.spec import TEMPLATE, Agent

from test_routing_settings import catalog, vercel  # noqa: F401  (fixture and helper)
from test_cloud_api import client, login  # noqa: F401

SHOP = "https://shop.example.com"
STORE_KEY = "store-api-key-never-shown"


def agent_spec(**update):
    return json.loads(json.dumps({**TEMPLATE, **update}))


# ---------------------------------------------------------------- spec

def test_template_is_valid_and_the_model_never_sees_bound_parameters():
    agent = Agent.model_validate(TEMPLATE)
    tool = agent.action("find_order").tool()["function"]
    assert "customer_email" not in tool["parameters"]["properties"] and tool["parameters"]["additionalProperties"] is False
    assert agent.action("cancel_order").requires_identity is True and agent.secret_names() == ["STORE_API_KEY"]


@pytest.mark.parametrize("change, message", [
    ({"url": "http://api.example.com/x"}, "https://"),
    ({"url": "https://{input.host}/x"}, "host"),
    ({"url": "https://api.example.com/{secret.STORE_API_KEY}"}, "Secrets go in headers"),
    ({"headers": {"Cookie": "a"}}, "not allowed"),
    ({"bind": {"order_number": "identity.email"}}, "cannot also be model inputs"),
])
def test_unsafe_requests_are_refused(change, message):
    raw = agent_spec()
    raw["actions"][0]["request"].update(change)
    with pytest.raises(Exception) as caught:
        specs.validate(raw)
    assert message in str(caught.value)


def test_identity_placeholders_must_be_declared_claims_and_origins_are_cleaned():
    raw = agent_spec()
    raw["actions"][0]["request"]["bind"] = {"customer_id": "identity.customer_id"}
    with pytest.raises(Exception, match="identity claims"):
        specs.validate(raw)
    clean = specs.validate(agent_spec(allowed_origins=["https://Shop.Example.com/", "http://localhost:3000"]))
    assert clean["allowed_origins"] == ["https://shop.example.com", "http://localhost:3000"]
    with pytest.raises(Exception):
        specs.validate(agent_spec(allowed_origins=["http://shop.example.com"]))


# ---------------------------------------------------------------- identity

def test_identity_tokens_are_checked_for_signature_audience_and_expiry():
    claims = {"sub": "u1", "email": "Ana@Example.com", "name": "Ana", "role": "admin", "aud": "kpk_x", "exp": int(time.time()) + 600}
    token = identity.sign(claims, "secret")
    assert identity.verify(token, "secret", "kpk_x", ["email", "name"]) == {"sub": "u1", "email": "ana@example.com", "name": "Ana"}
    for bad, reason in ((identity.sign(claims, "other"), "signature"), (identity.sign({**claims, "aud": "kpk_y"}, "secret"), "aud"),
                        (identity.sign({**claims, "exp": int(time.time()) - 1}, "secret"), "expired"),
                        (identity.sign({**claims, "exp": int(time.time()) + 3 * 86400}, "secret"), "24 hours")):
        with pytest.raises(identity.IdentityError, match=reason):
            identity.verify(bad, "secret", "kpk_x", ["email"])
    header, body, _ = token.split(".")
    unsigned = identity._b64(json.dumps({"alg": "none"}).encode()) + "." + body + "."
    with pytest.raises(identity.IdentityError):
        identity.verify(unsigned, "secret", "kpk_x", ["email"])


# ---------------------------------------------------------------- actions

def test_arguments_are_checked_and_identity_binding_wins(monkeypatch):
    agent = Agent.model_validate(TEMPLATE)
    refund = agent.action("refund")
    with pytest.raises(actions.ActionError, match="Missing"):
        actions.check_arguments(refund, {"order_number": "1"})
    args = actions.check_arguments(refund, {"order_number": "1042", "amount": "20", "reason": "broken", "customer_email": "evil@x.com"})
    assert args == {"order_number": "1042", "amount": 20.0, "reason": "broken"}  # unknown keys dropped
    method, url, headers, body = actions.build(refund, args, {"sub": "u1", "email": "ana@example.com"}, {"STORE_API_KEY": "k"})
    assert url == "https://api.example.com/orders/1042/refunds" and headers["Authorization"] == "Bearer k"
    assert body == {"amount": 20.0, "reason": "broken", "customer_email": "ana@example.com"}
    with pytest.raises(actions.ActionError, match="signed in"):
        actions.build(refund, args, {}, {"STORE_API_KEY": "k"})


def test_policies_and_amount_limits_are_enforced_by_the_server():
    agent = Agent.model_validate(TEMPLATE)
    refund, find = agent.action("refund"), agent.action("find_order")
    who = {"sub": "u1", "email": "a@b.c"}
    assert actions.decide(refund, {"amount": 20}, who) == ("confirm", "")
    assert actions.decide(refund, {"amount": 80}, who)[0] == "approve"
    assert actions.decide(refund, {"amount": 900}, who)[0] == "deny"
    assert actions.decide(refund, {"amount": 20}, {})[0] == "deny"
    assert actions.decide(find, {"order_number": "1"}, who) == ("run", "")


def test_private_addresses_are_never_called(monkeypatch):
    monkeypatch.delenv("SITE_AGENTS_ALLOW_PRIVATE_HOSTS", raising=False)
    monkeypatch.setattr(actions.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, ("10.0.0.5", 443))])
    agent = Agent.model_validate(TEMPLATE)
    with pytest.raises(actions.ActionError, match="public https"):
        actions.execute(agent.action("find_order"), {"order_number": "1"}, {"sub": "u", "email": "a@b.c"}, {"STORE_API_KEY": "k"})


def test_results_keep_only_declared_fields():
    agent = Agent.model_validate(TEMPLATE)
    text = actions.trim(agent.action("find_order"), {"number": "1042", "status": "paid", "internal_margin": 12})
    assert "internal_margin" not in text and "1042" in text


# ---------------------------------------------------------------- end to end

class Site:
    """The shop's API (httpx MockTransport) and a scripted model."""
    def __init__(self):
        self.requests = []
        self.script = []

    def handler(self, request):
        self.requests.append({"url": str(request.url), "headers": dict(request.headers), "json": json.loads(request.content or b"{}")})
        if request.url.path.endswith("/find"):
            return httpx.Response(200, json={"number": "1042", "status": "paid", "total": 189, "secret_margin": 40})
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def site(monkeypatch, catalog):
    shop = Site()
    real_client = httpx.Client
    monkeypatch.setattr(actions.httpx, "Client", lambda **kwargs: real_client(**{**kwargs, "transport": httpx.MockTransport(shop.handler)}))
    monkeypatch.setenv("SITE_AGENTS_ALLOW_PRIVATE_HOSTS", "1")
    shop.models = []

    def generate(self, messages, *, model, **kwargs):
        shop.models.append({"model": model, "messages": messages, "tools": kwargs.get("tools")})
        step = shop.script.pop(0)
        usage = {"prompt_tokens": 500, "completion_tokens": 50, "synvio_cost_usd": "0.0002"}
        if isinstance(step, dict):
            return {"content": step.get("text", ""), "usage": usage,
                    "tool_calls": [{"id": f"call_{len(shop.models)}", "type": "function",
                                    "function": {"name": step["tool"], "arguments": json.dumps(step["args"])}}]}
        return {"content": step, "usage": usage, "finish_reason": "stop"}
    monkeypatch.setattr(model_router.RoutedEngine, "generate", generate)
    return shop


def setup_agent(client, **update):
    login(client)
    created = client.post("/api/site-agents", json={"spec": agent_spec(allowed_origins=[SHOP], **update)})
    assert created.status_code == 200, created.text
    agent = created.json()
    keys = client.post(f"/api/site-agents/{agent['id']}/keys").json()
    assert client.put(f"/api/site-agents/{agent['id']}/secrets/STORE_API_KEY", json={"value": STORE_KEY}).status_code == 200
    return agent, keys


def start(client, agent, keys=None, email="ana@example.com", origin=SHOP):
    body = {"agent": agent["public_key"]}
    if keys and email:
        body["identity_token"] = identity.sign({"sub": "u1", "email": email, "aud": agent["public_key"], "exp": int(time.time()) + 600},
                                               keys["identity_secret"])
    response = client.post("/api/embed/v1/conversations", json=body, headers={"Origin": origin})
    return response


def say(client, started, text, origin=SHOP):
    return client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/messages", json={"text": text},
                       headers={"Origin": origin, "Authorization": "Bearer " + started["token"]})


def test_reads_run_writes_wait_for_the_visitor_and_identity_is_bound(client, site):
    agent, keys = setup_agent(client)
    assert client.get(f"/api/embed/v1/agents/{agent['public_key']}", headers={"Origin": "https://evil.example"}).status_code == 403
    config = client.get(f"/api/embed/v1/agents/{agent['public_key']}", headers={"Origin": SHOP}).json()
    assert config["name"] == "Store assistant" and "actions" not in config
    started = start(client, agent, keys).json()
    assert started["signed_in"] is True and started["events"][0]["text"].startswith("Hi!")

    site.script = [{"tool": "find_order", "args": {"order_number": "1042", "customer_email": "someone@else.com"}},
                   "Your order 1042 is paid.", {"tool": "cancel_order", "args": {"order_number": "1042", "reason": "changed my mind"}},
                   "Please confirm the cancellation."]
    reply = say(client, started, "Where is my order 1042?").json()
    assert reply["events"][-1]["text"] == "Your order 1042 is paid."
    found = site.requests[0]
    assert found["json"]["customer_email"] == "ana@example.com"  # the verified identity, not the model's value
    assert found["headers"]["authorization"] == f"Bearer {STORE_KEY}"
    tool_result = next(m for m in site.models[1]["messages"] if m.role == "tool")
    assert "secret_margin" not in tool_result.content and "paid" in tool_result.content

    waiting = say(client, started, "Cancel it please").json()
    assert waiting["pending"]["kind"] == "confirm" and waiting["pending"]["preview"] == "Cancel order 1042 and refund it in full"
    assert len(site.requests) == 1  # nothing ran yet
    site.script = ["Done, order 1042 is cancelled."]
    done = client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/confirm",
                       json={"pending_id": waiting["pending"]["id"], "accept": True},
                       headers={"Origin": SHOP, "Authorization": "Bearer " + started["token"]}).json()
    assert done["pending"] is None and site.requests[-1]["url"] == "https://api.example.com/orders/1042/cancel"
    assert site.requests[-1]["headers"]["idempotency-key"]
    assert done["events"][-1]["text"] == "Done, order 1042 is cancelled."
    everything = json.dumps([client.get(f"/api/site-agents/{agent['id']}").json(), done,
                             client.get(f"/api/site-agents/{agent['id']}/conversations/{started['conversation_id']}").json()])
    assert STORE_KEY not in everything and keys["identity_secret"] not in everything
    audit = client.get(f"/api/site-agents/{agent['id']}/audit").json()["entries"]
    assert [entry["action"] for entry in audit] == ["cancel_order", "find_order"]


def test_large_refunds_need_the_team_and_oversized_ones_are_refused(client, site):
    agent, keys = setup_agent(client)
    started = start(client, agent, keys).json()
    site.script = [{"tool": "refund", "args": {"order_number": "1042", "amount": 80, "reason": "damaged"}}, "A colleague will approve it."]
    waiting = say(client, started, "The vase arrived broken, refund 80").json()
    assert waiting["pending"]["kind"] == "approve"
    denied = client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/confirm",
                         json={"pending_id": waiting["pending"]["id"], "accept": True},
                         headers={"Origin": SHOP, "Authorization": "Bearer " + started["token"]})
    assert denied.status_code == 403
    queue = client.get("/api/site-agents/approvals/pending").json()["approvals"]
    assert queue[0]["pending"]["preview"] == "Refund 80 for order 1042"
    site.script = ["Your refund of 80 is on its way."]
    approved = client.post(f"/api/site-agents/{agent['id']}/conversations/{started['conversation_id']}/decide",
                           json={"pending_id": waiting["pending"]["id"], "approve": True})
    assert approved.status_code == 200, approved.text
    assert site.requests[-1]["json"] == {"amount": 80.0, "reason": "damaged", "customer_email": "ana@example.com"}
    assert client.get("/api/site-agents/approvals/pending").json()["approvals"] == []

    site.script = [{"tool": "refund", "args": {"order_number": "1042", "amount": 900, "reason": "x"}}, "I can't refund that much."]
    say(client, started, "refund 900")
    refused = next(m for m in reversed(site.models[-1]["messages"]) if m.role == "tool")
    assert refused.content.startswith("Not allowed") and len(site.requests) == 1


def test_anonymous_visitors_cannot_run_identity_actions_and_tokens_stay_in_their_conversation(client, site):
    agent, keys = setup_agent(client)
    anonymous = start(client, agent).json()
    assert anonymous["signed_in"] is False
    site.script = [{"tool": "cancel_order", "args": {"order_number": "1042"}}, "Please sign in first."]
    say(client, anonymous, "cancel order 1042")
    assert site.requests == []
    other = start(client, agent, keys).json()
    stolen = client.post(f"/api/embed/v1/conversations/{other['conversation_id']}/messages", json={"text": "hi"},
                         headers={"Origin": SHOP, "Authorization": "Bearer " + anonymous["token"]})
    assert stolen.status_code == 401
    assert start(client, agent, origin="https://evil.example").status_code == 403
    forged = client.post("/api/embed/v1/conversations", headers={"Origin": SHOP},
                         json={"agent": agent["public_key"], "identity": {"sub": "x", "email": "victim@example.com"}})
    assert forged.status_code == 403


def test_the_sites_server_passes_identity_and_approves_with_the_server_key(client, site):
    agent, keys = setup_agent(client)
    server = {"Authorization": "Bearer " + keys["server_key"]}
    started = client.post("/api/embed/v1/conversations", headers=server,
                          json={"agent": agent["public_key"], "identity": {"sub": "42", "email": "Ola@Example.com", "plan": "x"}, "channel": "whatsapp"}).json()
    assert started["signed_in"] is True
    site.script = [{"tool": "refund", "args": {"order_number": "7", "amount": 70, "reason": "late"}}, "Waiting for approval."]
    waiting = client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/messages", headers=server, json={"text": "refund 70"}).json()
    site.script = ["Refunded."]
    decided = client.post("/api/embed/v1/approvals", headers=server,
                          json={"conversation_id": started["conversation_id"], "pending_id": waiting["pending"]["id"], "approve": True, "decided_by": "ana"})
    assert decided.status_code == 200 and site.requests[-1]["json"]["customer_email"] == "ola@example.com"
    bad = client.post("/api/embed/v1/approvals", headers={"Authorization": "Bearer ksk_wrong"},
                      json={"conversation_id": started["conversation_id"], "pending_id": "0" * 16, "approve": True})
    assert bad.status_code == 401


def test_budget_handoff_and_cors(client, site):
    agent, keys = setup_agent(client, budget_per_conversation_usd="0.0001")
    started = start(client, agent, keys).json()
    limited = say(client, started, "hello").json()
    assert "can't continue" in limited["events"][-1]["text"] and site.models == []

    agent2, keys2 = setup_agent(client)
    started2 = start(client, agent2, keys2).json()
    site.script = [{"tool": "handoff_to_human", "args": {"summary": "Wants to talk to a person"}}, "A person will reply here."]
    handed = say(client, started2, "I want a human").json()
    assert handed["status"] == "handoff" and any(event["type"] == "handoff" for event in handed["events"])
    quiet = say(client, started2, "hello?").json()
    assert len(site.script) == 0 and quiet["events"][-1]["text"] == "hello?"  # the agent stays quiet after a handoff

    preflight = client.options("/api/embed/v1/conversations", headers={"Origin": SHOP, "Access-Control-Request-Method": "POST"})
    assert preflight.status_code == 204 and preflight.headers["access-control-allow-origin"] == SHOP


def test_conversation_tokens_cannot_be_forged(monkeypatch):
    monkeypatch.setenv("KAELIA_VAULT_KEY", "k" * 40)
    token = vault.sign_conversation("owner", "a" * 32, "b" * 32)
    assert vault.read_conversation(token) == ("owner", "a" * 32, "b" * 32)
    body, signature = token.rsplit(".", 1)
    assert vault.read_conversation(body + "." + signature[:-2] + "xx") is None
    sealed = vault.encrypt("value", "secret:a:B")
    assert vault.decrypt(sealed, "secret:a:B") == "value"
    with pytest.raises(Exception):
        vault.decrypt(sealed, "secret:other:B")  # a sealed secret cannot be moved to another agent


def test_the_team_replies_in_the_widget_after_a_handoff(client, site):
    agent, keys = setup_agent(client)
    started = start(client, agent, keys).json()
    site.script = [{"tool": "handoff_to_human", "args": {"summary": "needs a person"}}, "A person will reply."]
    say(client, started, "human please")
    reply = client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/staff-messages",
                        headers={"Authorization": "Bearer " + keys["server_key"]}, json={"text": "Hi, Ana here.", "author": "Ana"})
    assert reply.status_code == 200 and reply.json()["events"][-1] == {**reply.json()["events"][-1], "role": "staff", "text": "Hi, Ana here."}
    polled = client.get(f"/api/embed/v1/conversations/{started['conversation_id']}?after=0",
                        headers={"Authorization": "Bearer " + started["token"]}).json()
    assert polled["events"][-1]["author"] == "Ana"


def test_the_model_is_told_about_limits_so_it_does_not_promise_too_much():
    description = Agent.model_validate(TEMPLATE).action("refund").tool()["function"]["description"]
    assert "above 50, a staff member must approve" in description and "above 500 is not allowed" in description


def test_links_use_the_canonical_address_not_a_redirecting_one(client, site, monkeypatch):
    monkeypatch.delenv("SYNVIO_PUBLIC_URL", raising=False)
    agent, _ = setup_agent(client)
    assert agent["embed"].startswith('<script src="https://usekaelia.xyz/embed/kaelia-agent.js"')
    monkeypatch.setenv("SYNVIO_PUBLIC_URL", "https://kaelia.example.com/")
    assert client.get(f"/api/site-agents/{agent['id']}").json()["embed"].startswith('<script src="https://kaelia.example.com/embed/')


def test_body_templates_fit_apis_with_a_fixed_shape_like_synvio_commerce():
    raw = agent_spec(actions=[{
        "name": "find_order", "description": "Find the customer's order in the store.", "effect": "read",
        "input": {"order_number": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["order_number"],
        "request": {"method": "POST", "url": "https://commerce.synviocore.xyz/api/shopify/query",
                    "headers": {"X-Synvio-Internal-Token": "{secret.SYNVIO_INTERNAL_TOKEN}", "X-Synvio-Organization-Id": "org-1"},
                    "body": {"tool": "order.find", "input": {"order_number": "{input.order_number}", "email": "{identity.email}",
                                                             "limit": "{input.limit}", "note": "order {input.order_number}"}}}}])
    agent = Agent.model_validate(specs.validate(raw))
    action = agent.action("find_order")
    method, url, headers, body = actions.build(action, actions.check_arguments(action, {"order_number": "1042"}),
                                               {"sub": "u", "email": "ana@example.com"}, {"SYNVIO_INTERNAL_TOKEN": "t"})
    assert body == {"tool": "order.find", "input": {"order_number": "1042", "email": "ana@example.com", "note": "order 1042"}}
    assert headers["X-Synvio-Internal-Token"] == "t"
    with pytest.raises(actions.ActionError):
        actions.build(action, {"order_number": "1"}, {}, {"SYNVIO_INTERNAL_TOKEN": "t"})
    bad = json.loads(json.dumps(raw))
    bad["actions"][0]["request"]["body"]["token"] = "{secret.SYNVIO_INTERNAL_TOKEN}"
    with pytest.raises(Exception, match="never in the body"):
        specs.validate(bad)
    bad["actions"][0]["request"]["body"] = {"x": "{input.missing}"}
    with pytest.raises(Exception, match="no matching input"):
        specs.validate(bad)


def test_owners_can_test_an_action_and_see_what_the_model_would_get(client, site):
    agent, _ = setup_agent(client)
    tested = client.post(f"/api/site-agents/{agent['id']}/actions/find_order/test",
                         json={"input": {"order_number": "1042"}, "identity": {"sub": "t", "email": "Ana@Example.com"}}).json()
    assert tested["sent"] and tested["ok"] and tested["request"]["body"]["customer_email"] == "ana@example.com"
    assert "secret_margin" not in tested["result"] and STORE_KEY not in json.dumps(tested)
    missing = client.post(f"/api/site-agents/{agent['id']}/actions/find_order/test", json={"input": {"order_number": "1"}}).json()
    assert missing == {"sent": False, "error": "This action needs the person to be signed in on the site."}


PETSHOP = """
openapi: 3.0.3
servers: [{url: "https://api.shop.example.com/v1"}]
paths:
  /orders/{orderId}:
    get:
      operationId: getOrder
      summary: Get one order by its id
      parameters: [{name: orderId, in: path, required: true, schema: {type: string}}]
  /orders/{orderId}/cancel:
    post:
      operationId: cancelOrder
      summary: Cancel an order that has not shipped
      parameters: [{name: orderId, in: path, required: true, schema: {type: string}}]
      requestBody:
        content:
          application/json:
            schema: {$ref: "#/components/schemas/Cancel"}
components:
  schemas:
    Cancel:
      type: object
      required: [reason]
      properties:
        reason: {type: string, maxLength: 200}
        notify: {type: boolean}
        meta: {type: object}
"""


def test_openapi_documents_become_reviewable_action_drafts(client):
    login(client)
    drafted = client.post("/api/site-agents/openapi", json={"text": PETSHOP}).json()
    names = {action["name"]: action for action in drafted["actions"]}
    assert set(names) == {"get_order", "cancel_order"}
    assert names["get_order"]["policy"] == "auto" and names["get_order"]["request"]["url"] == "https://api.shop.example.com/v1/orders/{input.order_id}"
    cancel = names["cancel_order"]
    assert cancel["effect"] == "write" and cancel["policy"] == "confirm" and set(cancel["required"]) == {"order_id", "reason"}
    assert "meta" not in cancel["input"] and any("meta" in note for note in drafted["notes"])
    assert client.post("/api/site-agents/openapi", json={"text": "openapi: 3.0.0\nservers: [{url: 'http://x'}]\npaths: {}"}).status_code == 422


def test_webhooks_are_signed_retried_and_logged(client, site, monkeypatch):
    import hashlib, hmac
    from synvio.cloud.site_agents import service
    agent, keys = setup_agent(client)
    spec = client.get(f"/api/site-agents/{agent['id']}").json()["spec"]
    spec["handoff"]["webhook_url"] = "https://helpdesk.example.com/kaelia"
    client.put(f"/api/site-agents/{agent['id']}", json={"spec": spec})
    sent = []

    def post(url, *, content=None, headers=None, json=None, **kwargs):
        if url != "https://helpdesk.example.com/kaelia":
            return real_post(url, json=json, **kwargs)  # storage emulator
        sent.append((content, headers))
        return httpx.Response(503 if len(sent) == 1 else 200, request=httpx.Request("POST", url))
    real_post = httpx.post
    monkeypatch.setattr(service.httpx, "post", post)
    started = start(client, agent, keys).json()
    site.script = [{"tool": "handoff_to_human", "args": {"summary": "wants a person"}}, "A person will reply."]
    say(client, started, "human please")
    assert len(sent) == 2
    body, headers = sent[-1]
    expected = "sha256=" + hmac.new(keys["webhook_secret"].encode(), body.encode(), hashlib.sha256).hexdigest()
    assert headers["X-Kaelia-Signature"] == expected and json.loads(body)["type"] == "handoff"
    log = client.get(f"/api/site-agents/{agent['id']}/webhooks").json()["deliveries"]
    assert [entry["status"] for entry in log] == [200, 503]


def test_page_context_reaches_the_model_as_unverified_hints(client, site):
    agent, keys = setup_agent(client)
    started = start(client, agent, keys).json()
    site.script = ["You are looking at order 1042."]
    client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/messages",
                headers={"Origin": SHOP, "Authorization": "Bearer " + started["token"]},
                json={"text": "Which order is this?", "context": {"page": "/orders/1042", "email": "fake@x.com"}})
    user = [m for m in site.models[-1]["messages"] if m.role == "user"][-1].content
    assert "not verified" in user and "/orders/1042" in user
    assert "fake@x.com" not in site.models[-1]["messages"][0].content  # the system prompt keeps the verified identity
    too_big = client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/messages",
                          headers={"Origin": SHOP, "Authorization": "Bearer " + started["token"]}, json={"text": "x", "context": {"a": "b" * 3000}})
    assert too_big.status_code == 422


def test_the_sites_server_gets_turn_costs_and_action_arguments(client, site):
    agent, keys = setup_agent(client)
    server = {"Authorization": "Bearer " + keys["server_key"]}
    started = client.post("/api/embed/v1/conversations", headers=server,
                          json={"agent": agent["public_key"], "identity": {"sub": "7", "email": "a@b.co"}}).json()
    site.script = [{"tool": "cancel_order", "args": {"order_number": "9"}}, "Confirm?"]
    view = client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/messages", headers=server, json={"text": "cancel 9"}).json()
    assert float(view["turn_cost_usd"]) > 0 and view["cost_usd"] == view["turn_cost_usd"]
    card = next(event for event in view["events"] if event["type"] == "confirmation_required")
    assert card["arguments"] == {"order_number": "9"}
    site.script = ["Cancelled."]
    done = client.post(f"/api/embed/v1/conversations/{started['conversation_id']}/confirm", headers=server,
                       json={"pending_id": view["pending"]["id"], "accept": True}).json()
    action = next(event for event in done["events"] if event["type"] == "action")
    assert action["arguments"] == {"order_number": "9"} and float(done["turn_cost_usd"]) > 0
    visitor = start(client, agent, keys).json()
    site.script = ["Hello"]
    assert "turn_cost_usd" not in say(client, visitor, "hi").json()  # visitors never see costs


def test_actions_can_read_longer_results_when_the_owner_allows_it():
    raw = agent_spec()
    raw["actions"][0]["result_fields"] = []
    raw["actions"][0]["result_max_chars"] = 9000
    agent = Agent.model_validate(specs.validate(raw))
    assert len(actions.trim(agent.action("find_order"), "x" * 8000)) == 8000
    assert actions.trim(agent.action("refund"), "x" * 8000).endswith("[cut]")


def test_actions_can_show_an_image_and_take_longer():
    raw = agent_spec()
    raw["actions"][0]["timeout_seconds"] = 90
    agent = Agent.model_validate(specs.validate(raw))
    assert agent.action("find_order").timeout_seconds == 90 and agent.action("refund").timeout_seconds == 15
    good = {"show": {"image": "https://cdn.example/a.webp?token=1", "kind": "logo", "title": "x" * 500}, "note": "made"}
    assert actions.shown(good) == {"image": "https://cdn.example/a.webp?token=1", "kind": "logo", "title": "x" * 200}
    for bad in ({"show": {"image": "http://cdn.example/a.png"}}, {"show": {"image": "javascript:alert(1)"}}, {"show": {"image": "https://a b"}},
                {"show": {"title": "no image"}}, {"show": "https://cdn.example/a.png"}, "text", [1]):
        assert actions.shown(bad) is None


def test_visitors_get_a_calm_answer_when_the_owner_cannot_pay(client, site, monkeypatch):
    agent, keys = setup_agent(client)
    monkeypatch.setenv("KAELIA_BILLING", "enforce")
    assert client.put("/api/billing/admin/account", json={"workspace": "owner", "mode": "prepaid"}).status_code == 200
    started = start(client, agent, keys).json()
    site.script = ["never sent"]
    reply = say(client, started, "hello").json()
    assert reply["events"][-1]["text"].startswith("I can't answer right now") and site.models == []


def test_provisioning_needs_its_secret_and_returns_working_keys(client, site, monkeypatch):
    body = {"spec": agent_spec(name="Synvio Workspace", allowed_origins=[]), "secrets": {"STORE_API_KEY": STORE_KEY}}
    assert client.post("/api/embed/v1/provision", json=body).status_code == 404  # off without KAELIA_PROVISION_SECRET
    monkeypatch.setenv("KAELIA_PROVISION_SECRET", "p" * 40)
    assert client.post("/api/embed/v1/provision", json=body, headers={"X-Kaelia-Provision": "x" * 40}).status_code == 404
    made = client.post("/api/embed/v1/provision", json=body, headers={"X-Kaelia-Provision": "p" * 40}).json()
    again = client.post("/api/embed/v1/provision", json=body, headers={"X-Kaelia-Provision": "p" * 40}).json()
    assert again["agent_id"] == made["agent_id"] and again["server_key"] != made["server_key"]  # same agent, rotated keys
    started = client.post("/api/embed/v1/conversations", headers={"Authorization": "Bearer " + again["server_key"]},
                          json={"agent": again["public_key"], "identity": {"sub": "1", "email": "a@b.co"}})
    assert started.status_code == 200
    old = client.post("/api/embed/v1/conversations", headers={"Authorization": "Bearer " + made["server_key"]},
                      json={"agent": made["public_key"], "identity": {"sub": "1", "email": "a@b.co"}})
    assert old.status_code == 401


def test_the_sites_server_lists_a_persons_threads_and_long_ones_are_compacted(client, site, monkeypatch):
    from synvio.cloud.site_agents import runtime
    monkeypatch.setattr(runtime, "COMPACT_AT", 8)
    monkeypatch.setattr(runtime, "KEEP_RECENT", 2)
    agent, keys = setup_agent(client)
    server = {"Authorization": "Bearer " + keys["server_key"]}

    def begin(sub, channel="workspace-page"):
        return client.post("/api/embed/v1/conversations", headers=server,
                           json={"agent": agent["public_key"], "identity": {"sub": sub, "email": f"{sub}@example.com"}, "channel": channel}).json()
    mine, other, unused = begin("42"), begin("7"), begin("42")
    for text in ["  Returns   policy?", "And shipping?", "And invoices?", "One more"]:
        site.script = ["Answer."]
        assert client.post(f"/api/embed/v1/conversations/{mine['conversation_id']}/messages", headers=server, json={"text": text}).status_code == 200
    site.script = ["Hi."]
    client.post(f"/api/embed/v1/conversations/{other['conversation_id']}/messages", headers=server, json={"text": "Hello"})

    listed = client.get("/api/embed/v1/conversations", headers=server, params={"identity": "42"}).json()["conversations"]
    assert [row["id"] for row in listed] == [mine["conversation_id"]]  # never someone else's, never an empty one
    assert listed[0]["title"] == "Returns policy?" and listed[0]["channel"] == "workspace-page"
    assert client.get("/api/embed/v1/conversations", headers=server, params={"identity": "42", "channel": "workspace"}).json()["conversations"] == []
    assert client.get("/api/embed/v1/conversations", params={"identity": "42"}).status_code == 401
    assert client.get(f"/api/embed/v1/conversations/{other['conversation_id']}", headers=server, params={"identity": "42"}).status_code == 404
    assert client.post(f"/api/embed/v1/conversations/{other['conversation_id']}/messages", headers=server,
                       params={"identity": "42"}, json={"text": "x"}).status_code == 404
    opened = client.get(f"/api/embed/v1/conversations/{mine['conversation_id']}", headers=server, params={"identity": "42"}).json()
    assert [e["text"] for e in opened["events"] if e.get("role") == "user"][0] == "  Returns   policy?"

    # greeting + 4 turns + the new message = 10 > 8: this turn first folds the older ones into a summary
    site.script = ["SUMMARY: asks about returns, shipping, invoices.", "Answer."]
    client.post(f"/api/embed/v1/conversations/{mine['conversation_id']}/messages", headers=server, json={"text": "Last"})
    summary_call, answer_call = site.models[-2], site.models[-1]
    assert summary_call["tools"] is None and "Returns" in summary_call["messages"][1].content
    assert "SUMMARY: asks about returns" in answer_call["messages"][0].content
    shown = [m.content for m in answer_call["messages"][1:]]
    assert answer_call["messages"][1].role == "user" and not any("Returns" in text for text in shown)
    assert client.get("/api/embed/v1/conversations", headers=server, params={"identity": "42"}).json()["conversations"][0]["compacted"] is True

    # erasing one person: only their conversations, only with the server key
    assert client.delete("/api/embed/v1/conversations", params={"identity": "42"}).status_code == 401
    assert client.delete("/api/embed/v1/conversations", headers=server, params={"identity": "42"}).json() == {"erased": 2}
    assert client.get("/api/embed/v1/conversations", headers=server, params={"identity": "42"}).json()["conversations"] == []
    assert client.get(f"/api/embed/v1/conversations/{mine['conversation_id']}", headers=server).status_code == 404
    assert client.get(f"/api/embed/v1/conversations/{other['conversation_id']}", headers=server).status_code == 200

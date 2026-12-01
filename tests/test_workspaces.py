"""Workspace isolation: two invited people never see or change each other's data.

Supabase and Redis are emulated locally; no provider is called.
"""
import fakeredis
import httpx
import pytest
from fastapi.testclient import TestClient

from synvio.cloud import app as cloud
from synvio.cloud import store as store_module
from synvio.cloud.store import OWNER, PUBLIC, Store, WorkspaceRequired, reset_workspace, use_workspace

ORIGIN = "https://agents.example.test"
PEOPLE = {
    "owner-token": {"id": "0f0e0d0c-0000-4000-8000-000000000001", "email": "owner@example.test"},
    "guest-token": {"id": "1a2b3c4d-0000-4000-8000-000000000002", "email": "guest@example.test"},
    "third-token": {"id": "9e8d7c6b-0000-4000-8000-000000000003", "email": "third@example.test"},
}


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setenv("SYNVIO_AUTH_PROVIDER", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://auth.example.test")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    monkeypatch.setenv("SYNVIO_ALLOWED_EMAILS", "owner@example.test,guest@example.test,third@example.test")
    monkeypatch.setenv("SYNVIO_OWNER_EMAIL", "owner@example.test")
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://redis.example.test")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test-redis-token")
    monkeypatch.setenv("SYNVIO_ENABLE_TASKS", "1")
    monkeypatch.setenv("SYNVIO_SANDBOX_SNAPSHOT", "test-snapshot")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-never-sent")
    monkeypatch.delenv("SYNVIO_CLOUD_DEV", raising=False)
    redis = fakeredis.FakeRedis(decode_responses=True)

    def redis_post(url, *, json, **kwargs):
        assert url == "https://redis.example.test"
        return httpx.Response(200, json={"result": redis.execute_command(*json)}, request=httpx.Request("POST", url))

    def supabase(method, url, **kwargs):
        token = kwargs["headers"].get("Authorization", "").removeprefix("Bearer ")
        person = PEOPLE.get(token)
        if not url.endswith("/user") or not person:
            return httpx.Response(401, json={})
        return httpx.Response(200, json={**person, "email_confirmed_at": "2026-01-01", "is_anonymous": False})

    monkeypatch.setattr(httpx, "post", redis_post)
    monkeypatch.setattr(httpx, "request", supabase)
    clients = {}
    for name in ("owner", "guest", "third"):
        client = TestClient(cloud.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        client.cookies.set("__Host-synvio", f"{name}-token")
        clients[name] = client
    clients["anonymous"] = TestClient(cloud.app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    clients["redis"] = redis
    yield clients
    for name in ("owner", "guest", "third", "anonymous"):
        clients[name].close()


def say(client, text="hello"):
    reply = client.post("/api/assistant", json={"request_id": __import__("uuid").uuid4().hex, "message": text})
    assert reply.status_code == 200, reply.text
    return reply.json()["conversation_id"]


def conversation_ids(client):
    reply = client.get("/api/conversations")
    assert reply.status_code == 200, reply.text
    return {item["id"] for item in reply.json()["items"]}


def test_conversations_are_private_to_each_workspace(world):
    mine, theirs = say(world["owner"]), say(world["guest"])
    assert conversation_ids(world["owner"]) == {mine}
    assert conversation_ids(world["guest"]) == {theirs}
    assert conversation_ids(world["third"]) == set()
    assert world["guest"].get(f"/api/conversations/{mine}").status_code == 404
    assert world["owner"].get(f"/api/conversations/{theirs}").status_code == 404
    # Writing into someone else's conversation id creates nothing there.
    world["guest"].post("/api/assistant", json={"request_id": "a" * 32, "conversation_id": mine, "message": "hello"})
    owner_view = world["owner"].get(f"/api/conversations/{mine}").json()
    assert len(owner_view["messages"]) == 2


def test_the_owner_keeps_the_original_keys_and_guests_are_namespaced(world):
    mine, theirs = say(world["owner"]), say(world["guest"])
    keys = set(world["redis"].keys("*conversation:*"))
    assert f"synvio:v1:conversation:{mine}" in keys
    assert f"synvio:v1:ws:u1a2b3c4d000040008000000000000002:conversation:{theirs}" in keys
    assert not any(theirs in key and ":ws:" not in key for key in keys)


def test_routing_settings_do_not_leak_between_workspaces(world):
    before = world["owner"].get("/api/routing").json()
    current = world["guest"].get("/api/routing").json()["settings"]
    changed = world["guest"].put("/api/routing", json={**current, "budgets": {**current["budgets"], "chat": 0.01}})
    assert changed.status_code == 200, changed.text
    assert world["guest"].get("/api/routing").json()["settings"]["budgets"]["chat"] in (0.01, "0.01")
    assert world["owner"].get("/api/routing").json() == before


def test_platform_maintenance_is_owner_only(world):
    assert world["guest"].post("/api/setup/sandbox").status_code == 403
    assert world["guest"].post("/api/browser/prepare").status_code == 403
    assert world["guest"].post("/api/codex/environment/prepare").status_code == 403
    assert world["guest"].post("/api/evals", json={}).status_code == 403


def test_requests_without_a_session_reach_no_workspace_data(world):
    assert world["anonymous"].get("/api/conversations").status_code == 401
    token = use_workspace(PUBLIC)
    try:
        with pytest.raises(WorkspaceRequired):
            Store().key("conversation", "x")
        assert Store().key("quota", "login:x") == "synvio:v1:quota:login:x"  # rate limits are global
    finally:
        reset_workspace(token)


def test_two_invited_people_without_a_named_owner_cannot_sign_in(world, monkeypatch):
    monkeypatch.delenv("SYNVIO_OWNER_EMAIL")
    assert world["anonymous"].get("/api/session").json()["configured"] is False
    assert world["guest"].get("/api/conversations").status_code == 503


def test_workspace_names_are_validated():
    for bad in ("", "u", "u../x", "admin", "u" + "a" * 40):
        with pytest.raises(ValueError):
            use_workspace(bad)
    reset_workspace(use_workspace("u" + "a" * 32))
    reset_workspace(use_workspace(OWNER))


def test_codex_tasks_call_back_into_their_own_workspace(world):
    from synvio.cloud import codex_proxy
    token = use_workspace("u1a2b3c4d000040008000000000000002")
    try:
        store = Store()
        store.fields("b" * 32, status="queued")
        codex_proxy.provision(store, {"id": "b" * 32})
    finally:
        reset_workspace(token)
    assert world["redis"].get("synvio:v1:task-workspace:" + "b" * 32) == '"u1a2b3c4d000040008000000000000002"'
    # A wrong credential is refused inside the task's workspace, not looked up in the owner's.
    reply = world["anonymous"].post(f"/api/codex-proxy/{'b' * 32}/responses", headers={"Authorization": "Bearer wrong"}, json={})
    assert reply.status_code == 403
    assert store_module.current_workspace() is None


def test_the_owners_github_app_is_not_lent_to_other_workspaces(world, monkeypatch):
    for key in ("SYNVIO_GITHUB_APP_ID", "SYNVIO_GITHUB_PRIVATE_KEY", "SYNVIO_GITHUB_INSTALLATION_ID"):
        monkeypatch.setenv(key, "1")
    import asyncio
    from fastapi import HTTPException
    from synvio.cloud import github
    token = use_workspace("u1a2b3c4d000040008000000000000002")
    try:
        with pytest.raises(HTTPException) as refused:
            asyncio.run(github.installation_token())
        assert refused.value.status_code == 403
    finally:
        reset_workspace(token)


def test_tasks_and_costs_are_private(world):
    created = world["guest"].post("/api/tasks", json={"task": "Build a page", "runtime": "web"})
    assert created.status_code in (200, 201, 202), created.text
    task_id = created.json()["id"]
    assert world["owner"].get(f"/api/tasks/{task_id}").status_code == 404
    assert task_id not in {item["id"] for item in world["owner"].get("/api/tasks").json().get("items", [])}
    assert world["guest"].get(f"/api/tasks/{task_id}").status_code == 200


def test_projects_are_private(world):
    world["guest"].post("/api/tasks", json={"task": "Build a page", "runtime": "web"})
    owner = world["owner"].get("/api/projects").json()
    assert "Build a page" not in str(owner)


def test_daily_spending_is_counted_per_workspace_in_customer_prices(world):
    from decimal import Decimal
    from synvio.cloud import spend
    guest = use_workspace("u1a2b3c4d000040008000000000000002")
    try:
        spend.record(Decimal("1"), category="video")
        assert spend.today() == Decimal("1.5")
    finally:
        reset_workspace(guest)
    owner = use_workspace(OWNER)
    try:
        assert spend.today() == 0
    finally:
        reset_workspace(owner)

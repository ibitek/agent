"""Agent policy: browser levels, domains, never-typed data, approvals, run limits and context. No real VM or model."""
import asyncio

import pytest
from fastapi import HTTPException

from synvio.cloud import agent_policy
from synvio.cloud import browser_sessions as browser
from synvio.cloud.agent import loop as agent_loop
from synvio.cloud.agent_policy import PolicyBlocked, check_browser_action, normalise, sensitive
from synvio.cloud.metering import MeteredEngine
from synvio.cloud.store import Store

from test_browser_sessions import ID, remote, seed  # noqa: F401
from test_cloud_api import client, login  # noqa: F401
from test_kaelia_agent import BASE, FakeStore, Script, call, task


def settings(level="read", **browser):
    return normalise({"browser": {"level": level, **browser}})


def test_settings_are_clamped_and_domains_cleaned():
    clean = normalise({"browser": {"level": "god", "allowed_domains": ["https://Shop.example.com/path", "not a domain", "*.docs.dev"]},
                       "run": {"max_steps": 9999, "max_minutes": 0, "repeat_limit": "x"}, "context": {"compact_at": 5}})
    assert clean["browser"] == {"level": "read", "allowed_domains": ["shop.example.com", "*.docs.dev"], "blocked_domains": []}
    assert clean["run"]["max_steps"] == 120 and clean["run"]["max_minutes"] == 1 and clean["run"]["repeat_limit"] == 3
    assert clean["context"]["compact_at"] == 40


@pytest.mark.parametrize("level,operation,allowed", [
    ("read", "capture", True), ("read", "navigate", True), ("read", "click", False), ("read", "type", False),
    ("navigate", "click", True), ("navigate", "scroll", True), ("navigate", "type", False),
    ("forms", "type", True), ("forms", "key", True),
])
def test_levels_decide_which_actions_an_agent_may_take(level, operation, allowed):
    action = {"operation": operation, "url": "https://example.com", "text": "hello", "label": "Next"}
    if allowed:
        check_browser_action(settings(level), action, "https://example.com")
    else:
        with pytest.raises(PolicyBlocked):
            check_browser_action(settings(level), action, "https://example.com")


def test_domains_are_enforced_for_the_page_and_the_target():
    with pytest.raises(PolicyBlocked, match="blocked"):
        check_browser_action(settings("navigate", blocked_domains=["bank.example"]), {"operation": "click"}, "https://www.bank.example/login")
    with pytest.raises(PolicyBlocked, match="not on the list"):
        check_browser_action(settings("read", allowed_domains=["docs.example"]), {"operation": "navigate", "url": "https://other.example"}, "https://docs.example")
    check_browser_action(settings("read", allowed_domains=["docs.example"]), {"operation": "navigate", "url": "https://api.docs.example/x"}, "")


@pytest.mark.parametrize("text,kind", [("4111 1111 1111 1111", "card"), ("PL61109010140000071219812874", "bank"),
                                       ("password: hunter2", "password"), ("Order 12345", None)])
def test_card_bank_and_password_text_is_never_typed(text, kind):
    found = sensitive(text)
    assert (found is None) if kind is None else (kind in found)
    if kind:
        with pytest.raises(PolicyBlocked, match="never types"):
            check_browser_action(settings("irreversible"), {"operation": "type", "text": text}, "https://shop.example")


def test_irreversible_clicks_need_the_act_level_and_an_approval():
    action = {"operation": "click", "label": "Place order"}
    with pytest.raises(PolicyBlocked) as low:
        check_browser_action(settings("forms"), action, "https://shop.example")
    assert not low.value.approval
    with pytest.raises(PolicyBlocked) as high:
        check_browser_action(settings("irreversible"), action, "https://shop.example")
    assert high.value.approval
    check_browser_action(settings("navigate"), {"operation": "click", "label": "Next page"}, "https://shop.example")


def test_an_approved_action_runs_once_and_only_as_approved(client, remote):  # noqa: F811
    store = seed()
    store.put_json("settings", "agent", normalise({"browser": {"level": "irreversible"}}))
    action = browser.Action(request_id="c" * 32, operation="click", x=10, y=10, label="Wyślij wiadomość")
    with pytest.raises(HTTPException) as first:
        asyncio.run(browser.perform(ID, action, actor="agent"))
    assert first.value.status_code == 428
    approval = first.value.detail["approval_id"]
    assert [item["id"] for item in client.get("/api/agent/approvals").json()["items"]] == [approval]
    assert client.post(f"/api/agent/approvals/{approval}", json={"allow": True}).json()["status"] == "approved"
    other = browser.Action(request_id="d" * 32, operation="click", x=99, y=10, label="Wyślij wiadomość", approval=approval)
    with pytest.raises(HTTPException) as mismatch:
        asyncio.run(browser.perform(ID, other, actor="agent"))
    assert mismatch.value.status_code == 428  # a different click is not covered by that approval
    approved = browser.Action(request_id="e" * 32, operation="click", x=10, y=10, label="Wyślij wiadomość", approval=approval)
    assert asyncio.run(browser.perform(ID, approved, actor="agent"))["operation"] == "click"
    again = browser.Action(request_id="f" * 32, operation="click", x=10, y=10, label="Wyślij wiadomość", approval=approval)
    with pytest.raises(HTTPException) as reused:
        asyncio.run(browser.perform(ID, again, actor="agent"))
    assert reused.value.status_code == 428


def test_settings_api_round_trip(client):
    login(client)
    assert client.get("/api/agent/settings").json()["browser"]["level"] == "read"
    saved = client.put("/api/agent/settings", json={"browser": {"level": "forms", "blocked_domains": ["bank.example"]}, "run": {"max_steps": 30}}).json()
    assert saved["browser"]["level"] == "forms" and saved["run"]["max_steps"] == 30
    assert client.get("/api/agent/settings").json()["browser"]["blocked_domains"] == ["bank.example"]


def test_the_agent_stops_when_it_repeats_the_same_call():
    store = FakeStore()
    same = [call("search", pattern="Old title")]
    agent_loop.run(store, task(), BASE, MeteredEngine(Script([same] * 12), "gpt-4o-mini", 0.5), policy={"steps_per_attempt": 12, "tool_calls_per_task": 32})
    files, status, report = store.finished
    assert status == "paused" and "repeated the same action" in report["reason"]
    assert any(event.get("category") == "repeated_call" for event in store.events)


def test_context_usage_is_reported_and_large_contexts_are_compacted(monkeypatch):
    store = FakeStore()
    monkeypatch.setattr(agent_loop, "context_window", lambda model: 1000)
    turns = [[call("read_file", path="index.html")], [call("read_file", path="style.css")], [call("read_file", path="app.js")]] * 3
    agent_loop.run(store, task(), BASE, MeteredEngine(Script(turns), "gpt-4o-mini", 0.5), policy={"steps_per_attempt": 12, "tool_calls_per_task": 32})
    usage = [event for event in store.events if event.get("event") == "context_usage"]
    assert usage and usage[0]["limit"] == 1000 and all("percent" in event for event in usage)
    assert any(event["compacted"] for event in usage)


def test_long_tool_output_is_shortened_with_a_recall_hint():
    big = {**BASE, "big.txt": "x" * 40000}
    engine = Script([[call("read_file", path="big.txt")]])
    agent_loop.run(FakeStore(), task(), big, MeteredEngine(engine, "gpt-4o-mini", 0.5), policy={"steps_per_attempt": 4, "tool_calls_per_task": 32})
    tool_messages = [message for message in engine.seen[1]["messages"] if message.role == "tool"]
    assert all(len(message.content) <= agent_loop.MAX_TOOL_OUTPUT + 200 for message in tool_messages)

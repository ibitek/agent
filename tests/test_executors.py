"""Coordinator and executor contract, offline: fakeredis, fake engines, no network."""
from types import SimpleNamespace

import pytest

from synvio.cloud import app as cloud
from synvio.cloud.metering import BudgetExceeded
from synvio.cloud.runs import executors, openjarvis
from synvio.cloud.runs.events import normalize
from test_cloud_api import client, login  # noqa: F401  (shared fakeredis fixture)


@pytest.mark.parametrize(("task", "expected"), [
    ({"operation": "verify", "model_id": "codex:gpt", "runtime": "web"}, "verify"),
    ({"operation": "edit", "model_id": "codex:gpt", "runtime": "python"}, "codex"),
    ({"operation": "edit", "model_id": "codex-browser:gpt", "runtime": "app"}, "codex"),
    ({"operation": "edit", "model_id": "openai:low", "runtime": "web"}, "web-builder"),
    ({"operation": "edit", "model_id": "openai:low", "runtime": "source"}, "web-builder"),
    ({"operation": "edit", "model_id": "openai:low", "runtime": "python"}, "openjarvis-dev"),
])
def test_coordinator_picks_exactly_one_executor(task, expected):
    assert executors.select(task).name == expected


def test_worker_announces_the_executor_and_delegates_once(client, monkeypatch):
    from synvio.cloud import worker
    login(client)
    value = client.post("/api/tasks", json={"task": "Build a website", "runtime": "web"}).json()["id"]
    store = cloud.get_store()
    store.fields(value, status="running")
    seen = []

    class Fake:
        name, purpose = "web-builder", "repository"

        def run(self, ctx):
            seen.append(ctx.task_id)
            ctx.event({"event": "tool_call", "tool": "dev_write_file", "path": "index.html", "success": True})
            ctx.store.finish(ctx.task, {"index.html": "<h1>ok</h1>"}, "completed", {"task": ctx.task["task"], "success": True})
            return 0

    monkeypatch.setitem(executors.EXECUTORS, "web-builder", Fake())
    monkeypatch.setattr(worker, "select", lambda task: executors.EXECUTORS["web-builder"])
    assert worker.run(value) == 0
    assert seen == [value]
    kinds = [event["event"] for event in store.events(value, 0)]
    assert kinds.index("executor_selected") < kinds.index("tool_call")
    selected = next(event for event in store.events(value, 0) if event["event"] == "executor_selected")
    assert normalize(value, selected)["channel"] == "activity" and selected["executor"] == "web-builder"


def test_run_context_shares_limit_and_cancellation(client):
    login(client)
    value = client.post("/api/tasks", json={"task": "Build a calculator", "model_budget_usd": 0.0001}).json()["id"]
    store = cloud.get_store()
    task = store.get(value)
    ctx = executors.RunContext(store=store, task=task, baseline={}, policy={}, root=None)

    class Engine:
        calls = 0

        def generate(self, *args, **kwargs):
            Engine.calls += 1
            return {"content": "x", "usage": {"prompt_tokens": 10, "completion_tokens": 10}}

    from openjarvis.core.types import Message, Role
    with pytest.raises(BudgetExceeded):  # the cap blocks the call before the provider is reached
        ctx.meter(Engine()).generate([Message(role=Role.USER, content="hi")], model=task["model"], max_tokens=100_000)
    assert Engine.calls == 0
    store.fields(value, pause_requested=True)
    from synvio.cloud.interruptions import WorkPaused
    with pytest.raises(WorkPaused):
        ctx.check_stop()


def test_openjarvis_probe_names_the_exact_missing_access(monkeypatch):
    for name in ("OPENAI_API_KEY", "AI_GATEWAY_API_KEY", "VERCEL_OIDC_TOKEN", "SYNVIO_ENABLE_GATEWAY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    status = openjarvis.probe()
    assert status["installed"] and not status["research_ready"]
    assert status["missing"] == ["No model access: set OPENAI_API_KEY, enable the AI Gateway, add OPENROUTER_API_KEY, or run a local Ollama server."]
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-never-sent")
    assert openjarvis.probe()["research_ready"]


def test_openjarvis_research_runs_under_the_spending_limit(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-never-sent")
    calls = []

    class Engine:
        def generate(self, messages, **kwargs):
            calls.append(messages[0].content)
            return {"content": "Answer with sources.", "usage": {"prompt_tokens": 100, "completion_tokens": 50}}

    from contextlib import contextmanager

    @contextmanager
    def factory(model):
        yield Engine()

    research = openjarvis.OpenJarvisResearch(engine_factory=factory)
    result = research.answer("What changed in the release?", budget_usd=0.05)
    assert result["text"] == "Answer with sources." and calls == ["What changed in the release?"]
    assert result["cost_record"]["calls"][0]["state"] == "recorded"
    with pytest.raises(BudgetExceeded):
        research.answer("Again", budget_usd=0.000001)
    assert len(calls) == 1


def test_executors_endpoint_lists_roles_without_secrets(client, monkeypatch):
    login(client)
    body = client.get("/api/runs/executors").json()
    assert {item["name"] for item in body["executors"]} == {"codex", "web-builder", "verify", "openjarvis-dev", "kaelia-agent"}
    assert "test-key-never-sent" not in str(body)
    assert set(body["openjarvis"]) == {"installed", "engines", "research_ready", "missing"}

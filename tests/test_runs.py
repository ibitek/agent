"""Run core, offline: fakeredis, scripted provider, no network, no paid calls."""
import asyncio
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest

from synvio.cloud import app as cloud
from synvio.cloud.metering import BudgetExceeded, MeteredEngine
from synvio.cloud.runs import cost, events
from synvio.cloud.runs.state import RunState, derive_state
from test_cloud_api import client, login  # noqa: F401  (shared fakeredis fixture)

REQ = "a" * 32
MESSAGES = [SimpleNamespace(role="user", content="build a page")]


class ScriptedProvider:
    def __init__(self):
        self.calls = 0

    def generate(self, *args, **kwargs):
        self.calls += 1
        return {"content": "ok", "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}


def fake_worker(monkeypatch, *, outcome="success", max_tokens=1024, provider=None):
    """Stands in for the sandbox worker but uses the REAL meter and store."""
    provider = provider or ScriptedProvider()
    started = []

    async def worker(store, task_id, token):
        started.append(task_id)
        task = store.get(task_id)
        try:
            meter = MeteredEngine(provider, task["model"], task["model_budget_usd"], lambda event: store.write_cost(task_id, event))
            store.event(task_id, {"event": "tool_call", "tool": "dev_write_file", "success": True, "path": "index.html"})
            meter.generate(MESSAGES, model=task["model"], max_tokens=max_tokens)
            store.event(task_id, {"event": "preview_updated"})
            if outcome == "fail":
                raise RuntimeError("tests failed")
            files = {"index.html": "<h1>ok</h1>"}
            report = {"success": True, "files_created": ["index.html"], "files_modified": [], "cost_record": meter.summary()}
            store.checkpoint(task_id, {"version": 1}, files) if task["status"] == "running" else None
            store.finish(task, files, "completed", report)
            store.event(task_id, {"event": "task_finished", "status": "completed", "success": True})
        except Exception as exc:
            store.fields(task_id, status="paused" if outcome != "fail" else "failed", error=f"{type(exc).__name__}: {exc}", updated_at=time.time())
            store.event(task_id, {"event": "task_error", "error": str(exc)})
        finally:
            store.release(task_id)

    monkeypatch.setattr(cloud, "run_worker", worker)
    return started, provider


def make(client, cap=0.5, request_id=REQ, runtime="web", **extra):
    return client.post("/api/runs", json={"request_id": request_id, "task": "Build a landing page", "model_id": "openai:low",
                                          "max_cost_usd": cap, "runtime": runtime, **extra})


# ---- pure units -----------------------------------------------------------

@pytest.mark.parametrize("task,expected", [
    ({"status": "queued"}, RunState.QUEUED),
    ({"status": "running"}, RunState.RUNNING),
    ({"status": "running", "pause_requested": True}, RunState.CANCELLING),
    ({"status": "completed"}, RunState.SUCCEEDED),
    ({"status": "failed"}, RunState.FAILED),
    ({"status": "paused"}, RunState.PAUSED),
    ({"status": "paused", "cancel_requested": True}, RunState.CANCELLED),
    ({"status": "paused", "error": "BudgetExceeded: The AI budget has been reached."}, RunState.BUDGET_BLOCKED),
    ({"status": "paused", "failure_kind": "budget"}, RunState.BUDGET_BLOCKED),  # Codex proxy spending stop
    ({"status": "paused", "failure_kind": "provider_rate_limit"}, RunState.PAUSED),
    ({"status": "cancelled"}, RunState.CANCELLED),
])
def test_state_is_derived_from_stored_status(task, expected):
    assert derive_state(task) is expected


def test_unknown_status_is_loud():
    with pytest.raises(ValueError):
        derive_state({"status": "mystery"})


def test_events_have_stable_ids_cursor_and_no_duplicates():
    raw = [{"sequence": 2, "event": "tool_call", "tool": "x"}, {"sequence": 1, "event": "task_queued"},
           {"sequence": 2, "event": "tool_call", "tool": "x"}, {"sequence": 3, "event": "model_cost", "calls": [{"secret": 1}], "estimated_cost_usd": "0.1"}]
    first = events.page("r", raw)
    assert [item["event_id"] for item in first["items"]] == ["r:1", "r:2", "r:3"]
    assert [item["channel"] for item in first["items"]] == ["activity", "live", "cost"]
    assert first["items"][2]["data"] == {"estimated_cost_usd": "0.1", "calls": 1}  # ledger never leaks
    assert events.page("r", raw, after=first["cursor"])["items"] == []


def test_estimate_is_a_ceiling_and_flags_unaffordable_caps():
    ok = cost.estimate("gpt-4o-mini", 0.5)
    assert ok["kind"] == "estimate" and ok["affordable"] and ok["invoice_verified"] is False
    assert not cost.estimate("gpt-4o-mini", 0.0001)["affordable"]
    assert cost.estimate("gpt-4o-mini", None)["cap_usd"] is None


# ---- full flow ------------------------------------------------------------

def test_estimate_endpoint_needs_login_and_makes_no_provider_call(client):
    assert client.post("/api/runs/estimate", json={"model_id": "openai:low"}).status_code == 401
    login(client)
    body = client.post("/api/runs/estimate", json={"model_id": "openai:low", "max_cost_usd": 0.2}).json()
    assert body["model"] == "gpt-4o-mini" and body["affordable"]


def test_success_flow_conversation_result_events_and_measured_cost(client, monkeypatch):
    login(client)
    started, provider = fake_worker(monkeypatch)
    created = make(client).json()
    assert created["state"] == "queued" and created["cost"]["measured"]["status"] == "none"
    assert created["cost"]["estimate"]["kind"] == "estimate"
    run = client.post(f"/api/runs/{created['id']}/start").json()
    assert run["state"] == "succeeded" and run["terminal"] and not run["resumable"]
    assert run["result"] == {"produced_files": True, "open": "preview"}
    measured = run["cost"]["measured"]
    assert measured["kind"] == "measured" and measured["status"] == "recorded" and measured["calls_recorded"] == 1
    # 1000 in + 100 out on gpt-4o-mini = $0.00021 provider, x1.20 (chat model commission)
    assert Decimal(measured["model_usd"]) == Decimal("0.000252") and provider.calls == 1
    feed = client.get(f"/api/runs/{created['id']}/events").json()
    channels = {item["channel"] for item in feed["items"]}
    assert {"activity", "live", "cost"} <= channels
    assert feed["items"][-1]["type"] == "task_finished"
    ids = [item["event_id"] for item in feed["items"]]
    assert len(ids) == len(set(ids))


def test_python_runs_open_in_code_and_files(client, monkeypatch):
    login(client)
    fake_worker(monkeypatch)
    run = client.post(f"/api/runs/{make(client, runtime='python').json()['id']}/start").json()
    assert run["result"]["open"] == "code"


def test_failure_is_reported_and_resumable(client, monkeypatch):
    login(client)
    fake_worker(monkeypatch, outcome="fail")
    run = client.post(f"/api/runs/{make(client).json()['id']}/start").json()
    assert run["state"] == "failed" and run["resumable"] and "tests failed" in run["error"]
    assert run["cost"]["measured"]["calls_recorded"] == 1  # the call really happened, so it is shown


def test_refresh_replays_same_events_and_cursor_resumes_without_gaps(client, monkeypatch):
    login(client)
    fake_worker(monkeypatch)
    rid = make(client).json()["id"]
    client.post(f"/api/runs/{rid}/start")
    first = client.get(f"/api/runs/{rid}/events").json()
    again = client.get(f"/api/runs/{rid}/events").json()  # "refreshed window"
    assert first == again
    half = client.get(f"/api/runs/{rid}/events", params={"after": 2}).json()
    assert [i["seq"] for i in first["items"][:2]] == [1, 2]
    assert [i["event_id"] for i in half["items"]] == [i["event_id"] for i in first["items"][2:]]
    assert client.get(f"/api/runs/{rid}/events", params={"after": first["cursor"]}).json()["items"] == []
    assert client.get(f"/api/runs/{rid}").json()["state"] == "succeeded"


def test_budget_block_stops_before_the_provider_and_shows_zero_measured(client, monkeypatch):
    login(client)
    # Above the one-call minimum so preflight passes, below this call's reservation.
    started, provider = fake_worker(monkeypatch, max_tokens=16384)
    run = client.post(f"/api/runs/{make(client, cap=0.002).json()['id']}/start").json()
    assert run["state"] == "budget_blocked" and run["resumable"]
    assert provider.calls == 0 and run["cost"]["measured"]["status"] == "none"
    assert Decimal(run["cost"]["measured"]["model_usd"]) == 0


def test_unaffordable_cap_is_refused_before_any_task_exists(client, monkeypatch):
    login(client)
    started, _ = fake_worker(monkeypatch)
    response = make(client, cap=0.0001)
    assert response.status_code == 422 and "minimum" in response.json()["detail"]
    assert cloud.get_store().history(50) == [] and started == []


def test_cancel_queued_never_starts_the_worker(client, monkeypatch):
    login(client)
    started, _ = fake_worker(monkeypatch)
    rid = make(client).json()["id"]
    assert client.post(f"/api/runs/{rid}/cancel").json()["state"] == "cancelled"
    assert client.post(f"/api/runs/{rid}/start").json()["state"] == "cancelled"
    assert started == []
    assert client.post(f"/api/runs/{rid}/cancel").json()["state"] == "cancelled"  # repeatable


def test_cancel_running_blocks_the_next_paid_call_and_ends_cancelled(client, monkeypatch):
    from synvio.cloud.interruptions import WorkPaused
    login(client)
    rid = make(client).json()["id"]
    store = cloud.get_store()
    store.fields(rid, status="running")
    assert client.post(f"/api/runs/{rid}/cancel").json()["state"] == "cancelling"
    with pytest.raises(WorkPaused):  # the real guard the worker meets before its next call
        store.write_cost(rid, {"calls": [{"state": "reserved"}]})
    store.fields(rid, status="paused")  # what the worker does on WorkPaused
    run = client.get(f"/api/runs/{rid}").json()
    assert run["state"] == "cancelled" and run["cost"]["measured"]["status"] == "none"


def test_retry_does_not_duplicate_task_or_cost(client, monkeypatch):
    login(client)
    started, provider = fake_worker(monkeypatch)
    first = make(client).json()
    again = make(client).json()  # lost response, client retries
    assert again["id"] == first["id"] and again["replayed"] and not first["replayed"]
    client.post(f"/api/runs/{first['id']}/start")
    client.post(f"/api/runs/{first['id']}/start")  # double click
    late = make(client).json()  # retry after completion
    assert late["id"] == first["id"] and late["state"] == "succeeded"
    assert started == [first["id"]] and provider.calls == 1
    assert len(cloud.get_store().history(50)) == 1
    assert late["cost"]["measured"]["calls_recorded"] == 1


def test_same_request_id_with_other_payload_or_cap_is_rejected(client, monkeypatch):
    login(client)
    fake_worker(monkeypatch)
    assert make(client, cap=0.5).status_code == 202
    assert make(client, cap=0.9).status_code == 409
    assert client.post("/api/runs", json={"request_id": REQ, "task": "Something else", "model_id": "openai:low", "max_cost_usd": 0.5}).status_code == 409
    assert len(cloud.get_store().history(50)) == 1


def test_run_is_a_view_of_the_existing_task(client, monkeypatch):
    login(client)
    rid = make(client).json()["id"]
    task = client.get(f"/api/tasks/{rid}").json()  # old contract unchanged and still readable
    assert task["status"] == "queued" and task["model_budget_usd"] == pytest.approx(0.5 / 1.2)
    legacy = client.post("/api/tasks", json={"task": "x"})
    assert legacy.status_code == 429  # same project lock as before


# --- Interruption between creating the run and recording it for retry -------

class Interrupted(BaseException):
    """Stands in for a process kill: not an Exception, so no handler cleans up."""


def runs_service():
    from synvio.cloud.runs.adapter import TaskWorkerAdapter
    from synvio.cloud.runs.service import RunService
    return RunService(cloud.get_store(), TaskWorkerAdapter())


def spec(cap=0.5):
    from synvio.cloud.runs.adapter import RunSpec
    return RunSpec(task="Build a landing page", model_id="openai:low", provider_budget_usd=float(cost.provider_cap(cap)), runtime="web")


def test_crash_after_task_created_before_request_recorded_adopts_the_same_run(client, monkeypatch):
    login(client)
    started, provider = fake_worker(monkeypatch)
    service = runs_service()
    real = service._mark_created
    monkeypatch.setattr(service, "_mark_created", lambda *args: (_ for _ in ()).throw(Interrupted()))
    with pytest.raises(Interrupted):
        service.create(REQ, spec(), 0.5)
    store = cloud.get_store()
    assert len(store.history(50)) == 1
    record = store.get_json("run-request", REQ)
    assert record["state"] == "creating" and store.get(record["run_id"])  # the reservation names the task
    store.call("DEL", store.key("run-create-lock", REQ))  # a killed process never releases its lock; it expires
    monkeypatch.setattr(service, "_mark_created", real)
    retried = make(client).json()  # the normal client retry, through the API
    assert retried["id"] == record["run_id"] and retried["replayed"]
    assert store.get_json("run-request", REQ)["state"] == "created"
    client.post(f"/api/runs/{retried['id']}/start")
    client.post(f"/api/runs/{retried['id']}/start")
    again = make(client).json()
    assert again["id"] == retried["id"] and again["state"] == "succeeded"
    assert len(store.history(50)) == 1 and started == [retried["id"]] and provider.calls == 1
    assert again["cost"]["measured"]["calls_recorded"] == 1


def test_crash_after_reservation_before_task_created_creates_exactly_one_run(client, monkeypatch):
    login(client)
    started, provider = fake_worker(monkeypatch)
    service = runs_service()
    real = service.adapter.submit
    monkeypatch.setattr(service.adapter, "submit", lambda *args: (_ for _ in ()).throw(Interrupted()))
    with pytest.raises(Interrupted):
        service.create(REQ, spec(), 0.5)
    store = cloud.get_store()
    reserved = store.get_json("run-request", REQ)["run_id"]
    assert store.history(50) == [] and store.get(reserved) is None
    store.call("DEL", store.key("run-create-lock", REQ))
    monkeypatch.setattr(service.adapter, "submit", real)
    retried = make(client).json()
    assert retried["id"] == reserved and not retried["replayed"]
    assert make(client).json()["id"] == reserved
    client.post(f"/api/runs/{reserved}/start")
    assert len(store.history(50)) == 1 and started == [reserved] and provider.calls == 1


def test_reserved_run_id_cannot_be_created_twice(client):
    login(client)
    store = cloud.get_store()
    value = "c" * 32
    body = cloud.Task(task="Build a landing page", runtime="web")
    cloud.create_task_with_id(body, value)
    store.release(value)
    with pytest.raises(cloud.HTTPException) as error:
        cloud.create_task_with_id(body, value)
    assert error.value.status_code == 409 and len(store.history(50)) == 1


def test_legacy_task_route_does_not_accept_a_client_chosen_id(client):
    login(client)
    response = client.post("/api/tasks?value=" + "c" * 32, json={"task": "Build a calculator", "model_id": "openai:low"})
    assert response.status_code == 202 and response.json()["id"] != "c" * 32


def test_assistant_interrupted_after_creating_the_run_adopts_it_on_retry(client, monkeypatch):
    from synvio.cloud import assistant
    login(client)
    started, provider = fake_worker(monkeypatch)
    payload = {"request_id": "f" * 32, "message": "Build a calculator", "model_budget_usd": 0.1}
    real = assistant.Store
    # Interrupt the first request right after the run exists, before its reply is stored.
    def crashing():
        store = real()
        put = store.put_json
        def put_json(kind, key, value, *args, **kwargs):
            if kind == "conversation" and any(item.get("id") == "f" * 32 + "-reply" for item in value.get("messages", [])):
                raise Interrupted()
            return put(kind, key, value, *args, **kwargs)
        store.put_json = put_json
        return store
    monkeypatch.setattr(assistant, "Store", crashing)
    with pytest.raises(Interrupted):  # the handler itself, so the kill is not wrapped by ASGI middleware
        asyncio.run(assistant.send(assistant.Send(**payload)))
    store = cloud.get_store()
    [created] = store.history(50)
    store.call("DEL", store.key("conversation-lock", "f" * 32))  # a killed process never releases it
    monkeypatch.setattr(assistant, "Store", real)
    retried = client.post("/api/assistant", json=payload)
    assert retried.status_code == 200, retried.text
    assert retried.json()["task"]["id"] == created["id"] and retried.json()["task"]["status"] == "queued"
    assert client.post("/api/assistant", json=payload).json() == retried.json()
    client.post(f"/api/tasks/{created['id']}/run")
    client.post(f"/api/tasks/{created['id']}/run")
    chat = client.get("/api/conversations/" + "f" * 32).json()
    assert chat["last_task_id"] == created["id"]
    assert [item["id"] for item in chat["messages"]].count("f" * 32 + "-reply") == 1
    assert len(store.history(50)) == 1 and started == [created["id"]] and provider.calls == 1
    run = client.get(f"/api/runs/{created['id']}").json()
    assert run["state"] == "succeeded" and run["cost"]["measured"]["calls_recorded"] == 1

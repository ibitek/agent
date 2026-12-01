"""Kaelia agent core: native tools, read cache, loop guard, routed tool calls. No provider calls."""
import json
from types import SimpleNamespace

import httpx
import pytest

from synvio.cloud import model_router
from synvio.cloud.agent import loop as agent_loop
from synvio.cloud.agent.tools import ReadCache, run_tool, search
from synvio.cloud.metering import MeteredEngine
from synvio.cloud.runs.executors import select

from test_routing_settings import catalog  # noqa: F401  (fixture)

BASE = {"index.html": "<!doctype html><html><head><link rel=\"stylesheet\" href=\"style.css\"></head>"
                      "<body><h1>Old title</h1><script src=\"app.js\"></script></body></html>",
        "style.css": "h1 { color: black; }\n", "app.js": "console.log('hi')\n"}
POLICY = {"steps_per_attempt": 12, "tool_calls_per_task": 32}


def call(name, **args):
    return {"id": f"call_{name}_{len(json.dumps(args))}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class Script:
    supports_tools = True

    def __init__(self, turns):
        self.turns, self.seen = list(turns), []

    def generate(self, messages, *, model, max_tokens, **kwargs):
        self.seen.append({"messages": list(messages), **kwargs})
        turn = self.turns.pop(0) if self.turns else [call("finish", summary="Done.")]
        return {"content": "", "tool_calls": turn, "usage": {"prompt_tokens": 500, "completion_tokens": 80}}


class FakeStore:
    def __init__(self):
        self.events, self.finished, self.checkpoints = [], None, 0

    def event(self, task_id, data):
        self.events.append(data)

    def checkpoint(self, task_id, payload, files):
        self.checkpoints += 1

    def finish(self, task, files, status, report):
        self.finished = (files, status, report)


def task(**extra):
    return {"id": "a" * 32, "task": "Change the title to New title and make it blue", "runtime": "web", "model": "gpt-4o-mini", **extra}


def test_agent_searches_edits_reuses_reads_and_finishes():
    engine = Script([
        [call("search", pattern="Old title"), call("read_file", path="style.css")],
        [call("read_file", path="style.css"), call("edit_file", path="index.html", old="<h1>Old title</h1>", new="<h1>New title</h1>"),
         call("edit_file", path="style.css", old="color: black", new="color: #2563eb")],
        [call("finish", summary="Title changed and coloured blue.")],
    ])
    store = FakeStore()
    agent_loop.run(store, task(), BASE, MeteredEngine(engine, "gpt-4o-mini", 0.5), policy=POLICY)
    files, status, report = store.finished
    assert status == "completed" and report["success"] and report["executor"] == "kaelia-agent"
    assert "<h1>New title</h1>" in files["index.html"] and "#2563eb" in files["style.css"]
    assert set(report["files_modified"]) == {"index.html", "style.css"} and report["cost_record"]["calls"]
    second = engine.seen[1]["messages"]
    tool_outputs = [message.content for message in engine.seen[2]["messages"] if message.role == "tool"]
    assert any(output.startswith("Unchanged since step 1") for output in tool_outputs)  # the second read of style.css was not re-sent
    assert engine.seen[0]["tools"] and engine.seen[0]["tool_choice"] == "auto"
    assert "index.html" in second[1].content  # the file map is in the first request
    assert any(item.get("event") == "preview_updated" for item in store.events) and store.checkpoints == 2


def test_repeating_a_failing_edit_stops_before_wasting_budget():
    bad = [call("edit_file", path="index.html", old="<h2>missing</h2>", new="x")]
    store = FakeStore()
    agent_loop.run(store, task(), BASE, MeteredEngine(Script([bad] * 12), "gpt-4o-mini", 0.5), policy=POLICY)
    files, status, report = store.finished
    assert status == "paused" and not report["success"] and report["resume_blocked"] and files == BASE
    assert report["steps_used"] <= 6


def test_tools_reuse_file_safety_and_search_context():
    with pytest.raises(Exception):
        run_tool("write_file", {"path": "../secrets.txt", "content": "x"}, BASE, request="", application=False, source_only=False, cache=ReadCache(), step=1)
    hits = search(BASE, r"title")
    assert hits["matches"][0]["path"] == "index.html"


def test_routed_engine_sends_tools_and_returns_tool_calls(catalog, monkeypatch):
    sent = []
    reply = {"choices": [{"message": {"content": None, "tool_calls": [call("read_file", path="index.html")]}}],
             "usage": {"prompt_tokens": 50, "completion_tokens": 10}}
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: sent.append(kwargs["json"]) or httpx.Response(200, request=httpx.Request("POST", url), json=reply))
    messages = [SimpleNamespace(role="user", content="Edit"), agent_loop.AgentMessage("assistant", "", tool_calls=[call("list_files")]),
                agent_loop.AgentMessage("tool", "index.html", tool_call_id="call_list_files_2")]
    result = model_router.RoutedEngine().generate(messages, model="moonshotai/kimi-k2.7-code", tools=[{"type": "function"}], tool_choice="auto")
    assert result["tool_calls"][0]["function"]["name"] == "read_file"
    assert sent[0]["tools"] and sent[0]["messages"][1]["tool_calls"] and sent[0]["messages"][2]["tool_call_id"] == "call_list_files_2"
    # A model without tool support is never asked to call tools.
    from test_routing_settings import vercel
    catalog["vercel"]["models"] += model_router.parse("vercel", [vercel("acme/json-only", "0.1", "0.2", tags=("structured-output",))])
    model_router._entries_memo.update(key=None, value=None)
    with pytest.raises(model_router.RouteRejected, match="does not support tool use"):
        model_router.RoutedEngine().generate(messages, model="acme/json-only", tools=[{"type": "function"}])
    assert len(sent) == 1


def test_agent_is_selected_for_project_runtimes_and_resolves_the_coder(catalog):
    from synvio.cloud.common import resolve_model
    assert select({"model_id": "agent:auto", "runtime": "app"}).name == "kaelia-agent"
    assert select({"model_id": "agent:auto", "runtime": "python"}).name == "openjarvis-dev"
    assert resolve_model("agent:auto") == "moonshotai/kimi-k2.7-code"

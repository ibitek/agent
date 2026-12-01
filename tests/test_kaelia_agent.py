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


# ---------------------------------------------------------------- stage B: sandbox, verification, vision

from synvio.cloud.agent import sandbox as vm

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


class FakeBox:
    def __init__(self, verdicts):
        self.verdicts, self.synced, self.commands, self.checks = list(verdicts), [], [], []

    def sync(self, files):
        self.synced.append(dict(files))

    def run(self, command, *, timeout=60, network=False):
        self.commands.append((command, network))
        return {"exit_code": 0, "timed_out": False, "seconds": 0.4, "output": "ok"}

    def check(self, files, runtime, *, screenshots=True):
        self.checks.append((dict(files), screenshots))
        passed = self.verdicts.pop(0) if self.verdicts else True
        return {"passed": passed, "steps": [{"step": "render", "exit_code": 0, "output": "Rendered."}],
                "views": [{"viewport": "desktop", "issues": [] if passed else ["Horizontal overflow detected."], "title": "x", "horizontal_overflow": not passed}],
                "screenshots": [PNG, PNG] if screenshots else []}

    def describe(self, result):
        return vm.AgentSandbox.describe(None, result)


def test_finish_waits_for_a_passing_check_and_the_model_sees_screenshots(monkeypatch):
    monkeypatch.setattr(agent_loop, "model_sees_images", lambda model: True)
    engine = Script([
        [call("edit_file", path="style.css", old="color: black", new="color: #2563eb; width: 120vw")],
        [call("finish", summary="Blue title.")],                      # auto check fails: overflow
        [call("edit_file", path="style.css", old="; width: 120vw", new="")],
        [call("finish", summary="Blue title, no overflow.")],          # auto check passes
    ])
    engine.supports_images = True
    box = FakeBox([False, True])
    store = FakeStore()
    agent_loop.run(store, task(), BASE, MeteredEngine(engine, "gpt-4o-mini", 0.5), policy=POLICY, sandbox=box)
    files, status, report = store.finished
    assert status == "completed" and report["success"] and report["render_checked"] and report["verification_level"] == "render"
    assert "width" not in files["style.css"] and len(box.checks) == 2
    assert "Verified in a sandbox" in report["attempt_details"][0]["final_answer"]
    turn3 = engine.seen[2]["messages"]
    assert any("automatic verification failed" in message.content for message in turn3 if message.role == "tool")
    assert any(message.images for message in turn3 if message.role == "user")  # screenshots after the failed check
    assert {tool["function"]["name"] for tool in engine.seen[0]["tools"]} >= {"run_command", "check_project"}
    assert [item["event"] for item in store.events].count("command_result") == 2


def test_failed_verification_is_reported_honestly_after_two_forced_checks():
    engine = Script([[call("write_file", path="extra.css", content="body{width:200vw}")], [call("finish", summary="Done")],
                     [call("finish", summary="Done")], [call("finish", summary="Done anyway")]])
    store = FakeStore()
    agent_loop.run(store, task(), BASE, MeteredEngine(engine, "gpt-4o-mini", 0.5), policy=POLICY, sandbox=FakeBox([False, False]))
    _, status, report = store.finished
    assert status == "paused" and not report["success"] and report["reason"] == "verification_failed"
    assert "did not pass the sandbox checks" in report["attempt_details"][0]["final_answer"]


def test_run_command_syncs_files_and_records_the_result():
    engine = Script([[call("edit_file", path="app.js", old="hi", new="hello"), call("run_command", command="node app.js", needs_network=False)],
                     [call("check_project")], [call("finish", summary="Done")]])
    box = FakeBox([True])
    store = FakeStore()
    agent_loop.run(store, task(), BASE, MeteredEngine(engine, "gpt-4o-mini", 0.5), policy=POLICY, sandbox=box)
    _, status, report = store.finished
    assert status == "completed" and report["commands"] == [{"command": "node app.js", "exit_code": 0}]
    assert box.synced[0]["app.js"] == "console.log('hello')\n" and box.commands == [("node app.js", False)]
    assert len(box.checks) == 1  # finish after a passing check of the same files runs no second check
    assert not box.checks[0][1]  # this model cannot see images, so no screenshots were taken


def test_without_a_sandbox_the_agent_says_nothing_was_run():
    store = FakeStore()
    agent_loop.run(store, task(), BASE, MeteredEngine(Script([[call("edit_file", path="app.js", old="hi", new="yo")], [call("finish", summary="ok")]]), "gpt-4o-mini", 0.5), policy=POLICY)
    _, status, report = store.finished
    assert status == "completed" and "nothing was built" in report["attempt_details"][0]["final_answer"]
    assert report["verification_level"] == "static"


def test_routed_engine_sends_screenshots_only_to_vision_models(catalog, monkeypatch):
    sent = []
    reply = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 50, "completion_tokens": 10}}
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: sent.append(kwargs["json"]) or httpx.Response(200, request=httpx.Request("POST", url), json=reply))
    message = agent_loop.AgentMessage("user", "Look", images=[PNG])
    MeteredEngine(model_router.RoutedEngine(), "google/gemini-3.8-flash", 0.5).generate([message], model="google/gemini-3.8-flash")
    assert sent[0]["messages"][0]["content"][1] == {"type": "image_url", "image_url": {"url": PNG}}
    with pytest.raises(ValueError, match="cannot see images"):
        MeteredEngine(model_router.RoutedEngine(), "moonshotai/kimi-k2.7-code", 0.5).generate([message], model="moonshotai/kimi-k2.7-code")


class FakeVM:
    """Stands in for a Vercel Sandbox handle: records commands, serves a render report and screenshots."""
    def __init__(self, fail_build=False):
        self.calls, self.written, self.policies, self.fail_build = [], {}, [], fail_build
        vm_self = self

        class Batch:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def write_text(self, path, text): vm_self.written[path] = text

        class FS:
            def batch(self): return Batch()
            def mkdir(self, *args, **kwargs): pass
            def read_bytes(self, path): return b"\x89PNG\r\n\x1a\n" + b"0" * 64

        self.fs = FS()

    def update(self, network_policy):
        self.policies.append(network_policy)

    def create_command(self, command, args, **kwargs):
        self.calls.append(("serve", args[-1]))
        return SimpleNamespace(kill=lambda: None)

    def run_command(self, command, args=None, *, stdout=None, stderr=None, **kwargs):
        line = " ".join([command, *(args or [])])
        self.calls.append(("run", line))
        code = 0
        if "npm run build" in line and self.fail_build:
            code = 1
            stdout.write("error: Unexpected token in src/App.jsx:3:5")
        elif "visual_review" in line:
            stdout.write(json.dumps({"passed": True, "views": [
                {"viewport": "desktop", "issues": [], "metrics": {"title": "App", "horizontalOverflow": False}, "screenshot": "synvio-preview.png"},
                {"viewport": "mobile", "issues": [], "metrics": {"title": "App", "horizontalOverflow": False}, "screenshot": "kaelia-mobile.png"}]}) + "\n")
        return SimpleNamespace(returncode=code)


def sandbox_with(fake, monkeypatch):
    from synvio.cloud import dev_environment
    monkeypatch.setattr(dev_environment, "starter_files", lambda: {"package-lock.json": "LOCK", "package.json": "{}"})
    box = vm.AgentSandbox(None, {"id": "a" * 32})
    box.box = fake
    return box


def test_sandbox_builds_apps_from_cached_modules_and_renders(monkeypatch):
    fake = FakeVM()
    box = sandbox_with(fake, monkeypatch)
    files = {"package.json": json.dumps({"scripts": {"build": "vite build"}}), "package-lock.json": "LOCK", "index.html": "<div id=root>", "src/main.jsx": "x"}
    result = box.check(files, "app")
    lines = [line for kind, line in fake.calls if kind == "run"]
    assert result["passed"] and len(result["screenshots"]) == 2 and result["views"][0]["viewport"] == "desktop"
    assert any("cp -a" in line for line in lines) and not any("npm install" in line for line in lines)  # lockfile matches: no network
    assert any("npm run build -- --base=./" in line for line in lines) and ("serve", "/vercel/sandbox/project/dist") in fake.calls
    assert fake.written["/vercel/sandbox/project/src/main.jsx"] == "x" and not fake.policies
    box.sync(files)
    assert len(fake.written) == 4  # unchanged files are not re-uploaded
    assert "Checks passed." in box.describe(result)


def test_sandbox_reports_a_failing_build_and_opens_the_network_only_for_installs(monkeypatch):
    fake = FakeVM(fail_build=True)
    box = sandbox_with(fake, monkeypatch)
    files = {"package.json": json.dumps({"scripts": {"build": "vite build"}}), "index.html": "x"}
    result = box.check(files, "app")
    assert not result["passed"] and result["steps"][-1]["step"] == "build"
    assert "Unexpected token" in box.describe(result)
    assert len(fake.policies) == 2  # npm install: registry opened, then closed again

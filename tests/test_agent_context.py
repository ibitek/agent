"""Stage C: repository map, recall, context-keeper compaction and project memory. No provider calls."""
import json

import fakeredis
import pytest

from synvio.cloud.agent import context, loop as agent_loop, memory
from synvio.cloud.metering import MeteredEngine

from test_kaelia_agent import BASE, FakeStore, POLICY, call, task
from test_cloud_api import client, login  # noqa: F401


class MemoryStore(FakeStore):
    def __init__(self):
        super().__init__()
        self.saved = {}

    def get_json(self, kind, key, default=None):
        return self.saved.get((kind, key), default)

    def put_json(self, kind, key, value, expiry=None):
        self.saved[(kind, key)] = value


def test_repo_map_lists_symbols_for_larger_projects():
    files = {f"src/c{index}.jsx": f"export function Card{index}() {{}}\nconst Helper = () => null\n" for index in range(12)}
    files["src/styles.css"] = ".card { color: red }\n#main, .grid { display: grid }\n"
    text = context.repo_map(files)
    assert "src/c3.jsx (" in text and ": Card3, Helper" in text and ".card, #main" in text
    assert ":" not in context.repo_map({"index.html": "<p>x</p>"}).split(")", 1)[1]  # small projects: plain list


def test_recall_returns_earlier_details():
    archive = context.Archive()
    archive.add(2, "run_command", {"command": "npm run build"}, "vite v6\nerror: Cannot find module './Card' in src/App.jsx")
    found = archive.recall("cannot find module")
    assert found["results"][0]["step"] == 2 and "src/App.jsx" in found["results"][0]["excerpt"]
    assert archive.recall("nothing like this")["results"] == []
    with pytest.raises(ValueError):
        archive.recall(" ")


class KeeperScript:
    supports_tools = True

    def __init__(self, turns):
        self.turns, self.keeper_calls, self.seen = list(turns), [], []

    def generate(self, messages, *, model, max_tokens, **kwargs):
        if model == "gpt-4o":  # the context keeper
            self.keeper_calls.append(messages)
            return {"content": json.dumps({"goal": "Blue title", "done": ["read style.css lines 1-3"], "facts": ["h1 colour lives in style.css"]}),
                    "usage": {"prompt_tokens": 900, "completion_tokens": 60}}
        self.seen.append(list(messages))
        turn = self.turns.pop(0) if self.turns else [call("finish", summary="Done.")]
        return {"content": "", "tool_calls": turn, "usage": {"prompt_tokens": 400, "completion_tokens": 40}}


def test_long_runs_are_compacted_by_the_keeper_under_the_same_budget(monkeypatch):
    monkeypatch.setattr(agent_loop, "context_keeper", lambda engine, model: (engine.allow_model("gpt-4o"), "gpt-4o")[1])
    turns = [[call("search", pattern=f"term{index}")] for index in range(16)]
    turns += [[call("edit_file", path="style.css", old="black", new="blue")], [call("finish", summary="Done.")]]
    engine = KeeperScript(turns)
    meter = MeteredEngine(engine, "gpt-4o-mini", 1.0)
    store = FakeStore()
    agent_loop.run(store, task(), BASE, meter, policy={**POLICY, "steps_per_attempt": 30})
    _, status, report = store.finished
    assert status == "completed" and len(engine.keeper_calls) == 1
    later = engine.seen[-1]
    assert later[2].content.startswith(agent_loop.SUMMARY_PREFIX) and "h1 colour lives in style.css" in later[2].content
    assert sum(message.role == "assistant" for message in later) <= agent_loop.KEEP_TURNS + 3
    assert {entry["model"] for entry in report["cost_record"]["calls"]} == {"gpt-4o-mini", "gpt-4o"}  # one budget, two rate cards


def test_agent_reads_project_memory_and_can_add_to_it():
    store = MemoryStore()
    memory.save(store, "p" * 32, "Stack: plain HTML\nUse British spelling")

    class Script:
        supports_tools = True
        seen = []

        def generate(self, messages, *, model, max_tokens, **kwargs):
            Script.seen.append(messages)
            turns = [[call("save_memory", note="Title colour is set in style.css h1 rule")], [call("finish", summary="ok")]]
            return {"content": "", "tool_calls": turns[min(len(Script.seen) - 1, 1)], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}

    agent_loop.run(store, task(project_id="p" * 32), BASE, MeteredEngine(Script(), "gpt-4o-mini", 0.5), policy=POLICY)
    assert "Use British spelling" in Script.seen[0][0].content
    saved = memory.load(store, "p" * 32)
    assert saved["text"].endswith("- Title colour is set in style.css h1 rule") and saved["updated_by"] == "agent"
    assert memory.append(store, "p" * 32, "Title colour is set in style.css h1 rule") == saved["text"]  # no duplicates
    with pytest.raises(ValueError):
        memory.save(store, "p" * 32, "x" * 7000)


def test_memory_api_reads_and_saves(client):
    login(client)
    key = "a1" * 16
    assert client.get(f"/api/projects/{key}/memory").json()["text"] == ""
    saved = client.put(f"/api/projects/{key}/memory", json={"text": "Stack: React 19"}).json()
    assert saved["text"] == "Stack: React 19" and saved["updated_by"] == "owner"
    assert client.get(f"/api/projects/{key}/memory").json()["text"] == "Stack: React 19"
    assert client.put(f"/api/projects/{key}/memory", json={"text": "x" * 7000}).status_code == 422
    assert client.get("/api/projects/not-a-key/memory").status_code == 404

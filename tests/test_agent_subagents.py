"""Stage D: reviewer, vision and researcher subagents. No provider calls."""
import json
from contextlib import contextmanager
from decimal import Decimal

import pytest

from synvio.cloud.agent import loop as agent_loop, subagents
from synvio.cloud.metering import MeteredEngine

from test_kaelia_agent import BASE, PNG, FakeStore, POLICY, call, task


class Engine:
    supports_tools = True
    supports_images = True

    def __init__(self, turns):
        self.turns, self.helper_calls, self.seen = list(turns), [], []

    def generate(self, messages, *, model, max_tokens, **kwargs):
        if model == "gpt-4o":  # a subagent
            self.helper_calls.append(messages)
            return {"content": json.dumps({"verdict": "changes_needed", "issues": [{"file": "style.css", "problem": "h1 still black on mobile", "fix": "set colour in the base rule"}],
                                           "summary": "One requirement missing."}), "usage": {"prompt_tokens": 700, "completion_tokens": 90}}
        self.seen.append(list(messages))
        turn = self.turns.pop(0) if self.turns else [call("finish", summary="Done.")]
        return {"content": "", "tool_calls": turn, "usage": {"prompt_tokens": 400, "completion_tokens": 40}}


@pytest.fixture
def helper_model(monkeypatch):
    def model(self, role):
        self.meter.allow_model("gpt-4o")
        return {"model": "gpt-4o", "name": f"{role} model"}
    monkeypatch.setattr(subagents.Subagents, "_model", model)


def test_reviewer_sees_the_diff_and_the_request_and_is_billed_to_the_task(helper_model):
    engine = Engine([[call("edit_file", path="style.css", old="color: black", new="color: blue")],
                     [call("delegate", role="reviewer", goal="Check the title colour requirement")], [call("finish", summary="Blue.")]])
    store = FakeStore()
    agent_loop.run(store, task(), BASE, MeteredEngine(engine, "gpt-4o-mini", 0.5), policy=POLICY)
    _, status, report = store.finished
    review = engine.helper_calls[0][1].content
    assert "-h1 { color: black; }" in review and "+h1 { color: blue; }" in review and "make it blue" in review
    tool_reply = [message.content for message in engine.seen[2] if message.role == "tool"][-1]
    assert '"verdict": "changes_needed"' in tool_reply and "h1 still black on mobile" in tool_reply
    assert {call_["model"] for call_ in report["cost_record"]["calls"]} == {"gpt-4o-mini", "gpt-4o"}
    assert any(event.get("command") == "delegate reviewer" for event in store.events)


def test_vision_needs_images_and_receives_them(helper_model):
    helpers = subagents.Subagents(MeteredEngine(Engine([]), "gpt-4o-mini", 0.5), request="Blue title", baseline=BASE, images=[PNG])
    with pytest.raises(ValueError, match="No images"):
        helpers.run("vision", "Is the title blue?", "", "screenshots", BASE, [])
    engine = helpers.meter.engine
    helpers.run("vision", "Is the title blue?", "", "reference", BASE, [])
    assert engine.helper_calls[0][1].images == [PNG]


def test_research_is_one_bounded_search_billed_to_the_task(monkeypatch):
    class Provider:
        web_search = True

        def generate(self, messages, *, model, max_tokens):
            return {"content": "Vite 6 requires Node 18+.", "sources": [{"title": "Vite docs", "url": "https://vite.dev/guide/"}],
                    "usage": {"prompt_tokens": 800, "completion_tokens": 50}, "web_search_calls": 1}

    @contextmanager
    def fake_engine():
        yield Provider()
    import synvio.cloud.web_research as web_research
    monkeypatch.setattr(web_research, "engine", fake_engine)
    meter = MeteredEngine(Engine([]), "gpt-4o-mini", 0.5)
    result = subagents.Subagents(meter, request="x", baseline=BASE, images=[]).run("researcher", "Which Node version does Vite 6 need?", "", "none", BASE, [])
    assert result["sources"][0]["url"].startswith("https://vite.dev") and meter.calls[0]["subagent"]
    assert meter.spent > 0 and meter.spent >= Decimal("0.01")  # includes the search fee


def test_delegation_is_limited_per_run(helper_model):
    helpers = subagents.Subagents(MeteredEngine(Engine([]), "gpt-4o-mini", 0.5), request="x", baseline=BASE, images=[])
    changed = {**BASE, "app.js": "console.log('changed')\n"}
    for _ in range(subagents.MAX_DELEGATIONS):
        helpers.run("reviewer", "Review the change", "", "none", changed, [])
    with pytest.raises(ValueError, match="limit"):
        helpers.run("reviewer", "Review again", "", "none", changed, [])
    with pytest.raises(ValueError, match="no change"):
        subagents.Subagents(helpers.meter, request="x", baseline=BASE, images=[]).run("reviewer", "Review", "", "none", BASE, [])

"""AI motion drafting: routed model, contract checks, caching, metering. No provider calls."""
import json

import pytest

from synvio.cloud import model_router

from test_routing_settings import catalog, vercel  # noqa: F401  (fixture and helper)
from test_cloud_api import client, login  # noqa: F401

MODULE = """export const duration = 4;
export const loop = true;
export function setup({ canvas }) { return canvas.getContext('2d'); }
export function render(ctx, t, { width, height }) { ctx.fillRect(0, 0, width * t / 4, height); }"""


@pytest.fixture
def drafted(monkeypatch, catalog):
    calls = []

    def generate(self, messages, *, model, **kwargs):
        calls.append({"model": model, "messages": messages, **kwargs})
        content = json.dumps({"title": "Bar", "summary": "A bar grows.", "code": MODULE})
        return {"content": content, "usage": {"prompt_tokens": 900, "completion_tokens": 300, "synvio_cost_usd": "0.002"}}
    monkeypatch.setattr(model_router.RoutedEngine, "generate", generate)
    return calls


def body(**extra):
    return {"request_id": "d" * 32, "prompt": "A logo spinning in 3D", "ratio": "16:9", **extra}


def test_draft_uses_the_motion_role_and_is_cached(client, drafted):
    login(client)
    reply = client.post("/api/motion/draft", json=body())
    assert reply.status_code == 200, reply.text
    data = reply.json()
    assert data["code"] == MODULE and data["title"] == "Bar" and data["route"] == "Vercel AI Gateway"
    assert drafted[0]["response_format"] == {"type": "json_object"}
    system = drafted[0]["messages"][0].content
    assert "export function render" in system and "deterministic" in system
    assert client.post("/api/motion/draft", json=body()).json() == data and len(drafted) == 1  # same request id: no second call


def test_repairs_send_the_failing_code_and_error(client, drafted):
    login(client)
    client.post("/api/motion/draft", json=body(request_id="e" * 32, previous_code=MODULE, error="render at 1.00s: x is not defined"))
    texts = [message.content for message in drafted[0]["messages"]]
    assert any("x is not defined" in text for text in texts) and any(json.dumps(MODULE)[1:-1] in text for text in texts)


def test_code_outside_the_contract_is_refused(client, monkeypatch, catalog):
    login(client)
    monkeypatch.setattr(model_router.RoutedEngine, "generate", lambda self, messages, **kwargs: {
        "content": json.dumps({"title": "x", "code": "console.log('no exports')"}), "usage": {"prompt_tokens": 10, "completion_tokens": 5, "synvio_cost_usd": "0.0001"}})
    assert client.post("/api/motion/draft", json=body()).status_code == 502


def test_without_a_connected_gateway_nothing_is_called(client, monkeypatch):
    login(client)
    monkeypatch.delenv("SYNVIO_ENABLE_GATEWAY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(model_router.RoutedEngine, "generate", lambda *args, **kwargs: pytest.fail("No model call expected"))
    reply = client.post("/api/motion/draft", json=body())
    assert reply.status_code == 503 and "Connect Vercel AI Gateway" in reply.json()["detail"]


def test_cut_off_output_is_refused_even_when_the_json_was_repaired():
    from fastapi import HTTPException
    from synvio.cloud.motion_code import parse
    whole = json.dumps({"title": "Bar", "code": MODULE})
    cut = json.dumps({"title": "Bar", "code": MODULE[:-40]})  # a route "healed" the JSON around cut-off code
    assert parse(whole, "stop")["code"] == MODULE
    for content, reason in ((whole, "length"), (cut, None)):
        with pytest.raises(HTTPException) as caught:
            parse(content, reason)
        assert caught.value.status_code == 502 and "ran out of output space" in caught.value.detail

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
    plans = []
    calls = type("Calls", (list,), {})()

    def generate(self, messages, *, model, **kwargs):
        if "senior motion designer" in messages[0].content:
            plans.append(messages)
            return {"content": json.dumps({"direction": "**Concept** A bar grows across ten seconds.", "skills": ["easing", "no-such-skill"]}), "usage": {"prompt_tokens": 100, "completion_tokens": 50, "synvio_cost_usd": "0.0005"}}
        calls.append({"model": model, "messages": messages, **kwargs})
        content = json.dumps({"title": "Bar", "summary": "A bar grows.", "code": MODULE})
        return {"content": content, "usage": {"prompt_tokens": 900, "completion_tokens": 300, "synvio_cost_usd": "0.002"}}
    monkeypatch.setattr(model_router.RoutedEngine, "generate", generate)
    calls.plans = plans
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


PNG = "data:image/png;base64," + __import__("base64").b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()


def test_vision_models_see_the_reference_image(client, drafted, monkeypatch):
    from synvio.cloud import motion_code
    from synvio.cloud import images
    monkeypatch.setattr(motion_code, "routed_vision", lambda model: True)
    monkeypatch.setattr(images, "routed_vision", lambda model: True)
    login(client)
    assert client.post("/api/motion/draft", json=body(request_id="f" * 32, has_image=True, images=[PNG])).status_code == 200
    first = drafted[0]["messages"][1]
    assert first.images == [PNG] and "follow this artwork" in first.content


def test_models_without_vision_get_no_image(client, drafted, monkeypatch):
    from synvio.cloud import motion_code
    monkeypatch.setattr(motion_code, "routed_vision", lambda model: False)
    login(client)
    assert client.post("/api/motion/draft", json=body(request_id="a" * 32, has_image=True, images=[PNG])).status_code == 200
    assert not drafted[0]["messages"][1].images and "cannot see it" in drafted[0]["messages"][1].content


def test_revisions_keep_the_original_request(client, drafted):
    login(client)
    client.post("/api/motion/draft", json=body(request_id="b" * 32, prompt="make it smaller and darker",
                                               previous_code=MODULE, original_prompt="A rounded logo spinning in 3D"))
    texts = [message.content for message in drafted[0]["messages"]]
    assert "Request: A rounded logo spinning in 3D" in texts[1]
    assert "Change: make it smaller and darker" in texts[3] and "Keep everything" in texts[3]


def test_drafts_are_saved_in_the_chat_conversation(client, drafted):
    login(client)
    first = client.post("/api/motion/draft", json=body(request_id="c" * 32, prompt="zrób logo w 3D")).json()
    assert first["conversation_id"] == "c" * 32 and [item["role"] for item in first["messages"]] == ["user", "assistant"]
    assert first["messages"][1]["motion"]["code"] == MODULE and first["messages"][1]["content"].startswith("Gotowe")
    second = client.post("/api/motion/draft", json=body(request_id="1" * 32, prompt="pomniejsz je", previous_code=MODULE,
                                                         original_prompt="zrób logo w 3D", conversation_id="c" * 32)).json()
    assert second["conversation_id"] == "c" * 32 and second["messages"][1]["motion"]["prompt"] == "zrób logo w 3D"
    saved = client.get("/api/conversations/" + "c" * 32).json()
    assert [item["kind"] for item in saved["messages"]] == ["motion"] * 4
    assert any(item["id"] == "c" * 32 for item in client.get("/api/conversations").json()["items"])


def test_drafts_started_by_the_chat_tool_add_only_kaelias_reply(client, drafted):
    login(client)
    reply = client.post("/api/motion/draft", json=body(request_id="2" * 32, from_chat=True)).json()
    assert [item["role"] for item in reply["messages"]] == ["assistant"]


def test_an_svg_logo_is_sent_as_exact_vector_with_a_tested_example(client, drafted):
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" rx="3" fill="#242424"/></svg>'
    login(client)
    reply = client.post("/api/motion/draft", json=body(request_id="3" * 32, svg=svg)).json()
    ask = drafted[0]["messages"][1].content
    assert svg in ask and "THREE.SVGLoader().parse(svg)" in ask
    assert "THREE.SVGLoader" in drafted[0]["messages"][0].content and "svg }" in drafted[0]["messages"][0].content
    assert reply["messages"][-1]["motion"]["svg"] == svg


def test_a_plan_comes_first_and_reaches_the_code_and_the_chat(client, drafted):
    login(client)
    reply = client.post("/api/motion/draft", json=body(request_id="5" * 32)).json()
    assert len(drafted.plans) == 1 and drafted[0]["max_tokens"] >= 12000
    assert "Art direction" in drafted[0]["messages"][1].content and "ten seconds" in drafted[0]["messages"][1].content
    assert "ten seconds" in reply["messages"][-1]["content"]
    assert "language of the user" in drafted[0]["messages"][0].content


def test_repairs_skip_the_plan(client, drafted):
    login(client)
    client.post("/api/motion/draft", json=body(request_id="6" * 32, previous_code=MODULE, error="boom"))
    assert not drafted.plans and len(drafted) == 1


def test_the_plan_picks_skills_and_the_code_call_gets_them(client, drafted):
    login(client)
    client.post("/api/motion/draft", json=body(request_id="7" * 32))
    assert "Skills available:" in drafted.plans[0][1].content and "- easing:" in drafted.plans[0][1].content
    ask = drafted[0]["messages"][1].content
    assert "Skills chosen for this piece" in ask and "Easing curves" in ask and "no-such-skill" not in ask


COMPOSITION_MODULE = """import { AbsoluteFill, useCurrentFrame, interpolate } from 'remotion'
export const composition = { durationInFrames: 300, fps: 30 }
export default function Video() {
  const frame = useCurrentFrame()
  return <AbsoluteFill style={{ background: '#111', opacity: interpolate(frame, [0, 30], [0, 1]) }} />
}"""


@pytest.fixture
def composed(monkeypatch, catalog):
    calls = []

    def generate(self, messages, *, model, **kwargs):
        calls.append(messages)
        if "senior motion designer" in messages[0].content:
            content = {"direction": "**Concept** Three scenes of kinetic type.", "skills": [], "engine": "remotion"}
        else:
            content = {"title": "Type", "summary": "Words arrive.", "code": COMPOSITION_MODULE}
        return {"content": json.dumps(content), "usage": {"prompt_tokens": 100, "completion_tokens": 50, "synvio_cost_usd": "0.0005"}}
    monkeypatch.setattr(model_router.RoutedEngine, "generate", generate)
    return calls


def test_the_plan_can_choose_a_remotion_composition(client, composed):
    login(client)
    reply = client.post("/api/motion/draft", json=body(request_id="8" * 32, prompt="Kinetic typography in three scenes")).json()
    assert reply["engine"] == "remotion" and reply["code"] == COMPOSITION_MODULE
    assert "Remotion composition" in composed[1][0].content and "export default function Video" in composed[1][0].content
    assert reply["messages"][-1]["motion"]["engine"] == "remotion"


def test_a_chosen_engine_wins_and_its_contract_is_checked(client, composed):
    login(client)
    # Asked for the canvas engine, the composition module does not follow its contract.
    assert client.post("/api/motion/draft", json=body(request_id="9" * 32, engine="canvas")).status_code == 502
    assert "Remotion" not in composed[-1][0].content
    reply = client.post("/api/motion/draft", json=body(request_id="a" * 32, engine="remotion", previous_code=COMPOSITION_MODULE, error="x is not defined"))
    assert reply.status_code == 200 and reply.json()["engine"] == "remotion"
    assert client.post("/api/motion/draft", json=body(request_id="b" * 32, engine="flash")).status_code == 422


def test_cut_off_output_is_refused_even_when_the_json_was_repaired():
    from fastapi import HTTPException
    from synvio.cloud.motion_code import parse
    whole = json.dumps({"title": "Bar", "code": MODULE})
    cut = json.dumps({"title": "Bar", "code": MODULE.rstrip()[:-3]})  # a route "healed" the JSON around cut-off code
    assert parse(whole, "canvas", "stop")["code"] == MODULE
    for content, reason in ((whole, "length"), (cut, None)):
        with pytest.raises(HTTPException) as caught:
            parse(content, "canvas", reason)
        assert caught.value.status_code == 502

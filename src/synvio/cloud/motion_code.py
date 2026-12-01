"""AI motion: a routed model writes a self-contained animation module the browser runs.

The module runs in a sandboxed iframe (no cookies, no API access), is rendered
frame by frame from ``render(state, t)`` and recorded locally, so there is no
video-model charge. Runtime errors come back here once for an automatic repair.
"""
import asyncio
import json
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .metering import BudgetExceeded, MeteredEngine
from .store import Store

router = APIRouter(prefix="/api/motion")
MAX_CODE = 24_000
OUTPUT_TOKENS = 12_000  # reasoning models spend ~2k tokens thinking before the module itself
RATIOS = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1080, 1080), "4:5": (1080, 1350)}

CONTRACT = """You write one self-contained JavaScript ES module that renders an animation for Kaelia's motion player.

Contract (follow exactly):
- export const duration = <seconds, 2-20>;
- export const loop = <true|false>;  // true when the motion should loop seamlessly
- export function setup({ canvas, width, height, THREE, image }) { ...; return state; }
- export function render(state, t, { width, height }) { ... }   // draw the frame at time t (seconds)

Rules:
- render must be deterministic: the same t gives the same frame. No Date, no performance.now, no unseeded Math.random (write a small seeded PRNG if you need noise).
- Draw only into the given canvas. For 3D use THREE (three.js, already provided; do not import it) with
  new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true }) and call renderer.render(scene, camera) inside render.
  For 2D use canvas.getContext('2d'). Pick whichever fits the request; real 3D rotation needs THREE.
- No network, no imports, no DOM outside the canvas, no external fonts or images. `image` is the optional user reference
  (an HTMLImageElement or null); use it when given (e.g. as a texture or drawn bitmap).
- Build shapes from geometry and paths yourself (e.g. THREE.Shape + ExtrudeGeometry for a 3D logo, lights and a camera).
  Recreate brand marks only as simple generic shapes; do not claim to reproduce official artwork.
- Ease motion smoothly; for loops make the last frame match the first. Keep text legible and inside safe margins.
- Keep the module under 18,000 characters, readable, with short comments.

Reply with JSON only: {"title": "<short title>", "summary": "<one sentence on what it shows>", "code": "<the module>"}"""


class Draft(BaseModel):
    prompt: str = Field(min_length=3, max_length=3500)
    ratio: str = Field(default="16:9", pattern=r"^(?:16:9|9:16|1:1|4:5)$")
    has_image: bool = False
    previous_code: str | None = Field(default=None, max_length=MAX_CODE)
    error: str | None = Field(default=None, max_length=2000)
    request_id: str = Field(pattern=r"^[a-f0-9]{32}$")


def motion_model():
    from .model_roles import resolve
    from .routing_settings import current
    resolved = resolve("motion", current())
    if not resolved:
        raise HTTPException(503, "No connected model can write motion code yet. Connect Vercel AI Gateway or OpenRouter (with credits) in the server settings.")
    return resolved


def messages_for(body):
    from openjarvis.core.types import Message, Role
    width, height = RATIOS[body.ratio]
    ask = f"Canvas: {width}x{height} ({body.ratio}). Reference image provided: {'yes' if body.has_image else 'no'}.\nRequest: {body.prompt}"
    items = [Message(role=Role.SYSTEM, content=CONTRACT), Message(role=Role.USER, content=ask)]
    if body.previous_code:
        items.append(Message(role=Role.ASSISTANT, content=json.dumps({"title": "Current version", "summary": "", "code": body.previous_code})))
        follow = (f"The module failed in the player with this error:\n{body.error}\nFix the cause and return the full corrected module."
                  if body.error else f"Revise the current module for this request and return the full module: {body.prompt}")
        items.append(Message(role=Role.USER, content=follow))
    return items


CUT_OFF = "The model ran out of output space before the animation was finished. Nothing was applied; try again or simplify the request."


def parse(content, finish_reason=None):
    if finish_reason == "length":
        raise HTTPException(502, CUT_OFF)
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        raise HTTPException(502, "The model returned an unreadable draft. Nothing was applied; try again.") from None
    code = data.get("code") if isinstance(data, dict) else None
    if not isinstance(code, str) or not 40 <= len(code) <= MAX_CODE or "export function render" not in code or "export function setup" not in code:
        raise HTTPException(502, "The model's code does not follow the motion contract. Nothing was applied; try again.")
    if not code.rstrip().endswith(("}", ";")):
        raise HTTPException(502, CUT_OFF)  # a repaired, cut-off JSON string still parses
    return {"title": str(data.get("title") or "Motion")[:80], "summary": str(data.get("summary") or "")[:300], "code": code}


@router.post("/draft")
async def draft(body: Draft):
    from synvio.config import SYNVIOConfig
    from .gateway import engine_for
    from .routing_settings import load, provider_budget
    store = Store()
    cached = store.get_json("motion-draft", body.request_id)
    if cached:
        return cached
    if not store.allow_paid_request():
        raise HTTPException(429, "Your daily request limit has been reached. No model was called.")
    chosen = motion_model()
    model = chosen["model"]
    budget = provider_budget(load()["budgets"]["chat"])

    def persist(event):
        store.put_json("chat-cost", body.request_id, {"id": body.request_id, "conversation_id": None, "kind": "motion", **event})
        store.call("ZADD", store.key("chat-cost-history"), time.time(), body.request_id)

    def run():
        with engine_for(SYNVIOConfig(provider="openai", engine="cloud", model_override=model)) as engine:
            meter = MeteredEngine(engine, model, budget, persist)
            result = meter.generate(messages_for(body), model=model, max_tokens=OUTPUT_TOKENS, temperature=0.4, response_format={"type": "json_object"})
            return result, meter.summary()
    try:
        result, cost = await asyncio.to_thread(run)
    except BudgetExceeded as exc:
        raise HTTPException(409, str(exc)) from None
    except Exception as exc:
        if getattr(exc, "releases_reservation", False):
            raise HTTPException(402, str(exc)) from None
        raise
    reply = {**parse(result.get("content"), result.get("finish_reason")), "model": chosen["name"], "route": chosen["route_label"], "ratio": body.ratio,
             "cost_usd": cost.get("service_estimated_cost_usd")}
    store.put_json("motion-draft", body.request_id, reply, expiry=24 * 60 * 60)
    return reply

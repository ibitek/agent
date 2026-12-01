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

from .images import Images, routed_vision
from .metering import BudgetExceeded, MeteredEngine
from .store import Store

router = APIRouter(prefix="/api/motion")
MAX_CODE = 24_000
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
  Recreate third-party brand marks only as simple generic shapes; do not claim to reproduce official artwork.
- When a reference image is attached it is the user's own artwork: trace its silhouette, proportions, colours and details
  faithfully (shape by shape) instead of inventing a different mark, and keep it recognisable in every frame.
- Make curves look smooth and rounded, never faceted: curveSegments >= 48, bevelEnabled with bevelSegments >= 8,
  TubeGeometry/CapsuleGeometry with enough radial segments, round line caps and joins in 2D.
- Ease motion smoothly; for loops make the last frame match the first. Keep text legible and inside safe margins.
- Keep the module under 18,000 characters, readable, with short comments.

Reply with JSON only: {"title": "<short title>", "summary": "<one sentence on what it shows>", "code": "<the module>"}"""


class Draft(BaseModel):
    prompt: str = Field(min_length=3, max_length=3500)
    ratio: str = Field(default="16:9", pattern=r"^(?:16:9|9:16|1:1|4:5)$")
    has_image: bool = False
    # The reference itself (PNG/JPEG data URL), shown to vision models so they can follow the artwork.
    images: Images = Field(default_factory=list)
    previous_code: str | None = Field(default=None, max_length=MAX_CODE)
    # The request that produced previous_code, so a revision keeps the original intent.
    original_prompt: str | None = Field(default=None, max_length=3500)
    error: str | None = Field(default=None, max_length=2000)
    request_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    conversation_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    # Started by Kaelia's motion tool from a chat reply: the user's message is already in the chat.
    from_chat: bool = False


def motion_model():
    from .model_roles import resolve
    from .routing_settings import current
    resolved = resolve("motion", current())
    if not resolved:
        raise HTTPException(503, "No connected model can write motion code yet. Connect Vercel AI Gateway or OpenRouter (with credits) in the server settings.")
    return resolved


def messages_for(body, can_see=False):
    """The original request (with the reference image when the model can see it), then the revision or repair."""
    from openjarvis.core.types import Message, Role
    width, height = RATIOS[body.ratio]
    has_image = body.has_image or bool(body.images)
    shown = can_see and bool(body.images)
    if shown:
        note = "yes, attached below: follow this artwork closely"
    elif has_image:
        note = "yes (passed to setup() as `image`; you cannot see it, so use it as a texture or drawn bitmap)"
    else:
        note = "no"
    revising = bool(body.previous_code) and not body.error
    first = (body.original_prompt or body.prompt) if body.previous_code else body.prompt
    ask = f"Canvas: {width}x{height} ({body.ratio}). Reference image provided: {note}.\nRequest: {first}"
    items = [Message(role=Role.SYSTEM, content=CONTRACT), Message(role=Role.USER, content=ask, images=body.images if shown else None)]
    if body.previous_code:
        items.append(Message(role=Role.ASSISTANT, content=json.dumps({"title": "Current version", "summary": "", "code": body.previous_code})))
        follow = (f"The module failed in the player with this error:\n{body.error}\nFix the cause and return the full corrected module."
                  if not revising else
                  "Revise the current module. Keep everything the change below does not mention (subject, shapes, colours, "
                  f"motion), apply the change precisely and return the full module.\nChange: {body.prompt}")
        items.append(Message(role=Role.USER, content=follow))
    return items


def remember(store, body, reply):
    """Record the request and the drafted version in the chat conversation, so it survives reloads."""
    from .assistant import get_conversation, polish_context
    value = body.conversation_id or body.request_id
    try:
        conversation = get_conversation(store, value) if body.conversation_id else None
    except HTTPException:
        conversation, value = None, body.request_id  # expired: start a fresh one instead of losing the draft
    if conversation is None:
        conversation = {"id": value, "title": body.prompt[:80], "messages": [], "last_task_id": None, "project_id": value}
    if any(item.get("id") == body.request_id for item in conversation["messages"]):
        return value, []
    now = time.time()
    user = {"id": body.request_id, "role": "user", "content": body.prompt, "image_count": len(body.images), "kind": "motion", "created_at": now}
    polish = polish_context([*conversation["messages"], user])
    verb = ("Poprawiłam animację" if polish else "I revised the animation") if body.previous_code and not body.error else (
        "Naprawiłam animację" if polish else "I fixed the animation") if body.error else (
        "Gotowe, oto animacja" if polish else "Here is the animation")
    motion = {key: reply.get(key) for key in ("title", "summary", "code", "model", "route", "ratio", "cost_usd")}
    motion["prompt"] = body.original_prompt or body.prompt if body.previous_code else body.prompt
    assistant = {"id": body.request_id + "-reply", "role": "assistant", "kind": "motion",
                 "content": f"{verb}: **{reply['title']}**. {reply['summary']}".strip(), "motion": motion,
                 "cost_record": store.get_json("chat-cost", body.request_id), "inspection": [], "local_response": False, "created_at": now}
    added = [assistant] if body.from_chat else [user, assistant]
    conversation["messages"] += added
    conversation["updated_at"] = now
    store.put_json("conversation", value, conversation)
    store.call("ZADD", store.key("conversations"), now, value)
    return value, added


def parse(content):
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        raise HTTPException(502, "The model returned an unreadable draft. Nothing was applied; try again.") from None
    code = data.get("code") if isinstance(data, dict) else None
    if not isinstance(code, str) or not 40 <= len(code) <= MAX_CODE or "export function render" not in code or "export function setup" not in code:
        raise HTTPException(502, "The model's code does not follow the motion contract. Nothing was applied; try again.")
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
    if body.conversation_id:
        existing = store.get_json("conversation", body.conversation_id)
        if existing and len(existing.get("messages", [])) >= 99:
            raise HTTPException(409, "This conversation is full. Start a new conversation. No model was called.")
    if not store.allow_paid_request():
        raise HTTPException(429, "Your daily request limit has been reached. No model was called.")
    chosen = motion_model()
    model = chosen["model"]
    budget = provider_budget(load()["budgets"]["chat"])
    can_see = bool(body.images) and routed_vision(model)

    def persist(event):
        store.put_json("chat-cost", body.request_id, {"id": body.request_id, "conversation_id": body.conversation_id or body.request_id, "kind": "motion", **event})
        store.call("ZADD", store.key("chat-cost-history"), time.time(), body.request_id)

    def run():
        with engine_for(SYNVIOConfig(provider="openai", engine="cloud", model_override=model)) as engine:
            meter = MeteredEngine(engine, model, budget, persist)
            result = meter.generate(messages_for(body, can_see), model=model, max_tokens=9000, temperature=0.3, response_format={"type": "json_object"})
            return result, meter.summary()
    try:
        result, cost = await asyncio.to_thread(run)
    except BudgetExceeded as exc:
        raise HTTPException(409, str(exc)) from None
    except Exception as exc:
        if getattr(exc, "releases_reservation", False):
            raise HTTPException(402, str(exc)) from None
        raise
    reply = {**parse(result.get("content")), "model": chosen["name"], "route": chosen["route_label"], "ratio": body.ratio,
             "cost_usd": cost.get("service_estimated_cost_usd"), "saw_reference": can_see}
    # The chat conversation is the durable history; a short lock keeps a parallel chat reply from overwriting it.
    lock = store.key("conversation-lock", body.conversation_id or body.request_id)
    for _ in range(20):
        if store.call("SET", lock, body.request_id, "NX", "EX", 15):
            break
        await asyncio.sleep(0.5)
    else:
        lock = None
    try:
        conversation_id, messages = remember(store, body, reply)
    finally:
        if lock:
            store.call("EVAL", "if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) else return 0 end", 1, lock, body.request_id)
    reply = {**reply, "conversation_id": conversation_id, "messages": messages}
    store.put_json("motion-draft", body.request_id, reply, expiry=24 * 60 * 60)
    return reply

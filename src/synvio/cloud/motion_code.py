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
MAX_CODE = 40_000
RATIOS = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1080, 1080), "4:5": (1080, 1350)}

CONTRACT = """You write one self-contained JavaScript ES module that renders an animation for Kaelia's motion player.

Contract (follow exactly):
- export const duration = <seconds, 2-60: as long as the story needs, do not default to 5>;
- export const loop = <true|false>;  // true when the motion should loop seamlessly
- export function setup({ canvas, width, height, THREE, image, svg }) { ...; return state; }
- export function render(state, t, { width, height }) { ... }   // draw the frame at time t (seconds)

Rules:
- render must be deterministic: the same t gives the same frame. No Date, no performance.now, no unseeded Math.random (write a small seeded PRNG if you need noise).
- Draw only into the given canvas. For 3D use THREE (three.js, already provided; do not import it) with
  new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true }) and call renderer.render(scene, camera) inside render.
  For 2D use canvas.getContext('2d'). Pick whichever fits the request; real 3D rotation needs THREE.
  THREE also carries these addons: THREE.SVGLoader, THREE.RoomEnvironment (scene.environment = new THREE.PMREMGenerator(renderer)
  .fromScene(new THREE.RoomEnvironment(), 0.04).texture for soft studio reflections), THREE.RoundedBoxGeometry and
  THREE.BufferGeometryUtils, post-processing (THREE.EffectComposer, RenderPass, UnrealBloomPass, ShaderPass, OutputPass: use
  composer.render() inside render for bloom/glow), THREE.Reflector and THREE.SimplexNoise. Use MeshPhysicalMaterial with clearcoat for glossy objects and renderer.toneMapping = THREE.ACESFilmicToneMapping.
- No network, no imports, no DOM outside the canvas, no external fonts or images. `image` is the optional user reference
  (an HTMLImageElement or null); use it when given (e.g. as a texture or drawn bitmap).
- Build shapes from geometry and paths yourself (e.g. THREE.Shape + ExtrudeGeometry for a 3D logo, lights and a camera).
  Recreate third-party brand marks only as simple generic shapes; do not claim to reproduce official artwork.
- When `svg` is given (a string) it is the exact vector of the user's logo: build the logo from it, never redraw it by hand.
  const data = new THREE.SVGLoader().parse(svg); for each path: fills via THREE.SVGLoader.createShapes(path) and strokes
  via THREE.SVGLoader.pointsToStroke(subPath.getPoints(), path.userData.style) (skip fill/stroke 'none'), ExtrudeGeometry
  with small bevels, a material in path.color, each path slightly in front of the previous one (z += depth) so layers keep
  their SVG order. Put everything in a group, flip it (group.scale.y = -1), call group.updateMatrixWorld(true), centre it
  with a Box3 and scale it to fit.
  Give it real depth: a large soft bevel on the main body (rounded like a pillow), dark inset panels as glossy glass sunk
  into the body, and small features such as eyes as separate emissive pieces floating in front of the panel (they may bob
  or blink) instead of flat colour on colour. The example below does this.
- When a reference image is attached it is the user's own artwork: trace its silhouette, proportions, colours and details
  faithfully (shape by shape) instead of inventing a different mark, and keep it recognisable in every frame.
- Make curves look smooth and rounded, never faceted: curveSegments >= 48, bevelEnabled with bevelSegments >= 8,
  TubeGeometry/CapsuleGeometry with enough radial segments, round line caps and joins in 2D.
- Ease motion smoothly; for loops make the last frame match the first. Keep text legible and inside safe margins.
- Aim for the polish of a professional motion-design piece, not a demo: a clear structure with several beats (intro, build,
  hero moment, resolve) laid out over the whole duration; layered depth (background, midground, hero, foreground details,
  particles or atmosphere); considered colour (one palette, 1 accent) and typography; cinematic camera moves (slow dolly,
  parallax, orbit) instead of a static frame; secondary motion (overshoot, follow-through, stagger, drifting light).
  Write helper easings (easeInOutCubic, easeOutBack, easeOutExpo), a seeded PRNG and smoothstep, and drive everything from t.
  In 2D use gradients, shadowBlur glow, globalCompositeOperation 'lighter', clipping and many layered shapes; in 3D use
  lighting rigs, environment reflections, bloom, fog and depth. Never leave the screen empty or static.
- Write title and summary in the language of the user's request.
- Keep the module under 30,000 characters, readable, with short comments.

Reply with JSON only: {"title": "<short title>", "summary": "<one sentence on what it shows>", "code": "<the module>"}"""


# A working module for an SVG logo (tested in the player); the model adapts it instead of guessing the API.
SVG_EXAMPLE = """export const loop = true
export function setup({ canvas, width, height, THREE, svg }) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true, alpha: true })
  renderer.setSize(width, height, false)
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  const scene = new THREE.Scene()
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new THREE.RoomEnvironment(), 0.04).texture
  const camera = new THREE.PerspectiveCamera(30, width / height, 0.1, 100)
  camera.position.set(0, 0, 9)
  const key = new THREE.DirectionalLight(0xffffff, 1.4); key.position.set(-4, 3, 5); scene.add(key)
  const logo = new THREE.Group(), eyes = []
  let front = 0, headBack = 0, headFront = 0, screenFront = 0
  const extrude = (shape, depth, bevel) => new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 12, curveSegments: 48 })
  const put = (geometry, material, back) => {
    geometry.computeBoundingBox()
    const mesh = new THREE.Mesh(geometry, material)
    mesh.position.z = back - geometry.boundingBox.min.z
    logo.add(mesh)
    return { mesh, front: back + geometry.boundingBox.max.z - geometry.boundingBox.min.z }
  }
  for (const path of new THREE.SVGLoader().parse(svg).paths) {
    const style = path.userData.style
    const colour = new THREE.Color(path.color), lum = colour.r * 0.3 + colour.g * 0.59 + colour.b * 0.11
    if (style.fill && style.fill !== 'none') for (const shape of THREE.SVGLoader.createShapes(path)) {
      const size = new THREE.Box2(); shape.getPoints(12).forEach(p => size.expandByPoint(p))
      const w = size.max.x - size.min.x
      if (lum < 0.12 && w > 20) {
        // the screen: dark glass sunk into the head, so the face has a centre
        const m = new THREE.MeshPhysicalMaterial({ color: path.color, roughness: 0.05, metalness: 0.2, clearcoat: 1, clearcoatRoughness: 0.03 })
        const r = put(extrude(shape, 1, 1), m, headFront - 2.5); screenFront = r.front
      } else if (lum > 0.8 && w < 10) {
        // an eye: its own glowing piece that floats in front of the screen
        const m = new THREE.MeshStandardMaterial({ color: '#ffffff', emissive: '#ffffff', emissiveIntensity: 0.9, roughness: 0.3 })
        const r = put(extrude(shape, 1.5, 0.8), m, screenFront + 3.5); eyes.push(r.mesh)
      } else if (lum > 0.8) {
        // the head: a soft pillow, rounded all around
        const m = new THREE.MeshPhysicalMaterial({ color: path.color, roughness: 0.35, clearcoat: 0.8, clearcoatRoughness: 0.2 })
        headBack = front - 1
        const r = put(extrude(shape, 5, 4), m, headBack); front = headFront = r.front
      } else {
        const m = new THREE.MeshPhysicalMaterial({ color: path.color, roughness: 0.35, clearcoat: 0.8, clearcoatRoughness: 0.2 })
        const ear = colour.r > colour.b + 0.2
        const r = put(extrude(shape, ear ? 4 : 2, ear ? 1.6 : 0.8), m, ear ? headBack + 2 : front - 0.5)
        if (!ear) front = r.front
      }
    }
    if (style.stroke && style.stroke !== 'none') for (const sub of path.subPaths) {
      const geometry = THREE.SVGLoader.pointsToStroke(sub.getPoints(64), style)
      if (geometry) put(geometry, new THREE.MeshPhysicalMaterial({ color: style.stroke, roughness: 0.35, clearcoat: 0.8 }), front - 0.5)
    }
  }
  logo.scale.set(0.05, -0.05, 0.05)
  logo.updateMatrixWorld(true)
  const box = new THREE.Box3().setFromObject(logo), centre = box.getCenter(new THREE.Vector3())
  logo.position.sub(centre)
  const pivot = new THREE.Group(); pivot.add(logo); scene.add(pivot)
  return { renderer, scene, camera, pivot, eyes }
}
export function render({ renderer, scene, camera, pivot, eyes }, t) {
  const a = (t / duration) * Math.PI * 2
  pivot.rotation.set(-0.12, Math.sin(a) * 0.6, -0.1)
  eyes.forEach((eye, i) => { eye.position.y = (eye.userData.y ??= eye.position.y) + Math.sin(a * 2 + i) * 0.6; eye.scale.y = (t % 4) > 3.85 ? 0.12 : 1 })
  renderer.render(scene, camera)
}
"""

COMPOSITION = """You write one Remotion composition (React + Remotion) as a single JavaScript module with JSX for Kaelia's player.
It is previewed with @remotion/player and exported to MP4 in the browser, frame by frame.

Contract (follow exactly):
- export const composition = { durationInFrames: <frames>, fps: 30 };   // 2-60 s; as long as the story needs, never default to 5 s
- export default function Video({ image, svg }) { ... }                  // the whole piece; width and height come from useVideoConfig()
  `image` is the optional reference as a data URL (use <Img src={image} />), `svg` the optional exact SVG logo markup as a string.

Imports allowed (nothing else exists):
  import React, { useMemo } from 'react'
  import { AbsoluteFill, Sequence, Series, Img, interpolate, spring, Easing, useCurrentFrame, useVideoConfig, random, interpolateColors } from 'remotion'
  import { TransitionSeries, linearTiming, springTiming } from '@remotion/transitions'
  import { fade } from '@remotion/transitions/fade'      // also slide, wipe, flip, clock-wipe, none
  import { Rect, Circle, Triangle, Star, Ellipse } from '@remotion/shapes'
  import { noise2D, noise3D } from '@remotion/noise'
  import { evolvePath, interpolatePath, getLength } from '@remotion/paths'

Rules:
- Everything is a function of useCurrentFrame(): no useState animation, no setTimeout, no requestAnimationFrame, no Date,
  no Math.random (use random('seed') from remotion). The same frame must always render the same picture.
- Structure the piece with <Sequence from={...} durationInFrames={...}> or <TransitionSeries> scenes; each scene its own small component.
- Animate with spring({ frame, fps, config: { damping: 12-200 } }) and interpolate(frame, [a, b], [x, y], { extrapolateLeft: 'clamp',
  extrapolateRight: 'clamp', easing: Easing.bezier(...) }). Stagger lists and letters by a few frames each.
- Style with inline styles only. Use system-ui / sans-serif fonts (no external fonts, images or network). Size text from the frame
  height so every format works, keep it inside a 10% safe margin, contrast at least 4.5:1.
- An SVG logo: render it with <div dangerouslySetInnerHTML={{ __html: svg }} /> inside a sized box (never redraw it) and animate the box.
- Aim for the polish of a professional motion-design piece: several beats over the whole duration, layered depth (background,
  midground, hero, foreground), one palette with one accent, secondary motion, a clear hero moment, a clean ending.
- Write title and summary in the language of the user's request. Keep the module under 30,000 characters, readable, with short comments.

Reply with JSON only: {"title": "<short title>", "summary": "<one sentence on what it shows>", "code": "<the module>"}"""

ENGINES = ("canvas", "remotion")


class Draft(BaseModel):
    prompt: str = Field(min_length=3, max_length=3500)
    ratio: str = Field(default="16:9", pattern=r"^(?:16:9|9:16|1:1|4:5)$")
    has_image: bool = False
    # The reference itself (PNG/JPEG data URL), shown to vision models so they can follow the artwork.
    images: Images = Field(default_factory=list)
    # The exact vector of the reference (an SVG logo), passed to setup() as `svg`.
    svg: str | None = Field(default=None, max_length=20_000)
    previous_code: str | None = Field(default=None, max_length=MAX_CODE)
    # The request that produced previous_code, so a revision keeps the original intent.
    original_prompt: str | None = Field(default=None, max_length=3500)
    error: str | None = Field(default=None, max_length=2000)
    request_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    conversation_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    # Started by Kaelia's motion tool from a chat reply: the user's message is already in the chat.
    from_chat: bool = False
    # canvas: the setup/render module (2D, real 3D with three.js); remotion: a React composition; auto: the plan picks.
    engine: str = Field(default="auto", pattern=r"^(?:auto|canvas|remotion)$")


def motion_model():
    from .model_roles import resolve
    from .routing_settings import current
    resolved = resolve("motion", current())
    if not resolved:
        raise HTTPException(503, "No connected model can write motion code yet. Connect Vercel AI Gateway or OpenRouter (with credits) in the server settings.")
    return resolved


def messages_for(body, can_see=False, direction=None, guidance=None, engine="canvas"):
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
    if body.svg and engine == "remotion":
        ask += "\nThe reference is also an exact SVG logo, passed to Video as `svg`; render that markup, never redraw it:\n```svg\n" + body.svg + "\n```"
    elif body.svg:
        ask += "\nThe reference is also an exact SVG vector, passed to setup() as `svg`; build the logo from it:\n```svg\n" + body.svg + "\n```\nA tested module that extrudes an SVG logo; adapt it to the request and keep its SVG parsing:\n```js\n" + SVG_EXAMPLE + "```"
    if direction:
        ask += "\n\nArt direction to follow closely (timing, camera, palette, techniques):\n" + direction
    if guidance:
        ask += "\n\nSkills chosen for this piece; apply them:\n\n" + "\n\n".join(guidance)
    items =[Message(role=Role.SYSTEM, content=COMPOSITION if engine == "remotion" else CONTRACT), Message(role=Role.USER, content=ask, images=body.images if shown else None)]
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
    motion = {key: reply.get(key) for key in ("title", "summary", "code", "model", "route", "ratio", "cost_usd", "engine")}
    motion["svg"] = body.svg
    motion["prompt"] = body.original_prompt or body.prompt if body.previous_code else body.prompt
    assistant = {"id": body.request_id + "-reply", "role": "assistant", "kind": "motion",
                 "content": (f"{verb}: **{reply['title']}**. {reply['summary']}" + (f"\n\n{reply['direction']}" if reply.get("direction") else "")).strip(), "motion": motion,
                 "cost_record": store.get_json("chat-cost", body.request_id), "inspection": [], "local_response": False, "created_at": now}
    added = [assistant] if body.from_chat else [user, assistant]
    conversation["messages"] += added
    conversation["updated_at"] = now
    store.put_json("conversation", value, conversation)
    store.call("ZADD", store.key("conversations"), now, value)
    return value, added


PLAN = """You are a senior motion designer planning an animation before it is coded. Write the art direction in the language of
the user's request, as short Markdown: **Concept**, **Look** (palette with hex colours, materials, lighting, typography),
**Camera**, **Timeline** (beats with seconds across the whole duration, 8-30 s unless the user asks otherwise; never default to 5 s),
**Techniques** (what to render with: 2D canvas layers, three.js with bloom, particles, easing). Be concrete and ambitious, under
1,500 characters, never mention code errors. When skills are listed, also pick up to three that fit this piece.
Pick the engine: "remotion" (React composition: typography, several scenes with transitions, UI and product explainers,
captions, longer edited pieces) or "canvas" (real 3D with three.js, extruded logos, particles, generative and shader-like art).
Reply with JSON only: {"direction": "<markdown>", "skills": ["<skill name>", ...], "engine": "remotion|canvas"}"""


def plan_messages(body, can_see, skill_index=""):
    from openjarvis.core.types import Message, Role
    ask = f"Request: {body.prompt}\nFormat: {body.ratio}."
    if body.original_prompt and body.previous_code:
        ask = f"Original request: {body.original_prompt}\nChange to apply to the existing animation: {body.prompt}\nFormat: {body.ratio}."
    if body.svg:
        ask += " A logo vector is supplied and must be built exactly."
    if skill_index:
        ask += "\nSkills available:\n" + skill_index
    return [Message(role=Role.SYSTEM, content=PLAN), Message(role=Role.USER, content=ask, images=body.images if can_see else None)]


def parse_direction(content):
    data = json.loads(content)
    text = data.get("direction") if isinstance(data, dict) else None
    return text.strip()[:2500] if isinstance(text, str) and len(text.strip()) > 20 else None


def parse_skills(content):
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return []
    names = data.get("skills") if isinstance(data, dict) else None
    return [name for name in names if isinstance(name, str)][:3] if isinstance(names, list) else []


def skill_guidance(names):
    """Bodies of the chosen, enabled skills of this workspace (motion and design only)."""
    from .skills import load
    store = Store()
    loaded = [load(store, name) for name in names]
    return [item["text"][:6000] for item in loaded if item]


def skill_index_for_motion():
    from .skills import index_text
    store = Store()
    return "\n".join(part for part in (index_text(store, "motion"), index_text(store, "design")) if part)


def parse_engine(content):
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    value = data.get("engine") if isinstance(data, dict) else None
    return value if value in ENGINES else None


def follows_contract(code, engine):
    if not isinstance(code, str) or not 40 <= len(code) <= MAX_CODE:
        return False
    if engine == "remotion":
        return "export default" in code and "export const composition" in code
    return "export function render" in code and "export function setup" in code


CUT_OFF = "The model ran out of output space before the animation was finished. Nothing was applied; try again or simplify the request."


def parse(content, engine="canvas", finish_reason=None):
    if finish_reason == "length":
        raise HTTPException(502, CUT_OFF)  # some routes repair cut-off JSON, so a truncated module can still parse
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        raise HTTPException(502, "The model returned an unreadable draft. Nothing was applied; try again.") from None
    code = data.get("code") if isinstance(data, dict) else None
    if not follows_contract(code, engine):
        raise HTTPException(502, "The model's code does not follow the motion contract. Nothing was applied; try again.")
    if not code.rstrip().endswith(("}", ";")):
        raise HTTPException(502, CUT_OFF)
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
            direction, guidance = None, []
            engine = body.engine if body.engine != "auto" else None
            if not body.error:
                # First a short art direction (choosing skills from the library), then the code that follows it.
                try:
                    index = skill_index_for_motion()
                except Exception:
                    index = ""
                try:
                    plan = meter.generate(plan_messages(body, can_see, index), model=model, max_tokens=2500, temperature=0.6, response_format={"type": "json_object"})
                    direction = parse_direction(plan.get("content"))
                    guidance = skill_guidance(parse_skills(plan.get("content"))) if index else []
                    engine = engine or parse_engine(plan.get("content"))
                except (ValueError, TypeError, KeyError):
                    direction = None
            engine = engine or "canvas"  # repairs of older versions and plans without a choice keep the canvas engine
            result = meter.generate(messages_for(body, can_see, direction, guidance, engine), model=model, max_tokens=16000, temperature=0.3, response_format={"type": "json_object"})
            return (result, direction, engine), meter.summary()
    try:
        (result, direction, engine), cost = await asyncio.to_thread(run)
    except BudgetExceeded as exc:
        raise HTTPException(409, str(exc)) from None
    except Exception as exc:
        if getattr(exc, "releases_reservation", False):
            raise HTTPException(402, str(exc)) from None
        raise
    reply = {**parse(result.get("content"), engine, result.get("finish_reason")), "engine": engine, "model": chosen["name"], "route": chosen["route_label"], "ratio": body.ratio,
             "cost_usd": cost.get("service_estimated_cost_usd"), "saw_reference": can_see, "direction": direction}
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

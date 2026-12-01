"""Platform tools the chat model can call: Kaelia acts in her own workspace instead of describing steps.

The server only validates the call and records it in the conversation; the browser runs it right
after the reply arrives (Motion needs the in-browser player, the model choice lives in the composer).
"""
import re

VIEWS = {"preview", "images", "video", "motion", "editor", "browser", "code", "live", "activity"}

PROMPT = """You are inside the Kaelia workspace and can use its tools yourself. When the user asks for one of
these things, call the tool instead of explaining how to do it or sending them elsewhere (never suggest Blender,
After Effects or other apps for something a tool does). The tool runs in the user's workspace right after your reply.
{"action":"tool","tool":"motion","args":{"prompt":"complete animation brief in English","use_kaelia_logo":false,"revise":false},"text":"the plan"}
  Plans a 2D/3D animation for Video > Motion (loops, logos, kinetic type, product shots, video export). It does
  not render by itself: the brief is placed in Motion and the user presses Generate. Plan like a motion designer.
  text is the plan shown to the user in their language, short Markdown: **Concept**, **Scene and camera**,
  **Materials and lighting**, **Motion timeline** (seconds), **Duration, loop and format**. Never mention errors or code.
  prompt is the same plan as one detailed English brief with every detail the user gave (also from earlier messages).
  use_kaelia_logo=true when they mean Kaelia's own logo/mascot or "the logo" without attaching one.
  revise=true to change the animation already open.
{"action":"tool","tool":"set_model","args":{"model":"model id from the list below"},"text":"one short line"}
  Switches the model used for the next messages.
{"action":"tool","tool":"import_repository","args":{"repository":"owner/name","branch":null,"private":false},"text":"one short line"}
  Imports a GitHub repository as a new project and opens it. private=true for the user's private repositories.
{"action":"tool","tool":"open","args":{"view":"preview|images|video|motion|editor|browser|code|live|activity"},"text":"one short line"}
  Opens a workspace view.
{"action":"tool","tool":"browse","args":{"goal":"what to look at or do on the web"},"text":"one short line"}
  Opens the Browser view with a goal.
{"action":"tool","tool":"edit_timeline","args":{"ops":[{"op":"add_text","text":"Kaelia","at":0,"duration":3}]},"text":"one short line"}
  Edits the video in the Editor (one timeline per conversation, times in seconds). Operations:
  add_clip {source:"motion:<version id>", track:"v1", at, in, duration, transition_in:{type:fade|slide|wipe,duration}},
  add_text {text, at, duration, style:title|subtitle|caption}, move {clip, at, track}, trim {clip, in, duration},
  split {clip, at}, delete {clip}, set_transition {clip, transition}, set_gain {clip, gain dB}, set_text {clip, text},
  add_track {kind:video|text|audio}, set_ratio {ratio}, generate {prompt, duration, engine:auto|canvas|remotion, at}
  (generate writes a new Motion clip in the background and places it on the timeline when it is ready).
  Use clip ids and Motion version ids from the current timeline and assets below; never invent them.
{"action":"tool","tool":"save_skill","args":{"name":"lowercase-with-hyphens","title":"Short title","description":"When to use it, one sentence","category":"motion|design|build|video|writing|support|other","body":"Markdown steps and rules"},"text":"one short line"}
  Drafts a reusable skill from this conversation (a style, a workflow, a checklist) and opens it in Settings > Skills,
  where the user reviews and saves it. Use when the user asks to remember a way of working as a skill.
Always write text in the language of the user's latest message.
Use a tool only when the user asks for that action (or confirms your offer). For "do it" style follow-ups, act on
the earlier request. The text says in the user's language what you are doing, as already happening."""


def model_list():
    try:
        from .common import model_catalog
        items = [item for item in model_catalog() if item.get("available", True)][:30]
    except Exception:
        return ""
    return "Available models (id: label): " + "; ".join(f"{item['id']}: {item.get('label', item['id'])}" for item in items)


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def validate(action):
    """Return the normalised tool call, or None when it is not a valid call."""
    name = action.get("tool")
    args = action.get("args") if isinstance(action.get("args"), dict) else {}
    if name == "motion":
        prompt = _text(args.get("prompt"), 3500)
        if not prompt or len(prompt) < 3:
            return None
        return {"name": name, "args": {"prompt": prompt, "use_kaelia_logo": args.get("use_kaelia_logo") is True,
                                       "revise": args.get("revise") is True}}
    if name == "set_model":
        model = _text(args.get("model"), 120)
        return {"name": name, "args": {"model": model}} if model else None
    if name == "import_repository":
        repository = _text(args.get("repository"), 200)
        if not repository:
            return None
        repository = repository.removeprefix("https://github.com/").removesuffix(".git").strip("/")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            return None
        return {"name": name, "args": {"repository": repository, "branch": _text(args.get("branch"), 200),
                                       "private": args.get("private") is True}}
    if name == "open":
        view = _text(args.get("view"), 20)
        return {"name": name, "args": {"view": view.lower()}} if view and view.lower() in VIEWS else None
    if name == "edit_timeline":
        ops = args.get("ops")
        known = {"add_clip", "add_text", "move", "trim", "split", "delete", "set_transition", "set_gain", "set_text", "add_track", "set_ratio", "generate"}
        if not isinstance(ops, list) or not 0 < len(ops) <= 20 or any(not isinstance(op, dict) or op.get("op") not in known for op in ops):
            return None
        for op in ops:
            if op["op"] == "generate" and not _text(op.get("prompt"), 3500):
                return None
        return {"name": name, "args": {"ops": ops}}
    if name == "save_skill":
        from .skills import CATEGORIES, NAME
        skill = {key: _text(args.get(key), limit) for key, limit in (("name", 48), ("title", 80), ("description", 300), ("body", 12000))}
        if not all(skill.values()) or not NAME.fullmatch(skill["name"]) or len(skill["body"]) < 20:
            return None
        category = _text(args.get("category"), 20)
        return {"name": name, "args": {**skill, "category": category if category in CATEGORIES else "other"}}
    if name == "browse":
        goal = _text(args.get("goal"), 600)
        return {"name": name, "args": {"goal": goal}} if goal else None
    return None

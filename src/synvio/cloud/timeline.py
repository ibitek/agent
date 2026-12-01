"""Video editor: one timeline (edit decision list) per conversation, edited by people and by Kaelia.

The timeline is JSON: tracks of clips placed in seconds. Clips point at assets (Motion versions saved in
the conversation, or media kept in the user's browser). Every change is an operation, validated and applied
here, with undo and redo. The browser renders the timeline with Remotion for preview and export.
"""
import copy
import re
import time
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .store import Store

router = APIRouter(prefix="/api/timeline")
RATIOS = {"16:9", "9:16", "1:1", "4:5"}
KINDS = {"video", "text", "audio"}
TRANSITIONS = {"none", "fade", "slide", "wipe"}
STYLES = {"title", "subtitle", "caption"}
MAX_TRACKS, MAX_CLIPS, MAX_SECONDS, MAX_UNDO = 8, 200, 600.0, 30
ID = re.compile(r"^[a-z0-9-]{1,40}$")
SOURCE = re.compile(r"^(?:motion|local):[A-Za-z0-9_-]{1,80}$")


class TimelineError(ValueError):
    """An operation that cannot be applied; the message is shown to the person or the model."""


def empty(ratio="16:9"):
    return {"version": 1, "ratio": ratio, "fps": 30, "revision": 0, "tracks": [
        {"id": "v1", "kind": "video", "name": "Video 1", "clips": []},
        {"id": "t1", "kind": "text", "name": "Text", "clips": []},
        {"id": "a1", "kind": "audio", "name": "Audio", "clips": []}]}


def _num(value, name, low=0.0, high=MAX_SECONDS):
    try:
        number = round(float(value), 3)
    except (TypeError, ValueError):
        raise TimelineError(f"{name} must be a number of seconds.") from None
    if not low <= number <= high:
        raise TimelineError(f"{name} must be between {low:g} and {high:g} seconds.")
    return number


def duration(timeline):
    return max([clip["at"] + clip["duration"] for track in timeline["tracks"] for clip in track["clips"]] or [0])


def _track(timeline, track_id):
    for track in timeline["tracks"]:
        if track["id"] == track_id:
            return track
    raise TimelineError(f"There is no track {track_id!r}.")


def _clip(timeline, clip_id):
    for track in timeline["tracks"]:
        for clip in track["clips"]:
            if clip["id"] == clip_id:
                return track, clip
    raise TimelineError(f"There is no clip {clip_id!r}.")


def _new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _transition(value):
    if value in (None, "none"):
        return None
    if not isinstance(value, dict) or value.get("type") not in TRANSITIONS - {"none"}:
        raise TimelineError("A transition is {type: fade|slide|wipe, duration: seconds}.")
    return {"type": value["type"], "duration": _num(value.get("duration", 0.5), "Transition duration", 0.1, 3)}


def _sort(track):
    track["clips"].sort(key=lambda clip: (clip["at"], clip["id"]))


def apply(timeline, op):
    """Apply one operation to a copy of the timeline and return it. Raises TimelineError."""
    timeline = copy.deepcopy(timeline)
    if not isinstance(op, dict):
        raise TimelineError("Each operation is an object with an 'op' field.")
    kind = op.get("op")
    if kind == "add_clip":
        track = _track(timeline, op.get("track", "v1"))
        if track["kind"] == "text":
            raise TimelineError("Use add_text for the text track.")
        source = op.get("source")
        if not isinstance(source, str) or not SOURCE.fullmatch(source):
            raise TimelineError("A clip source is motion:<version id> or local:<asset id>.")
        start = _num(op.get("in", 0), "In point")
        length = _num(op.get("duration", 5), "Duration", 0.1)
        at = _num(op["at"], "Start") if op.get("at") is not None else max([c["at"] + c["duration"] for c in track["clips"]] or [0])
        clip = {"id": _new_id("c"), "source": source, "label": str(op.get("label") or source)[:80], "at": at, "in": start, "duration": length}
        if track["kind"] == "audio":
            clip["gain"] = _num(op.get("gain", 0), "Gain", -40, 12)
        else:
            clip["transition_in"] = _transition(op.get("transition_in"))
        track["clips"].append(clip)
        _sort(track)
    elif kind == "add_text":
        track = _track(timeline, op.get("track", "t1"))
        if track["kind"] != "text":
            raise TimelineError("Text goes on a text track.")
        text = op.get("text")
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 300:
            raise TimelineError("Text must be 1-300 characters.")
        style = op.get("style", "title")
        if style not in STYLES:
            raise TimelineError("Text style is title, subtitle or caption.")
        track["clips"].append({"id": _new_id("x"), "text": text.strip(), "style": style, "at": _num(op.get("at", 0), "Start"),
                               "duration": _num(op.get("duration", 3), "Duration", 0.2), "transition_in": _transition(op.get("transition_in", {"type": "fade", "duration": 0.4}))})
        _sort(track)
    elif kind in {"move", "trim", "set_transition", "set_gain", "set_text", "delete"}:
        track, clip = _clip(timeline, op.get("clip"))
        if kind == "move":
            if op.get("at") is not None:
                clip["at"] = _num(op["at"], "Start")
            if op.get("track") and op["track"] != track["id"]:
                target = _track(timeline, op["track"])
                if (target["kind"] == "text") != (track["kind"] == "text") or (target["kind"] == "audio") != (track["kind"] == "audio"):
                    raise TimelineError("A clip can move only to a track of the same kind.")
                track["clips"].remove(clip)
                target["clips"].append(clip)
                _sort(target)
        elif kind == "trim":
            if "text" in clip and op.get("in") is not None:
                raise TimelineError("Text clips have no in point; change their duration.")
            if op.get("in") is not None:
                clip["in"] = _num(op["in"], "In point")
            if op.get("duration") is not None:
                clip["duration"] = _num(op["duration"], "Duration", 0.1)
        elif kind == "set_transition":
            if track["kind"] == "audio":
                raise TimelineError("Audio clips have no visual transition.")
            clip["transition_in"] = _transition(op.get("transition"))
        elif kind == "set_gain":
            if track["kind"] != "audio":
                raise TimelineError("Gain applies to audio clips.")
            clip["gain"] = _num(op.get("gain"), "Gain", -40, 12)
        elif kind == "set_text":
            if "text" not in clip:
                raise TimelineError("Only text clips have text.")
            text = op.get("text")
            if not isinstance(text, str) or not 0 < len(text.strip()) <= 300:
                raise TimelineError("Text must be 1-300 characters.")
            clip["text"] = text.strip()
            if op.get("style") in STYLES:
                clip["style"] = op["style"]
        else:
            track["clips"].remove(clip)
        _sort(track)
    elif kind == "split":
        track, clip = _clip(timeline, op.get("clip"))
        cut = _num(op.get("at"), "Split point")
        if not clip["at"] + 0.05 < cut < clip["at"] + clip["duration"] - 0.05:
            raise TimelineError("The split point must be inside the clip.")
        second = {**copy.deepcopy(clip), "id": _new_id(clip["id"][0]), "at": cut, "duration": round(clip["at"] + clip["duration"] - cut, 3)}
        if "in" in clip:
            second["in"] = round(clip["in"] + cut - clip["at"], 3)
        if "transition_in" in second:
            second["transition_in"] = None
        clip["duration"] = round(cut - clip["at"], 3)
        track["clips"].append(second)
        _sort(track)
    elif kind == "add_track":
        track_kind = op.get("kind")
        if track_kind not in KINDS:
            raise TimelineError("A track is video, text or audio.")
        if len(timeline["tracks"]) >= MAX_TRACKS:
            raise TimelineError(f"A timeline has at most {MAX_TRACKS} tracks.")
        count = sum(1 for track in timeline["tracks"] if track["kind"] == track_kind) + 1
        timeline["tracks"].append({"id": f"{track_kind[0]}{count}-{uuid.uuid4().hex[:4]}", "kind": track_kind,
                                   "name": f"{track_kind.capitalize()} {count}", "clips": []})
    elif kind == "set_ratio":
        if op.get("ratio") not in RATIOS:
            raise TimelineError("Format is 16:9, 9:16, 1:1 or 4:5.")
        timeline["ratio"] = op["ratio"]
    else:
        raise TimelineError(f"Unknown operation {kind!r}. Use add_clip, add_text, move, trim, split, delete, set_transition, set_gain, set_text, add_track or set_ratio.")
    if sum(len(track["clips"]) for track in timeline["tracks"]) > MAX_CLIPS:
        raise TimelineError(f"A timeline has at most {MAX_CLIPS} clips.")
    if duration(timeline) > MAX_SECONDS:
        raise TimelineError(f"A timeline can be at most {MAX_SECONDS / 60:g} minutes long.")
    return timeline


def apply_all(timeline, ops):
    if not isinstance(ops, list) or not 0 < len(ops) <= 50:
        raise TimelineError("Send 1-50 operations.")
    for op in ops:
        timeline = apply(timeline, op)
    return timeline


# Storage: the timeline, plus undo and redo stacks, per conversation (and so per workspace).

def _load(store, key):
    saved = store.get_json("timeline", key)
    return saved or {"timeline": empty(), "undo": [], "redo": []}


def _save(store, key, state):
    state["timeline"]["revision"] += 1
    state["timeline"]["updated_at"] = time.time()
    store.put_json("timeline", key, state, expiry=None)
    return state["timeline"]


def _key(value):
    if not ID.fullmatch(value) and not re.fullmatch(r"[a-f0-9]{32}", value):
        raise HTTPException(422, "Invalid timeline id.")
    return value


class Ops(BaseModel):
    ops: list[dict] = Field(min_length=1, max_length=50)
    revision: int | None = None


@router.get("/{value}")
def get_timeline(value: str):
    state = _load(Store(), _key(value))
    return {**state["timeline"], "can_undo": bool(state["undo"]), "can_redo": bool(state["redo"])}


@router.post("/{value}/ops")
def run_ops(value: str, body: Ops):
    store, key = Store(), _key(value)
    state = _load(store, key)
    if body.revision is not None and body.revision != state["timeline"]["revision"]:
        raise HTTPException(409, "The timeline changed in the meantime. Reload it and try again.")
    try:
        changed = apply_all(state["timeline"], body.ops)
    except TimelineError as exc:
        raise HTTPException(422, str(exc)) from None
    state = {"timeline": changed, "undo": [*state["undo"], state["timeline"]][-MAX_UNDO:], "redo": []}
    saved = _save(store, key, state)
    return {**saved, "can_undo": True, "can_redo": False}


@router.post("/{value}/undo")
def undo(value: str):
    store, key = Store(), _key(value)
    state = _load(store, key)
    if not state["undo"]:
        raise HTTPException(409, "Nothing to undo.")
    previous = state["undo"].pop()
    previous["revision"] = state["timeline"]["revision"]
    state = {"timeline": previous, "undo": state["undo"], "redo": [*state["redo"], state["timeline"]][-MAX_UNDO:]}
    saved = _save(store, key, state)
    return {**saved, "can_undo": bool(state["undo"]), "can_redo": True}


@router.post("/{value}/redo")
def redo(value: str):
    store, key = Store(), _key(value)
    state = _load(store, key)
    if not state["redo"]:
        raise HTTPException(409, "Nothing to redo.")
    following = state["redo"].pop()
    following["revision"] = state["timeline"]["revision"]
    state = {"timeline": following, "undo": [*state["undo"], state["timeline"]][-MAX_UNDO:], "redo": state["redo"]}
    saved = _save(store, key, state)
    return {**saved, "can_undo": True, "can_redo": bool(state["redo"])}


def summary_for_model(store, conversation_id, conversation):
    """A compact view of the Editor for the chat model: clips with ids, and Motion versions it may place."""
    import json
    assets = [{"source": "motion:" + item["id"], "title": (item.get("motion") or {}).get("title"), "engine": (item.get("motion") or {}).get("engine") or "canvas"}
              for item in conversation.get("messages", []) if item.get("role") == "assistant" and (item.get("motion") or {}).get("code")][-12:]
    saved = store.get_json("timeline", conversation_id) if conversation_id else None
    timeline = (saved or {}).get("timeline")
    clips = [] if not timeline else [{"track": track["id"], "clip": clip["id"], **{key: clip[key] for key in ("source", "text", "at", "in", "duration") if key in clip}}
                                     for track in timeline["tracks"] for clip in track["clips"]][:60]
    if not assets and not clips:
        return ""
    return "Editor state (seconds): " + json.dumps({"ratio": (timeline or {}).get("ratio", "16:9"), "clips": clips, "motion_assets": assets}, ensure_ascii=False)

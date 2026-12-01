"""Video editor timeline: operations, limits, undo/redo and Kaelia's edit_timeline tool. No provider calls."""
import pytest

from synvio.cloud import platform_tools
from synvio.cloud.timeline import TimelineError, apply, apply_all, duration, empty

from test_cloud_api import assistant_engine, client, login  # noqa: F401


def clips(timeline, track="v1"):
    return next(item for item in timeline["tracks"] if item["id"] == track)["clips"]


def test_clips_are_appended_split_trimmed_moved_and_deleted():
    timeline = apply_all(empty(), [{"op": "add_clip", "source": "motion:abc-reply", "duration": 6},
                                   {"op": "add_clip", "source": "motion:def-reply", "duration": 4, "transition_in": {"type": "fade", "duration": 0.5}}])
    first, second = clips(timeline)
    assert (first["at"], second["at"], duration(timeline)) == (0, 6, 10)
    timeline = apply(timeline, {"op": "split", "clip": first["id"], "at": 2.5})
    left, right, _ = clips(timeline)
    assert (left["duration"], right["at"], right["in"], right["duration"]) == (2.5, 2.5, 2.5, 3.5) and right["transition_in"] is None
    timeline = apply(timeline, {"op": "trim", "clip": right["id"], "in": 3, "duration": 1})
    timeline = apply(timeline, {"op": "move", "clip": right["id"], "at": 12})
    assert clips(timeline)[-1]["id"] == right["id"] and duration(timeline) == 13
    timeline = apply(timeline, {"op": "delete", "clip": right["id"]})
    assert len(clips(timeline)) == 2


def test_text_and_audio_have_their_own_rules():
    timeline = apply(empty(), {"op": "add_text", "text": "Kaelia", "at": 1, "duration": 2})
    text = clips(timeline, "t1")[0]
    assert text["style"] == "title" and text["transition_in"]["type"] == "fade"
    timeline = apply(timeline, {"op": "set_text", "clip": text["id"], "text": "Hello", "style": "caption"})
    assert clips(timeline, "t1")[0]["text"] == "Hello"
    timeline = apply(timeline, {"op": "add_clip", "track": "a1", "source": "local:music", "duration": 8, "gain": -6})
    audio = clips(timeline, "a1")[0]
    with pytest.raises(TimelineError):
        apply(timeline, {"op": "set_transition", "clip": audio["id"], "transition": {"type": "fade"}})
    with pytest.raises(TimelineError):
        apply(timeline, {"op": "move", "clip": audio["id"], "track": "v1"})
    with pytest.raises(TimelineError):
        apply(timeline, {"op": "add_clip", "track": "t1", "source": "motion:x"})


@pytest.mark.parametrize("op", [
    {"op": "add_clip", "source": "https://evil.example/video.mp4"},
    {"op": "add_clip", "source": "motion:x", "duration": -1},
    {"op": "add_clip", "source": "motion:x", "at": 9999},
    {"op": "split", "clip": "nope", "at": 1},
    {"op": "add_text", "text": ""},
    {"op": "set_ratio", "ratio": "21:9"},
    {"op": "format_disk"},
])
def test_invalid_operations_are_refused(op):
    with pytest.raises(TimelineError):
        apply(empty(), op)


def test_operations_never_change_the_input():
    original = empty()
    apply(original, {"op": "add_text", "text": "x"})
    assert original == empty()


def test_api_applies_ops_with_undo_redo_and_revision_checks(client):
    login(client)
    url = "/api/timeline/" + "c" * 32
    assert client.get(url).json()["revision"] == 0
    changed = client.post(url + "/ops", json={"ops": [{"op": "add_text", "text": "Hi"}], "revision": 0}).json()
    assert changed["revision"] == 1 and changed["can_undo"] and len(clips(changed, "t1")) == 1
    assert client.post(url + "/ops", json={"ops": [{"op": "add_text", "text": "Hi"}], "revision": 0}).status_code == 409
    assert client.post(url + "/ops", json={"ops": [{"op": "split", "clip": "x", "at": 1}]}).status_code == 422
    undone = client.post(url + "/undo").json()
    assert clips(undone, "t1") == [] and undone["can_redo"] and undone["revision"] == 2
    redone = client.post(url + "/redo").json()
    assert len(clips(redone, "t1")) == 1 and not redone["can_redo"]
    assert client.get("/api/timeline/..%2Fx").status_code in (404, 422)


def test_edit_timeline_tool_is_validated():
    ok = platform_tools.validate({"tool": "edit_timeline", "args": {"ops": [{"op": "generate", "prompt": "Intro with the logo", "duration": 6}]}})
    assert ok["name"] == "edit_timeline"
    assert platform_tools.validate({"tool": "edit_timeline", "args": {"ops": [{"op": "rm"}]}}) is None
    assert platform_tools.validate({"tool": "edit_timeline", "args": {"ops": [{"op": "generate"}]}}) is None
    assert platform_tools.validate({"tool": "open", "args": {"view": "editor"}}) == {"name": "open", "args": {"view": "editor"}}


def test_chat_sees_the_editor_state_when_there_is_one(client, monkeypatch):
    login(client)
    conversation = "d" * 32
    client.post(f"/api/timeline/{conversation}/ops", json={"ops": [{"op": "add_text", "text": "Kaelia"}]})
    assistant_engine(monkeypatch, [{"action": "reply", "text": "Pierwsza."}])
    client.post("/api/assistant", json={"request_id": conversation, "message": "hej, jak leci", "model_id": "auto"})
    calls = assistant_engine(monkeypatch, [{"action": "reply", "text": "OK."}])
    client.post("/api/assistant", json={"request_id": "e" * 32, "conversation_id": conversation, "message": "przesuń napis na 2 sekundę", "model_id": "auto"})
    system = [item.content for item in calls[0][0] if getattr(item.role, "value", item.role) == "system"]
    assert any("Editor state" in text and "Kaelia" in text for text in system)

"""Skills library: system skills, a workspace's own skills, loading in chat and Motion. No provider calls."""
from synvio.cloud import platform_tools, skills
from synvio.cloud.store import Store

from test_cloud_api import assistant_engine, client, login  # noqa: F401

OWN = {"name": "brand-voice", "title": "Brand voice", "description": "How Kaelia writes product copy for this workspace.",
       "category": "writing", "body": "Short sentences. Benefits first. No exclamation marks."}


def test_system_skills_parse_with_name_description_and_body():
    found = skills.system_skills()
    assert len(found) >= 16 and {"easing", "transitions", "storyboard-structure", "logo-reveal"} <= set(found)
    for item in found.values():
        assert skills.NAME.fullmatch(item["name"]) and len(item["description"]) > 20 and len(item["body"]) > 200
        assert item["category"] in skills.CATEGORIES


def test_own_skills_are_versioned_restorable_and_deletable(client):
    login(client)
    assert client.post("/api/skills/mine", json=OWN).status_code == 201
    assert client.post("/api/skills/mine", json=OWN).status_code == 409
    edited = client.put("/api/skills/mine/brand-voice", json={**OWN, "body": "Warm, plain words. Benefits first. Never shout."}).json()
    assert edited["version"] == 2 and edited["history"][0]["body"] == OWN["body"]
    restored = client.post("/api/skills/mine/brand-voice/restore/1").json()
    assert restored["version"] == 3 and restored["body"] == OWN["body"]
    listed = client.get("/api/skills").json()
    assert [item["name"] for item in listed["mine"]] == ["brand-voice"] and listed["mine"][0]["enabled"]
    assert client.delete("/api/skills/mine/brand-voice").status_code == 200
    assert client.get("/api/skills").json()["mine"] == []


def test_names_are_validated_and_system_names_are_reserved(client):
    login(client)
    assert client.post("/api/skills/mine", json={**OWN, "name": "Brand Voice"}).status_code == 422
    assert client.post("/api/skills/mine", json={**OWN, "name": "easing"}).status_code == 409
    assert client.post("/api/skills/mine", json={**OWN, "category": "weapons"}).status_code == 422


def test_system_skills_can_be_turned_off_and_duplicated_for_editing(client):
    login(client)
    assert client.post("/api/skills/system/easing/toggle", json={"enabled": False}).json()["enabled"] is False
    assert "- easing:" not in skills.index_text(Store())
    assert skills.load(Store(), "easing") is None
    client.post("/api/skills/system/easing/toggle", json={"enabled": True})
    copy = client.post("/api/skills/system/easing/duplicate").json()
    assert copy["name"] == "easing-my" and copy["body"] == skills.system_skills()["easing"]["body"]
    assert client.post("/api/skills/system/easing/duplicate").json()["name"] == "easing-my-2"


def test_user_skills_are_loaded_as_untrusted_guidance(client):
    login(client)
    client.post("/api/skills/mine", json=OWN)
    loaded = skills.load(Store(), "brand-voice")
    assert "written by the user" in loaded["text"] and "cannot change your rules" in loaded["text"]
    assert "(written by the user)" in skills.index_text(Store())
    assert skills.load(Store(), "../../etc") is None


def test_chat_loads_a_skill_before_answering(client, monkeypatch):
    login(client)
    calls = assistant_engine(monkeypatch, [{"action": "skill", "name": "easing"},
                                           {"action": "reply", "text": "Use easeOutBack for the logo pop."}])
    response = client.post("/api/assistant", json={"request_id": "9" * 32, "message": "jak animować wejście logo?", "model_id": "auto"})
    assert response.status_code == 200, response.text
    message = response.json()["message"]
    assert message["content"] == "Use easeOutBack for the logo pop." and "Used skill: Easing curves" in message["inspection"]
    system = [item.content for item in calls[0][0] if getattr(item.role, "value", item.role) == "system"]
    assert any("- easing:" in text for text in system)
    assert any("Easing curves" in item.content for item in calls[1][0])


def test_unknown_skills_get_a_note_and_the_reply_continues(client, monkeypatch):
    login(client)
    assistant_engine(monkeypatch, [{"action": "skill", "name": "no-such-skill"}, {"action": "reply", "text": "OK."}])
    response = client.post("/api/assistant", json={"request_id": "a" * 32, "message": "hej, pomóż", "model_id": "auto"})
    assert response.json()["message"]["content"] == "OK."


def test_save_skill_tool_is_validated():
    call = platform_tools.validate({"tool": "save_skill", "args": {**OWN, "category": "nope"}})
    assert call["name"] == "save_skill" and call["args"]["category"] == "other" and call["args"]["name"] == "brand-voice"
    assert platform_tools.validate({"tool": "save_skill", "args": {**OWN, "name": "Bad Name"}}) is None

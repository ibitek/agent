"""Kaelia's platform tools: the chat model calls them, the server validates and records them. No provider calls."""
from synvio.cloud import platform_tools

from test_cloud_api import assistant_engine, client, login  # noqa: F401


def test_validate_normalises_known_tools_and_refuses_the_rest():
    call = platform_tools.validate({"tool": "motion", "args": {"prompt": "logo 3D, pętla", "use_kaelia_logo": True}})
    assert call == {"name": "motion", "args": {"prompt": "logo 3D, pętla", "use_kaelia_logo": True, "revise": False}}
    assert platform_tools.validate({"tool": "import_repository", "args": {"repository": "https://github.com/ibitek/kaelia.git"}})["args"]["repository"] == "ibitek/kaelia"
    assert platform_tools.validate({"tool": "import_repository", "args": {"repository": "../etc/passwd"}}) is None
    assert platform_tools.validate({"tool": "open", "args": {"view": "Motion"}}) == {"name": "open", "args": {"view": "motion"}}
    assert platform_tools.validate({"tool": "open", "args": {"view": "settings"}}) is None
    assert platform_tools.validate({"tool": "delete_everything", "args": {}}) is None
    assert platform_tools.validate({"tool": "motion", "args": {}}) is None


def test_chat_returns_a_tool_call_instead_of_instructions(client, monkeypatch):
    login(client)
    calls = assistant_engine(monkeypatch, [{"action": "tool", "tool": "motion", "text": "Robię animację w Motion.",
                                            "args": {"prompt": "Logo Kaelii w 3D, obraca się, pętla", "use_kaelia_logo": True}}])
    response = client.post("/api/assistant", json={"request_id": "7" * 32, "message": "to zrób to", "model_id": "auto"})
    assert response.status_code == 200, response.text
    message = response.json()["message"]
    assert message["kind"] == "tool" and message["content"] == "Robię animację w Motion."
    assert message["tool"] == {"name": "motion", "args": {"prompt": "Logo Kaelii w 3D, obraca się, pętla", "use_kaelia_logo": True, "revise": False}}
    assert response.json()["task"] is None
    prompts = [item.content for item in calls[0][0] if getattr(item.role, "value", item.role) == "system"]
    assert any('"tool":"motion"' in text for text in prompts)
    saved = client.get("/api/conversations/" + "7" * 32).json()["messages"]
    assert saved[-1]["tool"]["name"] == "motion"


def test_invalid_tool_calls_get_one_correction_and_never_run(client, monkeypatch):
    login(client)
    calls = assistant_engine(monkeypatch, [{"action": "tool", "tool": "format_disk", "args": {}},
                                           {"action": "reply", "text": "Nie mogę tego zrobić."}])
    response = client.post("/api/assistant", json={"request_id": "8" * 32, "message": "sformatuj dysk", "model_id": "auto"})
    assert response.status_code == 200, response.text
    assert response.json()["message"]["kind"] == "reply" and "tool" not in response.json()["message"]
    assert len(calls) == 2

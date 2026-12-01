"""Public site API: waitlist and consent record, without a session. Local Redis emulator only."""
import json

from synvio.cloud.public_site import LEGAL_VERSIONS

from test_cloud_api import client  # noqa: F401


def join(client, **extra):
    payload = {"email": "Ada@Example.com", "accept_terms": True, "terms_version": LEGAL_VERSIONS["terms"],
               "privacy_version": LEGAL_VERSIONS["privacy"], **extra}
    return client.post("/api/waitlist", json=payload)


def stored(client):
    keys = [key for key in client.redis.keys("*waitlist*") if "quota" not in key]
    assert len(keys) == 1
    return json.loads(client.redis.get(keys[0]))


def test_joining_works_without_a_session_and_records_each_consent(client):
    reply = join(client, product_updates=True)
    assert reply.status_code == 200 and reply.json() == {"ok": True}
    entry = stored(client)
    assert entry["email"] == "ada@example.com" and entry["product_updates"] is True
    documents = {item["document"]: item for item in entry["consents"]}
    assert documents["terms"]["version"] == LEGAL_VERSIONS["terms"] and documents["privacy"]["version"] == LEGAL_VERSIONS["privacy"]
    assert documents["product_updates"]["granted"] is True
    assert "user_agent" not in entry and "ip" not in json.dumps(entry)


def test_terms_must_be_accepted_and_versions_must_match(client):
    assert join(client, accept_terms=False).status_code == 422
    assert join(client, terms_version="0.0").status_code == 409
    assert not client.redis.keys("*waitlist:*")


def test_product_updates_are_off_unless_chosen(client):
    join(client)
    assert stored(client)["product_updates"] is False


def test_other_sites_cannot_post_and_attempts_are_limited(client):
    assert client.post("/api/waitlist", headers={"Origin": "https://evil.example"}, json={}).status_code in {403, 422}
    codes = [join(client, email=f"user{n}@example.com").status_code for n in range(6)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_the_same_reply_whether_or_not_already_listed(client):
    assert join(client).json() == join(client).json()


def test_legal_versions_are_public(client):
    assert client.get("/api/legal/versions").json() == LEGAL_VERSIONS

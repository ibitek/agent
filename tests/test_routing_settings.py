"""Modes, role resolution, privacy routing, budgets and daily limits. Offline: no provider calls."""
from decimal import Decimal
from types import SimpleNamespace

import fakeredis
import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from synvio.cloud import model_roles, model_router, routing_settings, spend
from synvio.cloud.metering import BudgetExceeded, MeteredEngine

ORIGIN = "https://agents.example.test"
PASSWORD = "test-only-password-with-at-least-20-characters"


def vercel(model_id, price_in, price_out, tags=("structured-output", "tool-use", "reasoning"), context=1_000_000, **extra):
    return {"id": model_id, "name": model_id.split("/")[1].replace("-", " ").title(), "owned_by": model_id.split("/")[0],
            "type": "language", "context_window": context, "max_tokens": 64000, "tags": list(tags),
            "pricing": {"input": str(Decimal(price_in) / 1_000_000), "output": str(Decimal(price_out) / 1_000_000), **extra}}


CATALOG = [
    vercel("anthropic/claude-haiku-5.5", "0.10", "0.50"),
    vercel("google/gemini-2.5-flash-lite", "0.10", "0.40"),
    vercel("google/gemini-3.8-flash", "0.75", "3.75", tags=("structured-output", "tool-use", "reasoning", "vision", "video-input")),
    vercel("anthropic/claude-opus-5.5", "4", "20"),
    vercel("moonshotai/kimi-k2.7-code", "0.95", "4", context=256_000),
    vercel("acme/tiny-context", "0.01", "0.02", context=8000),
    vercel("acme/no-json", "0.01", "0.02", tags=("tool-use",)),
    vercel("anthropic/claude-haiku-5.5-batch", "0.05", "0.25"),
]


@pytest.fixture
def redis(monkeypatch):
    from synvio.cloud.store import Store
    server = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://redis.example.test")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test")
    monkeypatch.setattr(Store, "call", lambda self, *command: server.execute_command(*command))
    return server


@pytest.fixture
def catalog(monkeypatch):
    catalogs = {"vercel": {"fetched_at": "2026-12-01", "source": "live", "models": model_router.parse("vercel", CATALOG)},
                "openrouter": {"fetched_at": None, "source": "none", "models": []}}
    monkeypatch.setattr(model_router, "route_catalogs", lambda store=None: catalogs)
    monkeypatch.setenv("SYNVIO_ENABLE_GATEWAY", "1")
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "test-only")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    return catalogs


def settings(**update):
    return routing_settings.validate(update)


# ---------------------------------------------------------------- settings

def test_defaults_match_the_owners_decisions():
    value = routing_settings.validate(None)
    assert value["mode"] == "balanced" and value["privacy"] == "no_training"
    assert value["budgets"] == {"chat": "1", "agent": "5", "media": None}
    assert value["limits"] == {"daily_usd": "25", "media_job_usd": "15", "confirm_step_usd": "0.5"}


def test_owner_can_change_limits_but_not_past_the_typo_ceiling(redis, monkeypatch):
    from synvio.cloud.store import Store
    saved = routing_settings.save(Store(), {"limits": {"daily_usd": "120"}, "budgets": {"chat": None}})
    assert saved["limits"]["daily_usd"] == "120" and saved["budgets"]["chat"] is None and saved["budgets"]["agent"] == "5"
    assert routing_settings.load()["limits"]["daily_usd"] == "120"
    monkeypatch.setenv("SYNVIO_LIMIT_CEILING_USD", "100")
    with pytest.raises(routing_settings.SettingsError, match="safety ceiling"):
        routing_settings.save(Store(), {"limits": {"daily_usd": "250"}})
    for bad in ({"mode": "turbo"}, {"privacy": "none"}, {"budgets": {"agent": "-1"}}, {"roles": {"astronaut": "x/y"}}):
        with pytest.raises(routing_settings.SettingsError):
            routing_settings.save(Store(), bad)


# ---------------------------------------------------------------- catalog and resolution

def test_tags_give_capabilities_and_variants_are_not_separate_models(catalog):
    found = model_router.entries()
    assert "anthropic/claude-haiku-5.5-batch" not in found and "acme/no-json" not in found
    flash = model_router.summary("google/gemini-3.8-flash")
    assert {"vision", "video", "tools", "json"} <= set(flash["caps"]) and flash["context"] == 1_000_000


def test_modes_resolve_roles_with_requirements_overrides_and_fallbacks(catalog):
    balanced = model_roles.resolve("chat", settings())
    assert balanced["model"] == "anthropic/claude-haiku-5.5" and balanced["source"] == "mode"
    cheap = model_roles.resolve("chat", settings(mode="cheap"))
    assert cheap["model"] == "google/gemini-2.5-flash-lite"  # cheapest available candidate
    assert model_roles.resolve("chat", settings(mode="max"))["model"] == "anthropic/claude-opus-5.5"
    assert model_roles.resolve("vision_video", settings())["model"] == "google/gemini-3.8-flash"
    pinned = model_roles.resolve("chat", settings(roles={"chat": "moonshotai/kimi-k2.7-code"}))
    assert pinned["model"] == "moonshotai/kimi-k2.7-code" and pinned["source"] == "override"
    # An override without the required context falls back to the mode and says why.
    long = model_roles.resolve("long_runner", settings(roles={"long_runner": "moonshotai/kimi-k2.7-code"}))
    assert long["model"] != "moonshotai/kimi-k2.7-code" and "unavailable or lacks" in long["warning"]
    # The cheap mode's coder list ends with Kimi K2.7 Code, the only one in this catalog.
    assert model_roles.resolve("coder", settings(mode="cheap"))["model"] == "moonshotai/kimi-k2.7-code"
    # No planner candidate of the cheap mode exists here: the cheapest capable model is used, with a warning.
    planner = model_roles.resolve("planner", settings(mode="cheap"))
    assert planner["source"] == "fallback" and planner["model"] == "acme/tiny-context" and planner["warning"]


def test_overview_has_modes_roles_models_and_cards(catalog):
    data = model_roles.overview(settings())
    assert [mode["id"] for mode in data["modes"]] == ["balanced", "cheap", "max"]
    assert data["modes"][0]["badge"] == "Recommended" and data["modes"][0]["chat_preview"]["model"] == "Claude Haiku 5.5"
    chat = next(row for row in data["roles"] if row["role"] == "chat")
    assert chat["active"] and chat["resolved"]["model"] == "anthropic/claude-haiku-5.5"
    assert {model["id"] for model in data["models"]} >= {"anthropic/claude-haiku-5.5", "google/gemini-3.8-flash"}
    card = data["cards"]["anthropic/claude-haiku-5.5"]
    assert card["best_role"] is None  # never an invented score
    assert card["privacy"]["level"] == "unknown" and card["strengths"][0] == "1M-token context"


# ---------------------------------------------------------------- privacy and provider prices

def providers(*rows):
    return [{"provider": name, "zdr": zdr, "no_training": no_training, "country": "US",
             "price": [str(price_in), str(price_in), str(price_out)]} for name, zdr, no_training, price_in, price_out in rows]


def test_varying_providers_are_pinned_and_priced_under_the_privacy_policy():
    item = {"id": "moonshotai/kimi-k3.1-pro", "price": ["2", "0.2", "10"], "tiers": [], "varies": True,
            "providers": providers(("cheap-trainer", False, False, "1.4", "7"), ("zdr-a", True, True, "2", "10"),
                                   ("zdr-b", True, True, "2", "10"), ("keeps", False, True, "1.8", "9"), ("dear", True, True, "1.7", "14"))}
    plan = model_router.plan("vercel", item, "no_training")
    # Allowed providers within 15% of the cheapest are pinned; the price is the dearest of them.
    assert plan["only"] == ["keeps", "zdr-a", "zdr-b"] and plan["price"] == ["2", "2", "10"]
    zdr = model_router.plan("vercel", item, "zdr")
    assert set(zdr["only"]) == {"zdr-a", "zdr-b"} and zdr["price"][2] == "10"  # "dear" is >15% above the cheapest
    assert model_router.plan("vercel", item, "any")["only"] == ["cheap-trainer"]
    unknown = model_router.plan("vercel", {**item, "providers": None}, "no_training")
    assert unknown["estimate"] == "upper" and Decimal(unknown["price"][2]) == Decimal("13.0")
    blocked = {**item, "varies": False, "providers": providers(("trainer", False, False, "1", "2"))}
    assert model_router.plan("vercel", blocked, "no_training") is None


def test_requests_carry_the_privacy_policy(catalog, redis, monkeypatch):
    from synvio.cloud.store import Store
    sent = []
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: sent.append(kwargs["json"]) or httpx.Response(
        200, request=httpx.Request("POST", url), json={"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}}))
    engine = model_router.RoutedEngine()
    message = [SimpleNamespace(role="user", content="Hi")]
    engine.generate(message, model="anthropic/claude-haiku-5.5")
    assert sent[-1]["providerOptions"] == {"gateway": {"disallowPromptTraining": True}}
    routing_settings.save(Store(), {"privacy": "zdr"})
    engine.generate(message, model="anthropic/claude-haiku-5.5")
    assert sent[-1]["providerOptions"] == {"gateway": {"disallowPromptTraining": True, "zeroDataRetention": True}}
    routing_settings.save(Store(), {"privacy": "any"})
    engine.generate(message, model="anthropic/claude-haiku-5.5")
    assert "providerOptions" not in sent[-1]
    assert "provider" not in model_router.RoutedEngine()._payload("openrouter", {"id": "x/y"}, message, 10, 0, None)
    routing_settings.save(Store(), {"privacy": "zdr"})
    assert model_router.RoutedEngine()._payload("openrouter", {"id": "x/y"}, message, 10, 0, None)["provider"] == {"data_collection": "deny", "zdr": True}


# ---------------------------------------------------------------- budgets and limits

class FakeEngine:
    def __init__(self, fail=None):
        self.fail = fail

    def generate(self, messages, *, model, max_tokens, **kwargs):
        if self.fail:
            raise self.fail
        return {"content": "ok", "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


def test_daily_limit_holds_settles_and_releases(redis):
    from synvio.cloud.store import Store
    routing_settings.save(Store(), {"limits": {"daily_usd": "0.0005"}})
    message = [SimpleNamespace(role="user", content="Hi")]
    with pytest.raises(BudgetExceeded, match="Today's spending limit"):
        MeteredEngine(FakeEngine(), "gpt-4o-mini", None).generate(message, model="gpt-4o-mini", max_tokens=1000)
    assert spend.today() == 0
    routing_settings.save(Store(), {"limits": {"daily_usd": "5"}})
    meter = MeteredEngine(FakeEngine(), "gpt-4o-mini", None)
    meter.generate(message, model="gpt-4o-mini", max_tokens=1000)
    assert spend.today() == Decimal(meter.summary()["estimated_cost_usd"]) * Decimal("1.2")
    rejected = model_router.RouteRejected("refused")
    with pytest.raises(model_router.RouteRejected):
        MeteredEngine(FakeEngine(rejected), "gpt-4o-mini", None).generate(message, model="gpt-4o-mini", max_tokens=1000)
    assert spend.today() == Decimal(meter.summary()["estimated_cost_usd"]) * Decimal("1.2")  # rejection released its hold


def test_workspace_budgets_split_chat_and_agent(redis):
    from synvio.cloud.assistant import Send, request_caps
    chat, agent = request_caps(Send(request_id="a" * 32, message="hi", budget_profile="workspace"))
    assert round(chat * 1.2, 6) == 1 and round(agent * 1.2, 6) == 5
    assert request_caps(Send(request_id="a" * 32, message="hi", model_budget_usd=0.5)) == (0.5, 0.5)


def test_media_jobs_respect_owner_limits(redis):
    from synvio.cloud.store import Store
    from synvio.cloud.video_render import media_limit_check
    media_limit_check(Decimal("14"))
    with pytest.raises(HTTPException, match="single image/video job limit"):
        media_limit_check(Decimal("16"))
    routing_settings.save(Store(), {"budgets": {"media": "3"}})
    with pytest.raises(HTTPException, match="image and video budget"):
        media_limit_check(Decimal("4"))


# ---------------------------------------------------------------- API

def test_settings_api_reads_and_saves(monkeypatch, catalog):
    from synvio.cloud import app as cloud
    monkeypatch.setenv("SYNVIO_PASSWORD", PASSWORD)
    monkeypatch.setenv("SYNVIO_SESSION_SECRET", "test-only-session-secret-with-at-least-32-characters")
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://redis.example.test")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test")
    server = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(httpx, "post", lambda url, *, json, **kwargs: httpx.Response(200, json={"result": server.execute_command(*json)}, request=httpx.Request("POST", url)))
    with TestClient(cloud.app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        assert client.post("/api/login", json={"password": PASSWORD}).status_code == 200
        data = client.get("/api/routing").json()
        assert data["settings"]["mode"] == "balanced" and data["today"]["limit_usd"] == "25" and data["connected"]["vercel"]
        saved = client.put("/api/routing", json={"mode": "cheap", "limits": {"daily_usd": "40"}}).json()
        assert saved["settings"]["mode"] == "cheap" and saved["settings"]["limits"]["daily_usd"] == "40"
        assert client.get("/api/routing").json()["settings"]["mode"] == "cheap"
        assert client.put("/api/routing", json={"limits": {"daily_usd": "5000"}}).status_code == 422
        assert client.put("/api/routing", json={"wallet": 1}).status_code == 422
        assert client.put("/api/routing", json={"mode": "max"}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_routed_auto_falls_back_to_the_built_in_model_when_gateways_refuse(monkeypatch, catalog):
    from test_cloud_api import assistant_engine, client as _client, login  # noqa: F401
    from synvio.cloud import assistant
    calls = []

    def refuse(self, messages, *, model, **kwargs):
        calls.append(model)
        raise model_router.RouteRejected("Vercel AI Gateway: add credits or verify the account.")
    monkeypatch.setattr(model_router.RoutedEngine, "generate", refuse)
    gen = _client.__wrapped__(monkeypatch)
    client = next(gen)
    try:
        login(client)
        fallback = assistant_engine(monkeypatch, [{"action": "reply", "text": "Answered by the built-in model."}])
        assert assistant.routed_chat_model(assistant.Send(request_id="c" * 32, message="x", model_id="auto")) == "anthropic/claude-haiku-5.5"
        response = client.post("/api/assistant", json={"request_id": "c" * 32, "message": "What is a closure in Python?",
                                                       "model_id": "auto", "budget_profile": "workspace"})
        assert response.status_code == 200, response.text
        assert response.json()["message"]["content"] == "Answered by the built-in model."
        assert calls == ["anthropic/claude-haiku-5.5"] and fallback[0][1]["model"] == "gpt-4o-mini"
    finally:
        gen.close()

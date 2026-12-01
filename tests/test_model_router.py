"""Routing between Vercel AI Gateway and OpenRouter: offline, no provider calls."""
from decimal import Decimal
from types import SimpleNamespace

import fakeredis
import httpx
import pytest
from fastapi import HTTPException

from synvio.cloud import model_router
from synvio.cloud.metering import MeteredEngine, RATES

VERCEL = [
    {"id": "mistral/codestral", "name": "Codestral", "owned_by": "mistral", "type": "language",
     "pricing": {"input": "0.0000003", "output": "0.0000009"}, "supported_parameters": ["response_format"]},
    {"id": "alibaba/qwen3-coder", "name": "Qwen3 Coder", "owned_by": "alibaba",
     "pricing": {"input": "0.0000004", "output": "0.000002"}, "supported_parameters": ["response_format"]},
    {"id": "google/only-vercel", "name": "Only Vercel", "owned_by": "google",
     "pricing": {"input": "0.000001", "output": "0.000002"}, "supported_parameters": ["response_format"]},
    {"id": "acme/no-json", "name": "No JSON", "owned_by": "acme",
     "pricing": {"input": "0.000001", "output": "0.000002"}, "supported_parameters": ["max_tokens"]},
]
OPENROUTER = [
    {"id": "mistralai/codestral", "name": "Mistral: Codestral", "context_length": 256000,
     "pricing": {"prompt": "0.0000003", "completion": "0.0000009"}, "supported_parameters": ["response_format"]},
    {"id": "qwen/qwen3-coder", "name": "Qwen: Qwen3 Coder", "pricing": {"prompt": "0.0000002", "completion": "0.000001"},
     "supported_parameters": ["response_format", "tools"]},
    {"id": "qwen/qwen3-coder:free", "name": "Qwen3 Coder (free)", "pricing": {"prompt": "0", "completion": "0"},
     "supported_parameters": ["response_format"]},
    {"id": "moonshotai/only-openrouter", "name": "MoonshotAI: Only OpenRouter",
     "pricing": {"prompt": "0.0000005", "completion": "0.000002"}, "supported_parameters": ["response_format"]},
    {"id": "openrouter/auto", "name": "Auto", "pricing": {"prompt": "-1", "completion": "-1"}, "supported_parameters": ["response_format"]},
    {"id": "acme/per-request", "name": "Per request", "pricing": {"prompt": "0.000001", "completion": "0.000001", "request": "0.01"},
     "supported_parameters": ["response_format"]},
]


@pytest.fixture
def routes(monkeypatch):
    catalogs = {"vercel": {"fetched_at": "2026-12-01", "source": "live", "models": model_router.parse("vercel", VERCEL)},
                "openrouter": {"fetched_at": "2026-12-01", "source": "live", "models": model_router.parse("openrouter", OPENROUTER)}}
    monkeypatch.setattr(model_router, "route_catalogs", lambda store=None: catalogs)
    monkeypatch.setenv("SYNVIO_ENABLE_GATEWAY", "1")
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "test-only-gateway")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-only-openrouter")
    monkeypatch.delenv("SYNVIO_OPENROUTER_FEE", raising=False)
    monkeypatch.delenv("SYNVIO_ENABLE_OPENROUTER", raising=False)
    return catalogs


def reply(url, cost=None, status=200):
    usage = {"prompt_tokens": 1000, "completion_tokens": 100}
    if cost is not None:
        usage["cost"] = cost
    return httpx.Response(status, request=httpx.Request("POST", url),
                          json={"choices": [{"message": {"content": '{"action":"reply","text":"ok"}'}}], "usage": usage})


def test_catalogs_merge_by_canonical_id_and_skip_unsafe_variants(routes):
    found = model_router.entries()
    assert set(found["mistral/codestral"]["routes"]) == {"vercel", "openrouter"}
    assert set(found["alibaba/qwen3-coder"]["routes"]) == {"vercel", "openrouter"}  # qwen -> alibaba
    assert set(found["google/only-vercel"]["routes"]) == {"vercel"}
    assert set(found["moonshotai/only-openrouter"]["routes"]) == {"openrouter"}
    assert found["moonshotai/only-openrouter"]["name"] == "Only OpenRouter"
    # Free/variant ids, variable-price routers, per-request fees and non-JSON models are not offered.
    assert not {"alibaba/qwen3-coder:free", "openrouter/auto", "acme/per-request", "acme/no-json"} & set(found)


def test_cheapest_connected_route_wins_including_openrouter_fee(routes, monkeypatch):
    # Equal list price: the credit fee makes Vercel cheaper.
    assert [route for route, _ in model_router.ranked_routes("mistral/codestral")] == ["vercel", "openrouter"]
    # OpenRouter is half price for Qwen even after the fee.
    assert [route for route, _ in model_router.ranked_routes("alibaba/qwen3-coder")] == ["openrouter", "vercel"]
    # A model available on only one route uses it; disconnecting a route removes it.
    assert [route for route, _ in model_router.ranked_routes("moonshotai/only-openrouter")] == ["openrouter"]
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert model_router.ranked_routes("moonshotai/only-openrouter") == []
    assert [route for route, _ in model_router.ranked_routes("alibaba/qwen3-coder")] == ["vercel"]
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setenv("SYNVIO_OPENROUTER_FEE", "0")
    summary = model_router.summary("mistral/codestral")
    assert summary["saving_percent"] is None and summary["selected"]["route"] == "openrouter"  # tie -> alphabetical


def test_budget_rate_is_the_dearest_route_and_listing_shows_the_choice(routes):
    from synvio.cloud.common import routed_catalog
    rate = RATES["alibaba/qwen3-coder"]
    assert rate == (Decimal("0.4"), Decimal("0.4"), Decimal("2"))  # Vercel is the ceiling
    rows = {row["id"]: row for row in routed_catalog()}
    qwen = rows["gateway:alibaba/qwen3-coder"]
    assert qwen["available"] and qwen["route"] == "openrouter" and qwen["saving_percent"] == 47
    assert qwen["description"] == "Via OpenRouter · 47% cheaper than the other route"
    assert [row["route"] for row in qwen["routes"]] == ["openrouter", "vercel"] and qwen["routes"][0]["selected"]
    assert rows["gateway:moonshotai/only-openrouter"]["description"] == "Via OpenRouter"


def test_unconnected_routes_do_not_flood_the_list(routes, monkeypatch):
    from synvio.cloud.common import resolve_model, routed_catalog
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.delenv("SYNVIO_ENABLE_GATEWAY")
    ids = {row["id"] for row in routed_catalog()}
    assert "gateway:moonshotai/only-openrouter" not in ids
    assert "gateway:mistral/codestral" in ids  # pinned snapshot model stays as a connection hint
    with pytest.raises(HTTPException) as caught:
        resolve_model("gateway:mistral/codestral")
    assert caught.value.status_code == 403


def test_engine_calls_cheapest_route_with_privacy_and_meters_its_cost(routes, monkeypatch):
    sent = []
    def post(url, **kwargs):
        sent.append((url, kwargs))
        return reply(url, cost=0.0003)
    monkeypatch.setattr(httpx, "post", post)
    meter = MeteredEngine(model_router.RoutedEngine(), "alibaba/qwen3-coder", "0.10")
    meter.generate([SimpleNamespace(role="user", content="Hi")], model="alibaba/qwen3-coder", response_format={"type": "json_object"})
    url, kwargs = sent[0]
    assert url == "https://openrouter.ai/api/v1/chat/completions" and kwargs["json"]["model"] == "qwen/qwen3-coder"
    assert kwargs["json"]["provider"] == {"data_collection": "deny"} and kwargs["headers"]["Authorization"] == "Bearer test-only-openrouter"
    call = meter.summary()["calls"][0]
    assert call["state"] == "recorded" and call["provider_route"] == "openrouter"
    assert Decimal(call["estimated_cost_usd"]) == Decimal("0.0003") * Decimal("1.055")


def test_route_rejection_falls_through_but_ambiguous_errors_do_not(routes, monkeypatch):
    sent = []
    def post(url, **kwargs):
        sent.append(url)
        return reply(url, status=402) if "openrouter" in url else reply(url)
    monkeypatch.setattr(httpx, "post", post)
    meter = MeteredEngine(model_router.RoutedEngine(), "alibaba/qwen3-coder", "0.10")
    meter.generate([SimpleNamespace(role="user", content="Hi")], model="alibaba/qwen3-coder")
    assert sent == ["https://openrouter.ai/api/v1/chat/completions", "https://ai-gateway.vercel.sh/v1/chat/completions"]
    call = meter.summary()["calls"][0]
    assert call["provider_route"] == "vercel"
    assert Decimal(call["estimated_cost_usd"]) == (1000 * Decimal("0.4") + 100 * Decimal("2")) / 1_000_000

    sent.clear()
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: sent.append(url) or reply(url, status=500))
    meter = MeteredEngine(model_router.RoutedEngine(), "alibaba/qwen3-coder", "0.10")
    with pytest.raises(httpx.HTTPStatusError):
        meter.generate([SimpleNamespace(role="user", content="Hi")], model="alibaba/qwen3-coder")
    assert len(sent) == 1 and meter.summary()["calls"][0]["state"] == "unresolved" and meter.blocked


def test_all_routes_rejecting_releases_the_reservation(routes, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: reply(url, status=429))
    meter = MeteredEngine(model_router.RoutedEngine(), "mistral/codestral", "0.10")
    with pytest.raises(model_router.RouteRejected, match="rate limit"):
        meter.generate([SimpleNamespace(role="user", content="Hi")], model="mistral/codestral")
    summary = meter.summary()
    assert summary["calls"][0]["state"] == "rejected" and Decimal(summary["unresolved_reservation_usd"]) == 0


def test_tiered_prices_bill_by_prompt_size():
    item = model_router.parse_vercel({"id": "anthropic/x", "pricing": {
        "input": "0.000003", "output": "0.000015",
        "input_tiers": [{"cost": "0.000003", "min": 0, "max": 200001}, {"cost": "0.000006", "min": 200001}],
        "output_tiers": [{"cost": "0.000015", "min": 0, "max": 200001}, {"cost": "0.0000225", "min": 200001}]},
        "supported_parameters": ["response_format"]})
    small = model_router.call_cost("vercel", item, {"prompt_tokens": 1000, "completion_tokens": 0})
    large = model_router.call_cost("vercel", item, {"prompt_tokens": 300000, "completion_tokens": 0})
    assert small == Decimal("0.003") and large == Decimal("1.8")
    assert model_router.ceiling_rates("vercel", item) == (Decimal("6"), Decimal("6"), Decimal("22.5"))


def test_sync_stores_compact_live_catalogs_only_for_connected_routes(monkeypatch):
    from synvio.cloud.store import Store
    redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://redis.test")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test")
    monkeypatch.setattr(Store, "call", lambda self, *command: redis.execute_command(*command))
    monkeypatch.delenv("SYNVIO_ENABLE_GATEWAY", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-only-openrouter")
    fetched = []
    def get(url, **kwargs):
        fetched.append(url)
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": OPENROUTER})
    monkeypatch.setattr(httpx, "get", get)
    assert model_router.sync(now=1_000_000) == {"vercel": "not_connected", "openrouter": "updated"}
    assert fetched == ["https://openrouter.ai/api/v1/models"]
    saved = Store().get_json(model_router.STORE_KIND, "openrouter")
    assert {item["id"] for item in saved["models"]} == {"mistralai/codestral", "qwen/qwen3-coder", "moonshotai/only-openrouter"}
    assert model_router.route_catalogs()["openrouter"]["source"] == "live"
    redis.delete(Store().key(model_router.STORE_KIND + "-lock", "openrouter"))
    assert model_router.sync(now=1_000_100)["openrouter"] == "fresh" and len(fetched) == 1
    assert model_router.sync(force=True, now=1_000_200)["openrouter"] == "updated" and len(fetched) == 2

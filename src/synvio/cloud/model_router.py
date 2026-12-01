"""One model list across Vercel AI Gateway and OpenRouter, routed to the cheaper path.

* Both catalogs are normalised into per-route prices (USD per 1M tokens).
* The same model offered by both routes is merged under one canonical id
  (``owner/name``, with known owner aliases such as ``qwen`` -> ``alibaba``).
  Only exact matches after normalisation are merged: comparing two different
  models would be worse than not comparing at all.
* OpenRouter prices include the configurable credit-purchase fee
  (``SYNVIO_OPENROUTER_FEE``, default 5.5%), so equal list prices do not make
  OpenRouter look cheaper than it is.
* Live catalogs are refreshed at most every few hours into Redis, in a compact
  form. Without a sync, the pinned Vercel snapshot is used and OpenRouter
  shows nothing; prices are never invented.
* Metering reserves at the most expensive tier of any route (a ceiling) and
  records the cost of the route that actually answered.
* Only route-level rejections (401/402/403/429: nothing was generated) fall
  through to the next route. Timeouts and 5xx stay ambiguous and are never
  retried automatically.
"""
import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx

from . import gateway

MILLION = Decimal(1_000_000)
NOMINAL_INPUT, NOMINAL_OUTPUT = 4096, 1024
SYNC_SECONDS = 6 * 60 * 60
MEMO_SECONDS = 300
STORE_KIND = "model-catalog"
ROUTE_LABELS = {"vercel": "Vercel AI Gateway", "openrouter": "OpenRouter"}
ENDPOINTS = {
    "vercel": ("https://ai-gateway.vercel.sh/v1/models", "https://ai-gateway.vercel.sh/v1/chat/completions"),
    "openrouter": ("https://openrouter.ai/api/v1/models", "https://openrouter.ai/api/v1/chat/completions"),
}
# Provider names that differ between the two catalogs for the same company.
OWNER_ALIASES = {"qwen": "alibaba", "x-ai": "xai", "mistralai": "mistral", "meta-llama": "meta", "z-ai": "zai"}
# Explicit, reviewed matches for models whose names differ beyond the owner.
# Keys are "route:id", values the canonical id. Add entries only after checking
# both providers document the same model.
MODEL_ALIASES: dict[str, str] = {}
REJECTED = {401, 402, 403, 429}

_memo = {"at": 0.0, "routes": None}


class RouteRejected(ValueError):
    """Every connected route refused the request before generating anything."""
    releases_reservation = True


# ---------------------------------------------------------------- parsing

def _dec(value):
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number >= 0 else None


def canonical(route, model_id):
    alias = MODEL_ALIASES.get(f"{route}:{model_id}")
    if alias:
        return alias
    owner, _, name = model_id.lower().partition("/")
    return f"{OWNER_ALIASES.get(owner, owner)}/{name}" if name else None


def _per_million(value):
    return str(value * MILLION)


def _tiers(pricing, base):
    """Vercel tiers -> [[min_prompt_tokens, in, cache, out], ...] per 1M tokens."""
    bounds = sorted({int(tier.get("min", 0)) for tier in pricing.get("input_tiers") or []})
    if not bounds:
        return []
    def pick(field, minimum, fallback):
        for tier in pricing.get(field) or []:
            low, high = int(tier.get("min", 0)), tier.get("max")
            if low <= minimum and (high is None or minimum < int(high)):
                return _dec(tier.get("cost"))
        return fallback
    result = []
    for minimum in bounds:
        rate_in = pick("input_tiers", minimum, base[0])
        # Without a separate cache price, cached input costs the same as input in that tier.
        cache_fallback = base[1] if _dec(pricing.get("input_cache_read")) is not None else rate_in
        values = [rate_in, pick("input_cache_read_tiers", minimum, cache_fallback), pick("output_tiers", minimum, base[2])]
        if None in values:
            return None
        result.append([minimum, *(_per_million(value) for value in values)])
    return result


VARIANT_SUFFIXES = ("-batch", "-fast", "-highspeed", "-ultrafast")
TAG_CAPABILITIES = {"tool-use": "tools", "tools": "tools", "structured-output": "json", "response_format": "json",
                    "structured_outputs": "json", "vision": "vision", "video-input": "video", "reasoning": "reasoning",
                    "web-search": "web_search", "file-input": "files", "implicit-caching": "caching",
                    "explicit-caching": "caching", "open-weights": "open_weights"}
VARIES_SAFETY = Decimal("1.3")  # until per-provider prices are synced


def capabilities(*groups):
    found = {TAG_CAPABILITIES[value] for group in groups for value in (group or []) if value in TAG_CAPABILITIES}
    return sorted(found)


def _int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def parse_vercel(item):
    pricing = item.get("pricing") or {}
    model_id = item["id"]
    caps = capabilities(item.get("tags"), item.get("supported_parameters"))
    # Batch is asynchronous and "fast" tiers bill 2x: they are variants, not separate choices.
    if "json" not in caps or model_id.endswith(VARIANT_SUFFIXES):
        return None
    rate_in, rate_out = _dec(pricing.get("input")), _dec(pricing.get("output"))
    if rate_in is None or rate_out is None or str(item.get("type", "language")) != "language":
        return None
    cache = _dec(pricing.get("input_cache_read"))
    base = (rate_in, rate_in if cache is None else cache, rate_out)
    tiers = _tiers(pricing, base)
    if tiers is None:
        return None
    return {"id": model_id, "name": item.get("name") or model_id, "owner": item.get("owned_by") or model_id.split("/")[0],
            "price": [_per_million(value) for value in base], "tiers": tiers, "varies": bool(pricing.get("varies_by_provider")),
            "context": _int(item.get("context_window")), "max_output": _int(item.get("max_tokens")), "caps": caps,
            "description": str(item.get("description") or "")[:400]}


def parse_openrouter(item):
    model_id = str(item.get("id") or "")
    # Variants (":free", ":nitro", ":online"...) differ in price, limits or data
    # policy; free variants may log prompts. They are not merged or offered.
    if not model_id or ":" in model_id or "/" not in model_id:
        return None
    architecture = item.get("architecture") or {}
    inputs = architecture.get("input_modalities") or []
    caps = capabilities(item.get("supported_parameters"), ["vision"] if "image" in inputs else [], ["video-input"] if "video" in inputs else [])
    if "json" not in caps:
        return None
    pricing = item.get("pricing") or {}
    rate_in, rate_out = _dec(pricing.get("prompt")), _dec(pricing.get("completion"))
    if rate_in is None or rate_out is None or (_dec(pricing.get("request")) or 0) > 0:
        return None  # negative = variable price (e.g. auto routers); per-request fees unsupported
    cache = _dec(pricing.get("input_cache_read"))
    name = str(item.get("name") or model_id)
    top = item.get("top_provider") or {}
    return {"id": model_id, "name": name.split(": ", 1)[-1] if ": " in name else name,
            "owner": model_id.split("/")[0], "tiers": [], "varies": False, "context": _int(item.get("context_length")),
            "max_output": _int(top.get("max_completion_tokens")), "caps": caps, "description": str(item.get("description") or "")[:400],
            "price": [_per_million(value) for value in (rate_in, rate_in if cache is None else cache, rate_out)]}


def parse_endpoints(data):
    """Per-provider prices and data policy from /v1/models/{id}/endpoints (Vercel)."""
    rows = []
    for endpoint in ((data or {}).get("data") or data or {}).get("endpoints") or []:
        pricing = endpoint.get("pricing") or {}
        rate_in, rate_out = _dec(pricing.get("prompt")), _dec(pricing.get("completion"))
        if rate_in is None or rate_out is None:
            continue
        cache = _dec(pricing.get("input_cache_read"))
        rows.append({"provider": str(endpoint.get("provider_name") or "")[:40], "zdr": bool(endpoint.get("has_zdr")),
                     "no_training": bool(endpoint.get("has_no_training")), "country": str(endpoint.get("headquarters_country") or "")[:2],
                     "price": [_per_million(value) for value in (rate_in, rate_in if cache is None else cache, rate_out)]})
    return rows


PARSERS = {"vercel": parse_vercel, "openrouter": parse_openrouter}


def parse(route, raw_items):
    result = []
    for item in raw_items or []:
        try:
            parsed = PARSERS[route](item)
        except (KeyError, TypeError, ValueError, AttributeError):
            parsed = None
        if parsed:
            result.append(parsed)
    return result


# ---------------------------------------------------------------- catalogs

ENDPOINTS_KIND = "model-endpoints"
ENDPOINTS_URL = "https://ai-gateway.vercel.sh/v1/models/{model}/endpoints"
MAX_ENDPOINT_FETCHES = 60


def _snapshot(route):
    path = Path(__file__).with_name({"vercel": "gateway_catalog.json", "openrouter": "openrouter_catalog.json"}[route])
    if not path.exists():
        return {"fetched_at": None, "source": "none", "models": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"fetched_at": data.get("verified_at"), "source": "snapshot", "models": parse(route, data.get("models") or data.get("data"))}


def _store():
    from .store import Store, ready
    return Store() if ready() else None


def route_catalogs(store=None):
    """Return {route: {"fetched_at", "source", "models"}}; Redis first, then snapshots."""
    if _memo["routes"] is not None and time.monotonic() - _memo["at"] < MEMO_SECONDS and store is None:
        return _memo["routes"]
    routes = {route: _snapshot(route) for route in ENDPOINTS}
    providers = {}
    try:
        store = store or _store()
        for route in ENDPOINTS:
            saved = store.get_json(STORE_KIND, route) if store else None
            if saved and saved.get("models"):
                routes[route] = {**saved, "source": "live"}
        providers = (store.get_json(STORE_KIND, ENDPOINTS_KIND) if store else None) or {}
    except Exception:
        pass  # Storage problems fall back to snapshots; they never block the list.
    for item in routes["vercel"]["models"]:
        if item["id"] in providers.get("models", {}):
            item["providers"] = providers["models"][item["id"]]
    _memo.update(at=time.monotonic(), routes=routes)
    return routes


def _wanted_endpoints(models):
    """Vercel models whose provider details matter: varying prices and routing candidates."""
    from .model_roles import candidate_ids
    wanted = candidate_ids()
    chosen = [item["id"] for item in models if item.get("varies") or canonical("vercel", item["id"]) in wanted]
    return chosen[:MAX_ENDPOINT_FETCHES]


def _fetch_endpoints(model_ids):
    from concurrent.futures import ThreadPoolExecutor

    def one(model_id):
        try:
            response = httpx.get(ENDPOINTS_URL.format(model=model_id), timeout=6, headers={"Accept": "application/json"})
            response.raise_for_status()
            rows = parse_endpoints(response.json())
            return model_id, rows or None
        except Exception:
            return model_id, None
    with ThreadPoolExecutor(max_workers=8) as pool:
        return {model_id: rows for model_id, rows in pool.map(one, model_ids) if rows}


def sync(store=None, force=False, now=None):
    """Refresh stale live catalogs into Redis. Returns {route: status}. Never raises."""
    status = {route: "not_connected" for route in ENDPOINTS if not connected(route)}
    if len(status) == len(ENDPOINTS):
        return status
    try:
        store = store or _store()
    except Exception:
        store = None
    if store is None:
        return {route: status.get(route, "storage_unavailable") for route in ENDPOINTS}
    now = now or time.time()
    for route, (url, _) in ENDPOINTS.items():
        if route in status:
            continue
        try:
            saved = store.get_json(STORE_KIND, route) or {}
            if not force and now - float(saved.get("fetched_ts") or 0) < SYNC_SECONDS:
                status[route] = "fresh"
                continue
            if not store.call("SET", store.key(STORE_KIND + "-lock", route), "1", "NX", "EX", 120):
                status[route] = "in_progress"
                continue
            response = httpx.get(url, timeout=8, headers={"Accept": "application/json"})
            response.raise_for_status()
            models = parse(route, response.json().get("data"))
            if not models:
                status[route] = "empty"
                continue
            stamp = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
            store.put_json(STORE_KIND, route, {"fetched_at": stamp, "fetched_ts": now, "models": models}, expiry=7 * 24 * 60 * 60)
            if route == "vercel":
                details = _fetch_endpoints(_wanted_endpoints(models))
                store.put_json(STORE_KIND, ENDPOINTS_KIND, {"fetched_at": stamp, "models": details}, expiry=7 * 24 * 60 * 60)
            status[route] = "updated"
        except Exception:
            status[route] = "failed"
    _memo.update(at=0.0, routes=None)
    return status


# ---------------------------------------------------------------- routing

def openrouter_fee():
    value = _dec(os.environ.get("SYNVIO_OPENROUTER_FEE", "0.055"))
    return value if value is not None and value < 1 else Decimal("0.055")


def fee(route):
    return Decimal(1) + (openrouter_fee() if route == "openrouter" else 0)


def connected(route):
    if route == "vercel":
        return gateway.connected()
    if route == "openrouter":
        return bool(os.environ.get("OPENROUTER_API_KEY", "").strip()) and os.environ.get("SYNVIO_ENABLE_OPENROUTER", "1") != "0"
    return False


def token(route):
    return gateway.token() if route == "vercel" else os.environ.get("OPENROUTER_API_KEY", "").strip()


def privacy_policy():
    from .routing_settings import current
    return current()["privacy"]


def provider_allowed(row, policy):
    return policy == "any" or (row["no_training"] and (policy != "zdr" or row["zdr"]))


def _row_nominal(price):
    return NOMINAL_INPUT * Decimal(price[0]) + NOMINAL_OUTPUT * Decimal(price[2])


def plan(route, item, policy=None):
    """Price and provider restriction for one route under the privacy policy; None = not allowed.

    The gateway enforces the policy itself (disallowPromptTraining / zeroDataRetention,
    OpenRouter data_collection / zdr). Known provider lists additionally let us drop
    models nobody can serve under the policy and price varying providers honestly.
    """
    policy = policy or privacy_policy()
    rows = item.get("providers")
    if route == "vercel" and rows:
        allowed = sorted((row for row in rows if provider_allowed(row, policy)), key=lambda row: _row_nominal(row["price"]))
        if not allowed:
            return None
        if item.get("varies"):
            # Pin the cheapest allowed providers (within 15%) and price at the dearest of them.
            cheapest = _row_nominal(allowed[0]["price"])
            chosen = [row for row in allowed if _row_nominal(row["price"]) <= cheapest * Decimal("1.15")]
            price = [str(max(Decimal(row["price"][index]) for row in chosen)) for index in range(3)]
            return {"price": price, "tiers": [], "only": [row["provider"] for row in chosen], "estimate": "providers"}
        return {"price": item["price"], "tiers": item.get("tiers") or [], "only": None, "estimate": "list"}
    if item.get("varies"):
        return {"price": [str(Decimal(value) * VARIES_SAFETY) for value in item["price"]], "tiers": [], "only": None, "estimate": "upper"}
    return {"price": item["price"], "tiers": item.get("tiers") or [], "only": None, "estimate": "list"}


_entries_memo = {"key": None, "value": None}


def entries(store=None):
    """{canonical: {"id", "name", "owner", "routes": {route: parsed}}}, rebuilt only when catalogs change."""
    catalogs = route_catalogs(store)
    if store is None and _entries_memo["key"] is catalogs:
        return _entries_memo["value"]
    merged = {}
    for route, catalog in catalogs.items():
        for item in catalog["models"]:
            key = canonical(route, item["id"])
            if not key:
                continue
            entry = merged.setdefault(key, {"id": key, "name": item["name"], "owner": key.split("/")[0], "routes": {}})
            entry["routes"][route] = {**item, "fetched_at": catalog.get("fetched_at"), "catalog_source": catalog.get("source")}
            if route == "vercel":
                entry["name"] = item["name"]
    if store is None:
        _entries_memo.update(key=catalogs, value=merged)
    return merged


def entry(model):
    return entries().get(model)


def _priced(route, item):
    priced = plan(route, item)
    return None if priced is None else {**item, **priced}


def effective_rates(route, item, prompt_tokens=0):
    """(input, cached input, output) USD per 1M tokens for this route, fee included."""
    values = item["price"]
    for tier in item.get("tiers") or []:
        if prompt_tokens >= tier[0]:
            values = tier[1:]
    return tuple(Decimal(value) * fee(route) for value in values)


def ceiling_rates(route, item):
    rows = [item["price"]] + [tier[1:] for tier in item.get("tiers") or []]
    return tuple(max(Decimal(row[index]) for row in rows) * fee(route) for index in range(3))


def nominal_cost(route, item):
    rate_in, _, rate_out = effective_rates(route, item)
    return (NOMINAL_INPUT * rate_in + NOMINAL_OUTPUT * rate_out) / MILLION


def ranked_routes(model, only=None):
    """Connected routes allowed by the privacy policy, priced, cheapest first."""
    found = entry(model)
    if not found:
        return []
    pairs = []
    for route, item in found["routes"].items():
        if connected(route) and (only is None or route == only):
            priced = _priced(route, item)
            if priced is not None:
                pairs.append((route, priced))
    return sorted(pairs, key=lambda pair: (nominal_cost(*pair), pair[0]))


def rate_for(model):
    """Conservative rate card for budgets: the highest tier of any allowed route."""
    found = entry(model)
    if not found:
        return None
    rows = [ceiling_rates(route, priced) for route, item in found["routes"].items() if (priced := _priced(route, item))]
    if not rows:
        return None
    return tuple(max(row[index] for row in rows) for index in range(3))


def call_cost(route, item, usage):
    """Cost of one answered call: provider-reported cost when given, else rates."""
    reported = _dec(usage.get("cost")) if isinstance(usage.get("cost"), (int, float, str)) else None
    if reported is not None:
        return reported * fee(route)
    prompt = int(usage.get("prompt_tokens") or 0)
    output = int(usage.get("completion_tokens") or 0)
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    cached = min(int(cached), prompt)
    rate_in, rate_cache, rate_out = effective_rates(route, item, prompt)
    return ((prompt - cached) * rate_in + cached * rate_cache + output * rate_out) / MILLION


def privacy_summary(route, item, policy=None):
    """What the card shows: ok (no training + ZDR), retention (no training, may retain), training, unknown."""
    policy = policy or privacy_policy()
    if route == "openrouter":
        return {"level": "retention" if policy != "zdr" else "ok", "enforced": policy != "any",
                "detail": "OpenRouter is asked to use only providers that do not collect data" + (" and keep zero retention." if policy == "zdr" else ".")}
    rows = item.get("providers")
    if not rows:
        return {"level": "unknown", "enforced": policy != "any",
                "detail": "Provider details not synced yet. Vercel enforces the policy on each request."}
    counted = {"providers": len(rows), "no_training": sum(row["no_training"] for row in rows), "zdr": sum(row["zdr"] and row["no_training"] for row in rows),
               "countries": sorted({row["country"] for row in rows if row["country"]})}
    level = "ok" if counted["zdr"] else "retention" if counted["no_training"] else "training"
    return {"level": level, "enforced": policy != "any", **counted,
            "detail": f"{counted['no_training']} of {counted['providers']} providers do not train on data; {counted['zdr']} also keep zero retention."}


def summary(model):
    """Public description of a model's routes, for the model list and cards."""
    found = entry(model)
    if not found:
        return None
    routes = []
    for route, raw in found["routes"].items():
        item = _priced(route, raw)
        privacy = privacy_summary(route, raw)
        if item is None:
            routes.append({"route": route, "label": ROUTE_LABELS[route], "model": raw["id"], "connected": connected(route), "allowed": False,
                           "privacy": privacy, "nominal_cost": Decimal("Infinity"), "prices_from": raw.get("fetched_at")})
            continue
        rate_in, rate_cache, rate_out = effective_rates(route, item)
        routes.append({"route": route, "label": ROUTE_LABELS[route], "model": item["id"], "connected": connected(route), "allowed": True,
                       "input_per_million": rate_in, "cached_input_per_million": rate_cache, "output_per_million": rate_out,
                       "nominal_cost": nominal_cost(route, item), "price_estimate": item["estimate"], "privacy": privacy,
                       "prices_from": item.get("fetched_at"), "catalog_source": item.get("catalog_source")})
    routes.sort(key=lambda row: (row["nominal_cost"], row["route"]))
    live = [row for row in routes if row["connected"] and row["allowed"]]
    selected = live[0] if live else None
    saving = None
    priced = [row for row in routes if row["allowed"]]
    if selected and len(priced) > 1:
        dearest = max(row["nominal_cost"] for row in priced if row is not selected)
        if dearest > 0 and dearest > selected["nominal_cost"]:
            saving = int(((dearest - selected["nominal_cost"]) / dearest * 100).to_integral_value())
    first = next(iter(found["routes"].values()))
    caps = sorted({cap for item in found["routes"].values() for cap in item.get("caps") or []})
    context = max((item.get("context") or 0) for item in found["routes"].values()) or None
    output = max((item.get("max_output") or 0) for item in found["routes"].values()) or None
    return {"id": model, "name": found["name"], "owner": found["owner"], "routes": routes, "selected": selected, "saving_percent": saving,
            "caps": caps, "context": context, "max_output": output, "description": first.get("description") or ""}


# ---------------------------------------------------------------- engine

class RoutedEngine:
    """OpenAI-compatible chat completions through the cheapest connected route."""
    engine_id = "synvio-router"
    is_cloud = True

    def __init__(self, only=None):
        self.only = only
        self.last_route = None

    supports_tools = True
    supports_images = True  # only vision-capable models are given images (require_vision in metering)

    @staticmethod
    def _message(message):
        item = {"role": getattr(message.role, "value", str(message.role)), "content": message.content}
        images = getattr(message, "images", None)
        if images:
            item["content"] = [{"type": "text", "text": message.content or ""},
                               *({"type": "image_url", "image_url": {"url": image}} for image in images)]
        for extra in ("tool_calls", "tool_call_id"):
            if getattr(message, extra, None):
                item[extra] = getattr(message, extra)
        return item

    def _payload(self, route, item, messages, max_tokens, temperature, response_format, tools=None, tool_choice=None):
        payload = {"model": item["id"], "max_tokens": max_tokens, "temperature": temperature,
                   "messages": [self._message(message) for message in messages]}
        if response_format:
            payload["response_format"] = response_format
        if tools:
            payload.update(tools=tools, tool_choice=tool_choice or "auto")
        policy = privacy_policy()
        if route == "openrouter":
            provider = {}
            if policy != "any":
                provider["data_collection"] = "deny"
            if policy == "zdr":
                provider["zdr"] = True
            if provider:
                payload["provider"] = provider
            payload["usage"] = {"include": True}
        else:
            options = {}
            if policy != "any":
                options["disallowPromptTraining"] = True
            if policy == "zdr":
                options["zeroDataRetention"] = True
            if item.get("only"):
                options.update(only=item["only"], order=item["only"])
            if options:
                payload["providerOptions"] = {"gateway": options}
        return payload

    def generate(self, messages, *, model, max_tokens=1000, temperature=0.2, response_format=None, tools=None, tool_choice=None):
        routes = ranked_routes(model, self.only)
        if not routes:
            raise ValueError("This model is not connected or approved. Connect AI Gateway or OpenRouter in the server settings.")
        refusals = []
        for route, item in routes:
            url = ENDPOINTS[route][1]
            if tools and "tools" not in (item.get("caps") or []):
                refusals.append(f"{ROUTE_LABELS[route]}: this model does not support tool use.")
                continue
            response = httpx.post(url, json=self._payload(route, item, messages, max_tokens, temperature, response_format, tools, tool_choice),
                                  headers={"Authorization": "Bearer " + token(route)}, timeout=60)
            if response.status_code in REJECTED:
                refusals.append(f"{ROUTE_LABELS[route]}: {self._reason(route, response.status_code)}")
                continue
            response.raise_for_status()
            data = response.json()
            message = data["choices"][0]["message"]
            content = message.get("content")
            calls = message.get("tool_calls") or []
            if not isinstance(content, str) and not calls:
                raise ValueError("The model route returned no text response.")
            usage = dict(data.get("usage") or {})
            usage["synvio_cost_usd"] = str(call_cost(route, item, usage))
            usage["synvio_route"] = route
            self.last_route = route
            # "length" means the output limit cut the answer; some routes repair cut-off JSON, so callers must check it.
            result = {"content": content or "", "usage": usage, "model": model, "route": route,
                      "finish_reason": data["choices"][0].get("finish_reason")}
            if calls:
                result["tool_calls"] = [{"id": call.get("id"), "type": "function", "function": {
                    "name": (call.get("function") or {}).get("name", ""), "arguments": (call.get("function") or {}).get("arguments") or "{}"}}
                    for call in calls if isinstance(call, dict)]
            return result
        error = RouteRejected("No model route accepted the request; nothing was generated. " + " ".join(refusals))
        error.status_code = 429 if any("rate limit" in text for text in refusals) else 402
        raise error

    @staticmethod
    def _reason(route, status):
        if status == 429:
            return "rate limit reached."
        if status == 402:
            return "add credits or verify the account." if route == "vercel" else "insufficient OpenRouter credits."
        return "authorization failed; check the key or project connection."

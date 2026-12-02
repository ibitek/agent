"""Roles, modes and the live resolution of which model serves each role.

Profiles (``routing_profiles.json``) list candidates per mode and role. A role
resolves to the first available candidate that meets the role's requirements
and the privacy policy (``ordered``), or to the cheapest such candidate
(``cheapest``). The owner's role overrides win. When no candidate fits, the
cheapest qualifying model is used and a warning explains why.
"""
import json
from decimal import Decimal
from pathlib import Path

from . import model_router

PROFILES = json.loads(Path(__file__).with_name("routing_profiles.json").read_text(encoding="utf-8"))
SCORES = json.loads(Path(__file__).with_name("model_scores.json").read_text(encoding="utf-8"))

# "active" roles are used by Kaelia today; the rest are configured ahead of the agent features.
ROLES = {
    "chat": {"label": "Conversation", "hint": "Everyday questions and answers with Auto.", "needs": ["json"], "active": True},
    "router": {"label": "Request classifier", "hint": "Decides which role a message needs. Tiny and fast.", "needs": ["json"]},
    "orchestrator": {"label": "Task lead", "hint": "Plans multi-step work and delegates to helpers.", "needs": ["json", "tools"], "min_context": 200_000},
    "planner": {"label": "Reasoning & planning", "hint": "Architecture and difficult decisions.", "needs": ["json", "reasoning"]},
    "planner_high": {"label": "Hardest problems", "hint": "Used only when a task is marked high complexity.", "needs": ["json", "reasoning"]},
    "coder": {"label": "Coding", "hint": "Writes and fixes code across files.", "needs": ["json", "tools"], "min_context": 128_000},
    "long_runner": {"label": "Long tasks", "hint": "Long autonomous work on a large context.", "needs": ["json", "tools"], "min_context": 900_000},
    "context_keeper": {"label": "Context keeper", "hint": "Summaries, compaction and project memory. Runs often, so it should be cheap.", "needs": ["json"], "min_context": 200_000},
    "researcher": {"label": "Web research", "hint": "Search helper for facts, docs and sources.", "needs": ["json"]},
    "vision": {"label": "Images & screenshots", "hint": "Understands pictures, screenshots and PDFs.", "needs": ["json", "vision"]},
    "vision_video": {"label": "Video understanding", "hint": "Reads video input.", "needs": ["json", "video"]},
    "motion": {"label": "Motion & animation", "hint": "Writes animation code (2D canvas or 3D) for the Motion studio.", "needs": ["json"], "active": True},
    "site_agent": {"label": "Site agents", "hint": "Kaelia agents embedded on websites and panels: talk to visitors and run approved actions.",
                   "needs": ["json", "tools"], "active": True},
    "reviewer": {"label": "Reviewer", "hint": "Checks results before they are handed back.", "needs": ["json", "reasoning"]},
}
MODES = {
    "balanced": {"label": "Balanced", "badge": "Recommended", "summary": "The best quality for the price in every role. Expensive models only for the hardest steps."},
    "cheap": {"label": "Economy", "badge": "Lowest cost", "summary": "The cheapest model that can do each job. Good for drafts and simple work."},
    "max": {"label": "Maximum", "badge": "Best results", "summary": "The strongest model for every role, regardless of price. Your limits still apply."},
}
CAP_LABELS = {"tools": "Tool use", "json": "Structured output", "vision": "Images", "video": "Video input", "reasoning": "Reasoning",
              "web_search": "Web search", "files": "Files", "caching": "Prompt caching", "open_weights": "Open weights"}


_scores_memo = {"at": 0.0, "value": {}}


def evaluated_scores():
    """Ratings from the owner's own evaluation runs (Redis), cached for a minute."""
    import time
    if time.monotonic() - _scores_memo["at"] < 60:
        return _scores_memo["value"]
    value = {}
    try:
        from .store import Store, ready
        value = (Store().get_json("model-scores", "all") or {}) if ready() else {}
    except Exception:
        pass
    _scores_memo.update(at=time.monotonic(), value=value)
    return value


def candidate_ids():
    return {model for mode in PROFILES["modes"].values() for models in mode["roles"].values() for model in models}


def meets(summary, role):
    spec = ROLES[role]
    if not set(spec["needs"]) <= set(summary["caps"]):
        return False
    return not spec.get("min_context") or (summary["context"] or 0) >= spec["min_context"]


def _option(model, role):
    info = model_router.summary(model)
    if not info or not info["selected"] or not meets(info, role):
        return None
    return info


def resolve(role, settings, catalog=None):
    """{role, model, name, route, nominal_cost, source, warning} or None when nothing qualifies."""
    mode = PROFILES["modes"][settings["mode"]]
    override = settings["roles"].get(role)
    warning = None
    if override:
        info = _option(override, role)
        if info:
            return _resolved(role, info, "override")
        warning = f"Your choice for this role ({override}) is unavailable or lacks a required capability, so the mode default is used."
    options = [info for model in mode["roles"].get(role, []) if (info := _option(model, role))]
    if options:
        if mode["strategy"] == "cheapest":
            options.sort(key=lambda info: info["selected"]["nominal_cost"])
        return _resolved(role, options[0], "mode", warning)
    catalog = catalog if catalog is not None else model_router.entries()
    fallback = [info for model in catalog if (info := _option(model, role))]
    if not fallback:
        return None
    fallback.sort(key=lambda info: info["selected"]["nominal_cost"])
    return _resolved(role, fallback[0], "fallback",
                     warning or "None of this mode's models is available right now, so the cheapest capable model is used.")


def _resolved(role, info, source, warning=None):
    selected = info["selected"]
    return {"role": role, "model": info["id"], "name": info["name"], "route": selected["route"], "route_label": selected["label"],
            "nominal_cost": selected["nominal_cost"], "source": source, "warning": warning}


def strengths(info):
    """Up to three strengths from catalog capabilities (not a quality score)."""
    found = []
    if (info["context"] or 0) >= 900_000:
        found.append("1M-token context")
    elif (info["context"] or 0) >= 200_000:
        found.append(f"{info['context'] // 1000}k context")
    for cap in ("reasoning", "tools", "video", "vision", "web_search"):
        if cap in info["caps"] and len(found) < 3:
            found.append(CAP_LABELS[cap])
    return found


def card(model):
    """Everything the expandable model card shows."""
    from .pricing import text_category
    from .retail import service_amount
    info = model_router.summary(model)
    if not info:
        return None
    scores = {**(SCORES["scores"].get(model) or {}), **(evaluated_scores().get(model) or {})}
    best = max(scores.items(), key=lambda pair: pair[1]["score"]) if scores else None
    routes = []
    for row in info["routes"]:
        price = None
        if row["allowed"]:
            price = {key: service_amount(row[key], text_category(model)) for key in ("input_per_million", "cached_input_per_million", "output_per_million")}
        routes.append({"route": row["route"], "label": row["label"], "connected": row["connected"], "allowed": row["allowed"],
                       "selected": row is info["selected"], "pricing": price, "price_estimate": row.get("price_estimate"),
                       "privacy": row["privacy"], "prices_from": row.get("prices_from")})
    privacy = (info["selected"] or (info["routes"][0] if info["routes"] else {})).get("privacy") or {"level": "unknown"}
    return {"id": model, "name": info["name"], "provider": info["owner"], "description": info["description"],
            "context": info["context"], "max_output": info["max_output"], "capabilities": [CAP_LABELS[cap] for cap in info["caps"] if cap in CAP_LABELS],
            "strengths": strengths(info), "scores": scores,
            "best_role": {"role": best[0], "label": ROLES.get(best[0], {}).get("label", best[0]), **best[1]} if best else None,
            "routes": routes, "privacy": privacy, "saving_percent": info["saving_percent"],
            "available": bool(info["selected"]), "roles": [role for role in ROLES if meets(info, role)]}


def overview(settings):
    """Modes, roles with their resolved models for the active mode, and cards for the models in use."""
    from .pricing import text_category
    from .retail import service_amount
    catalog = model_router.entries()
    rows, used = [], set()
    for role, spec in ROLES.items():
        resolved = resolve(role, settings, catalog)
        if resolved:
            used.add(resolved["model"])
            resolved = {**resolved, "nominal_cost": service_amount(resolved["nominal_cost"], text_category(resolved["model"]))}
        candidates = [model for model in PROFILES["modes"][settings["mode"]]["roles"].get(role, [])]
        rows.append({"role": role, **{key: spec[key] for key in ("label", "hint")}, "active": spec.get("active", False),
                     "needs": spec["needs"], "needs_labels": [CAP_LABELS[need] for need in spec["needs"]], "min_context": spec.get("min_context"),
                     "resolved": resolved, "candidates": candidates})
    selectable = []
    for model in sorted(catalog, key=lambda key: catalog[key]["name"].lower()):
        info = model_router.summary(model)
        if info and info["selected"]:
            selected = info["selected"]
            selectable.append({"id": model, "name": info["name"], "provider": info["owner"], "caps": info["caps"], "context": info["context"],
                               "route": selected["route"], "input_per_million": service_amount(selected["input_per_million"], text_category(model)),
                               "output_per_million": service_amount(selected["output_per_million"], text_category(model))})
    previews = {}
    for mode in MODES:
        preview = resolve("chat", {**settings, "mode": mode, "roles": {}}, catalog)
        previews[mode] = None if not preview else {"model": preview["name"], "nominal_cost": service_amount(preview["nominal_cost"], text_category(preview["model"]))}
    return {"modes": [{"id": mode, **meta, "chat_preview": previews[mode]} for mode, meta in MODES.items()],
            "roles": rows, "models": selectable, "cards": {model: card(model) for model in sorted(used | candidate_ids()) if model in catalog},
            "profile_reviewed_at": PROFILES["reviewed_at"]}


def nominal(value):
    return Decimal(str(value))

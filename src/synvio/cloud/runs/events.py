"""Event contract shared by Live, Activity and diagnostics. Pure, no I/O.

Every stored event already has a monotonically increasing ``sequence`` per
run. This module gives it a stable identity (``event_id``), a channel and a
bounded public payload, so a client can reconnect with ``after=<cursor>`` and
merge by ``event_id`` without gaps or duplicates.
"""

CHANNEL_BY_TYPE = {
    # Real work: files, commands, screenshots, preview refreshes.
    "tool_call": "live", "command_started": "live", "command_result": "live",
    "browser_screenshot": "live", "preview_updated": "live", "project_image_saved": "live",
    "strategy_change": "live", "codex_workspace": "live", "application_build": "live",
    "preview_source_check": "live", "application_source_check": "live",
    # Lifecycle: the run's own story.
    "task_queued": "activity", "executor_selected": "activity", "task_finished": "activity", "task_error": "activity",
    "task_cancelled": "activity", "work_resumed": "activity", "pause_requested": "activity",
    "cancel_requested": "activity", "edit_rejected": "activity", "repair_limit_reached": "activity",
    # Money.
    "model_cost": "cost",
}
PAGE = 500
MAX_TEXT = 4000
HIDDEN = {"event", "created_at", "sequence"}
COST_FIELDS = ("blocked", "estimated_cost_usd", "service_estimated_cost_usd", "service_reserved_usd", "unresolved_reservation_usd", "budget_usd")


def _clip(value):
    if isinstance(value, str):
        return value[:MAX_TEXT]
    if isinstance(value, list):
        return [_clip(item) for item in value[:50]]
    if isinstance(value, dict):
        return {key: _clip(item) for key, item in list(value.items())[:50]}
    return value


def normalize(run_id, raw):
    sequence = int(raw["sequence"])
    kind = str(raw.get("event") or "unknown")
    channel = CHANNEL_BY_TYPE.get(kind, "diagnostic")
    if channel == "cost":
        # Never forward the full call ledger to the event stream.
        data = {key: raw[key] for key in COST_FIELDS if key in raw}
        data["calls"] = len(raw.get("calls") or [])
    else:
        data = _clip({key: value for key, value in raw.items() if key not in HIDDEN})
    return {"event_id": f"{run_id}:{sequence}", "run_id": run_id, "seq": sequence, "type": kind,
            "channel": channel, "at": raw.get("created_at"), "data": data}


def page(run_id, raw_events, after=0):
    """Normalized events after a cursor, in order, without duplicates."""
    seen, items = set(), []
    for raw in sorted(raw_events, key=lambda item: item["sequence"]):
        if raw["sequence"] <= after or raw["sequence"] in seen:
            continue
        seen.add(raw["sequence"])
        items.append(normalize(run_id, raw))
    cursor = items[-1]["seq"] if items else after
    return {"items": items, "cursor": cursor, "has_more": len(raw_events) >= PAGE}

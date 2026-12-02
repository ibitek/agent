"""Owner-editable routing settings: mode, budgets, spending limits, privacy, role overrides.

All amounts are service prices in USD, the same numbers the UI shows. They are
stored in Redis and editable in Settings. ``SYNVIO_LIMIT_CEILING_USD`` (default
1000) is only a typo guard: no single limit can be set above it.
"""
import os
import time
from decimal import Decimal, InvalidOperation

MODES = ("balanced", "cheap", "max")
PRIVACY = ("zdr", "no_training", "any")
STORE_KIND = "settings"
STORE_ID = "routing"
DEFAULTS = {
    "mode": "balanced",
    "budgets": {"chat": "1", "agent": "5", "media": None},
    "limits": {"daily_usd": "25", "media_job_usd": "15", "confirm_step_usd": "0.50"},
    "privacy": "no_training",
    "builder": "codex",
    "roles": {},
}
BUILDERS = ("codex", "agent")
_memo = {"at": 0.0, "value": None}
MEMO_SECONDS = 30


class SettingsError(ValueError):
    pass


def ceiling():
    try:
        value = Decimal(os.environ.get("SYNVIO_LIMIT_CEILING_USD", "1000"))
    except InvalidOperation:
        value = Decimal(1000)
    return value if value.is_finite() and value > 0 else Decimal(1000)


def _amount(value, field, allow_none):
    if value is None or value == "":
        if allow_none:
            return None
        raise SettingsError(f"{field} needs an amount.")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise SettingsError(f"{field} must be a number.") from None
    if not number.is_finite() or number <= 0:
        raise SettingsError(f"{field} must be more than $0.")
    if number > ceiling():
        raise SettingsError(f"{field} is above the server safety ceiling of ${ceiling()}. Ask the administrator to raise SYNVIO_LIMIT_CEILING_USD.")
    return format(number.normalize(), "f")


def validate(value):
    """Merge a partial update over the defaults and return a clean settings object."""
    value = value or {}
    result = {"mode": value.get("mode", DEFAULTS["mode"]), "privacy": value.get("privacy", DEFAULTS["privacy"])}
    if result["mode"] not in MODES:
        raise SettingsError("Unknown mode.")
    if result["privacy"] not in PRIVACY:
        raise SettingsError("Unknown privacy policy.")
    result["builder"] = value.get("builder", DEFAULTS["builder"])
    if result["builder"] not in BUILDERS:
        raise SettingsError("Unknown builder.")
    budgets = {**DEFAULTS["budgets"], **(value.get("budgets") or {})}
    result["budgets"] = {"chat": _amount(budgets["chat"], "Chat budget", True),
                         "agent": _amount(budgets["agent"], "Agent task budget", True),
                         "media": _amount(budgets["media"], "Image and video budget", True)}
    limits = {**DEFAULTS["limits"], **(value.get("limits") or {})}
    result["limits"] = {"daily_usd": _amount(limits["daily_usd"], "Daily limit", True),
                        "media_job_usd": _amount(limits["media_job_usd"], "Single image/video job limit", True),
                        "confirm_step_usd": _amount(limits["confirm_step_usd"], "Confirmation threshold", True)}
    roles = value.get("roles") or {}
    from .model_roles import ROLES
    if not isinstance(roles, dict) or any(role not in ROLES or not isinstance(model, str) or len(model) > 120 for role, model in roles.items()):
        raise SettingsError("Role overrides must map known roles to model ids.")
    result["roles"] = {role: model for role, model in roles.items() if model}
    return result


def load(store=None):
    try:
        if store is None:
            from .store import Store, ready
            store = Store() if ready() else None
        saved = store.get_json(STORE_KIND, STORE_ID) if store else None
    except Exception:
        saved = None
    try:
        return validate(saved)
    except SettingsError:
        return validate(None)  # A stored value that no longer validates falls back to defaults.


def save(store, update):
    merged = load(store)
    for key in ("mode", "privacy", "builder"):
        if key in update:
            merged[key] = update[key]
    for key in ("budgets", "limits"):
        if key in update:
            merged[key] = {**merged[key], **(update[key] or {})}
    if "roles" in update:
        merged["roles"] = update["roles"] or {}
    clean = validate(merged)
    store.put_json(STORE_KIND, STORE_ID, clean, expiry=None)
    from .store import current_workspace
    _memo.update(at=time.monotonic(), value=clean, workspace=current_workspace())
    return clean


def current():
    """Cached settings for hot paths (routing, metering)."""
    from .store import current_workspace
    workspace = current_workspace()  # settings are per workspace: never serve one workspace's cached copy to another
    if _memo["value"] is None or time.monotonic() - _memo["at"] > MEMO_SECONDS or _memo.get("workspace") != workspace:
        _memo.update(at=time.monotonic(), value=load(), workspace=workspace)
    return _memo["value"]


def provider_budget(service_amount):
    """Service price (what the owner sets) to the provider-cost cap the meters use.

    Text budgets use the highest text commission, so the customer price never exceeds the cap."""
    from .pricing import text_budget_factor
    return None if service_amount is None else float(Decimal(service_amount) / text_budget_factor())

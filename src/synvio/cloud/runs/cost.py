"""Preflight estimate and measured cost, kept visibly separate. Pure, no I/O.

* ``estimate``  - computed BEFORE work from the rate card and the user's cap.
  It is a ceiling and a minimum, never a prediction of the final price.
* ``measured``  - built only from provider usage recorded after each call and
  priced at the pinned rate card. ``invoice_verified`` stays false: this is
  not an invoice and not a wallet ledger.
* ``pending``   - reservations whose provider outcome is unknown.
"""
from decimal import Decimal

from ..metering import RATES, RATE_VERSION, MILLION
from ..pricing import text_budget_factor, text_category
from ..retail import sandbox_usage, service_amount

FACTOR = text_budget_factor()  # caps are customer prices; this converts them without exceeding them

NOMINAL_INPUT_TOKENS = 4096
NOMINAL_OUTPUT_TOKENS = 1024
ZERO = Decimal(0)


def provider_cap(max_cost_usd):
    """User-visible cap (service price) to provider cost; None means no cap."""
    return None if max_cost_usd is None else Decimal(str(max_cost_usd)) / FACTOR


def estimate(model, max_cost_usd):
    if model not in RATES:
        raise ValueError("No approved rate card exists for this model.")
    rate_in, _, rate_out = RATES[model]
    minimum = (NOMINAL_INPUT_TOKENS * rate_in + NOMINAL_OUTPUT_TOKENS * rate_out) / MILLION
    cap = provider_cap(max_cost_usd)
    return {
        "kind": "estimate", "currency": "USD", "model": model, "rate_version": RATE_VERSION,
        "cap_usd": None if max_cost_usd is None else str(cap * FACTOR),
        "minimum_call_usd": service_amount(minimum, text_category(model)),
        "basis": f"One call of about {NOMINAL_INPUT_TOKENS} input and {NOMINAL_OUTPUT_TOKENS} output tokens",
        "affordable": cap is None or cap >= minimum,
        "invoice_verified": False,
    }


def _dec(value):
    return Decimal(str(value)) if value not in (None, "") else ZERO


def measured(task):
    record = task.get("cost_record") or {}
    calls = record.get("calls") or []
    recorded = [call for call in calls if call.get("state") == "recorded"]
    pending = _dec(record.get("unresolved_reservation_usd"))
    compute = sandbox_usage(task)
    if pending > 0:
        status = "pending"
    elif recorded:
        status = "recorded"
    else:
        status = "none"
    spent = _dec(record.get("estimated_cost_usd"))
    cap = task.get("model_budget_usd")
    return {
        "kind": "measured", "currency": "USD", "status": status, "rate_version": record.get("rate_version") or RATE_VERSION,
        "model_usd": record.get("service_estimated_cost_usd") or service_amount(spent, text_category(task.get("model"))), "calls_recorded": len(recorded),
        "pending_usd": service_amount(pending, text_category(task.get("model"))), "compute_estimate_usd": compute["service_estimated_cost_usd"],
        "cap_usd": None if cap is None else str(Decimal(str(cap)) * FACTOR),
        "blocked": bool(record.get("blocked")), "invoice_verified": False,
    }

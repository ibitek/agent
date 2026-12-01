"""Account-wide daily spending: reservations before paid calls, settled after.

Amounts here are provider costs (what the meters track); the owner's daily limit
is a service price and is converted with the retail factor. Without Redis this
is a no-op, like the other storage-backed limits in local tests.
"""
from datetime import datetime, timezone
from decimal import Decimal


class DailyLimitReached(RuntimeError):
    pass


def _store():
    from .store import Store, ready
    return Store() if ready() else None


def _key(store, day=None):
    return store.key("spend-day", day or datetime.now(timezone.utc).strftime("%Y-%m-%d"))


def provider_limit(settings=None):
    from .retail import FACTOR
    from .routing_settings import current
    value = (settings or current())["limits"]["daily_usd"]
    return None if value is None else Decimal(value) / FACTOR


def today(store=None):
    store = store or _store()
    if store is None:
        return Decimal(0)
    raw = store.call("GET", _key(store))
    try:
        return Decimal(str(raw)) if raw else Decimal(0)
    except ArithmeticError:
        return Decimal(0)


def _add(store, amount):
    key = _key(store)
    value = store.call("INCRBYFLOAT", key, format(amount, "f"))
    store.call("EXPIRE", key, 3 * 24 * 60 * 60)
    try:
        return Decimal(str(value))
    except ArithmeticError:
        return None  # A storage double without counters; the per-request caps still apply.


def reserve(amount, store=None):
    """Hold ``amount`` against today's limit or raise DailyLimitReached. Returns a release token."""
    store = store or _store()
    if store is None or amount <= 0:
        return None
    limit = provider_limit()
    total = _add(store, amount)
    if total is None:
        return None
    if limit is not None and total > limit:
        _add(store, -amount)
        from .retail import service_amount
        raise DailyLimitReached(f"Today's spending limit is reached (${Decimal(service_amount(total - amount)):.2f} of "
                                f"${Decimal(service_amount(limit)):.2f}). No new paid call was sent. Raise it in Settings → Modes & limits.")
    return (store, amount)


def settle(token, actual):
    """Replace a reservation with the recorded cost (actual may be lower or higher)."""
    if token is None:
        return
    store, reserved = token
    if actual != reserved:
        _add(store, actual - reserved)


def release(token):
    if token is not None:
        store, reserved = token
        _add(store, -reserved)


def check(amount, store=None):
    """Raise when ``amount`` would not fit in what is left today (no hold)."""
    store = store or _store()
    limit = provider_limit()
    if store is None or limit is None:
        return
    spent = today(store)
    if spent + amount > limit:
        from .retail import service_amount
        raise DailyLimitReached(f"This would exceed today's spending limit (${Decimal(service_amount(spent)):.2f} used of "
                                f"${Decimal(service_amount(limit)):.2f}). Raise it in Settings → Modes & limits.")


def record(amount, store=None):
    """Add a cost that had no reservation (e.g. a priced media job)."""
    store = store or _store()
    if store is not None and amount > 0:
        _add(store, amount)

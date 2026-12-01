"""Account-wide daily spending: reservations before paid calls, settled after.

Callers pass provider costs (what the meters track) with their pricing category;
the counter keeps customer prices per workspace, so it compares directly with the
daily limit the person set. Without Redis this is a no-op, like the other
storage-backed limits in local tests.
"""
from datetime import datetime, timezone
from decimal import Decimal


class DailyLimitReached(RuntimeError):
    pass


def _store():
    from .store import Store, ready
    return Store() if ready() else None


def _key(store, day=None):
    return store.key("spend-day-v2", day or datetime.now(timezone.utc).strftime("%Y-%m-%d"))


def _price(amount, category):
    from .pricing import factor
    return Decimal(str(amount)) * factor(category)


def daily_limit(settings=None):
    from .routing_settings import current
    value = (settings or current())["limits"]["daily_usd"]
    return None if value is None else Decimal(value)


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


def reserve(amount, store=None, category="chat"):
    """Hold a provider ``amount`` against today's limit or raise DailyLimitReached. Returns a release token."""
    store = store or _store()
    if store is None or amount <= 0:
        return None
    price = _price(amount, category)
    limit = daily_limit()
    total = _add(store, price)
    if total is None:
        return None
    if limit is not None and total > limit:
        _add(store, -price)
        raise DailyLimitReached(f"Today's spending limit is reached (${total - price:.2f} of ${limit:.2f}). "
                                "No new paid call was sent. Raise it in Settings → Modes & limits.")
    return (store, price, category)


def settle(token, actual):
    """Replace a reservation with the recorded provider cost (actual may be lower or higher)."""
    if token is None:
        return
    store, reserved, category = token
    price = _price(actual, category)
    if price != reserved:
        _add(store, price - reserved)


def release(token):
    if token is not None:
        store, reserved, _ = token
        _add(store, -reserved)


def check(amount, store=None, category="chat"):
    """Raise when a provider ``amount`` would not fit in what is left today (no hold)."""
    store = store or _store()
    limit = daily_limit()
    if store is None or limit is None:
        return
    spent = today(store)
    if spent + _price(amount, category) > limit:
        raise DailyLimitReached(f"This would exceed today's spending limit (${spent:.2f} used of ${limit:.2f}). "
                                "Raise it in Settings → Modes & limits.")


def record(amount, store=None, category="chat"):
    """Add a provider cost that had no reservation (e.g. a priced media job)."""
    store = store or _store()
    if store is not None and amount > 0:
        _add(store, _price(amount, category))

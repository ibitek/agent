"""One ledger per workspace, in micro-USD at customer prices.

Balance  = funds - spent - held
funds    = deposits + grants + adjustments - refunds
spent    = settled usage
held     = open reservations (a paid call in flight)

Account modes:
  prepaid   the default for customers: with KAELIA_BILLING=enforce a call needs available funds
  postpaid  businesses such as Synvio: may go below zero down to -credit_limit, invoiced monthly
  internal  the platform owner's own workspace: recorded, never blocked
All balance changes are single Redis scripts, so two calls can never spend the same funds.
"""
import json
import os
import secrets
import time
from decimal import ROUND_CEILING, Decimal

MICRO = Decimal(1_000_000)
STATE, ENTRIES, HOLD, ACCOUNT, REFERENCE = "billing", "billing-ledger", "billing-hold", "billing-account", "billing-reference"
MODES = ("prepaid", "postpaid", "internal")
KEEP_ENTRIES = 2000
HOLD_SECONDS = 2 * 60 * 60


class InsufficientFunds(RuntimeError):
    """Raised before a paid call when the workspace cannot pay for it."""


def setting():
    value = (os.environ.get("KAELIA_BILLING") or "observe").strip().lower()
    return value if value in {"off", "observe", "enforce"} else "observe"


def micro(usd):
    return int((Decimal(str(usd)) * MICRO).to_integral_value(rounding=ROUND_CEILING))


def usd(value):
    return str((Decimal(int(value)) / MICRO).quantize(Decimal("0.000001")))


def _store():
    from ..store import Store, ready
    return Store() if ready() else None


def account(store=None):
    from ..store import OWNER, current_workspace
    store = store or _store()
    saved = (store.get_json(ACCOUNT, "current") if store else None) or {}
    default_mode = "internal" if (current_workspace() or OWNER) == OWNER else "prepaid"
    mode = saved.get("mode") if saved.get("mode") in MODES else default_mode
    return {"mode": mode, "credit_limit_usd": str(Decimal(saved.get("credit_limit_usd") or "0")),
            "invoice_email": saved.get("invoice_email"), "customer": saved.get("customer") or {}}


def save_account(store, update):
    current = account(store)
    merged = {**current, **{key: value for key, value in update.items() if value is not None}}
    if merged["mode"] not in MODES:
        raise ValueError("Unknown billing mode.")
    limit = Decimal(str(merged["credit_limit_usd"]))
    if limit < 0 or limit > 100000:
        raise ValueError("Credit limit must be between 0 and 100000 USD.")
    merged["credit_limit_usd"] = str(limit)
    store.put_json(ACCOUNT, "current", merged, expiry=None)
    return merged


def balances(store=None):
    store = store or _store()
    if store is None:
        return {"funds": 0, "spent": 0, "held": 0}
    raw = store.call("HMGET", store.key(STATE, "current"), "funds", "spent", "held") or [None, None, None]
    funds, spent, held = (int(value or 0) for value in raw)
    return {"funds": funds, "spent": spent, "held": held}


def summary(store=None):
    store = store or _store()
    acc, b = account(store), balances(store)
    balance = b["funds"] - b["spent"] - b["held"]
    credit = micro(acc["credit_limit_usd"]) if acc["mode"] == "postpaid" else 0
    return {**acc, "setting": setting(), "balance_usd": usd(balance), "funds_usd": usd(b["funds"]), "spent_usd": usd(b["spent"]),
            "held_usd": usd(b["held"]), "available_usd": usd(balance + credit) if acc["mode"] != "internal" else None,
            "blocks_calls": setting() == "enforce" and acc["mode"] != "internal"}


def _log(store, entry):
    key = store.key(ENTRIES, "current")
    store.call("LPUSH", key, json.dumps({"at": time.time(), **entry}, ensure_ascii=False))
    store.call("LTRIM", key, 0, KEEP_ENTRIES - 1)


def entries(store=None, limit=100):
    store = store or _store()
    if store is None:
        return []
    return [json.loads(row) for row in store.call("LRANGE", store.key(ENTRIES, "current"), 0, limit - 1) or []]


_RESERVE = """
local funds = tonumber(redis.call('HGET', KEYS[1], 'funds') or '0')
local spent = tonumber(redis.call('HGET', KEYS[1], 'spent') or '0')
local held = tonumber(redis.call('HGET', KEYS[1], 'held') or '0')
local amount = tonumber(ARGV[1])
if ARGV[2] == '1' and funds - spent - held + tonumber(ARGV[3]) < amount then return -1 end
redis.call('HINCRBY', KEYS[1], 'held', amount)
redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[4])
return 1
"""

_SETTLE = """
local reserved = tonumber(redis.call('GET', KEYS[2]) or '-1')
if reserved < 0 then return 0 end
redis.call('DEL', KEYS[2])
redis.call('HINCRBY', KEYS[1], 'held', -reserved)
redis.call('HINCRBY', KEYS[1], 'spent', tonumber(ARGV[1]))
return 1
"""


def hold(price_usd, category, store=None):
    """Reserve a customer price before a paid call. Returns a hold token, or None when billing is off."""
    if setting() == "off":
        return None
    store = store or _store()
    if store is None:
        return None
    amount = micro(price_usd)
    if amount <= 0:
        return None
    acc = account(store)
    enforce = setting() == "enforce" and acc["mode"] != "internal"
    credit = micro(acc["credit_limit_usd"]) if acc["mode"] == "postpaid" else 0
    value = secrets.token_hex(12)
    ok = store.call("EVAL", _RESERVE, 2, store.key(STATE, "current"), store.key(HOLD, value), amount, "1" if enforce else "0", credit, HOLD_SECONDS)
    if ok is not None and int(ok) == -1:
        raise InsufficientFunds("Your Kaelia balance is too low for this. Add funds in Settings → Wallet." if acc["mode"] == "prepaid"
                               else "Your Kaelia credit limit is reached. Contact us to raise it.")
    return {"id": value, "amount": amount, "category": category, "store": store}


def settle(token, actual_price_usd, reference=None):
    if not token:
        return
    store, amount = token["store"], micro(actual_price_usd)
    done = store.call("EVAL", _SETTLE, 2, store.key(STATE, "current"), store.key(HOLD, token["id"]), max(amount, 0))
    if done is not None and int(done) and amount > 0:
        _log(store, {"type": "usage", "amount_usd": usd(amount), "category": token["category"], "reference": reference})


def release(token):
    if token:
        settle(token, 0)


def charge(price_usd, category, reference=None, store=None):
    """Usage that was not reserved first (a priced media job)."""
    token = hold(price_usd, category, store) if setting() != "off" else None
    settle(token, price_usd, reference)


def check(price_usd, store=None):
    """Raise InsufficientFunds when a call of this price would not be allowed (no hold)."""
    if setting() != "enforce":
        return
    store = store or _store()
    if store is None:
        return
    s = summary(store)
    if s["mode"] != "internal" and Decimal(s["available_usd"]) < Decimal(str(price_usd)):
        raise InsufficientFunds("Your Kaelia balance is too low for this. Add funds in Settings → Wallet.")


def credit(store, amount_usd, kind, reference, details=None):
    """Deposit, grant, refund (negative) or adjustment. Idempotent per reference (e.g. a provider payment id)."""
    if kind not in {"deposit", "grant", "refund", "adjustment"}:
        raise ValueError("Unknown entry type.")
    if reference and not store.call("SET", store.key(REFERENCE, f"{kind}:{reference}"), "1", "NX"):
        return False  # already recorded: webhooks are delivered more than once
    amount = micro(abs(Decimal(str(amount_usd))))
    store.call("HINCRBY", store.key(STATE, "current"), "funds", -amount if kind == "refund" or Decimal(str(amount_usd)) < 0 else amount)
    _log(store, {"type": kind, "amount_usd": usd(amount), "reference": reference, **(details or {})})
    return True


def month_usage(store=None):
    """Usage by category for the current calendar month (from the entry log)."""
    from datetime import datetime, timezone
    start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    totals = {}
    for entry in entries(store, KEEP_ENTRIES):
        if entry.get("at", 0) < start:
            break
        if entry.get("type") == "usage":
            totals[entry.get("category") or "other"] = totals.get(entry.get("category") or "other", 0) + micro(entry["amount_usd"])
    return {key: usd(value) for key, value in sorted(totals.items())}

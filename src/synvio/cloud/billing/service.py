"""/api/billing: the workspace's balance and history, adding funds, provider webhooks, platform-owner tools."""
import json
import time
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import ledger, providers

router = APIRouter(prefix="/api/billing")
CHECKOUT = "billing-checkout"  # global: provider session -> workspace (refunds and support)
QUICK_AMOUNTS = ["10", "25", "50", "100"]


def _store():
    from ..store import Store
    return Store()


def _workspace():
    from ..store import OWNER, current_workspace
    return current_workspace() or OWNER


def _in_workspace(workspace):
    from contextlib import contextmanager
    from ..store import reset_workspace, use_workspace

    @contextmanager
    def scope():
        token = use_workspace(workspace)
        try:
            yield
        finally:
            reset_workspace(token)
    return scope()


@router.get("")
def overview():
    store = _store()
    provider = providers.current()
    return {**ledger.summary(store), "currency": "USD",
            "provider": {"id": provider.id, "label": provider.label, "live": provider.live, "ready": provider.ready()},
            "deposit": {"min_usd": str(providers.MIN_DEPOSIT), "max_usd": str(providers.MAX_DEPOSIT), "quick": QUICK_AMOUNTS},
            "month_usage_usd": ledger.month_usage(store), "entries": ledger.entries(store, 50),
            "note": "Prices are provider cost plus the published commission (see Pricing). Tax is added at checkout."}


class Checkout(BaseModel):
    amount_usd: Decimal = Field(ge=providers.MIN_DEPOSIT, le=providers.MAX_DEPOSIT, decimal_places=2)


@router.post("/checkout")
def checkout(body: Checkout, request: Request):
    provider = providers.current()
    if not provider.ready():
        raise HTTPException(503, f"{provider.label} is not configured yet.")
    if ledger.account(_store())["mode"] != "prepaid":
        raise HTTPException(409, "This workspace is billed by invoice. No deposit is needed.")
    origin = f"https://{request.headers.get('host', 'usekaelia.xyz')}"
    try:
        session = provider.create_checkout(_workspace(), body.amount_usd, origin + "/app")
    except providers.ProviderError as exc:
        raise HTTPException(502, str(exc)) from None
    _store().put_json(CHECKOUT, session["session"], {"workspace": _workspace(), "provider": provider.id, "amount_usd": str(body.amount_usd),
                                                     "created_at": time.time()}, expiry=400 * 24 * 60 * 60)
    return session


class SandboxPayment(BaseModel):
    session: str = Field(pattern=r"^sbx_[A-Za-z0-9_-]{16,40}$")


@router.post("/sandbox/complete")
def sandbox_complete(body: SandboxPayment):
    """The test checkout page 'pays'. Only for the signed-in workspace that started it; marked as a test entry."""
    if providers.name() != "sandbox":
        raise HTTPException(404, "Test payments are off.")
    store = _store()
    session = store.get_json("billing-sandbox", body.session)
    if not session or session["workspace"] != _workspace():
        raise HTTPException(404, "This test checkout has expired. Start again from Wallet.")
    added = ledger.credit(store, session["amount_usd"], "deposit", body.session, {"provider": "sandbox", "test": True})
    store.call("DEL", store.key("billing-sandbox", body.session))
    return {"credited": added, "balance": ledger.summary(store)}


@router.get("/sandbox/{session}")
def sandbox_session(session: str):
    if providers.name() != "sandbox":
        raise HTTPException(404, "Test payments are off.")
    found = _store().get_json("billing-sandbox", session)
    if not found or found["workspace"] != _workspace():
        raise HTTPException(404, "This test checkout has expired.")
    return {"amount_usd": found["amount_usd"]}


@router.post("/webhooks/{provider_id}")
async def webhook(provider_id: str, request: Request):
    """Public: authenticated by the provider's signature. Credits the workspace named in the checkout metadata."""
    provider = providers.PROVIDERS.get(provider_id)
    if not provider or not provider.live or not provider.ready():
        raise HTTPException(404, "Unknown payment provider.")
    raw = await request.body()
    try:
        events = provider.parse_webhook({key.lower(): value for key, value in request.headers.items()}, raw)
    except (providers.ProviderError, ValueError, KeyError):
        raise HTTPException(400, "Invalid webhook.") from None
    store = _store()
    handled = []
    for event in events:
        # Refunds may not carry our metadata: find the workspace from the original checkout.
        workspace = event.get("workspace") or (store.get_json(CHECKOUT, event.get("transaction") or event.get("reference") or "") or {}).get("workspace")
        if not workspace:
            store.call("LPUSH", store.key("billing-unmatched"), json.dumps({**event, "provider": provider.id, "at": time.time()}))
            continue
        with _in_workspace(workspace):
            scoped = _store()
            if event["type"] == "payment_succeeded":
                ledger.credit(scoped, event["amount_usd"], "deposit", event["reference"], {"provider": provider.id})
            elif event["type"] == "refunded":
                ledger.credit(scoped, event["amount_usd"], "refund", event["reference"], {"provider": provider.id})
        handled.append(event["reference"])
    return {"received": True, "handled": handled}


# ------------------------------------------------------------------ platform owner (the "owner" workspace only)

class AccountUpdate(BaseModel):
    workspace: str = Field(min_length=3, max_length=40)
    mode: str | None = Field(default=None, pattern=r"^(?:prepaid|postpaid|internal)$")
    credit_limit_usd: Decimal | None = Field(default=None, ge=0, le=100000)
    invoice_email: str | None = Field(default=None, max_length=200)
    customer: dict | None = None  # e.g. {"name": "SYNVIO Core", "tax_id": "..."} for invoices


class Grant(BaseModel):
    workspace: str = Field(min_length=3, max_length=40)
    amount_usd: Decimal = Field(gt=-100000, lt=100000)
    kind: str = Field(default="grant", pattern=r"^(?:grant|adjustment|refund)$")
    note: str = Field(default="", max_length=300)


def _require_platform_owner():
    from ..store import OWNER
    if _workspace() != OWNER:
        raise HTTPException(403, "Only the platform owner can do this.")


@router.put("/admin/account")
def admin_account(body: AccountUpdate):
    """Set a workspace's billing mode, e.g. Synvio: postpaid with a credit limit, invoiced monthly."""
    _require_platform_owner()
    with _in_workspace(body.workspace):
        try:
            return ledger.save_account(_store(), {"mode": body.mode, "credit_limit_usd": body.credit_limit_usd,
                                                  "invoice_email": body.invoice_email, "customer": body.customer})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None


@router.post("/admin/credit")
def admin_credit(body: Grant):
    _require_platform_owner()
    import secrets
    with _in_workspace(body.workspace):
        store = _store()
        ledger.credit(store, body.amount_usd, body.kind, "admin:" + secrets.token_hex(8), {"note": body.note})
        return ledger.summary(store)


@router.get("/admin/statement")
def admin_statement(workspace: str, month: str | None = None):
    """Usage of one workspace for a month (YYYY-MM), for an invoice to a postpaid customer such as Synvio."""
    _require_platform_owner()
    from datetime import datetime, timezone
    month = month or datetime.now(timezone.utc).strftime("%Y-%m")
    with _in_workspace(workspace):
        store = _store()
        rows = [entry for entry in ledger.entries(store, ledger.KEEP_ENTRIES)
                if datetime.fromtimestamp(entry.get("at", 0), timezone.utc).strftime("%Y-%m") == month]
        totals = {}
        for entry in rows:
            if entry.get("type") == "usage":
                totals[entry.get("category") or "other"] = totals.get(entry.get("category") or "other", Decimal(0)) + Decimal(entry["amount_usd"])
        return {"workspace": workspace, "month": month, "account": ledger.account(store),
                "usage_usd": {key: str(value) for key, value in totals.items()}, "total_usd": str(sum(totals.values(), Decimal(0))),
                "entries": len(rows)}

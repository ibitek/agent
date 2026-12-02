"""Payment providers behind one interface.

    create_checkout(workspace, amount_usd, return_url) -> {"url", "session"}
    parse_webhook(headers, raw_body) -> [{"type": "payment_succeeded"|"refunded", "workspace", "amount_usd", "reference"}]

sandbox  test payments, enabled by default: a Kaelia page "pays" without money, entries are marked test.
stripe   Checkout Session (mode=payment); webhook checkout.session.completed and charge.refunded,
         Stripe-Signature (t=..., v1=HMAC-SHA256 of "t.payload").
paddle   Paddle Billing transaction with a custom price; webhook transaction.completed and adjustment.updated,
         Paddle-Signature (ts=...;h1=HMAC-SHA256 of "ts:payload"). Paddle is a Merchant of Record (tax handled).

KAELIA_PAYMENTS_PROVIDER selects one (sandbox by default). The workspace id travels in the checkout metadata
and comes back in the webhook, so a payment is credited to the right workspace without a session.
"""
import hashlib
import hmac
import json
import os
import secrets
import time
from decimal import Decimal

import httpx

MIN_DEPOSIT, MAX_DEPOSIT = Decimal("10"), Decimal("1000")
TOLERANCE = 300  # seconds of clock skew accepted on webhook signatures


class ProviderError(RuntimeError):
    pass


def name():
    value = (os.environ.get("KAELIA_PAYMENTS_PROVIDER") or "sandbox").strip().lower()
    return value if value in PROVIDERS else "sandbox"


def current():
    return PROVIDERS[name()]


class Sandbox:
    """Test payments: no money moves. The checkout page is /billing/sandbox.html."""
    id, label, live = "sandbox", "Test payments", False

    def ready(self):
        return True

    def create_checkout(self, workspace, amount_usd, return_url):
        from ..store import Store
        session = "sbx_" + secrets.token_urlsafe(18)
        Store().put_json("billing-sandbox", session, {"workspace": workspace, "amount_usd": str(amount_usd), "created_at": time.time()}, expiry=3600)
        return {"session": session, "url": f"/billing/sandbox.html?session={session}"}

    def parse_webhook(self, headers, raw):
        raise ProviderError("The sandbox has no webhooks.")


class Stripe:
    id, label, live = "stripe", "Stripe", True
    api = "https://api.stripe.com/v1"

    def ready(self):
        return bool(os.environ.get("STRIPE_SECRET_KEY") and os.environ.get("STRIPE_WEBHOOK_SECRET"))

    def create_checkout(self, workspace, amount_usd, return_url):
        cents = int(Decimal(str(amount_usd)) * 100)
        form = {"mode": "payment", "success_url": return_url + "?billing=success", "cancel_url": return_url + "?billing=cancelled",
                "line_items[0][quantity]": "1", "line_items[0][price_data][currency]": "usd",
                "line_items[0][price_data][unit_amount]": str(cents), "line_items[0][price_data][product_data][name]": "Kaelia balance",
                "metadata[workspace]": workspace, "payment_intent_data[metadata][workspace]": workspace, "automatic_tax[enabled]": "true"}
        response = httpx.post(self.api + "/checkout/sessions", data=form, auth=(os.environ["STRIPE_SECRET_KEY"], ""), timeout=20)
        if response.status_code >= 300:
            raise ProviderError("Stripe did not create the checkout.")
        data = response.json()
        return {"session": data["id"], "url": data["url"]}

    def parse_webhook(self, headers, raw):
        signature = headers.get("stripe-signature", "")
        parts = dict(item.split("=", 1) for item in signature.split(",") if "=" in item)
        timestamp = parts.get("t", "")
        expected = hmac.new(os.environ["STRIPE_WEBHOOK_SECRET"].encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
        if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > TOLERANCE or not hmac.compare_digest(expected, parts.get("v1", "")):
            raise ProviderError("Invalid Stripe signature.")
        event = json.loads(raw)
        item = event.get("data", {}).get("object", {})
        if event.get("type") == "checkout.session.completed" and item.get("payment_status") == "paid":
            return [{"type": "payment_succeeded", "workspace": (item.get("metadata") or {}).get("workspace"),
                     "amount_usd": str(Decimal(item.get("amount_subtotal") or item.get("amount_total") or 0) / 100), "reference": item.get("id")}]
        if event.get("type") == "charge.refunded":
            return [{"type": "refunded", "workspace": (item.get("metadata") or {}).get("workspace"),
                     "amount_usd": str(Decimal(item.get("amount_refunded") or 0) / 100), "reference": item.get("id"),
                     "transaction": item.get("payment_intent")}]
        return []


class Paddle:
    id, label, live = "paddle", "Paddle", True

    def api(self):
        return "https://sandbox-api.paddle.com" if os.environ.get("PADDLE_ENVIRONMENT") == "sandbox" else "https://api.paddle.com"

    def ready(self):
        return bool(os.environ.get("PADDLE_API_KEY") and os.environ.get("PADDLE_WEBHOOK_SECRET") and os.environ.get("PADDLE_PRODUCT_ID"))

    def create_checkout(self, workspace, amount_usd, return_url):
        cents = str(int(Decimal(str(amount_usd)) * 100))
        body = {"items": [{"quantity": 1, "price": {"description": "Kaelia balance", "product_id": os.environ["PADDLE_PRODUCT_ID"],
                                                    "unit_price": {"amount": cents, "currency_code": "USD"}, "tax_mode": "account_setting"}}],
                "custom_data": {"workspace": workspace}, "checkout": {"url": return_url}}
        response = httpx.post(self.api() + "/transactions", json=body, timeout=20,
                              headers={"Authorization": "Bearer " + os.environ["PADDLE_API_KEY"]})
        if response.status_code >= 300:
            raise ProviderError("Paddle did not create the checkout.")
        data = response.json().get("data", {})
        return {"session": data.get("id"), "url": (data.get("checkout") or {}).get("url")}

    def parse_webhook(self, headers, raw):
        parts = dict(item.split("=", 1) for item in headers.get("paddle-signature", "").split(";") if "=" in item)
        timestamp = parts.get("ts", "")
        expected = hmac.new(os.environ["PADDLE_WEBHOOK_SECRET"].encode(), f"{timestamp}:".encode() + raw, hashlib.sha256).hexdigest()
        if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > TOLERANCE or not hmac.compare_digest(expected, parts.get("h1", "")):
            raise ProviderError("Invalid Paddle signature.")
        event = json.loads(raw)
        item = event.get("data", {})
        if event.get("event_type") == "transaction.completed":
            # Credit the net amount (before tax): tax belongs to the Merchant of Record, not to the balance.
            totals = (item.get("details") or {}).get("totals") or {}
            return [{"type": "payment_succeeded", "workspace": (item.get("custom_data") or {}).get("workspace"),
                     "amount_usd": str(Decimal(totals.get("subtotal") or 0) / 100), "reference": item.get("id")}]
        if event.get("event_type") == "adjustment.updated" and item.get("action") == "refund" and item.get("status") == "approved":
            totals = item.get("totals") or {}
            return [{"type": "refunded", "workspace": (item.get("custom_data") or {}).get("workspace"),
                     "amount_usd": str(Decimal(totals.get("subtotal") or 0) / 100), "reference": item.get("id"),
                     "transaction": item.get("transaction_id")}]
        return []


PROVIDERS = {provider.id: provider for provider in (Sandbox(), Stripe(), Paddle())}

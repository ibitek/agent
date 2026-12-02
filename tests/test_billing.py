"""Billing: one ledger per workspace behind spend.reserve/settle, modes, test payments and provider webhooks."""
import hashlib
import hmac
import json
import time
from decimal import Decimal

import pytest

from synvio.cloud import spend
from synvio.cloud.billing import ledger, providers
from synvio.cloud.store import Store, reset_workspace, use_workspace

from test_cloud_api import client, login  # noqa: F401

CUSTOMER = "u1234567890"


class workspace:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        self.token = use_workspace(self.value)
        return Store()

    def __exit__(self, *exc):
        reset_workspace(self.token)


def test_observe_records_usage_without_blocking(client, monkeypatch):
    monkeypatch.setenv("KAELIA_BILLING", "observe")
    with workspace(CUSTOMER) as store:
        token = spend.reserve(Decimal("0.10"), category="chat")
        assert ledger.summary(store)["held_usd"] == "0.120000"  # customer price: provider cost + 20 %
        spend.settle(token, Decimal("0.05"))
        summary = ledger.summary(store)
        assert summary["spent_usd"] == "0.060000" and summary["held_usd"] == "0.000000" and summary["balance_usd"] == "-0.060000"
        assert ledger.entries(store)[0] == {**ledger.entries(store)[0], "type": "usage", "amount_usd": "0.060000", "category": "chat"}
        assert ledger.month_usage(store) == {"chat": "0.060000"}


def test_enforce_needs_funds_and_a_test_payment_adds_them(client, monkeypatch):
    monkeypatch.setenv("KAELIA_BILLING", "enforce")
    with workspace(CUSTOMER) as store:
        with pytest.raises(spend.FundsRequired, match="Add funds"):
            spend.reserve(Decimal("0.01"), category="chat")
        assert ledger.summary(store)["held_usd"] == "0.000000"  # nothing stays reserved after a refusal
        session = providers.current().create_checkout(CUSTOMER, Decimal("10"), "https://usekaelia.xyz/app")
        assert session["url"].startswith("/billing/sandbox.html?session=sbx_")
        assert ledger.credit(store, "10", "deposit", session["session"], {"provider": "sandbox", "test": True})
        assert not ledger.credit(store, "10", "deposit", session["session"])  # a repeated delivery adds nothing
        token = spend.reserve(Decimal("1"), category="multimodal")
        spend.settle(token, Decimal("1"))
        assert ledger.summary(store)["balance_usd"] == "8.900000"  # 10 - 1 x 1.10


def test_the_platform_owner_is_never_blocked_and_postpaid_customers_use_credit(client, monkeypatch):
    monkeypatch.setenv("KAELIA_BILLING", "enforce")
    login(client)
    spend.release(spend.reserve(Decimal("5"), category="chat"))  # owner workspace: internal
    assert client.get("/api/billing").json()["mode"] == "internal"
    updated = client.put("/api/billing/admin/account", json={"workspace": CUSTOMER, "mode": "postpaid", "credit_limit_usd": "1",
                                                             "customer": {"name": "SYNVIO Core"}})
    assert updated.status_code == 200 and updated.json()["mode"] == "postpaid"
    with workspace(CUSTOMER) as store:
        spend.settle(spend.reserve(Decimal("0.5"), category="chat"), Decimal("0.5"))  # -0.60, within credit
        with pytest.raises(spend.FundsRequired, match="credit limit"):
            spend.reserve(Decimal("0.5"), category="chat")
        assert ledger.summary(store)["available_usd"] == "0.400000"
    statement = client.get(f"/api/billing/admin/statement?workspace={CUSTOMER}").json()
    assert statement["usage_usd"] == {"chat": "0.600000"} and statement["account"]["customer"]["name"] == "SYNVIO Core"


def test_the_sandbox_checkout_credits_only_the_workspace_that_started_it(client, monkeypatch):
    login(client)
    monkeypatch.setenv("KAELIA_BILLING", "enforce")
    overview = client.get("/api/billing").json()
    assert overview["provider"] == {"id": "sandbox", "label": "Test payments", "live": False, "ready": True}
    assert client.post("/api/billing/checkout", json={"amount_usd": "5"}).status_code == 422  # below the minimum
    assert client.post("/api/billing/checkout", json={"amount_usd": "25"}).status_code == 409  # the owner is internal
    with workspace(CUSTOMER):
        session = providers.current().create_checkout(CUSTOMER, Decimal("25"), "x")
    stolen = client.post("/api/billing/sandbox/complete", json={"session": session["session"]})
    assert stolen.status_code == 404  # the owner's session cannot complete another workspace's checkout


def stripe_signature(secret, body, at=None):
    at = str(at or int(time.time()))
    return f"t={at},v1=" + hmac.new(secret.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()


def test_stripe_webhooks_are_verified_and_credit_the_workspace_once(client, monkeypatch):
    monkeypatch.setenv("KAELIA_PAYMENTS_PROVIDER", "stripe")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_x")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test")
    body = json.dumps({"type": "checkout.session.completed", "data": {"object": {
        "id": "cs_1", "payment_status": "paid", "amount_subtotal": 2500, "amount_total": 3075, "metadata": {"workspace": CUSTOMER}}}}).encode()
    bad = client.post("/api/billing/webhooks/stripe", content=body, headers={"Stripe-Signature": stripe_signature("wrong", body)})
    assert bad.status_code == 400
    old = client.post("/api/billing/webhooks/stripe", content=body, headers={"Stripe-Signature": stripe_signature("whsec_test", body, int(time.time()) - 3600)})
    assert old.status_code == 400  # replayed long after it was signed
    for _ in range(2):
        ok = client.post("/api/billing/webhooks/stripe", content=body, headers={"Stripe-Signature": stripe_signature("whsec_test", body)})
        assert ok.status_code == 200 and ok.json()["handled"] == ["cs_1"]
    with workspace(CUSTOMER) as store:
        assert ledger.summary(store)["funds_usd"] == "25.000000"  # net of tax, credited once


def test_paddle_webhooks_credit_net_amounts_and_refunds(client, monkeypatch):
    monkeypatch.setenv("KAELIA_PAYMENTS_PROVIDER", "paddle")
    for key, value in {"PADDLE_API_KEY": "k", "PADDLE_WEBHOOK_SECRET": "pdl_secret", "PADDLE_PRODUCT_ID": "pro_1"}.items():
        monkeypatch.setenv(key, value)

    def send(event):
        raw = json.dumps(event).encode()
        at = str(int(time.time()))
        signature = f"ts={at};h1=" + hmac.new(b"pdl_secret", f"{at}:".encode() + raw, hashlib.sha256).hexdigest()
        return client.post("/api/billing/webhooks/paddle", content=raw, headers={"Paddle-Signature": signature})
    assert send({"event_type": "transaction.completed", "data": {"id": "txn_1", "custom_data": {"workspace": CUSTOMER},
                                                                 "details": {"totals": {"subtotal": "5000", "tax": "1150"}}}}).status_code == 200
    Store().put_json("billing-checkout", "txn_1", {"workspace": CUSTOMER})
    assert send({"event_type": "adjustment.updated", "data": {"id": "adj_1", "action": "refund", "status": "approved", "transaction_id": "txn_1",
                                                              "totals": {"subtotal": "2000"}}}).status_code == 200
    with workspace(CUSTOMER) as store:
        assert ledger.summary(store)["funds_usd"] == "30.000000"
        assert [entry["type"] for entry in ledger.entries(store)] == ["refund", "deposit"]


def test_billing_off_changes_nothing(client, monkeypatch):
    monkeypatch.setenv("KAELIA_BILLING", "off")
    with workspace(CUSTOMER) as store:
        spend.settle(spend.reserve(Decimal("1"), category="chat"), Decimal("1"))
        assert ledger.entries(store) == [] and ledger.summary(store)["spent_usd"] == "0.000000"

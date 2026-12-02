"""Kaelia billing: who pays for what Kaelia does, in one ledger per workspace.

ledger     balances and entries in micro-USD (customer prices): deposits, grants, usage, refunds, holds
providers  payment providers behind one interface: sandbox (test payments, works now), Stripe, Paddle
service    /api/billing: account, history, checkout, provider webhooks, platform-owner tools

Every paid call already passes spend.reserve/settle/release/record (chat, Motion, images, video, sandboxes,
site agents). Those functions call the ledger, so billing covers everything in one place.

KAELIA_BILLING (env): off (no ledger), observe (record usage, never block; the default) or enforce
(prepaid workspaces need funds, postpaid ones stay within their credit limit). See docs/BILLING.md.
"""

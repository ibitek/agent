"""Published pricing: one source (pricing.json) for the server, the app and the public pages."""
import json
import re
from decimal import Decimal
from pathlib import Path

from synvio.cloud import pricing
from synvio.cloud.retail import service_amount

from test_cloud_api import client  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def test_commissions_are_the_published_ones():
    assert {key: int(pricing.commission(key)) for key in pricing.CATEGORIES} == {
        "chat": 20, "multimodal": 10, "image": 30, "video": 50, "compute": 40}


def test_small_text_models_are_chat_and_frontier_models_are_multimodal():
    assert pricing.text_category("gpt-4o-mini") == "chat" and pricing.text_category("gpt-4.1-mini") == "chat"
    assert pricing.text_category("gpt-4o") == "multimodal" and pricing.text_category("gpt-6.1-sol") == "multimodal"
    assert pricing.text_category("gateway:gpt-4o") == "multimodal"


def test_customer_price_is_provider_cost_plus_commission():
    assert Decimal(service_amount("1", "video")) == Decimal("1.5")
    assert Decimal(service_amount("1", "compute")) == Decimal("1.4")


def test_text_budgets_never_exceed_the_customer_cap():
    cap = Decimal("1")
    provider = cap / pricing.text_budget_factor()
    assert all(provider * pricing.factor(category) <= cap for category in ("chat", "multimodal"))


def test_web_copies_match_pricing_json():
    source = (ROOT / "web/src/site/pricing.js").read_text(encoding="utf-8")
    shown = dict(re.findall(r"id: '(\w+)'.*?commission: (\d+)", source))
    assert {key: int(value) for key, value in shown.items()} == {key: int(pricing.commission(key)) for key in pricing.CATEGORIES}
    factor = re.search(r"TEXT_BUDGET_FACTOR = ([\d.]+)", (ROOT / "web/src/spendCap.js").read_text(encoding="utf-8")).group(1)
    assert Decimal(factor) == pricing.text_budget_factor()


def test_pricing_api_is_public_and_lists_models_with_both_prices(client):
    data = client.get("/api/pricing").json()
    assert [item["id"] for item in data["categories"]] == list(pricing.CATEGORIES)
    mini = next(item for item in data["models"] if item["id"] == "gpt-4o-mini")
    assert mini["category"] == "chat" and Decimal(mini["input_per_million"]) == Decimal(mini["provider_input_per_million"]) * Decimal("1.2")

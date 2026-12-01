"""Published commission per category: the one source for prices, budgets and the Pricing page.

Price to the customer = provider cost x (1 + commission / 100). A text model is a "chat" model
when its input price is at or below the small-model threshold, otherwise "multimodal";
``models`` in pricing.json can pin a model to a category.
"""
import json
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

CATEGORIES = ("chat", "multimodal", "image", "video", "compute")


@lru_cache(maxsize=1)
def data():
    return json.loads((Path(__file__).with_name("pricing.json")).read_text(encoding="utf-8"))


def commission(category):
    try:
        return Decimal(data()["categories"][category]["commission"])
    except KeyError:
        raise ValueError(f"Unknown pricing category: {category}") from None


def factor(category):
    return 1 + commission(category) / 100


def text_category(model):
    """chat or multimodal for a text model id (bare OpenAI name or routed provider/name)."""
    model = str(model or "").removeprefix("gateway:")
    pinned = data()["models"].get(model)
    if pinned:
        return pinned
    try:
        from .metering import RATES
        rate_in = RATES[model][0]
    except Exception:
        return "chat"  # unknown models are metered nowhere; the higher text commission is the safe default
    return "chat" if Decimal(rate_in) <= Decimal(data()["small_model_max_input_per_million"]) else "multimodal"


def text_budget_factor():
    """Converts a text budget set as a customer price to provider cost without ever exceeding it."""
    return max(factor("chat"), factor("multimodal"))


def public():
    """Categories for the Pricing page and the app."""
    return {"version": data()["version"], "note": data()["note"],
            "categories": [{"id": key, **{name: data()["categories"][key][name] for name in ("name", "covers")},
                            "commission_percent": int(commission(key))} for key in CATEGORIES]}

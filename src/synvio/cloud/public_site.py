"""Public pages' API: the waitlist and its consent record. No account is created here.

Open sign-up waits for workspace isolation (plan stage 2), so the public site collects
only an email address and the consents given with it, each tied to a document version.
"""
import hashlib
import re
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import auth
from .store import Store

router = APIRouter(prefix="/api")

# Current versions of the published documents; the site sends the versions it showed.
LEGAL_VERSIONS = {"terms": "0.1", "privacy": "0.1"}
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
KEEP = 2 * 365 * 24 * 60 * 60  # a waitlist entry is removed after two years without an invitation


class Join(BaseModel):
    email: str = Field(min_length=6, max_length=254)
    accept_terms: bool
    terms_version: str = Field(max_length=12)
    privacy_version: str = Field(max_length=12)
    product_updates: bool = False


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


@router.post("/waitlist")
def join(request: Request, body: Join):
    auth.check_origin(request)
    email = body.email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise HTTPException(422, "Enter a valid email address.")
    if not body.accept_terms:
        raise HTTPException(422, "Accept the Terms of Service and the Privacy Policy to join.")
    if body.terms_version != LEGAL_VERSIONS["terms"] or body.privacy_version != LEGAL_VERSIONS["privacy"]:
        raise HTTPException(409, "The documents were updated. Reload the page to read the current versions.")
    store = Store()
    client = _hash(request.client.host if request.client else "unknown")
    if not store.meter(f"waitlist:{client}", 5, 3600):
        raise HTTPException(429, "Too many attempts. Please try again in an hour.")
    key = _hash(email)
    now = time.time()
    entry = store.get_json("waitlist", key) or {"email": email, "joined_at": now}
    # Each consent is recorded with what was shown, so it can be demonstrated and withdrawn.
    consents = [*entry.get("consents", []),
                {"document": "terms", "version": body.terms_version, "accepted_at": now},
                {"document": "privacy", "version": body.privacy_version, "accepted_at": now},
                {"document": "product_updates", "granted": body.product_updates, "at": now}][-30:]
    entry.update({"consents": consents, "product_updates": body.product_updates, "updated_at": now,
                  "user_agent_hash": _hash(request.headers.get("user-agent", ""))[:16]})
    store.put_json("waitlist", key, entry, expiry=KEEP)
    # The same answer whether or not the address was already listed, so the form reveals nothing.
    return {"ok": True}


@router.get("/legal/versions")
def versions():
    return LEGAL_VERSIONS


@router.get("/pricing")
def pricing_table():
    """Published commissions and every text model's provider price next to Kaelia's price."""
    from decimal import Decimal
    from .metering import RATES
    from .pricing import factor, public, text_category

    def row(model, name, provider, rate_in, rate_out):
        category = text_category(model)
        price = lambda value: str((Decimal(value) * factor(category)).quantize(Decimal("0.0001")))
        return {"id": model, "name": name, "provider": provider, "category": category,
                "provider_input_per_million": str(Decimal(rate_in).quantize(Decimal("0.0001"))),
                "provider_output_per_million": str(Decimal(rate_out).quantize(Decimal("0.0001"))),
                "input_per_million": price(rate_in), "output_per_million": price(rate_out)}

    rows = [row(model, model, "openai", rates[0], rates[2]) for model, rates in dict.items(RATES)]
    try:
        from . import model_router
        for model, info in sorted(model_router.entries().items(), key=lambda pair: pair[1].get("name", pair[0]).lower()):
            rates = model_router.rate_for(model)
            if rates and len(rows) < 400:
                rows.append(row(model, info.get("name") or model, info.get("owner") or model.split("/")[0], rates[0], rates[2]))
    except Exception:
        pass  # The pinned models above are always priced; live catalogs add the rest when available.
    return {**public(), "models": rows, "tax": "Added at checkout for your country by the Merchant of Record."}

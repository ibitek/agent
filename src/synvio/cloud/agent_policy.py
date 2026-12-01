"""What Kaelia's agents may do in this workspace: browser control level, domains, run limits, context.

Browser actions by an agent pass check_browser_action() before they reach the VM. Some things are never
allowed (typing card or bank numbers, passwords), some need the person's one-time approval (sending,
buying, deleting), and page text never changes these rules. Run limits stop loops before they cost money.
"""
import hashlib
import json
import re
import secrets
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .store import Store

router = APIRouter(prefix="/api/agent")

LEVELS = ("read", "navigate", "forms", "irreversible")
LEVEL_INFO = {
    "read": "Look only: open the addresses you give and read or capture those pages.",
    "navigate": "Browse: also click, scroll and use tabs. No typing.",
    "forms": "Fill forms: type and press keys. Never passwords or payment details.",
    "irreversible": "Act: may also send, buy or delete, each time only after you approve it.",
}
OPERATION_LEVEL = {"capture": "read", "inspect": "read", "select_tab": "read", "move": "read", "navigate": "read",
                   "scroll": "navigate", "new_tab": "navigate", "close_tab": "navigate", "click": "navigate",
                   "type": "forms", "key": "forms"}
DEFAULTS = {
    "browser": {"level": "read", "allowed_domains": [], "blocked_domains": []},
    "run": {"max_steps": 60, "max_minutes": 20, "max_delegations": 6, "repeat_limit": 3},
    "context": {"compact_at": 70},
}
LIMITS = {"max_steps": (5, 120), "max_minutes": (1, 60), "max_delegations": (0, 12), "repeat_limit": (2, 6)}
# Words on a button or link that mean the click has effects outside the page (EN + PL).
RISKY = re.compile(r"\b(?:send|submit|buy|purchase|pay|order|checkout|place order|confirm|delete|remove|publish|post|transfer|subscribe|"
                   r"sign up|register|book|reserve|wyślij|wyslij|kup|kupuję|zapłać|zaplac|zamów|zamow|potwierdź|potwierdz|usuń|usun|opublikuj|przelej|zarejestruj)\b", re.I)
DOMAIN = re.compile(r"^(?=.{1,253}$)(?:\*\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class PolicyBlocked(Exception):
    def __init__(self, message, *, approval=False):
        super().__init__(message)
        self.approval = approval


def _clean_domains(values):
    out = []
    for value in values or []:
        value = str(value).strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        if value and DOMAIN.fullmatch(value) and value not in out:
            out.append(value)
    return out[:100]


def normalise(raw):
    raw = raw if isinstance(raw, dict) else {}
    browser, run, context = raw.get("browser") or {}, raw.get("run") or {}, raw.get("context") or {}
    level = browser.get("level") if browser.get("level") in LEVELS else DEFAULTS["browser"]["level"]
    limits = {}
    for key, (low, high) in LIMITS.items():
        try:
            limits[key] = min(high, max(low, int(run.get(key, DEFAULTS["run"][key]))))
        except (TypeError, ValueError):
            limits[key] = DEFAULTS["run"][key]
    try:
        compact_at = min(90, max(40, int(context.get("compact_at", DEFAULTS["context"]["compact_at"]))))
    except (TypeError, ValueError):
        compact_at = DEFAULTS["context"]["compact_at"]
    return {"browser": {"level": level, "allowed_domains": _clean_domains(browser.get("allowed_domains")),
                        "blocked_domains": _clean_domains(browser.get("blocked_domains"))},
            "run": limits, "context": {"compact_at": compact_at}}


def load(store=None):
    try:
        store = store or Store()
        return normalise(store.get_json("settings", "agent"))
    except Exception:
        return normalise({})


def _matches(host, pattern):
    pattern = pattern.removeprefix("*.")
    return host == pattern or host.endswith("." + pattern)


def luhn(digits):
    total, alternate = 0, False
    for char in reversed(digits):
        number = int(char)
        if alternate:
            number = number * 2 - 9 if number > 4 else number * 2
        total, alternate = total + number, not alternate
    return total % 10 == 0


def sensitive(text):
    """Card numbers (Luhn), IBANs and obvious secrets are never typed by an agent."""
    compact = re.sub(r"[\s-]", "", text or "")
    for match in re.findall(r"\d{13,19}", compact):
        if luhn(match):
            return "a payment card number"
    if re.search(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", compact.upper()):
        return "a bank account number"
    if re.search(r"(?i)\b(?:password|hasło|haslo|passwd|api[_-]?key|secret)\s*[:=]", text or ""):
        return "a password or secret"
    return None


def check_browser_action(settings, action, page_url=""):
    """Raise PolicyBlocked when an agent's browser action is not allowed (approval=True: allowed once approved)."""
    browser = settings["browser"]
    operation = action.get("operation")
    needed = OPERATION_LEVEL.get(operation)
    if needed is None:
        raise PolicyBlocked("Unknown browser action.")
    if LEVELS.index(needed) > LEVELS.index(browser["level"]):
        raise PolicyBlocked(f"Kaelia's browser access is set to “{browser['level']}”. {LEVEL_INFO[browser['level']]} Change it in Settings → Agent.")
    targets = [url for url in (page_url, action.get("url") if operation == "navigate" else None) if url]
    for url in targets:
        host = (urlsplit(url).hostname or "").lower()
        if any(_matches(host, item) for item in browser["blocked_domains"]):
            raise PolicyBlocked(f"{host} is on your blocked list for Kaelia's browser.")
        if browser["allowed_domains"] and not any(_matches(host, item) for item in browser["allowed_domains"]):
            raise PolicyBlocked(f"{host} is not on the list of sites Kaelia may use. Add it in Settings → Agent.")
    if operation == "type":
        found = sensitive(action.get("text", ""))
        if found:
            raise PolicyBlocked(f"Kaelia never types {found}. Enter it yourself.")
    label = " ".join(str(action.get(key) or "") for key in ("label", "text") if operation in {"click", "key"})
    if operation in {"click", "key"} and RISKY.search(label):
        if browser["level"] != "irreversible":
            raise PolicyBlocked("This looks like it sends, buys or deletes something. Allow “Act” in Settings → Agent, or do it yourself.")
        raise PolicyBlocked(f"Kaelia wants to {operation} “{label.strip()[:80]}”. This needs your approval.", approval=True)


# One-time approvals for irreversible actions: created by the agent's attempt, granted by the person.

def _digest(session, action):
    relevant = {key: action.get(key) for key in ("operation", "url", "x", "y", "text", "key", "label", "tab")}
    return hashlib.sha256(json.dumps([session, relevant], sort_keys=True).encode()).hexdigest()


def request_approval(store, session, action, page_url, reason):
    value = secrets.token_hex(16)
    item = {"id": value, "session": session, "digest": _digest(session, action), "operation": action.get("operation"),
            "label": str(action.get("label") or action.get("text") or "")[:120], "page": page_url[:300], "reason": reason[:300],
            "status": "pending", "created_at": time.time()}
    store.put_json("agent-approval", value, item, expiry=600)
    pending = [entry for entry in (store.get_json("agent-approvals", "pending") or []) if store.get_json("agent-approval", entry)][-19:]
    store.put_json("agent-approvals", "pending", [*pending, value], expiry=600)
    return item


def consume_approval(store, value, session, action):
    """True once for an approved, unused approval that matches exactly this action."""
    if not value or not re.fullmatch(r"[a-f0-9]{32}", value):
        return False
    item = store.get_json("agent-approval", value)
    if not item or item["status"] != "approved" or item["digest"] != _digest(session, action):
        return False
    item["status"] = "used"
    store.put_json("agent-approval", value, item, expiry=600)
    return True


class Decision(BaseModel):
    allow: bool


@router.get("/settings")
def get_settings():
    return {**load(), "levels": [{"id": level, "text": LEVEL_INFO[level]} for level in LEVELS], "limits": LIMITS}


@router.put("/settings")
def put_settings(body: dict):
    clean = normalise(body)
    Store().put_json("settings", "agent", clean, expiry=None)
    return clean


@router.get("/approvals")
def approvals():
    store = Store()
    items = [store.get_json("agent-approval", value) for value in store.get_json("agent-approvals", "pending") or []]
    return {"items": [item for item in items if item and item["status"] == "pending"]}


@router.post("/approvals/{value}")
def decide(value: str, body: Decision):
    store = Store()
    item = store.get_json("agent-approval", value) if re.fullmatch(r"[a-f0-9]{32}", value) else None
    if not item or item["status"] != "pending":
        raise HTTPException(404, "This approval request has expired or was already answered.")
    item["status"] = "approved" if body.allow else "denied"
    item["decided_at"] = time.time()
    store.put_json("agent-approval", value, item, expiry=600)
    return item

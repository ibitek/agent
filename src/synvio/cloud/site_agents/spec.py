"""Agent and action specifications, validated before anything is stored.

An agent's freedom is in how it helps; what it may do is fixed here and enforced by the server:
every action has an effect (read/write), a policy (auto, confirm, approve, never), optional amount
limits, and parameters the model can never set because they are bound to the verified identity.
"""
import re
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

NAME = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
SECRET_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,39}$")
CLAIM = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
PLACEHOLDER = re.compile(r"\{(input|identity|secret)\.([A-Za-z0-9_]{1,40})\}")
ORIGIN = re.compile(r"^https://[a-z0-9.-]{1,253}(?::\d{2,5})?$|^http://(?:localhost|127\.0\.0\.1)(?::\d{2,5})?$")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
FIELD_TYPES = {"string", "number", "integer", "boolean"}
RESERVED_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "cookie"}
MAX_ACTIONS = 30


class Field_(BaseModel):
    """One input the model fills in. Deliberately small: flat objects of simple types."""
    type: Literal["string", "number", "integer", "boolean"] = "string"
    description: str = Field(default="", max_length=300)
    enum: list[str] | None = Field(default=None, max_length=50)
    max_length: int | None = Field(default=None, ge=1, le=10000)
    minimum: float | None = None
    maximum: float | None = None


class Limit(BaseModel):
    """Amount rules: above auto_max a human approves; above max the action is refused."""
    field: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    auto_max: float | None = Field(default=None, ge=0)
    max: float | None = Field(default=None, ge=0)


class Request(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "POST"
    url: str = Field(max_length=500)
    headers: dict[str, str] = Field(default_factory=dict)
    # Parameters the model never chooses: {"customer_email": "identity.email"}. Sent in the body (or the
    # query for GET) and they override anything the model wrote under the same name.
    bind: dict[str, str] = Field(default_factory=dict)
    # Optional JSON body template for APIs with a fixed shape, e.g. {"tool": "order.find", "input": {"number":
    # "{input.order_number}", "email": "{identity.email}"}}. A string that is exactly one placeholder keeps the
    # value's type; an optional input that was not given removes its key. bind is still added at the top level.
    body: dict | None = None

    @field_validator("body")
    @classmethod
    def _body(cls, value):
        if value is None:
            return value
        import json as _json
        if len(_json.dumps(value)) > 4000:
            raise ValueError("The body template is too large (4000 characters).")
        def walk(node, depth):
            if depth > 6:
                raise ValueError("The body template is nested too deeply.")
            if isinstance(node, dict):
                for key, item in node.items():
                    if not isinstance(key, str) or "{" in key:
                        raise ValueError("Body keys are fixed text.")
                    walk(item, depth + 1)
            elif isinstance(node, list):
                for item in node:
                    walk(item, depth + 1)
            elif isinstance(node, str) and any(kind == "secret" for kind, _ in PLACEHOLDER.findall(node)):
                raise ValueError("Secrets go in headers, never in the body.")
        walk(value, 0)
        return value

    def template_text(self):
        """Every template string of the request, for placeholder checks."""
        parts = [self.url, *self.headers.values()]
        def walk(node):
            if isinstance(node, dict):
                for item in node.values():
                    walk(item)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
            elif isinstance(node, str):
                parts.append(node)
        walk(self.body)
        return "\n".join(parts)

    @field_validator("url")
    @classmethod
    def _url(cls, value):
        parts = urlsplit(value.replace("{", "").replace("}", ""))
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("Action URLs must use https:// with a host name.")
        host = urlsplit(value).netloc
        if PLACEHOLDER.search(host) or "{" in host:
            raise ValueError("The host of an action URL cannot contain placeholders.")
        for kind, _ in PLACEHOLDER.findall(value):
            if kind == "secret":
                raise ValueError("Secrets go in headers, never in the URL.")
        return value

    @field_validator("headers")
    @classmethod
    def _headers(cls, value):
        if len(value) > 12:
            raise ValueError("At most 12 headers.")
        for name in value:
            if not re.fullmatch(r"[A-Za-z0-9-]{1,60}", name) or name.lower() in RESERVED_HEADERS:
                raise ValueError(f"Header {name!r} is not allowed.")
        return value

    @field_validator("bind")
    @classmethod
    def _bind(cls, value):
        for name, source in value.items():
            if not NAME.fullmatch(name) or not re.fullmatch(r"identity\.[a-z][a-z0-9_]{0,39}", source):
                raise ValueError("bind maps a parameter name to identity.<claim>.")
        return value


class Action(BaseModel):
    name: str
    description: str = Field(min_length=5, max_length=600)
    effect: Literal["read", "write"] = "read"
    input: dict[str, Field_] = Field(default_factory=dict)
    required: list[str] = Field(default_factory=list)
    request: Request
    policy: Literal["auto", "confirm", "approve", "never"] = "auto"
    requires_identity: bool | None = None  # default: True for write actions
    limit: Limit | None = None
    preview: str = Field(default="", max_length=300)  # shown on the confirmation card, e.g. "Cancel order {input.order_id}"
    result_fields: list[str] = Field(default_factory=list, max_length=40)
    result_max_chars: int = Field(default=4000, ge=500, le=12000)  # how much of the API's answer the model reads
    timeout_seconds: int = Field(default=15, ge=5, le=120)  # slow work such as generating an image needs longer

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        if not NAME.fullmatch(value) or value in {"handoff_to_human"}:
            raise ValueError("Action names are lowercase_with_underscores (2–40 characters).")
        return value

    @model_validator(mode="after")
    def _check(self):
        if len(self.input) > 20:
            raise ValueError("At most 20 inputs per action.")
        for name in self.input:
            if not NAME.fullmatch(name):
                raise ValueError(f"Input name {name!r} must be lowercase_with_underscores.")
        unknown = set(self.required) - set(self.input)
        if unknown:
            raise ValueError(f"Required inputs are not defined: {', '.join(sorted(unknown))}.")
        clash = set(self.input) & set(self.request.bind)
        if clash:
            raise ValueError(f"Inputs bound to the identity cannot also be model inputs: {', '.join(sorted(clash))}.")
        if self.request.body is not None and self.request.method == "GET":
            raise ValueError("GET actions cannot have a body template.")
        for kind, key in PLACEHOLDER.findall(self.request.template_text() + "\n" + self.preview):
            if kind == "input" and key not in self.input:
                raise ValueError(f"Placeholder {{input.{key}}} has no matching input.")
        if self.limit and (self.limit.field not in self.input or self.input[self.limit.field].type not in {"number", "integer"}):
            raise ValueError("A limit must refer to a number input of this action.")
        if self.requires_identity is None:
            self.requires_identity = self.effect == "write"
        return self

    def tool(self):
        """The function definition the model sees (bound parameters are invisible to it)."""
        properties = {}
        for name, item in self.input.items():
            schema = {"type": item.type}
            if item.description:
                schema["description"] = item.description
            if item.enum:
                schema["enum"] = item.enum
            properties[name] = schema
        note = {"read": "Read only.", "write": "Changes data."}[self.effect]
        if self.policy == "confirm":
            note += " The person is asked to confirm before it runs."
        elif self.policy == "approve":
            note += " A staff member approves it before it runs."
        if self.limit:
            if self.limit.auto_max is not None:
                note += f" If {self.limit.field} is above {self.limit.auto_max:g}, a staff member must approve it first."
            if self.limit.max is not None:
                note += f" {self.limit.field} above {self.limit.max:g} is not allowed."
        return {"type": "function", "function": {"name": self.name, "description": f"{self.description} {note}",
                                                 "parameters": {"type": "object", "properties": properties,
                                                                "required": self.required, "additionalProperties": False}}}


class Identity(BaseModel):
    required: bool = False  # the widget refuses to start a conversation without a verified identity
    claims: list[str] = Field(default_factory=lambda: ["email", "name"], max_length=20)

    @field_validator("claims")
    @classmethod
    def _claims(cls, value):
        if any(not CLAIM.fullmatch(claim) for claim in value):
            raise ValueError("Claims are lowercase_with_underscores.")
        return value


class Appearance(BaseModel):
    title: str = Field(default="Kaelia", max_length=60)
    subtitle: str = Field(default="", max_length=120)
    color: str = "#2f6f5e"
    position: Literal["right", "left"] = "right"
    launcher: str = Field(default="Ask Kaelia", max_length=40)

    @field_validator("color")
    @classmethod
    def _color(cls, value):
        if not COLOR.fullmatch(value):
            raise ValueError("Colour is #rrggbb.")
        return value


class Handoff(BaseModel):
    enabled: bool = True
    webhook_url: str | None = Field(default=None, max_length=500)  # POSTed when the agent hands over or needs approval
    message: str = Field(default="I've passed this to a person on the team. They will reply here.", max_length=300)

    @field_validator("webhook_url")
    @classmethod
    def _url(cls, value):
        if value and urlsplit(value).scheme != "https":
            raise ValueError("The webhook must use https://.")
        return value


class Agent(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    instructions: str = Field(default="", max_length=12000)
    greeting: str = Field(default="Hi! How can I help?", max_length=300)
    model: str = Field(default="auto", max_length=140)  # "auto" = the Site agents role of the workspace's mode
    budget_per_conversation_usd: Decimal = Field(default=Decimal("0.10"), gt=0, le=5)  # customer prices
    daily_budget_usd: Decimal = Field(default=Decimal("5"), gt=0, le=1000)
    allowed_origins: list[str] = Field(default_factory=list, max_length=20)
    identity: Identity = Field(default_factory=Identity)
    actions: list[Action] = Field(default_factory=list)
    handoff: Handoff = Field(default_factory=Handoff)
    appearance: Appearance = Field(default_factory=Appearance)
    accept_images: bool = True
    enabled: bool = True

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, value):
        cleaned = []
        for origin in value:
            origin = origin.strip().rstrip("/").lower()
            if not ORIGIN.fullmatch(origin):
                raise ValueError(f"{origin!r} is not an origin such as https://shop.example.com.")
            if origin not in cleaned:
                cleaned.append(origin)
        return cleaned

    @model_validator(mode="after")
    def _check(self):
        if len(self.actions) > MAX_ACTIONS:
            raise ValueError(f"At most {MAX_ACTIONS} actions.")
        names = [action.name for action in self.actions]
        if len(names) != len(set(names)):
            raise ValueError("Action names must be unique.")
        for action in self.actions:
            for kind, key in PLACEHOLDER.findall(action.request.template_text() + "\n" + action.preview):
                if kind == "identity" and key not in self.identity.claims and key != "sub":
                    raise ValueError(f"{action.name}: identity.{key} is not one of the agent's identity claims.")
            for source in action.request.bind.values():
                if source.split(".", 1)[1] not in [*self.identity.claims, "sub"]:
                    raise ValueError(f"{action.name}: {source} is not one of the agent's identity claims.")
        return self

    def action(self, name):
        return next((item for item in self.actions if item.name == name), None)

    def secret_names(self):
        return sorted({key for action in self.actions for kind, key in PLACEHOLDER.findall("".join(action.request.headers.values()))
                       if kind == "secret"})


def validate(raw):
    """A stored dict of a valid agent (decimals as strings)."""
    return Agent.model_validate(raw or {}).model_dump(mode="json")


TEMPLATE = {
    "name": "Store assistant",
    "instructions": "You help customers of our store with orders, deliveries and returns. Be brief and friendly. "
                    "Look up the order before you change anything. Offer a person when you cannot help.",
    "greeting": "Hi! I can check your order, change the delivery address or cancel an order that has not shipped yet.",
    "model": "auto",
    "budget_per_conversation_usd": "0.10",
    "daily_budget_usd": "5",
    "allowed_origins": ["https://shop.example.com"],
    "identity": {"required": False, "claims": ["email", "name"]},
    "actions": [
        {"name": "find_order", "description": "Find the signed-in customer's order by its number.", "effect": "read",
         "input": {"order_number": {"type": "string", "description": "Order number, e.g. 1042", "max_length": 20}},
         "required": ["order_number"],
         "request": {"method": "POST", "url": "https://api.example.com/orders/find",
                     "headers": {"Authorization": "Bearer {secret.STORE_API_KEY}"}, "bind": {"customer_email": "identity.email"}},
         "policy": "auto", "requires_identity": True, "result_fields": ["number", "status", "total", "items", "shipping_address"]},
        {"name": "cancel_order", "description": "Cancel an order that has not shipped yet and refund it in full.", "effect": "write",
         "input": {"order_number": {"type": "string", "max_length": 20}, "reason": {"type": "string", "max_length": 300}},
         "required": ["order_number"],
         "request": {"method": "POST", "url": "https://api.example.com/orders/{input.order_number}/cancel",
                     "headers": {"Authorization": "Bearer {secret.STORE_API_KEY}"}, "bind": {"customer_email": "identity.email"}},
         "policy": "confirm", "preview": "Cancel order {input.order_number} and refund it in full"},
        {"name": "refund", "description": "Refund part of an order, e.g. for a damaged item.", "effect": "write",
         "input": {"order_number": {"type": "string", "max_length": 20}, "amount": {"type": "number", "minimum": 0},
                   "reason": {"type": "string", "max_length": 300}},
         "required": ["order_number", "amount", "reason"],
         "request": {"method": "POST", "url": "https://api.example.com/orders/{input.order_number}/refunds",
                     "headers": {"Authorization": "Bearer {secret.STORE_API_KEY}"}, "bind": {"customer_email": "identity.email"}},
         "policy": "confirm", "limit": {"field": "amount", "auto_max": 50, "max": 500},
         "preview": "Refund {input.amount} for order {input.order_number}"},
    ],
    "handoff": {"enabled": True, "webhook_url": None},
    "appearance": {"title": "Store help", "subtitle": "Usually replies instantly", "color": "#2f6f5e", "position": "right", "launcher": "Need help?"},
    "accept_images": True,
    "enabled": True,
}

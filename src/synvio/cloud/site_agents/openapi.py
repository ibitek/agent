"""Draft actions from an OpenAPI 3 description, for the owner to review before saving.

Reads become `auto`, everything that changes data becomes `confirm`; the owner decides the rest
(limits, identity binding, result fields). Only flat inputs of simple types are taken: path and
query parameters and the top-level properties of a JSON request body.
"""
import re

from .spec import NAME

METHODS = ("get", "post", "put", "patch", "delete")
TYPES = {"string": "string", "number": "number", "integer": "integer", "boolean": "boolean"}
MAX_DRAFTS = 30


def _name(operation, method, path):
    raw = operation.get("operationId") or f"{method}_{path}"
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", raw)
    value = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    if not value or not value[0].isalpha():
        value = "op_" + value
    return value[:40].rstrip("_") or "operation"


def _key(raw):
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(raw or ""))
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")[:40]


def _resolve(document, node, depth=0):
    while isinstance(node, dict) and "$ref" in node and depth < 10:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            return {}
        target = document
        for part in ref[2:].split("/"):
            target = target.get(part, {}) if isinstance(target, dict) else {}
        node, depth = target, depth + 1
    return node if isinstance(node, dict) else {}


def _field(document, schema, description=""):
    schema = _resolve(document, schema)
    kind = TYPES.get(schema.get("type"))
    if not kind:
        return None
    field = {"type": kind}
    text = (description or schema.get("description") or "").strip()
    if text:
        field["description"] = text[:300]
    if kind == "string" and isinstance(schema.get("enum"), list) and all(isinstance(item, str) for item in schema["enum"]):
        field["enum"] = schema["enum"][:50]
    if kind == "string":
        field["max_length"] = min(int(schema.get("maxLength") or 500), 2000)
    for key, target in (("minimum", "minimum"), ("maximum", "maximum")):
        if isinstance(schema.get(key), (int, float)) and kind in {"number", "integer"}:
            field[target] = schema[key]
    return field


def drafts(document):
    """[action dict] ready for the agent spec (validated by the caller), plus notes on what was skipped."""
    if not isinstance(document, dict) or not str(document.get("openapi", "")).startswith("3"):
        raise ValueError("This is not an OpenAPI 3 document.")
    servers = [server.get("url", "") for server in document.get("servers", []) if isinstance(server, dict)]
    base = next((url.rstrip("/") for url in servers if url.startswith("https://")), None)
    if not base:
        raise ValueError("The document needs an https:// server URL (servers[0].url).")
    actions, notes, seen = [], [], set()
    for path, item in (document.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        shared = item.get("parameters") or []
        for method in METHODS:
            operation = item.get(method)
            if not isinstance(operation, dict):
                continue
            name = _name(operation, method, path)
            while name in seen:
                name = (name[:37] + "_" + str(len(seen)))[:40]
            if not NAME.fullmatch(name):
                notes.append(f"{method.upper()} {path}: no usable name.")
                continue
            inputs, required, url = {}, [], path
            for parameter in [*shared, *(operation.get("parameters") or [])]:
                parameter = _resolve(document, parameter)
                if parameter.get("in") not in {"path", "query"}:
                    continue
                key = _key(parameter.get("name"))
                field = _field(document, parameter.get("schema") or {}, parameter.get("description", ""))
                if not key or not NAME.fullmatch(key) or not field:
                    notes.append(f"{name}: parameter {parameter.get('name')} skipped.")
                    continue
                inputs[key] = field
                if parameter.get("required") or parameter.get("in") == "path":
                    required.append(key)
                if parameter.get("in") == "path":
                    url = url.replace("{" + str(parameter.get("name")) + "}", "{input." + key + "}")
            body = _resolve(document, ((operation.get("requestBody") or {}).get("content") or {}).get("application/json", {}).get("schema") or {})
            for key, schema in (body.get("properties") or {}).items():
                clean = _key(key)
                field = _field(document, schema)
                if not NAME.fullmatch(clean) or not field or clean in inputs:
                    notes.append(f"{name}: body field {key} skipped (only simple top-level fields).")
                    continue
                inputs[clean] = field
                if key in (body.get("required") or []):
                    required.append(clean)
            if re.search(r"\{(?!input\.)[^}]*\}", url):
                notes.append(f"{name}: path has parameters that could not be mapped.")
                continue
            description = (operation.get("summary") or operation.get("description") or f"{method.upper()} {path}").strip()
            if len(description) < 5:
                description = f"{method.upper()} {path}"
            write = method != "get"
            actions.append({"name": name, "description": description[:600], "effect": "write" if write else "read",
                            "input": dict(list(inputs.items())[:20]), "required": [key for key in dict.fromkeys(required) if key in inputs],
                            "request": {"method": method.upper(), "url": base + url, "headers": {}},
                            "policy": "confirm" if write else "auto"})
            seen.add(name)
            if len(actions) >= MAX_DRAFTS:
                notes.append(f"Only the first {MAX_DRAFTS} operations were drafted.")
                return actions, notes
    return actions, notes

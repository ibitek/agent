"""Small, dependency-light settings shared by the public API and worker."""

import json
import os
import re
from pathlib import PurePosixPath, PureWindowsPath

from fastapi import HTTPException

MODELS = {"openai:low": "gpt-4o-mini", "openai:medium": "gpt-4o", "openai:high": "gpt-4o"}
MODELS.update({"openai:gpt-4.1-mini": "gpt-4.1-mini", "openai:gpt-4.1": "gpt-4.1"})
MODELS.update({'openai:gpt-6.1-sol':'gpt-6.1-sol','openai:gpt-6-astra':'gpt-6-astra',
               'codex-browser:gpt-6.1-sol':'gpt-6.1-sol','codex:gpt-6.1-sol':'gpt-6.1-sol','codex:gpt-6-astra':'gpt-6-astra'})
# Kaelia's public address for links that outside services call back (Codex proxy, video references, the embed
# widget). usekaelia.xyz is canonical; app.usekaelia.xyz and www redirect to it, agents.synviocore.xyz is the old one.
PUBLIC_URL = "https://usekaelia.xyz"


def public_origin():
    return (os.environ.get("SYNVIO_PUBLIC_URL") or PUBLIC_URL).rstrip("/")

AUTO_MODEL = "auto"
AUTO_CODEX_MODEL = "gpt-6.1-sol"
PROJECT = "project"
MAX_FILE_BYTES = 256 * 1024
MAX_PROJECT_BYTES = 2 * 1024 * 1024
MAX_PROJECT_FILES = 100
JOB_SECONDS = 220


def greeting(text: str) -> bool:
    value = " ".join(re.sub(r"[^\w\s]", "", text.casefold()).split())
    if re.fullmatch(r"(?:yo+|he+j+|he+y+|siema+)", value):
        return True
    return value in {"siema", "siemka", "siemanko", "hej", "hejka", "hejo", "cześć", "czesc", "witam", "dzień dobry", "dzien dobry", "dobry wieczór", "dobry wieczor", "elo", "yo", "hi", "hello", "hey", "how are you", "co tam", "co słychać", "co slychac", "good morning", "good afternoon", "good evening"}


def local_reply() -> dict:
    return {"mode": "chat", "content": "Hi! What would you like to explore or build today?", "model": None, "tokens": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, "estimated_cost_usd": 0.0, "local_response": True}


def resolve_model(model_id: str) -> str:
    if model_id == AUTO_MODEL:
        model_id = "openai:low"
    if model_id.startswith("agent:"):
        from .model_roles import resolve
        from .model_router import ranked_routes
        from .routing_settings import current
        name = model_id.removeprefix("agent:")
        if name == "auto":
            chosen = resolve("coder", current())
            if not chosen:
                raise HTTPException(403, "Kaelia Agent needs a connected coding model. Connect Vercel AI Gateway or OpenRouter (with credits).")
            return chosen["model"]
        if not ranked_routes(name):
            raise HTTPException(403, "Connect Vercel AI Gateway or OpenRouter before selecting this model.")
        return name
    if model_id.startswith('gateway:'):
        from .model_router import ranked_routes
        name = model_id.removeprefix('gateway:')
        if not ranked_routes(name):
            raise HTTPException(403, 'Connect AI Gateway or OpenRouter before selecting this model.')
        return name
    if model_id not in MODELS:
        raise HTTPException(422, "Unknown model.")
    # The expensive model needs an explicit server-side opt-in as well.
    if model_id != "openai:low" and os.environ.get("SYNVIO_ALLOW_EXPENSIVE_MODELS") != "1":
        raise HTTPException(403, "This model is disabled in cost settings. Select gpt-4o-mini.")
    from . import openai_route
    if not openai_route.available():
        raise HTTPException(503, "No model access: connect Vercel AI Gateway or set an OpenAI key in the server settings.")
    return MODELS[model_id]


def model_catalog() -> list[dict]:
    from .metering import RATES
    from .retail import service_amount
    from . import openai_route
    ready = openai_route.available()
    result = [{
        "id": AUTO_MODEL, "label": "Auto", "provider": "openai", "engine": "auto",
        "available": ready, "unavailable_reason": "The model API key is not configured.",
        "capabilities": {"images": True},
        "description": "OpenJarvis with GPT-4o mini for general requests. Codex with GPT-6.1 Sol for project edits when available.",
    }]
    try:
        from .model_roles import MODES, resolve
        from .routing_settings import current
        settings = current()
        chat = resolve("chat", settings)
        if chat:
            result[0].update(available=True, description=f"{MODES[settings['mode']]['label']} mode: {chat['name']} for conversation, "
                             "Codex with GPT-6.1 Sol for project edits when available. Change it in Modes & limits.")
    except Exception:
        pass  # Routing is optional; Auto keeps its built-in behaviour.
    try:
        from .store import Store
        access = Store().get_json('codex-access','project') or {}
    except Exception:
        access = {}
    for mode, model in MODELS.items():
        if mode == 'openai:high':
            continue  # Retain old IDs for saved runs without duplicate choices.
        affordable = mode == "openai:low" or os.environ.get("SYNVIO_ALLOW_EXPENSIVE_MODELS") == "1"
        result.append({"id": mode, "provider": "openai", "engine": "cloud", "model": model, "reasoning_mode": mode.split(":")[1], "label": ("Codex + Browser · "+model) if mode.startswith("codex-browser:") else ("Codex · "+model) if mode.startswith(("codex:","codex-browser:")) else model, "available": ready and affordable, "unavailable_reason": None if ready and affordable else "The model API key is not configured." if not ready else "Model disabled in cost settings."})
        if mode.startswith(('codex:','codex-browser:')):
            result[-1]['engine']='codex'
            result[-1]['available']=ready and affordable and bool(access.get('available'))
            if not result[-1]['available']:
                result[-1]['unavailable_reason']=access.get('reason') or 'Use Check Codex access to verify this account.'
        elif model in {'gpt-6.1-sol','gpt-6-astra'}:
            result[-1]['engine']='responses'
        checked=(access.get('models') or {}).get(model)
        if checked and not checked['available']:
            result[-1]['available']=False
            result[-1]['unavailable_reason']='This model is not available to the server API account.'
        from .pricing import text_category
        rate = [service_amount(value, text_category(model)) for value in RATES[model]]
        result[-1].update(reasoning_mode=reasoning_for(mode), pricing={"input_per_million": str(rate[0]), "cached_input_per_million": str(rate[1]), "output_per_million": str(rate[2]), "currency": "USD"}, capabilities={"images": not mode.startswith("gateway:"), "workspace":mode.startswith(("codex:","codex-browser:"))}, description={"gpt-6.1-sol":"Codex workspace · reasoning, terminal and files" if mode.startswith(("codex:","codex-browser:")) else "Advanced coding · Responses API", "gpt-6-astra":"Codex workspace · highest capability" if mode.startswith(("codex:","codex-browser:")) else "Advanced reasoning · Responses API", "gpt-4o-mini": "Everyday · lowest cost", "gpt-4.1-mini": "Balanced · coding and instructions", "gpt-4.1": "Advanced · complex coding", "gpt-4o": "General purpose"}[model])
    try:
        from .model_roles import MODES, resolve
        from .routing_settings import current
        settings = current()
        coder = resolve("coder", settings)
    except Exception:
        coder, settings = None, None
    result.insert(1, {"id": "agent:auto", "label": "Kaelia Agent", "provider": "kaelia", "engine": "agent", "available": bool(coder),
                      "unavailable_reason": None if coder else "Connect Vercel AI Gateway or OpenRouter (with credits) to use Kaelia Agent.",
                      "description": (f"Kaelia's own coding agent with {coder['name']} ({MODES[settings['mode']]['label']} mode): native tools, "
                                      "searches before reading, never re-reads unchanged code.") if coder else "Kaelia's own coding agent on any routed model.",
                      "capabilities": {"images": False, "workspace": True}})
    result.extend(routed_catalog())
    return result


def routed_catalog() -> list[dict]:
    """Models from Vercel AI Gateway and OpenRouter, each priced at its cheaper connected route."""
    from . import gateway, model_roles, model_router
    from .retail import service_amount
    model_router.sync()  # At most every few hours; failures keep the previous catalog.
    snapshot = {item['id'] for item in gateway.CATALOG['models']}
    rows = []
    for model in sorted(model_router.entries()):
        info = model_router.summary(model)
        selected = info['selected']
        # Unconnected routes would flood the list; keep the pinned snapshot as connection hints.
        if not selected and model not in snapshot:
            continue
        allowed = [row for row in info['routes'] if row['allowed']]
        if not allowed and model not in snapshot:
            continue  # No provider can serve it under the privacy setting.
        shown = selected or (allowed or info['routes'])[0]
        if selected:
            description = 'Via ' + selected['label']
            if info['saving_percent']:
                description += f" · {info['saving_percent']}% cheaper than the other route"
            elif len(allowed) > 1:
                description += ' · same price on both routes'
        elif not allowed:
            description = 'Blocked by your privacy setting: no provider for this model meets it.'
        else:
            description = 'Connect ' + ' or '.join(row['label'] for row in info['routes']) + ' to use this model.'
        from .pricing import text_category
        category = text_category(model)
        price = lambda row: None if not row['allowed'] else {
            'input_per_million': service_amount(row['input_per_million'], category), 'cached_input_per_million': service_amount(row['cached_input_per_million'], category),
            'output_per_million': service_amount(row['output_per_million'], category), 'currency': 'USD', 'pricing_category': category}
        rows.append({'id': 'gateway:' + model, 'provider': info['owner'], 'engine': 'gateway', 'model': model, 'label': info['name'],
                     'available': bool(selected), 'unavailable_reason': None if selected else description,
                     'description': description, 'pricing': price(shown), 'pricing_verified_at': shown['prices_from'],
                     'route': selected['route'] if selected else None, 'saving_percent': info['saving_percent'],
                     'routes': [{'route': row['route'], 'label': row['label'], 'connected': row['connected'], 'selected': row is selected,
                                 'pricing': price(row), 'prices_from': row['prices_from']} for row in info['routes']],
                     'capabilities': {'images': False, 'workspace': False}, 'card': model_roles.card(model)})
    return rows


def reasoning_for(model_id):
    return model_id.split(':')[1] if model_id in {'openai:low', 'openai:medium', 'openai:high'} else 'medium'


def limits() -> dict:
    return {"steps_per_attempt": 40, "tool_calls_per_task": 32, "attempts": 1, "model_test_runs": 2, "test_timeout_seconds": 30, "cancellation": "queued_tasks_only", "execution_backend": "vercel_sandbox"}


def safe_path(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 200 or "\x00" in value or PureWindowsPath(value).drive:
        raise ValueError("Invalid file path.")
    value = value.replace("\\", "/")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"..", "."} or part.startswith(".") for part in value.split("/")):
        raise ValueError("Files must stay inside the project; hidden files are not allowed.")
    return str(path)


def validate_files(files: dict[str, str], *, max_file_bytes=MAX_FILE_BYTES) -> dict[str, str]:
    if len(files) > MAX_PROJECT_FILES:
        raise ValueError("The project exceeds the 100-file limit.")
    result = {}
    for name, content in files.items():
        if not isinstance(content, str) or len(content.encode()) > max_file_bytes:
            raise ValueError(f"The file exceeds the {max_file_bytes // 1024} KiB limit.")
        result[safe_path(name)] = content
    for name in result:
        if any(str(parent) in result for parent in PurePosixPath(name).parents if str(parent) != "."):
            raise ValueError("A project path cannot be both a file and a folder.")
    if len(json.dumps(result).encode()) > MAX_PROJECT_BYTES:
        raise ValueError("The project exceeds the 2 MiB limit.")
    return result


def public_error(exc: Exception) -> str:
    message = f"{type(exc).__name__}: {exc}"
    for name, value in os.environ.items():
        if value and ("TOKEN" in name or "SECRET" in name or "PASSWORD" in name or "API_KEY" in name or "PRIVATE_KEY" in name):
            message = message.replace(value, "[redacted]")
    return message[:2000]


def redact_data(value):
    secrets = [secret for name, secret in os.environ.items() if secret and any(part in name for part in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "PRIVATE_KEY"))]

    def clean(item):
        if isinstance(item, str):
            for secret in secrets:
                item = item.replace(secret, "[redacted]")
            return item
        if isinstance(item, list):
            return [clean(value) for value in item]
        if isinstance(item, dict):
            return {key: clean(value) for key, value in item.items()}
        return item

    return clean(json.loads(json.dumps(value, ensure_ascii=False, default=str)))


def estimate(model: str, usage: dict) -> float | None:
    # Prices come from the same pinned OpenJarvis as the local report.
    try:
        from openjarvis.engine.cloud import estimate_cost
        return float(estimate_cost(model, int(usage["prompt_tokens"]), int(usage["completion_tokens"])))
    except (ImportError, KeyError, TypeError, ValueError):
        return None

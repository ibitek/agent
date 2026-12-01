"""OpenJarvis adapter for research and operational tasks.

Codex works on the repository; OpenJarvis answers questions and runs
operational steps. Both go through the same spending limit (``MeteredEngine``)
and, when attached to a run, the same events and cancellation.

``probe`` reports what can actually run here without calling any model and
without reading secret values: it only checks whether they are present.
"""
import importlib.metadata
import os

import httpx

from ..metering import MeteredEngine

RESEARCH_MODEL_ID = "openai:low"
OLLAMA_URL = "http://127.0.0.1:11434/api/tags"


def _installed():
    try:
        return importlib.metadata.version("openjarvis")
    except importlib.metadata.PackageNotFoundError:
        return None


def _ollama_reachable():
    try:
        return httpx.get(OLLAMA_URL, timeout=0.5).status_code == 200
    except httpx.HTTPError:
        return False


def probe(*, check_local=False):
    """What OpenJarvis can do in this environment, and what exactly is missing."""
    version = _installed()
    from .. import openai_route
    cloud_key = openai_route.direct()
    gateway = os.environ.get("SYNVIO_ENABLE_GATEWAY") == "1" and bool(os.environ.get("VERCEL_OIDC_TOKEN") or os.environ.get("AI_GATEWAY_API_KEY"))
    openrouter = bool(os.environ.get("OPENROUTER_API_KEY", "").strip()) and os.environ.get("SYNVIO_ENABLE_OPENROUTER", "1") != "0"
    local = _ollama_reachable() if check_local else None
    missing = []
    if not version:
        missing.append("The openjarvis package is not installed.")
    if not (cloud_key or gateway or openrouter or local):
        missing.append("No model access: set OPENAI_API_KEY, enable the AI Gateway, add OPENROUTER_API_KEY, or run a local Ollama server.")
    return {
        "installed": version, "engines": {"cloud_openai": cloud_key, "ai_gateway": gateway, "openrouter": openrouter, "local_ollama": local},
        "research_ready": not missing, "missing": missing,
    }


class OpenJarvisResearch:
    """One bounded research answer through an OpenJarvis engine, under a spending limit."""
    name, purpose = "openjarvis-research", "research"

    def __init__(self, engine_factory=None):
        self._engine_factory = engine_factory

    def _engine(self, model):
        if self._engine_factory:
            return self._engine_factory(model)
        from synvio.config import SYNVIOConfig
        from ..gateway import engine_for
        return engine_for(SYNVIOConfig(provider="openai", engine="cloud", model_override=model))

    def answer(self, question, *, budget_usd, persist=None, check_stop=lambda: None, max_tokens=800):
        if not question or len(question) > 4000:
            raise ValueError("Ask a question of 1-4000 characters.")
        from openjarvis.core.types import Message, Role
        from ..common import resolve_model
        model = resolve_model(RESEARCH_MODEL_ID)
        check_stop()
        with self._engine(model) as engine:
            meter = MeteredEngine(engine, model, budget_usd, persist or (lambda event: None))
            result = meter.generate([Message(role=Role.USER, content=question)], model=model, max_tokens=max_tokens)
            check_stop()
            return {"text": result.get("content", ""), "cost_record": meter.summary()}

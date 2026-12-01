"""Vercel AI Gateway connection. Model routing lives in model_router."""
import json
import os
from contextlib import contextmanager
from pathlib import Path


CATALOG = json.loads(Path(__file__).with_name('gateway_catalog.json').read_text(encoding='utf-8'))


def token():
    value = os.environ.get('AI_GATEWAY_API_KEY') or os.environ.get('VERCEL_OIDC_TOKEN')
    if value:
        return value.strip()
    if os.environ.get('VERCEL') == '1':
        try:
            from vercel.oidc import get_vercel_oidc_token_sync
            return get_vercel_oidc_token_sync()
        except Exception:
            return None
    return None


def connected():
    return os.environ.get('SYNVIO_ENABLE_GATEWAY') == '1' and bool(token())


def __getattr__(name):
    # Kept for older imports: Vercel snapshot models the router can meter.
    if name == 'SUPPORTED':
        from .model_router import parse_vercel
        return {item['id']: item for item in CATALOG['models'] if parse_vercel(item)}
    raise AttributeError(name)


def GatewayEngine():
    """Vercel-only route, for callers that must not use OpenRouter."""
    from .model_router import RoutedEngine
    return RoutedEngine(only='vercel')


OPENAI_CHAT = {'gpt-4o-mini', 'gpt-4o', 'gpt-4.1-mini', 'gpt-4.1'}


def routed(model):
    from .model_router import entry
    return entry(model) is not None


@contextmanager
def engine_for(config):
    from .responses import MODELS, engine
    from . import openai_route
    if config.model_override in MODELS:
        with engine() as instance:
            yield instance
    elif config.model_override in OPENAI_CHAT and not openai_route.direct() and openai_route.available():
        yield openai_route.GatewayChatEngine()  # OpenAI chat models without an OpenAI key
    elif config.model_override and '/' in config.model_override and routed(config.model_override):
        from .model_router import RoutedEngine
        yield RoutedEngine()
    else:
        from synvio.runtime import engine_for as existing_engine
        with existing_engine(config) as engine:
            yield engine

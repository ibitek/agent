"""Where OpenAI models are called: directly with OPENAI_API_KEY, otherwise through Vercel AI Gateway.

Removing the OpenAI key switches every OpenAI call (Responses, Codex proxy,
images, web research, chat models) to the gateway, which serves the same
models as ``openai/<model>`` and is billed on the gateway account.
"""
import os

import httpx

from . import gateway

OPENAI_V1 = "https://api.openai.com/v1"
GATEWAY_V1 = "https://ai-gateway.vercel.sh/v1"


def direct():
    return bool(os.environ.get("OPENAI_API_KEY", "").strip())


def available():
    return direct() or gateway.connected()


def base_url():
    return OPENAI_V1 if direct() else GATEWAY_V1


def key():
    return os.environ["OPENAI_API_KEY"].strip() if direct() else (gateway.token() or "")


def model_name(model):
    """The id the upstream expects for an OpenAI model."""
    return model if direct() or model.startswith("openai/") else "openai/" + model


def client_args(timeout=60):
    return {"api_key": key(), "base_url": base_url(), "max_retries": 0, "timeout": timeout}


def label():
    return "OpenAI" if direct() else "Vercel AI Gateway"


class GatewayChatEngine:
    """OpenAI chat models (gpt-4o-mini, gpt-4.1…) through the gateway's chat completions."""
    engine_id = "openai-via-gateway"
    is_cloud = True

    def generate(self, messages, *, model, max_tokens=1000, temperature=0.2, response_format=None):
        payload = {"model": model_name(model), "max_tokens": max_tokens, "temperature": temperature,
                   "messages": [{"role": getattr(message.role, "value", str(message.role)), "content": message.content} for message in messages]}
        if response_format:
            payload["response_format"] = response_format
        response = httpx.post(GATEWAY_V1 + "/chat/completions", json=payload, headers={"Authorization": "Bearer " + key()}, timeout=60)
        if response.status_code in {401, 402, 403, 429}:
            from .model_router import RouteRejected
            error = RouteRejected(f"Vercel AI Gateway refused the request ({response.status_code}); nothing was generated.")
            error.status_code = response.status_code
            raise error
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"].get("content")
        if not isinstance(content, str):
            raise ValueError("The gateway returned no text response.")
        return {"content": content, "usage": data.get("usage") or {}, "model": model}

"""Interchangeable LLM providers behind one tiny interface.

Every provider does one thing: take a system prompt, a user message and a JSON
schema, and return the model's JSON text plus token usage. Financial logic,
validation rules and evaluation never see which provider ran.

    provider = make_provider("qwen2.5:7b")        # local, free (Ollama)
    provider = make_provider("claude-haiku-5-5")  # optional, paid (Anthropic)
    completion = provider.complete(LLMRequest(...))

Only the standard library is needed for Ollama; the Anthropic SDK is imported
lazily, so it stays an optional dependency.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from models import get_model


@dataclass(frozen=True)
class LLMRequest:
    system: str
    user: str
    schema: dict
    max_tokens: int = 8000
    effort: str | None = None  # Anthropic only; other providers ignore it
    # Earlier turns, oldest first: ({"role": "user"|"assistant", "content": str}, ...).
    # Empty for the single-call investigation; used by the agent loop.
    history: tuple = ()


@dataclass(frozen=True)
class Completion:
    text: str | None
    stop_reason: str  # "end" | "max_tokens" | "refusal" | provider-specific
    input_tokens: int
    output_tokens: int
    provider: str
    model: str
    settings: dict  # exactly what was sent besides the prompt (for attribution)


class ProviderError(RuntimeError):
    """The provider could not be reached or returned an unusable HTTP response."""


class Provider(Protocol):
    name: str
    model: str

    def complete(self, request: LLMRequest) -> Completion: ...


# --------------------------------------------------------------------------- Ollama (local)

class OllamaProvider:
    """Local model through Ollama's native /api/chat with a JSON-schema `format`.

    temperature=0 and a fixed seed make runs repeatable on the same machine.
    """

    name = "ollama"

    def __init__(self, model: str, base_url: str = "http://localhost:11434", timeout_s: float = 600,
                 num_ctx: int = 8192, seed: int = 0,
                 post: Callable[[str, dict, float], dict] | None = None):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.options = {"temperature": 0, "seed": seed, "num_ctx": num_ctx}
        self._post = post or _http_post_json

    def complete(self, request: LLMRequest) -> Completion:
        options = {**self.options, "num_predict": request.max_tokens}
        body = {
            "model": self.model,
            "stream": False,
            "format": request.schema,
            "options": options,
            "messages": [{"role": "system", "content": request.system}, *request.history,
                         {"role": "user", "content": request.user}],
        }
        data = self._post(f"{self.base_url}/api/chat", body, self.timeout_s)
        done = data.get("done_reason")
        return Completion(
            text=(data.get("message") or {}).get("content"),
            stop_reason="max_tokens" if done == "length" else ("end" if done == "stop" else str(done)),
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
            provider=self.name, model=self.model, settings={"options": options},
        )


def _http_post_json(url: str, body: dict, timeout_s: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise ProviderError(f"Ollama HTTP {exc.code}: {exc.read()[:300]!r}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ProviderError(f"No se pudo conectar con Ollama en {url} ({exc}). ¿Está abierta la app de Ollama?") from None


# --------------------------------------------------------------------------- Anthropic (optional, paid)

class AnthropicProvider:
    name = "anthropic"
    _STOP = {"end_turn": "end", "max_tokens": "max_tokens", "refusal": "refusal"}

    def __init__(self, model: str, client: Any = None):
        self.model = model
        if client is None:
            import anthropic  # optional dependency, imported only when used

            client = anthropic.Anthropic()
        self.client = client

    def complete(self, request: LLMRequest) -> Completion:
        effort = request.effort or get_model(self.model).default_effort
        response = self.client.messages.create(
            model=self.model,
            max_tokens=request.max_tokens,
            system=request.system,
            messages=[*request.history, {"role": "user", "content": request.user}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": request.schema}},
        )
        text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), None)
        usage = getattr(response, "usage", None)
        return Completion(
            text=text,
            stop_reason=self._STOP.get(response.stop_reason, str(response.stop_reason)),
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            provider=self.name, model=self.model, settings={"effort": effort},
        )


# --------------------------------------------------------------------------- factory

def make_provider(model_id: str, **kwargs) -> Provider:
    """Pick the provider from the model registry, so callers only ever name a model."""
    info = get_model(model_id)
    if info.provider == "ollama":
        return OllamaProvider(model_id, **kwargs)
    if info.provider == "anthropic":
        return AnthropicProvider(model_id, **kwargs)
    raise ValueError(f"No provider implementation for '{info.provider}'.")


def timed(provider: Provider, request: LLMRequest) -> tuple[Completion, float]:
    start = time.perf_counter()
    completion = provider.complete(request)
    return completion, time.perf_counter() - start

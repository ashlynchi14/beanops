"""Model registry: supported model IDs, which provider serves them, and prices.

Anthropic prices are USD per million tokens for the first-party Claude API, standard
(non-batch, global routing, no caching). Verified against
PRICING_SOURCE on PRICING_VERIFIED; re-check before quoting costs.
Thinking tokens are billed as output tokens and are included in
usage.output_tokens. Local (Ollama) models cost $0 in API fees.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

PRICING_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
PRICING_VERIFIED = "2026-12-15"
MTOK = Decimal(1_000_000)


@dataclass(frozen=True)
class ModelInfo:
    id: str
    provider: str  # "ollama" (local, free) or "anthropic" (paid)
    label: str
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    default_effort: str | None  # None: provider has no effort setting
    max_prompt_tokens_at_price: int | None = None  # Haiku 5.5 costs more above 100k prompt tokens


MODELS: dict[str, ModelInfo] = {
    m.id: m
    for m in (
        ModelInfo("qwen2.5:7b", "ollama", "Qwen 2.5 7B (local, Ollama)", Decimal("0"), Decimal("0"), None),
        ModelInfo("claude-haiku-5-5", "anthropic", "Claude Haiku 5.5", Decimal("0.10"), Decimal("0.50"), "medium", 100_000),
        ModelInfo("claude-sonnet-5-5", "anthropic", "Claude Sonnet 5.5", Decimal("2.00"), Decimal("10.00"), "high"),
        ModelInfo("claude-opus-5-5", "anthropic", "Claude Opus 5.5", Decimal("4.00"), Decimal("20.00"), "medium"),
    )
}

# Default: the free local model. Anthropic models stay available but cost money.
DEFAULT_MODEL = "qwen2.5:7b"
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


class UnknownModelError(ValueError):
    pass


def get_model(model_id: str) -> ModelInfo:
    try:
        return MODELS[model_id]
    except KeyError:
        raise UnknownModelError(
            f"Model '{model_id}' is not in the registry (known: {', '.join(MODELS)}). "
            "Add it with verified prices before use so costs can be attributed."
        ) from None


def cost_usd(model_id: str, input_tokens: int, output_tokens: int) -> Decimal:
    """Cost of one request from its reported usage."""
    m = get_model(model_id)
    if m.max_prompt_tokens_at_price is not None and input_tokens > m.max_prompt_tokens_at_price:
        raise ValueError(f"{model_id}: prompt over {m.max_prompt_tokens_at_price} tokens uses a higher price tier "
                         "that this registry does not model.")
    return (Decimal(input_tokens) * m.input_per_mtok + Decimal(output_tokens) * m.output_per_mtok) / MTOK

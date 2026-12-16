"""Single-prompt LLM baseline: the model does everything, no deterministic code.

This is the "obvious first version" a developer might build: send the raw
closeout and notes, ask for the math and the explanations in one call, and
trust the answer. It is deliberately reasonable (not a strawman): it gets a
clear task description, the same categories and the same structured output
format, so differences in the results come from the architecture, not from
a sabotaged prompt.
"""
from __future__ import annotations

import json
from typing import Any

from investigate import CATEGORIES
from models import get_model

BASELINE_SYSTEM = """You help the manager of a café in Mexico City close the cash register.

Given the shift data and the staff notes, compute the expected cash (opening float + cash sales − recorded cash expenses, where cash sales = total tablet sales − card payments in Clip) and the variance (counted cash − expected cash; negative means a shortage). Then explain the variance using the notes. Use the categories provided. Only include explanations the notes support; if the notes do not explain the difference, leave it unexplained."""

BASELINE_SCHEMA = {
    "type": "object",
    "properties": {
        "expected_cash": {"type": "string"},
        "variance": {"type": "string"},
        "causes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "category": {"type": "string", "enum": sorted(CATEGORIES)},
                    "amount": {"type": "string"},
                    "explanation": {"type": "string"},
                },
                "required": ["evidence_ids", "category", "amount", "explanation"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["expected_cash", "variance", "causes"],
    "additionalProperties": False,
}


def build_request(model_input: dict, model: str, effort: str | None = None, max_tokens: int = 16000) -> dict:
    """model_input holds ONLY 'closeout' and 'evidence' (see evals.runner.model_input)."""
    info = get_model(model)
    payload: dict[str, Any] = {
        "currency": "MXN",
        "shift": model_input["closeout"],
        "staff_notes": model_input["evidence"],
        "categories": {k: v.label for k, v in CATEGORIES.items()},
    }
    return {
        "model": model,
        "max_tokens": max_tokens,
        "system": BASELINE_SYSTEM,
        "messages": [{"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=1)}],
        "output_config": {"effort": effort or info.default_effort,
                          "format": {"type": "json_schema", "schema": BASELINE_SCHEMA}},
    }

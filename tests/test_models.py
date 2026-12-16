from decimal import Decimal

import pytest

from models import DEFAULT_MODEL, MODELS, UnknownModelError, cost_usd, get_model


def test_default_model_is_registered():
    assert DEFAULT_MODEL in MODELS


@pytest.mark.parametrize("model,inp,out,expected", [
    # hand-computed: tokens * price / 1,000,000
    ("claude-haiku-5-5", 2_000, 1_500, "0.00095"),      # 0.0002 + 0.00075
    ("claude-sonnet-5-5", 2_000, 1_500, "0.019"),       # 0.004 + 0.015
    ("claude-opus-5-5", 1_000_000, 1_000_000, "24"),    # 4 + 20
])
def test_cost(model, inp, out, expected):
    assert cost_usd(model, inp, out) == Decimal(expected)


def test_unknown_model():
    with pytest.raises(UnknownModelError):
        get_model("claude-made-up")


def test_haiku_long_prompt_tier_not_silently_underpriced():
    with pytest.raises(ValueError):
        cost_usd("claude-haiku-5-5", 150_000, 10)

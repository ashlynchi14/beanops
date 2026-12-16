"""Provider adapters, tested with fakes. No network (except a refused localhost port), no cost."""
import json
from types import SimpleNamespace

import pytest

from providers import (
    AnthropicProvider,
    LLMRequest,
    OllamaProvider,
    ProviderError,
    _http_post_json,
    make_provider,
)

REQ = LLMRequest(system="SYS", user="USER", schema={"type": "object"}, max_tokens=1234, effort="low")


# ---------------------------------------------------------------- Ollama

def fake_post(reply):
    calls = []

    def post(url, body, timeout):
        calls.append((url, body, timeout))
        return reply
    return post, calls


def test_ollama_request_shape_and_parsing():
    post, calls = fake_post({"message": {"content": '{"hypotheses": []}'}, "done_reason": "stop",
                             "prompt_eval_count": 900, "eval_count": 40})
    c = OllamaProvider("qwen2.5:7b", post=post).complete(REQ)
    url, body, _ = calls[0]
    assert url == "http://localhost:11434/api/chat"
    assert body["format"] == {"type": "object"} and body["stream"] is False
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]
    assert body["options"]["temperature"] == 0 and body["options"]["seed"] == 0
    assert body["options"]["num_predict"] == 1234
    assert (c.text, c.stop_reason, c.input_tokens, c.output_tokens) == ('{"hypotheses": []}', "end", 900, 40)
    assert c.provider == "ollama" and c.settings["options"]["temperature"] == 0


def test_ollama_length_maps_to_max_tokens():
    post, _ = fake_post({"message": {"content": '{"hyp'}, "done_reason": "length"})
    assert OllamaProvider("qwen2.5:7b", post=post).complete(REQ).stop_reason == "max_tokens"


def test_ollama_unreachable_raises_provider_error():
    # Port 9 on localhost is refused immediately: exercises the real HTTP path without the network.
    with pytest.raises(ProviderError, match="Ollama"):
        _http_post_json("http://127.0.0.1:9/api/chat", {}, 2)


# ---------------------------------------------------------------- Anthropic (optional)

class FakeAnthropic:
    def __init__(self, stop="end_turn", text='{"hypotheses": []}'):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)
        self._reply = SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)],
                                      usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    def _create(self, **kw):
        self.calls.append(kw)
        return self._reply


def test_anthropic_request_shape():
    fake = FakeAnthropic()
    c = AnthropicProvider("claude-haiku-5-5", client=fake).complete(REQ)
    sent = fake.calls[0]
    assert sent["model"] == "claude-haiku-5-5" and sent["max_tokens"] == 1234 and sent["system"] == "SYS"
    assert sent["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert "fallbacks" not in sent and "betas" not in sent
    assert (c.stop_reason, c.input_tokens, c.output_tokens) == ("end", 10, 5)


def test_anthropic_default_effort_from_registry():
    fake = FakeAnthropic()
    AnthropicProvider("claude-sonnet-5-5", client=fake).complete(LLMRequest("s", "u", {}, 10))
    assert fake.calls[0]["output_config"]["effort"] == "high"


@pytest.mark.parametrize("stop,expected", [("max_tokens", "max_tokens"), ("refusal", "refusal")])
def test_anthropic_stop_mapping(stop, expected):
    assert AnthropicProvider("claude-haiku-5-5", client=FakeAnthropic(stop)).complete(REQ).stop_reason == expected


# ---------------------------------------------------------------- factory

def test_factory_dispatches_by_registry():
    assert isinstance(make_provider("qwen2.5:7b"), OllamaProvider)
    assert isinstance(make_provider("claude-haiku-5-5", client=FakeAnthropic()), AnthropicProvider)


def test_factory_rejects_unknown():
    from models import UnknownModelError
    with pytest.raises(UnknownModelError):
        make_provider("gemini-who-knows")


def test_history_is_sent_between_system_and_user():
    post, calls = fake_post({"message": {"content": "{}"}, "done_reason": "stop"})
    hist = ({"role": "user", "content": "u1"}, {"role": "assistant", "content": "a1"})
    OllamaProvider("qwen2.5:7b", post=post).complete(LLMRequest("SYS", "u2", {}, 10, history=hist))
    assert [m["content"] for m in calls[0][1]["messages"]] == ["SYS", "u1", "a1", "u2"]
    fake = FakeAnthropic()
    AnthropicProvider("claude-haiku-5-5", client=fake).complete(LLMRequest("SYS", "u2", {}, 10, "low", hist))
    assert [m["content"] for m in fake.calls[0]["messages"]] == ["u1", "a1", "u2"]

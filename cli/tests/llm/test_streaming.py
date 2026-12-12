from typing import Any

import litellm
import pytest

from securityvalley.llm import request_queue


def chunks(text: str) -> list[litellm.ModelResponseStream]:
    words = [{"content": word} for word in text.split(" ")]
    return [
        litellm.ModelResponseStream(choices=[{"index": 0, "delta": delta}]) for delta in words
    ]


def test_streams_only_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_completion(**kwargs: Any) -> Any:
        calls.append(kwargs)
        if kwargs["stream"]:
            return iter(chunks("one two three"))
        return litellm.ModelResponse(choices=[{"message": {"content": "plain"}}])

    monkeypatch.setattr(request_queue, "completion", fake_completion)
    messages = [{"role": "user", "content": "hi"}]

    monkeypatch.delenv("LLM_STREAM", raising=False)
    plain = request_queue.complete(model="m", messages=messages)
    assert plain.choices[0].message.content == "plain"

    monkeypatch.setenv("LLM_STREAM", "1")
    streamed = request_queue.complete(model="m", messages=messages)
    assert streamed.choices[0].message.content == "onetwothree"
    assert [call["stream"] for call in calls] == [False, True]

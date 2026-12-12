import pytest

from securityvalley.llm.llm import sampling_args


def test_nothing_is_sent_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LLM_MAX_TOKENS", "LLM_TEMPERATURE", "LLM_REPEAT_PENALTY"):
        monkeypatch.delenv(name, raising=False)
    assert sampling_args() == {}


def test_limits_for_a_small_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MAX_TOKENS", "700")
    monkeypatch.setenv("LLM_TEMPERATURE", "0.3")
    monkeypatch.setenv("LLM_REPEAT_PENALTY", "1.1")
    assert sampling_args() == {
        "max_tokens": 700,
        "temperature": 0.3,
        "extra_body": {"repeat_penalty": 1.1},
    }

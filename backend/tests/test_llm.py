"""The AI client: answer budgets that fit the provider's limits, one retry, and a reason for each failure."""
import json

import httpx
import pytest

from app import llm


@pytest.fixture()
def provider(monkeypatch):
    replies: list[httpx.Response] = []
    sent: list[dict] = []

    def handler(request):
        sent.append(json.loads(request.content))
        return replies.pop(0)

    monkeypatch.setattr(llm, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(llm, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm, "RETRY_WAIT_SECONDS", 0)
    return replies, sent


def ok(answer: dict) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})


def error(status: int, code: str = "", message: str = "", **extra) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message, **extra}})


def test_the_request_caps_the_answer_and_keeps_reasoning_short(provider, monkeypatch):
    replies, sent = provider
    monkeypatch.setattr(llm, "LLM_MODEL", "openai/gpt-oss-20b")
    replies.append(ok({"summary": "x"}))
    assert llm.chat_json("system", "user") == {"summary": "x"}
    body = sent[0]
    assert body["max_completion_tokens"] == llm.LLM_MAX_OUTPUT_TOKENS <= 3000
    assert body["reasoning_effort"] == "low" and body["response_format"] == {"type": "json_object"}
    monkeypatch.setattr(llm, "LLM_MODEL", "llama-3.3-70b-versatile")
    replies.append(ok({}))
    llm.chat_json("system", "user")
    assert "reasoning_effort" not in sent[1]


@pytest.mark.parametrize("reply, kind", [
    (error(413, "rate_limit_exceeded", "Request too large: Limit 8000, Requested 9500"), "too_big"),
    (error(401, "invalid_api_key", "Invalid API Key"), "key"),
    (error(500, "", "boom"), "provider"),
])
def test_each_failure_says_what_it_was_and_is_not_retried(provider, reply, kind):
    replies, sent = provider
    replies.append(reply)
    with pytest.raises(llm.Unavailable) as exc:
        llm.chat_json("system", "user")
    assert exc.value.kind == kind and len(sent) == 1


def test_a_busy_provider_gets_one_retry(provider):
    replies, sent = provider
    replies.extend([error(429, "rate_limit_exceeded", "try again"), ok({"summary": "x"})])
    assert llm.chat_json("system", "user") == {"summary": "x"} and len(sent) == 2
    replies.extend([error(429), error(429)])
    with pytest.raises(llm.Unavailable) as exc:
        llm.chat_json("system", "user")
    assert exc.value.kind == "busy" and len(sent) == 4


def test_a_broken_answer_is_retried_and_its_text_never_logged(provider):
    replies, sent = provider
    cv_words = "Asha Rahman built SkillHub"
    broken = error(400, "json_validate_failed", "Failed to validate JSON", failed_generation=cv_words)
    replies.extend([broken, broken])
    with pytest.raises(llm.Unavailable) as exc:
        llm.chat_json("system", "user")
    assert exc.value.kind == "bad_answer" and len(sent) == 2
    assert cv_words not in str(exc.value)


def test_a_timeout_is_named(provider, monkeypatch):
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    monkeypatch.setattr(llm, "_transport", httpx.MockTransport(slow))
    with pytest.raises(llm.Unavailable) as exc:
        llm.chat_json("system", "user")
    assert exc.value.kind == "timeout"


def test_no_key_is_named(monkeypatch):
    monkeypatch.setattr(llm, "LLM_API_KEY", "")
    with pytest.raises(llm.Unavailable) as exc:
        llm.chat_json("system", "user")
    assert exc.value.kind == "key"

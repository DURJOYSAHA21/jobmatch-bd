"""
One small client for an OpenAI-compatible chat API (Groq by default, design
doc §7.3). Config only: change LLM_BASE_URL / LLM_MODEL to change provider.

Every failure (no key, HTTP error, timeout, non-JSON answer) raises
Unavailable, so callers have exactly one thing to handle: fall back.
Unavailable.kind says which failure it was, in words the app can show:
"key", "too_big", "busy", "timeout", "bad_answer" or "provider".
Tests never call it: they monkeypatch chat_json and available.
"""
import json
import logging
import time

import httpx

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MAX_OUTPUT_TOKENS, LLM_MODEL, USER_AGENT

TIMEOUT_SECONDS = 30
RETRY_WAIT_SECONDS = 3  # one retry, for a busy provider or an answer that wasn't JSON
logger = logging.getLogger(__name__)
# Tests replace this with httpx.MockTransport.
_transport: httpx.BaseTransport | None = None


class Unavailable(Exception):
    """The model can't be used right now; use the non-AI path."""

    def __init__(self, message: str, kind: str = "provider"):
        super().__init__(message)
        self.kind = kind


def available() -> bool:
    return bool(LLM_API_KEY)


def _kind(status: int, code: str) -> str:
    if status in (401, 403):
        return "key"
    if status == 413 or code in ("request_too_large", "context_length_exceeded"):
        return "too_big"
    if status == 429:
        return "busy"
    if code == "json_validate_failed":
        return "bad_answer"
    return "provider"


def _error_of(res: httpx.Response) -> tuple[str, str]:
    """The provider's error code and message. Never its failed_generation: that holds the person's CV."""
    try:
        err = res.json().get("error") or {}
    except ValueError:
        return "", ""
    return str(err.get("code") or err.get("type") or ""), str(err.get("message") or "")[:300]


def _body(system: str, user: str) -> dict:
    body = {
        "model": LLM_MODEL,
        "temperature": 0.1,
        "max_completion_tokens": LLM_MAX_OUTPUT_TOKENS,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if LLM_MODEL.startswith("openai/gpt-oss"):
        # Reasoning tokens count toward the answer budget and the per-minute limit; this task needs little.
        body["reasoning_effort"] = "low"
    return body


def _once(system: str, user: str) -> dict:
    try:
        with httpx.Client(transport=_transport, timeout=TIMEOUT_SECONDS) as client:
            res = client.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {LLM_API_KEY}", "User-Agent": USER_AGENT},
                json=_body(system, user),
            )
    except httpx.TimeoutException as exc:
        raise Unavailable("timeout", "timeout") from exc
    except httpx.HTTPError as exc:
        raise Unavailable(f"network: {type(exc).__name__}", "provider") from exc
    if res.status_code >= 400:
        code, message = _error_of(res)
        raise Unavailable(f"HTTP {res.status_code} {code}: {message}", _kind(res.status_code, code))
    try:
        answer = json.loads(res.json()["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise Unavailable("answer is not JSON", "bad_answer") from exc
    if not isinstance(answer, dict):
        raise Unavailable("answer is not a JSON object", "bad_answer")
    return answer


def chat_json(system: str, user: str) -> dict:
    """Ask for a JSON object; returns it parsed. A busy provider or a broken answer gets one retry."""
    if not LLM_API_KEY:
        raise Unavailable("no LLM_API_KEY", "key")
    try:
        return _once(system, user)
    except Unavailable as exc:
        if exc.kind not in ("busy", "bad_answer"):
            raise
        logger.info("LLM call failed (%s), retrying once", exc)
    time.sleep(RETRY_WAIT_SECONDS)
    return _once(system, user)

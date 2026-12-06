"""
One small client for an OpenAI-compatible chat API (Groq by default, design
doc §7.3). Config only: change LLM_BASE_URL / LLM_MODEL to change provider.

Every failure (no key, HTTP error, timeout, non-JSON answer) raises
Unavailable, so callers have exactly one thing to handle: fall back.
Tests never call it: they monkeypatch chat_json and available.
"""
import json

import httpx

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, USER_AGENT

TIMEOUT_SECONDS = 30


class Unavailable(Exception):
    """The model can't be used right now; use the non-AI path."""


def available() -> bool:
    return bool(LLM_API_KEY)


def chat_json(system: str, user: str) -> dict:
    """Ask for a JSON object; returns it parsed."""
    if not LLM_API_KEY:
        raise Unavailable("no LLM_API_KEY")
    try:
        res = httpx.post(
            f"{LLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {LLM_API_KEY}", "User-Agent": USER_AGENT},
            json={
                "model": LLM_MODEL,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=TIMEOUT_SECONDS,
        )
        res.raise_for_status()
        answer = json.loads(res.json()["choices"][0]["message"]["content"])
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise Unavailable(str(exc)) from exc
    if not isinstance(answer, dict):
        raise Unavailable("answer is not a JSON object")
    return answer

"""OpenAI-compatible chat client with retry and reasoning_content handling."""

from __future__ import annotations

import time

from openai import OpenAI

from . import config

_client = OpenAI(
    api_key=config.LLM_API_KEY,
    base_url=config.LLM_BASE_URL,
    timeout=config.LLM_TIMEOUT,
)


def chat(messages: list[dict], tools: list[dict] | None = None,
         tool_choice: str = "auto", temperature: float = 0.0, retries: int = 2,
         timeout: float | None = None):
    """Single chat completion with light retry/backoff. Returns the message object.

    timeout: optional per-request timeout override (used by the loop's budget guard
    to bound the final conclude call so the total stays under the latency ceiling).
    """
    client = _client.with_options(timeout=timeout) if timeout else _client
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            kwargs: dict = {
                "model": config.MODEL,
                "messages": messages,
                "temperature": temperature,
            }
            if tools:
                kwargs["tools"] = tools
                kwargs["tool_choice"] = tool_choice
            resp = client.chat.completions.create(**kwargs)
            return resp.choices[0].message
        except Exception as exc:  # network / 5xx / rate limit
            last_exc = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise last_exc  # type: ignore[misc]


def content_of(message) -> str:
    """Some reasoning models put the text in reasoning_content; handle both."""
    text = (getattr(message, "content", None) or "").strip()
    if text:
        return text
    reasoning = getattr(message, "reasoning_content", None)
    return (reasoning or "").strip()

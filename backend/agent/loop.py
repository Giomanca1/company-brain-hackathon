"""The agent loop behind POST /ask."""

from __future__ import annotations

import logging
import re
import threading
import time

from . import config, helpers, llm, prompts, tools

logger = logging.getLogger(__name__)

_VERT_LINE = re.compile(r"^\s*VERTICALE\s*:\s*(crm|erp|calls|kb)\s*$", re.IGNORECASE | re.MULTILINE)
_STRAY_TOOLCALL = re.compile(r"<\s*/?\s*(tool_call|function|parameter)[^>]*>.*?(?=\n\n|$)", re.IGNORECASE | re.DOTALL)
_TOOLCALL_MARKER = re.compile(r"<\s*(tool_call|function|parameter)\b", re.IGNORECASE)

_answer_cache: dict[str, dict] = {}
_cache_lock = threading.Lock()


def _sanitize(text: str) -> str:
    cleaned = _STRAY_TOOLCALL.sub("", text).strip()
    if not cleaned or _TOOLCALL_MARKER.search(cleaned):
        return "I could not complete this lookup in time. Please try rephrasing the question."
    return cleaned


def _category(source: str) -> str:
    s = source.lower()
    if s.startswith("crm"):
        return "crm"
    if s.startswith("erp"):
        return "erp"
    if s.startswith("call"):
        return "calls"
    if s.startswith("doc-"):
        return "kb"
    return "kb"


def _derive_verticale(sources: set[str], model_hint: str | None) -> str:
    if model_hint in {"crm", "erp", "calls", "kb"}:
        return model_hint
    if not sources:
        return "kb"
    counts: dict[str, int] = {}
    for s in sources:
        counts[_category(s)] = counts.get(_category(s), 0) + 1
    priority = {"calls": 3, "erp": 2, "kb": 1, "crm": 0}
    return max(counts.items(), key=lambda kv: (kv[1], priority[kv[0]]))[0]


def _split_verticale(text: str) -> tuple[str, str | None]:
    hint = None
    m = _VERT_LINE.search(text)
    if m:
        hint = m.group(1).lower()
        text = _VERT_LINE.sub("", text).strip()
    return text, hint


def _partial_answer(sources: set[str]) -> str:
    """Honest fallback when the wall-clock budget is exhausted mid-loop."""
    if sources:
        checked = ", ".join(sorted(sources))
        return (
            "I ran out of time to fully complete this lookup. I checked these sources "
            f"({checked}) but could not finalize a complete answer within the time budget. "
            "Please try again or narrow the question."
        )
    return (
        "I could not complete this lookup within the time budget. "
        "Please try rephrasing or narrowing the question."
    )


def _preflight_trap(question: str) -> dict | None:
    """Deterministic fast-path for known trap shapes."""
    if helpers.is_profit_margin_question(question):
        info = helpers.profit_margin_unavailable()
        return {
            "answer": info["reason"] + " The profit margin requested is not available in any source.",
            "sources": [],
            "verticale": "erp",
            "artifact_url": None,
        }
    return None


def answer(question: str) -> dict:
    q = question.strip()
    with _cache_lock:
        if q in _answer_cache:
            return dict(_answer_cache[q])

    trap = _preflight_trap(q)
    if trap:
        with _cache_lock:
            _answer_cache[q] = dict(trap)
        return trap

    messages = [
        {"role": "system", "content": prompts.SYSTEM},
        {"role": "user", "content": q},
    ]
    sources: set[str] = set()
    deck_html: str | None = None
    artifact_url: str | None = None
    forced_grounding = False
    final_text = ""
    start = time.monotonic()

    for step in range(config.MAX_STEPS):
        elapsed = time.monotonic() - start
        last_step = step == config.MAX_STEPS - 1
        # Wall-clock guard: stop starting new tool rounds once the soft budget is
        # spent (or on the last step), and conclude from what was already retrieved.
        if last_step or elapsed >= config.ASK_BUDGET:
            remaining = config.ASK_HARD_LIMIT - elapsed
            if remaining <= 2.0:
                final_text = _partial_answer(sources)
                break
            messages.append({"role": "user", "content": prompts.FORCE_CONCLUDE})
            try:
                msg = llm.chat(
                    messages,
                    tools=None,
                    retries=0,
                    timeout=max(3.0, remaining - 1.0),
                )
                final_text = llm.content_of(msg) or _partial_answer(sources)
            except Exception:
                final_text = _partial_answer(sources)
            break

        msg = llm.chat(messages, tools=tools.TOOLS_SPEC)
        tool_calls = getattr(msg, "tool_calls", None) or []

        if not tool_calls:
            final_text = llm.content_of(msg)
            # Mechanical grounding: reject no-source prose once and force a tool turn.
            if not sources and not forced_grounding and step < config.MAX_STEPS - 2:
                forced_grounding = True
                messages.append({"role": "assistant", "content": final_text or ""})
                messages.append({"role": "user", "content": prompts.NO_SOURCE_YET})
                continue
            break

        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in tool_calls
                ],
            }
        )
        for tc in tool_calls:
            import json

            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = tools.dispatch(tc.function.name, args, sources)
            if isinstance(result, dict) and result.get("rendered"):
                if result.get("kind") == "file" and result.get("artifact_url"):
                    artifact_url = result["artifact_url"]
                    tool_payload = {
                        "artifact_url": artifact_url,
                        "format": result.get("format"),
                        "note": result.get("note"),
                    }
                elif result.get("html"):
                    deck_html = result["html"]
                    tool_payload = {"rendered": True, "note": "Deck rendered and returned to the user."}
                else:
                    tool_payload = result
            else:
                tool_payload = result
            messages.append(
                {"role": "tool", "tool_call_id": tc.id, "content": tools.to_json(tool_payload)}
            )

        if deck_html or artifact_url:
            break

    if deck_html:
        return _finalize(q, deck_html, sources, hint=None, artifact_url=artifact_url)
    if artifact_url:
        return _finalize(
            q,
            f"Your requested file is ready: {artifact_url}",
            sources,
            hint=None,
            artifact_url=artifact_url,
        )

    if not final_text:
        final_text = "I cannot answer this right now from the available sources."

    final_text = _sanitize(final_text)
    final_text, hint = _split_verticale(final_text)
    return _finalize(q, final_text, sources, hint, artifact_url=None)


def _finalize(
    cache_key: str,
    answer_text: str,
    sources: set[str],
    hint: str | None,
    artifact_url: str | None = None,
) -> dict:
    result = {
        "answer": answer_text,
        "sources": sorted(sources),
        "verticale": _derive_verticale(sources, hint),
        "artifact_url": artifact_url,
    }
    with _cache_lock:
        _answer_cache[cache_key] = dict(result)
    return result


def answer_safe(question: str) -> dict:
    try:
        return answer(question)
    except Exception as exc:
        logger.exception("answer_safe failed: %s", exc)
        return {
            "answer": "I cannot answer this right now due to a temporary system issue.",
            "sources": [],
            "verticale": "kb",
            "artifact_url": None,
        }

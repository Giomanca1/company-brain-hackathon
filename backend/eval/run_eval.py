"""Tiny eval harness for the Company Brain.

Runs the questions in questions.jsonl through the agent and checks the answer
against expected facts. Measures BOTH failure directions:
- correctness/hallucination: expected facts present, forbidden strings absent
- false refusal: an answerable question that wrongly says "not available"

Usage (from backend/, with .env loaded):
    uv run python -m eval.run_eval
    uv run python -m eval.run_eval --http http://localhost:8000   # hit the live server
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

_QUESTIONS = Path(__file__).resolve().parent / "questions.jsonl"

_REFUSAL_MARKERS = ("not in our records", "no customer", "does not exist",
                    "not found", "no such", "not stored", "cannot answer")
_AFFIRMATIVE = ("yes", "qualif", "eligible", "does qualify", "qualifies for")


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _contains(answer: str, needle: str) -> bool:
    a = answer.lower()
    n = needle.lower()
    if n in a:
        return True
    nd = _digits(needle)
    if nd and len(nd) >= 2:  # numeric fact: compare digits-only
        return nd in _digits(answer)
    return False


def _looks_like_refusal(answer: str) -> bool:
    a = answer.lower()
    # Strong refusal phrases — always count, including trap preflight answers.
    hard = (
        "not stored", "not in our records", "no customer", "does not exist",
        "not found", "no such", "cannot answer", "not available in any source",
        "is not available",
    )
    if any(m in a for m in hard):
        return True
    if any(m in a for m in _AFFIRMATIVE):
        return False
    if "not available" in a:
        return len(a) <= 120
    return False


def check(case: dict, answer: str) -> tuple[bool, list[str]]:
    problems: list[str] = []
    for s in case.get("expect_all", []):
        if not _contains(answer, s):
            problems.append(f"missing required: {s!r}")
    if (anys := case.get("expect_any")):
        if not any(_contains(answer, s) for s in anys):
            problems.append(f"missing any-of: {anys}")
    for s in case.get("must_not_contain", []):
        if _contains(answer, s):
            problems.append(f"forbidden present: {s!r}")
    # false-refusal check for answerable questions
    if not case.get("refuse") and _looks_like_refusal(answer):
        problems.append("FALSE REFUSAL on answerable question")
    # missed-refusal check for traps
    if case.get("refuse") and not _looks_like_refusal(answer):
        problems.append("trap not refused (possible hallucination)")
    return (len(problems) == 0, problems)


def _load_cases() -> list[dict]:
    return [json.loads(line) for line in _QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]


def _answer_local(question: str) -> dict:
    from agent import loop
    loop._answer_cache.clear()
    return loop.answer(question)


def _answer_http(base: str, question: str) -> dict:
    import httpx
    r = httpx.post(f"{base}/ask", json={"question": question}, timeout=60)
    return r.json()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", default=None, help="Base URL to hit the live server instead of importing the loop.")
    args = ap.parse_args()

    cases = _load_cases()
    passed = 0
    false_refusals = 0
    latencies: list[float] = []

    for case in cases:
        t = time.time()
        try:
            resp = _answer_http(args.http, case["question"]) if args.http else _answer_local(case["question"])
        except Exception as exc:
            print(f"[{case['id']}] ERROR: {exc}")
            continue
        dt = time.time() - t
        latencies.append(dt)
        ok, problems = check(case, resp.get("answer", ""))
        passed += ok
        if any("FALSE REFUSAL" in p for p in problems):
            false_refusals += 1
        status = "PASS" if ok else "FAIL"
        print(f"[{case['id']}] {status}  {dt:4.1f}s  vert={resp.get('verticale')}  "
              f"sources={resp.get('sources')}")
        if not ok:
            for p in problems:
                print(f"      - {p}")
            print(f"      answer: {resp.get('answer','')[:160].replace(chr(10),' ')}")

    n = len(cases)
    print("\n" + "=" * 60)
    print(f"PASSED {passed}/{n}   false-refusals: {false_refusals}   "
          f"latency avg {sum(latencies)/len(latencies):.1f}s max {max(latencies):.1f}s")
    return 0 if passed == n else 1


if __name__ == "__main__":
    sys.exit(main())

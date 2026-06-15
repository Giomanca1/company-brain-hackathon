"""Thin, efficiency-aware client for the Al Dente mock APIs.

Design goals:
- One auth header, sensible timeout.
- Pagination-aware fetching (check pagination.total, page with limit=200).
- Per-process cache so the repeated self-test and multi-step loops stay cheap.
- resolve_customer(): normalize + search to avoid false "not found" on name variants.
- Surgical transcript extraction (search instead of full download).
"""

from __future__ import annotations

import re
import threading
from typing import Any

import httpx

from . import config

# Endpoints the agent is allowed to call (prefixes). Anything else is rejected.
ALLOWED_PREFIXES = (
    "crm/customers",
    "crm/opportunities",
    "crm/orders",
    "crm/invoices",
    "calls",
    "erp/production-orders",
    "erp/inventory",
    "erp/suppliers",
    "erp/bom",
    "erp/shipments",
)

_cache: dict[str, Any] = {}
_cache_lock = threading.Lock()

_client = httpx.Client(
    base_url=config.MOCK_API_BASE_URL,
    headers={"Authorization": f"Bearer {config.MOCK_API_TOKEN}"},
    timeout=config.API_TIMEOUT,
)


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(f"{status}: {detail}")


def _norm_path(path: str) -> str:
    return path.strip().strip("/")


def is_allowed(path: str) -> bool:
    p = _norm_path(path)
    return any(p == pre or p.startswith(pre + "/") or p.startswith(pre + "?") for pre in ALLOWED_PREFIXES)


def _cache_key(path: str, params: dict | None) -> str:
    items = sorted((params or {}).items())
    return f"{_norm_path(path)}?{items}"


# Deterministic semantic aliases so model wording maps to real filter values.
_STAGE_ALIASES = {
    "open": ["qualification", "negotiation"],
    "closed": ["won", "lost"],
}


def normalize_params(params: dict | None) -> dict:
    """Expand semantic aliases the model may use (e.g. stage='open')."""
    out = dict(params or {})
    stage = out.get("stage")
    if isinstance(stage, str) and stage.lower() in _STAGE_ALIASES:
        out["stage"] = list(_STAGE_ALIASES[stage.lower()])
    elif isinstance(stage, list):
        expanded: list[str] = []
        for s in stage:
            expanded.extend(_STAGE_ALIASES.get(str(s).lower(), [s]))
        out["stage"] = expanded
    return out


def _clean_params(params: dict | None) -> dict:
    out = {}
    for k, v in (params or {}).items():
        if v is None or v == "":
            continue
        out[k] = v
    return out


def raw_get(path: str, params: dict | None = None) -> dict:
    """Single GET with cache. Returns parsed JSON. Raises ApiError on non-200."""
    path = _norm_path(path)
    params = _clean_params(params)
    key = _cache_key(path, params)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    try:
        resp = _client.get("/" + path, params=params)
    except httpx.HTTPError as exc:  # network/timeout
        raise ApiError(599, f"network error calling {path}: {exc}") from exc
    if resp.status_code != 200:
        raise ApiError(resp.status_code, resp.text[:300])
    data = resp.json()
    with _cache_lock:
        _cache[key] = data
    return data


def paginate_all(path: str, params: dict | None = None, cap: int = config.AGGREGATE_ROW_CAP) -> list[dict]:
    """Page through a list endpoint and return all rows (up to cap), using pagination.total."""
    params = dict(_clean_params(params))
    params["limit"] = config.PAGE_LIMIT
    params["offset"] = 0
    rows: list[dict] = []
    first = raw_get(path, params)
    rows.extend(first.get("data", []))
    total = int(first.get("pagination", {}).get("total", len(rows)))
    while len(rows) < total and len(rows) < cap:
        params["offset"] = len(rows)
        page = raw_get(path, params)
        batch = page.get("data", [])
        if not batch:
            break
        rows.extend(batch)
    return rows[:cap]


def list_endpoint(path: str, params: dict | None = None, max_rows: int = 50) -> dict:
    """Targeted list call for the agent. Returns trimmed rows + the true total.

    Keeps efficiency in check: returns at most max_rows to the model, but always
    surfaces pagination.total so the model knows whether to aggregate.
    """
    params = dict(_clean_params(normalize_params(params)))
    if isinstance(params.get("stage"), list):
        # list-valued filter can't go in one GET; union via aggregate path instead.
        rows: list[dict] = []
        seen: set = set()
        for st in params["stage"]:
            p = dict(params)
            p["stage"] = st
            for r in paginate_all(path, p):
                if r.get("id") in seen:
                    continue
                seen.add(r.get("id"))
                rows.append(r)
        return {"data": rows[:max_rows], "total": len(rows), "returned": min(len(rows), max_rows)}
    params.setdefault("limit", min(max_rows, config.PAGE_LIMIT))
    data = raw_get(path, params)
    rows = data.get("data", [])
    total = data.get("pagination", {}).get("total", len(rows))
    return {"data": rows[:max_rows], "total": total, "returned": min(len(rows), max_rows)}


def get_one(path: str) -> dict:
    """GET a single resource by full path, e.g. crm/customers/CUST-0132."""
    return raw_get(path)


# --- Transcripts: surgical extraction ----------------------------------------

def transcript(call_id: str, search: str | None = None, speaker: str | None = None,
               limit: int = 20) -> dict:
    path = f"calls/{call_id}/transcript"
    params = _clean_params({"search": search, "speaker": speaker, "limit": limit})
    data = raw_get(path, params)
    segments = data.get("segments", [])
    return {
        "call_id": call_id,
        "segments": segments[:limit],
        "total_segments": data.get("pagination", {}).get("total", len(segments)),
    }


# --- Customer resolution: anti-over-refusal -----------------------------------

_LEGAL_SUFFIXES = re.compile(
    r"\b(s\.?p\.?a\.?|s\.?r\.?l\.?|s\.?n\.?c\.?|s\.?a\.?s\.?|spa|srl|snc|sas)\b",
    re.IGNORECASE,
)


def _normalize_name(name: str) -> str:
    s = name.lower()
    s = _LEGAL_SUFFIXES.sub(" ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def resolve_customer(name: str) -> dict:
    """Find customers matching a (possibly messy) name, tolerant of variants but
    NOT of generic-word collisions.

    Strategy: gather candidates via several searches, then keep only STRONG matches
    where every distinctive token of the query appears in the candidate's name (so
    "Supermercati Bianchi" does NOT match "Primato Supermercati" on the word
    "supermercati" alone). Returns strong matches; an empty list after this justifies
    a "no such customer" answer.
    """
    attempts: list[str] = []
    candidates: dict[str, dict] = {}

    def _try(term: str):
        term = term.strip()
        if not term or term in attempts:
            return
        attempts.append(term)
        try:
            rows = list_endpoint("crm/customers", {"search": term}, max_rows=25)["data"]
        except ApiError:
            return
        for r in rows:
            candidates[r.get("id")] = r

    norm = _normalize_name(name)
    q_tokens = [t for t in norm.split(" ") if len(t) >= 3]
    _try(name)
    _try(norm)
    _try(norm.replace(" ", ""))  # GranMercato vs Gran Mercato
    for tok in sorted(q_tokens, key=len, reverse=True)[:2]:
        _try(tok)

    def _is_strong(cand: dict) -> bool:
        cname = _normalize_name(cand.get("company_name", ""))
        cname_collapsed = cname.replace(" ", "")
        if not q_tokens:
            return bool(norm) and norm in cname
        # every distinctive query token must appear in the candidate name
        return all(tok in cname or tok in cname_collapsed for tok in q_tokens)

    strong = [c for c in candidates.values() if _is_strong(c)]

    return {
        "query": name,
        "normalized": norm,
        "attempts": attempts,
        "matches": strong,
        "candidates_considered": len(candidates),
        "note": (
            "matches is empty: no customer name matches all parts of the query, so this "
            "customer does not exist in the CRM."
            if not strong
            else "matches lists the customer(s) whose name matches every part of the query."
        ),
    }

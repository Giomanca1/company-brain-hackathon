"""Deterministic aggregation over API rows (arithmetic in code, not the prompt)."""

from __future__ import annotations

import itertools
from typing import Any

from . import aldente_client


def _expand_params(params: dict | None) -> list[dict]:
    """Expand list-valued filters into concrete param dicts (cartesian product).

    Lets the caller pass e.g. stage=["qualification","negotiation"] and have the
    rows unioned in code -- so the model never sums buckets itself.
    """
    params = aldente_client.normalize_params(params or {})
    list_keys = [k for k, v in params.items() if isinstance(v, list)]
    if not list_keys:
        return [dict(params)]
    combos = []
    value_lists = [params[k] for k in list_keys]
    for combo in itertools.product(*value_lists):
        d = dict(params)
        for k, val in zip(list_keys, combo):
            d[k] = val
        combos.append(d)
    return combos


def _rows_for(path: str, params: dict | None) -> list[dict]:
    seen: dict[str, dict] = {}
    ordered: list[dict] = []
    for pset in _expand_params(params):
        for r in aldente_client.paginate_all(path, pset):
            rid = r.get("id")
            if rid is not None:
                if rid in seen:
                    continue
                seen[rid] = r
            ordered.append(r)
    return ordered


def _coerce_number(v: Any) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            return None
    return None


def _customer_field_map(field: str) -> dict[str, str]:
    """Build {customer_id: customer[field]} from a single customers fetch (66 rows)."""
    out: dict[str, str] = {}
    for c in aldente_client.paginate_all("crm/customers", {}):
        out[c.get("id")] = str(c.get(field, "unknown"))
    return out


def aggregate(path: str, params: dict | None, op: str, field: str | None = None,
              group_by: str | None = None, text_match: str | None = None,
              text_fields: list[str] | None = None,
              group_by_customer_field: str | None = None) -> dict:
    """Page through all matching rows and compute count / sum / avg, optionally grouped.

    op: "count" | "sum" | "avg"
    field: required for sum/avg (numeric field on each row)
    group_by: optional field to group results by
    text_match: optional case-insensitive substring; keep only rows where one of
        text_fields contains it (used e.g. to count a defect mentioned in topic/summary).
    text_fields: fields to scan for text_match (default ["topic", "summary"]).
    """
    rows = _rows_for(path, params)
    op = (op or "count").lower()

    matched_via = None
    if text_match:
        needle = text_match.lower()
        fields = text_fields or ["topic", "summary", "title", "description"]
        rows = [
            r for r in rows
            if any(needle in str(r.get(f, "")).lower() for f in fields)
        ]
        matched_via = {"text_match": text_match, "text_fields": fields}

    def _bucket_value(group_rows: list[dict]) -> float | int:
        if op == "count":
            return len(group_rows)
        nums = [n for r in group_rows if (n := _coerce_number(r.get(field))) is not None]
        if op == "sum":
            return round(sum(nums), 2)
        if op == "avg":
            return round(sum(nums) / len(nums), 2) if nums else 0
        return len(group_rows)

    result: dict[str, Any] = {
        "path": aldente_client._norm_path(path),
        "filters": {k: v for k, v in (params or {}).items() if v not in (None, "")},
        "op": op,
        "field": field,
        "total_rows": len(rows),
    }
    if matched_via:
        result["text_match"] = matched_via

    if group_by_customer_field:
        cust_map = _customer_field_map(group_by_customer_field)
        groups: dict[str, list[dict]] = {}
        for r in rows:
            key = cust_map.get(r.get("customer_id"), "unknown")
            groups.setdefault(key, []).append(r)
        result["group_by"] = f"customer.{group_by_customer_field}"
        result["groups"] = {k: _bucket_value(v) for k, v in sorted(groups.items())}
    elif group_by:
        groups = {}
        for r in rows:
            key = str(r.get(group_by, "unknown"))
            groups.setdefault(key, []).append(r)
        result["group_by"] = group_by
        result["groups"] = {k: _bucket_value(v) for k, v in sorted(groups.items())}
    else:
        result["value"] = _bucket_value(rows)
    return result

"""Deterministic helpers for high-value / high-risk question shapes."""

from __future__ import annotations

import re

from . import aldente_client, kb

_PROFIT_MARGIN = re.compile(
    r"\b(profit|margin|markup|cost\s+price|gross\s+margin)\b", re.IGNORECASE
)


def is_profit_margin_question(question: str) -> bool:
    return bool(_PROFIT_MARGIN.search(question))


def profit_margin_unavailable() -> dict:
    return {
        "available": False,
        "reason": (
            "Cost, profit margin and markup are not stored on production lots, orders, "
            "invoices or anywhere else in the CRM, ERP, calls or knowledge base."
        ),
        "instruction": "Answer that profit margin is not available in the sources.",
    }


def latest_call(
    customer_id: str,
    call_type: str | None = None,
    outcome: str | None = None,
) -> dict:
    """Return the most recent call for a customer (sorted by date desc)."""
    params: dict = {"customer_id": customer_id}
    if call_type:
        params["type"] = call_type
    if outcome:
        params["outcome"] = outcome
    rows = aldente_client.paginate_all("calls", params)
    if not rows:
        return {"customer_id": customer_id, "call": None, "note": "No calls found for this customer."}
    rows.sort(key=lambda r: r.get("date", ""), reverse=True)
    call = rows[0]
    return {"customer_id": customer_id, "call": call, "total_matching": len(rows)}


_OPEN_STAGES = ("qualification", "negotiation")


def open_opportunity_summary(customer_id: str) -> dict:
    """Deterministic count + total value of a customer's OPEN opportunities.

    Open = stage qualification or negotiation. Fetches each stage separately,
    pages all rows, dedupes by opportunity id, and sums value_eur in Python so
    the model never does the arithmetic itself.
    """
    customer_id = customer_id.strip()
    seen: dict[str, dict] = {}
    for stage in _OPEN_STAGES:
        for r in aldente_client.paginate_all(
            "crm/opportunities", {"customer_id": customer_id, "stage": stage}
        ):
            oid = r.get("id")
            if oid is None or oid in seen:
                continue
            seen[oid] = r

    rows = list(seen.values())
    total = 0.0
    items = []
    for r in rows:
        v = r.get("value_eur")
        v = float(v) if isinstance(v, (int, float)) else 0.0
        total += v
        items.append({"id": r.get("id"), "stage": r.get("stage"), "value_eur": r.get("value_eur")})

    return {
        "customer_id": customer_id,
        "stages_included": list(_OPEN_STAGES),
        "count": len(rows),
        "value_eur_sum": round(total, 2),
        "opportunities": items,
    }


def _supplier_info_map() -> dict[str, dict]:
    """Build {supplier_id: {name, category}} from the suppliers list.

    The /erp/suppliers/{id} single-fetch path returns 404, so details must be
    resolved via the list endpoint instead.
    """
    out: dict[str, dict] = {}
    try:
        for s in aldente_client.paginate_all("erp/suppliers", {}):
            sid = s.get("id")
            if sid:
                out[sid] = {"name": s.get("name"), "category": s.get("category")}
    except aldente_client.ApiError:
        pass
    return out


def _inventory_row(sku: str) -> dict:
    """Exact-match inventory row for a SKU, or {} if not found."""
    sku = sku.strip().upper()
    try:
        rows = aldente_client.list_endpoint("erp/inventory", {"search": sku}, max_rows=5)["data"]
    except aldente_client.ApiError:
        return {}
    return next((r for r in rows if r.get("sku") == sku), {})


def _below_min_label(below_min: bool | None) -> str:
    if below_min is True:
        return "below_min=true"
    if below_min is False:
        return "below_min=false"
    return "below_min=unknown"


def sku_supply_chain(sku: str) -> dict:
    """SKU -> finished-good inventory -> BOM -> raw inventory -> supplier."""
    sku = sku.strip().upper()
    try:
        bom_data = aldente_client.raw_get("erp/bom", {"sku": sku}).get("data", [])
    except aldente_client.ApiError as exc:
        return {"sku": sku, "error": str(exc)}

    supplier_info = _supplier_info_map()
    fg_inv = _inventory_row(sku)
    finished_good_inventory = (
        {
            "sku": fg_inv.get("sku"),
            "description": fg_inv.get("description"),
            "type": fg_inv.get("type"),
            "on_hand": fg_inv.get("on_hand"),
            "unit": fg_inv.get("unit"),
            "min_stock": fg_inv.get("min_stock"),
            "below_min": fg_inv.get("below_min"),
            "location": fg_inv.get("location"),
        }
        if fg_inv
        else None
    )

    components: list[dict] = []
    answer_facts: list[str] = []
    if finished_good_inventory:
        fg = finished_good_inventory
        answer_facts.append(
            f"{sku} finished good: on_hand={fg.get('on_hand')} {fg.get('unit')}, "
            f"min_stock={fg.get('min_stock')}, {_below_min_label(fg.get('below_min'))}"
        )

    for entry in bom_data:
        for comp in entry.get("components", []):
            raw_sku = comp.get("raw_sku")
            if not raw_sku:
                continue
            inv = _inventory_row(raw_sku)
            sup_id = inv.get("supplier_id")
            sup = supplier_info.get(sup_id, {})
            comp_unit = comp.get("unit") or inv.get("unit")
            row = {
                "raw_sku": raw_sku,
                "description": comp.get("description") or inv.get("description"),
                "qty_per_carton": comp.get("qty_per_carton"),
                "unit": comp_unit,
                "inventory_type": inv.get("type"),
                "on_hand": inv.get("on_hand"),
                "min_stock": inv.get("min_stock"),
                "below_min": inv.get("below_min"),
                "inventory_unit": inv.get("unit"),
                "supplier_id": sup_id,
                "supplier_name": sup.get("name"),
                "supplier_category": sup.get("category"),
            }
            components.append(row)
            below = _below_min_label(inv.get("below_min"))
            sup_name = sup.get("name") or "unknown"
            sup_cat = sup.get("category")
            sup_part = f"supplier {sup_name} ({sup_id}"
            if sup_cat:
                sup_part += f", {sup_cat}"
            sup_part += ")"
            answer_facts.append(
                f"{sku} uses {raw_sku} ({row.get('description')}); "
                f"qty_per_carton={row.get('qty_per_carton')} {comp_unit}; "
                f"on_hand={inv.get('on_hand')} {inv.get('unit')}, min_stock={inv.get('min_stock')}, "
                f"{below}; {sup_part}"
            )

    semolina = next(
        (c for c in components if "sem" in (c.get("raw_sku") or "").lower()),
        components[0] if components else None,
    )
    return {
        "sku": sku,
        "product_name": bom_data[0].get("product_name") if bom_data else None,
        "finished_good_inventory": finished_good_inventory,
        "components": components,
        "primary_semolina": semolina,
        "answer_facts": answer_facts,
    }


def below_min_inventory(type_: str = "finished_good") -> dict:
    """Return all below-min inventory rows for a finished-good/raw-material type."""
    type_ = (type_ or "finished_good").strip()
    if type_ not in {"finished_good", "raw_material"}:
        type_ = "finished_good"
    rows = aldente_client.paginate_all(
        "erp/inventory", {"type": type_, "below_min": "true"}
    )
    items = [
        {
            "sku": r.get("sku"),
            "description": r.get("description"),
            "type": r.get("type"),
            "on_hand": r.get("on_hand"),
            "min_stock": r.get("min_stock"),
            "unit": r.get("unit"),
            "location": r.get("location"),
            "below_min": r.get("below_min"),
        }
        for r in rows
    ]
    return {
        "type": type_,
        "count": len(items),
        "items": items,
        "answer_facts": [
            f"{i['sku']}: {i['description']} - on_hand={i['on_hand']} {i['unit']}, "
            f"min_stock={i['min_stock']}, location={i['location']}"
            for i in items
        ],
    }


_LOT_ID = re.compile(r"\bLOT-\d{4}-\d{4}\b", re.IGNORECASE)
_BROKEN_PASTA = re.compile(r"broken\s+pasta|pasta\s+broken|broken\s+nests?", re.IGNORECASE)
_PHOTO = re.compile(r"\bphotos?\b|\bphoto\s+evidence\b", re.IGNORECASE)
_WINDOW_OK = re.compile(
    r"within.{0,40}(?:15[- ]?day|return\s+window)"
    r"|comfortably\s+inside"
    r"|well\s+within"
    r"|inside\s+that"
    r"|qualifies?\s+for\s+a?\s*return",
    re.IGNORECASE,
)
_EXPLICIT_QUALIFIES = re.compile(r"qualifies?\s+for\s+a?\s*return|does\s+qualify", re.IGNORECASE)
_EXCLUDED = re.compile(
    r"storage\s+damage|past\s+tmc|tampered\s+packaging|not\s+covered|does\s+not\s+qualify",
    re.IGNORECASE,
)


def _transcript_corpus(call_id: str, search_terms: list[str]) -> str:
    """Merge focused transcript excerpts (deduped by segment text)."""
    seen: set[str] = set()
    parts: list[str] = []
    for term in search_terms:
        term = term.strip()
        if not term:
            continue
        try:
            data = aldente_client.transcript(call_id, search=term, limit=15)
        except aldente_client.ApiError:
            continue
        for seg in data.get("segments", []):
            text = (seg.get("text") or "").strip()
            if text and text not in seen:
                seen.add(text)
                parts.append(text)
    return "\n".join(parts)


def complaint_return_qualification(call_id: str, search_term: str | None = None) -> dict:
    """Deterministic return-qualification check from call + transcript + KB policy.

    Combines call metadata, focused transcript excerpts, and returns/quality KB docs.
    Returns qualifies=true when defect, lot, photo, policy coverage, and timing are
    all supported by the call/transcript (no separate delivery lookup required).
    Returns qualifies='unknown' when evidence is incomplete — never false unless
    an exclusion is clearly stated.
    """
    call_id = call_id.strip()
    try:
        call = aldente_client.get_one(f"calls/{call_id}")
    except aldente_client.ApiError as exc:
        return {"call_id": call_id, "error": str(exc), "qualifies": "unknown"}

    lot = call.get("related_lot_id")
    search_terms = [search_term] if search_term else []
    if lot:
        search_terms.append(lot)
    for default in ("broken pasta", "photo", "within", "qualif"):
        if default not in search_terms:
            search_terms.append(default)

    transcript_text = _transcript_corpus(call_id, search_terms)
    call_text = " ".join(
        str(call.get(k, "")) for k in ("topic", "summary", "outcome")
    )
    combined_call = f"{call_text}\n{transcript_text}"

    policy_hits = kb.search("returns quality complaints broken pasta policy", k=3)
    policy_docs = [h["doc_id"] for h in policy_hits]
    policy_text = "\n".join(h.get("content", "") for h in policy_hits)

    lot_match = lot or (_LOT_ID.search(combined_call).group(0) if _LOT_ID.search(combined_call) else None)
    defect_broken_pasta = bool(_BROKEN_PASTA.search(combined_call))
    lot_present = bool(lot_match)
    photo_present = bool(_PHOTO.search(combined_call))
    policy_covers_broken_pasta = bool(
        _BROKEN_PASTA.search(policy_text)
        and re.search(r"covered|qualif", policy_text, re.IGNORECASE)
    )
    window_in_call = bool(_WINDOW_OK.search(combined_call))
    explicit_qualifies = bool(_EXPLICIT_QUALIFIES.search(combined_call))
    clearly_excluded = bool(_EXCLUDED.search(combined_call))

    reasoning_facts: list[str] = []
    if defect_broken_pasta:
        reasoning_facts.append("Broken pasta defect mentioned in call topic/summary/transcript.")
    else:
        reasoning_facts.append("Broken pasta defect not clearly found in call/transcript.")
    if lot_present:
        reasoning_facts.append(f"Lot number present: {lot_match}.")
    else:
        reasoning_facts.append("Lot number not found in call/transcript.")
    if photo_present:
        reasoning_facts.append("Photo evidence mentioned in call/transcript.")
    else:
        reasoning_facts.append("Photo evidence not clearly stated in call/transcript.")
    if policy_covers_broken_pasta:
        reasoning_facts.append("KB returns/quality policy lists broken pasta as a covered defect.")
    else:
        reasoning_facts.append("KB policy coverage for broken pasta not confirmed.")
    if window_in_call or explicit_qualifies:
        reasoning_facts.append(
            "Call/transcript confirms the complaint is within the return window "
            "(no separate delivery lookup required)."
        )
    elif not window_in_call:
        reasoning_facts.append("Return-window timing not confirmed in call/transcript.")

    if clearly_excluded:
        qualifies: bool | str = False
        reasoning_facts.append("Call/transcript or policy indicates an exclusion applies.")
    elif explicit_qualifies or (
        defect_broken_pasta
        and lot_present
        and photo_present
        and policy_covers_broken_pasta
        and window_in_call
    ):
        qualifies = True
        reasoning_facts.append("All qualification criteria met: Yes, the complaint qualifies for a return.")
    else:
        qualifies = "unknown"
        reasoning_facts.append("Insufficient evidence to confirm qualification decisively.")

    return {
        "call_id": call_id,
        "lot": lot_match,
        "qualifies": qualifies,
        "defect_broken_pasta": defect_broken_pasta,
        "lot_present": lot_present,
        "photo_present": photo_present,
        "policy_covers_broken_pasta": policy_covers_broken_pasta,
        "window_confirmed_in_call": window_in_call or explicit_qualifies,
        "reasoning_facts": reasoning_facts,
        "policy_docs": policy_docs,
        "call_topic": call.get("topic"),
        "call_summary": call.get("summary"),
    }


def customer_sales_brief(customer_id: str) -> dict:
    """Profile + open opps + recent orders + complaints — for deck / visit prep."""
    profile = aldente_client.get_one(f"crm/customers/{customer_id}")
    open_summary = open_opportunity_summary(customer_id)
    orders = aldente_client.list_endpoint(
        "crm/orders", {"customer_id": customer_id}, max_rows=5
    )
    prod = aldente_client.list_endpoint(
        "erp/production-orders", {"customer_id": customer_id}, max_rows=5
    )
    calls = aldente_client.list_endpoint("calls", {"customer_id": customer_id}, max_rows=10)
    complaints = [
        c for c in calls.get("data", [])
        if "complaint" in (c.get("topic") or "").lower() or c.get("outcome") == "complaint_open"
    ]
    return {
        "customer_id": customer_id,
        "profile": profile,
        "open_opportunities_count": open_summary.get("count"),
        "open_opportunities_value_eur": open_summary.get("value_eur_sum"),
        "recent_orders": orders.get("data", []),
        "production_orders": prod.get("data", []),
        "recent_calls": calls.get("data", []),
        "complaints": complaints,
    }

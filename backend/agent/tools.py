"""Tool schemas exposed to the model + dispatch to Python implementations."""

from __future__ import annotations

import json
from typing import Any

from . import aggregate, aldente_client, artifacts, helpers, kb

TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "search_kb",
            "description": (
                "Search the Al Dente knowledge base (product specs, returns/quality policies, "
                "2026 wholesale price list DOC-015, GDO capitolati). Pass DOC-### for exact fetch. "
                "Returns doc_id, title, score, snippet, match_reason, and full content."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search terms or DOC-015 / PAS-SPA-500 / 'returns policy broken pasta'."},
                    "k": {"type": "integer", "description": "Documents to return (default 5).", "default": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "call_api",
            "description": (
                "Call one Al Dente data endpoint with exact-match filters. Allowed: crm/customers, "
                "crm/opportunities, crm/orders, crm/invoices, calls, erp/production-orders, "
                "erp/inventory, erp/suppliers, erp/bom, erp/shipments. Use aggregate for counts/sums."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "params": {"type": "object", "additionalProperties": True},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "aggregate",
            "description": (
                "Page ALL matching rows and compute count/sum/avg in code. Filter values may be LISTS. "
                "Use text_match to scan call topic+summary. Use group_by_customer_field='channel' for channel group-bys."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "params": {"type": "object", "additionalProperties": True},
                    "op": {"type": "string", "enum": ["count", "sum", "avg"]},
                    "field": {"type": "string"},
                    "group_by": {"type": "string"},
                    "text_match": {"type": "string"},
                    "group_by_customer_field": {"type": "string"},
                },
                "required": ["path", "op"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_transcript",
            "description": "Extract call transcript segments by search term. Never download the full transcript.",
            "parameters": {
                "type": "object",
                "properties": {
                    "call_id": {"type": "string"},
                    "search": {"type": "string"},
                },
                "required": ["call_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "resolve_customer",
            "description": "Resolve customer name to CRM records (spacing/legal-suffix tolerant). Call before saying a customer does not exist.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complaint_return_qualification",
            "description": (
                "Deterministic check whether a call's quality complaint qualifies for a return "
                "under the KB returns/quality policy. Combines call metadata, focused transcript "
                "excerpts, and policy docs. Returns qualifies=true when criteria are met in the "
                "call/transcript (no separate delivery lookup needed). Use for 'does this complaint "
                "qualify for a return?' questions once you have the call_id."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "call_id": {"type": "string"},
                    "search_term": {
                        "type": "string",
                        "description": "Optional transcript search term (e.g. defect or lot id).",
                    },
                },
                "required": ["call_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "latest_call",
            "description": "Get the most recent call for a customer_id, optionally filtered by type/outcome.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string"},
                    "type": {"type": "string", "enum": ["sales", "support"]},
                    "outcome": {"type": "string"},
                },
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_opportunity_summary",
            "description": (
                "Deterministic count and total value (value_eur) of a customer's OPEN opportunities "
                "(stages qualification + negotiation), summed in code. ALWAYS use this for "
                "'how many open opportunities / what is their total value' questions instead of "
                "summing values yourself."
            ),
            "parameters": {
                "type": "object",
                "properties": {"customer_id": {"type": "string"}},
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sku_supply_chain",
            "description": (
                "Deterministic SKU -> BOM raw materials -> supplier -> inventory/below-min for each component. "
                "Use for 'which semolina does SKU X use' style questions."
            ),
            "parameters": {
                "type": "object",
                "properties": {"sku": {"type": "string"}},
                "required": ["sku"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "customer_sales_brief",
            "description": (
                "One-shot sales visit brief: customer profile, open opportunities total, recent orders, "
                "production orders, and complaint calls. Use before building HTML decks."
            ),
            "parameters": {
                "type": "object",
                "properties": {"customer_id": {"type": "string"}},
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "build_html_deck",
            "description": "Render inline HTML slide deck AFTER gathering real data. Becomes the final answer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "subtitle": {"type": "string"},
                    "slides": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "heading": {"type": "string"},
                                "body_html": {"type": "string", "description": "Use <ul><li>, <table>, <p> only."},
                            },
                            "required": ["heading", "body_html"],
                        },
                    },
                },
                "required": ["title", "slides"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_file_artifact",
            "description": (
                "Generate a downloadable PDF or XLSX file saved to /files/. Use when the user explicitly "
                "asks for pdf/xlsx/docx/pptx (pdf and xlsx supported). Populate with real fetched data only."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "format": {"type": "string", "enum": ["pdf", "xlsx"]},
                    "title": {"type": "string"},
                    "sections": {
                        "type": "array",
                        "description": "For PDF: [{heading, lines:[str]}]",
                        "items": {"type": "object"},
                    },
                    "sheets": {
                        "type": "array",
                        "description": "For XLSX: [{name, headers:[], rows:[[...]]}]",
                        "items": {"type": "object"},
                    },
                },
                "required": ["format", "title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "below_min_inventory_report",
            "description": (
                "Deterministically list or generate a PDF/XLSX report of inventory below minimum stock. "
                "Use for ERP questions like 'products below minimum stock' or 'generate a PDF/XLSX with products below minimum stock'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": ["finished_good", "raw_material"],
                        "description": "Inventory type. Use finished_good for products.",
                        "default": "finished_good",
                    },
                    "format": {
                        "type": "string",
                        "enum": ["text", "pdf", "xlsx"],
                        "description": "Use text for direct answers, pdf/xlsx for downloadable artifacts.",
                        "default": "text",
                    },
                    "title": {"type": "string"},
                },
            },
        },
    },
]


def _source_for_path(path: str) -> str:
    return aldente_client._norm_path(path)


def _kb_results(hits: list[dict]) -> list[dict]:
    return [
        {
            "doc_id": h["doc_id"],
            "title": h["title"],
            "score": h["score"],
            "snippet": h.get("snippet", ""),
            "match_reason": h.get("match_reason", "bm25"),
            "content": h["content"],
        }
        for h in hits
    ]


def dispatch(name: str, args: dict, sources: set[str]) -> Any:
    try:
        if name == "search_kb":
            query = args.get("query", "")
            k = int(args.get("k", 5) or 5)
            hits = kb.search(query, k)
            for h in hits:
                sources.add(h["doc_id"])
            if not hits:
                return {"results": [], "note": "No matching knowledge-base document."}
            return {"results": _kb_results(hits)}

        if name == "call_api":
            path = args.get("path", "")
            if not aldente_client.is_allowed(path):
                return {"error": f"Endpoint '{path}' is not allowed."}
            params = args.get("params") or {}
            segments = aldente_client._norm_path(path).split("/")
            is_single = len(segments) >= 2 and segments[-1] and any(c.isdigit() for c in segments[-1])
            sources.add(_source_for_path(path))
            if is_single and not params:
                return aldente_client.get_one(path)
            return aldente_client.list_endpoint(path, params)

        if name == "aggregate":
            path = args.get("path", "")
            if not aldente_client.is_allowed(path):
                return {"error": f"Endpoint '{path}' is not allowed."}
            sources.add(_source_for_path(path))
            gbcf = args.get("group_by_customer_field")
            if gbcf:
                sources.add("crm/customers")
            return aggregate.aggregate(
                path=path,
                params=args.get("params") or {},
                op=args.get("op", "count"),
                field=args.get("field"),
                group_by=args.get("group_by"),
                text_match=args.get("text_match"),
                group_by_customer_field=gbcf,
            )

        if name == "get_transcript":
            call_id = args.get("call_id", "")
            sources.add(f"calls/{call_id}/transcript")
            return aldente_client.transcript(call_id, search=args.get("search"))

        if name == "resolve_customer":
            sources.add("crm/customers")
            return aldente_client.resolve_customer(args.get("name", ""))

        if name == "complaint_return_qualification":
            call_id = args.get("call_id", "")
            sources.add(f"calls/{call_id}")
            sources.add(f"calls/{call_id}/transcript")
            result = helpers.complaint_return_qualification(
                call_id, search_term=args.get("search_term")
            )
            for doc_id in result.get("policy_docs") or []:
                sources.add(doc_id)
            return result

        if name == "latest_call":
            sources.add("calls")
            return helpers.latest_call(
                args.get("customer_id", ""),
                call_type=args.get("type"),
                outcome=args.get("outcome"),
            )

        if name == "open_opportunity_summary":
            sources.add("crm/opportunities")
            return helpers.open_opportunity_summary(args.get("customer_id", ""))

        if name == "sku_supply_chain":
            sku = args.get("sku", "")
            sources.update({"erp/bom", "erp/inventory", "erp/suppliers"})
            return helpers.sku_supply_chain(sku)

        if name == "customer_sales_brief":
            cid = args.get("customer_id", "")
            sources.update(
                {
                    f"crm/customers/{cid}",
                    "crm/opportunities",
                    "crm/orders",
                    "calls",
                    "erp/production-orders",
                }
            )
            return helpers.customer_sales_brief(cid)

        if name == "build_html_deck":
            html_out = artifacts.render_deck(
                title=args.get("title", "Briefing"),
                subtitle=args.get("subtitle", ""),
                slides=args.get("slides", []),
            )
            return {"html": html_out, "rendered": True, "kind": "html_deck"}

        if name == "generate_file_artifact":
            fmt = (args.get("format") or "pdf").lower()
            title = args.get("title", "Report")
            if fmt == "pdf":
                filename, _ = artifacts.generate_pdf(title, args.get("sections") or [])
            elif fmt == "xlsx":
                filename, _ = artifacts.generate_xlsx(title, args.get("sheets") or [])
            else:
                return {"error": f"Format '{fmt}' not supported yet. Use pdf or xlsx."}
            url = artifacts.artifact_url(filename)
            return {
                "artifact_url": url,
                "filename": filename,
                "format": fmt,
                "rendered": True,
                "kind": "file",
                "note": f"File saved. Tell the user to download: {url}",
            }

        if name == "below_min_inventory_report":
            inv_type = args.get("type") or "finished_good"
            fmt = (args.get("format") or "text").lower()
            title = args.get("title") or (
                "Products below minimum stock"
                if inv_type == "finished_good"
                else "Raw materials below minimum stock"
            )
            sources.add("erp/inventory")
            report = helpers.below_min_inventory(inv_type)
            items = report.get("items") or []
            if fmt == "pdf":
                lines = [
                    f"{r.get('sku')} - {r.get('description')}: on hand {r.get('on_hand')} "
                    f"{r.get('unit')} vs min {r.get('min_stock')} ({r.get('location')})"
                    for r in items
                ]
                filename, _ = artifacts.generate_pdf(title, [{"heading": title, "lines": lines}])
                url = artifacts.artifact_url(filename)
                return {
                    "artifact_url": url,
                    "filename": filename,
                    "format": "pdf",
                    "count": report.get("count"),
                    "rendered": True,
                    "kind": "file",
                    "note": f"File saved. Tell the user to download: {url}",
                }
            if fmt == "xlsx":
                rows = [
                    [
                        r.get("sku"),
                        r.get("description"),
                        r.get("on_hand"),
                        r.get("min_stock"),
                        r.get("unit"),
                        r.get("location"),
                    ]
                    for r in items
                ]
                filename, _ = artifacts.generate_xlsx(
                    title,
                    [
                        {
                            "name": "Below minimum",
                            "headers": ["SKU", "Description", "On hand", "Min stock", "Unit", "Location"],
                            "rows": rows,
                        }
                    ],
                )
                url = artifacts.artifact_url(filename)
                return {
                    "artifact_url": url,
                    "filename": filename,
                    "format": "xlsx",
                    "count": report.get("count"),
                    "rendered": True,
                    "kind": "file",
                    "note": f"File saved. Tell the user to download: {url}",
                }
            return report

        return {"error": f"Unknown tool '{name}'."}
    except aldente_client.ApiError as exc:
        return {"error": f"API error {exc.status}: {exc.detail}"}
    except Exception as exc:
        return {"error": f"tool '{name}' failed: {exc}"}


def to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)

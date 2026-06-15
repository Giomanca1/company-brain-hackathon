"""Knowledge-graph snapshot of Al Dente's network.

The snapshot is built OFFLINE (run `python graph_data.py`) and saved to
data/graph_snapshot.json, so GET /graph just loads a file - no live API calls,
no runtime efficiency cost, no latency impact on /ask.

Nodes: customers, products (finished goods), raw materials, suppliers.
Edges: customer -ordered-> product, product -uses-> raw_material,
       raw_material -supplied_by-> supplier.
"""

from __future__ import annotations

import json
from pathlib import Path

_SNAPSHOT = Path(__file__).resolve().parent / "data" / "graph_snapshot.json"


def load() -> dict:
    """Return the saved snapshot, or an empty graph if it hasn't been built."""
    if _SNAPSHOT.exists():
        return json.loads(_SNAPSHOT.read_text(encoding="utf-8"))
    return {"nodes": [], "edges": [], "note": "snapshot not built yet"}


def build() -> dict:
    """Fetch entities from the Al Dente APIs and assemble the graph snapshot."""
    from agent import aldente_client as c

    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    edge_seen: set[tuple] = set()

    def add_node(node_id: str, label: str, ntype: str, meta: dict | None = None):
        if node_id and node_id not in nodes:
            nodes[node_id] = {"id": node_id, "label": label, "type": ntype, "meta": meta or {}}

    def add_edge(src: str, dst: str, label: str):
        key = (src, dst, label)
        if src in nodes and dst in nodes and key not in edge_seen:
            edge_seen.add(key)
            edges.append({"source": src, "target": dst, "label": label})

    # Customers
    for cust in c.paginate_all("crm/customers", {}):
        add_node(cust["id"], cust.get("company_name", cust["id"]), "customer",
                 {"channel": cust.get("channel"), "city": cust.get("city"), "status": cust.get("status")})

    # Suppliers
    for sup in c.paginate_all("erp/suppliers", {}):
        add_node(sup["id"], sup.get("name", sup["id"]), "supplier",
                 {"category": sup.get("category"), "city": sup.get("city")})

    # Raw materials -> supplier
    for rm in c.paginate_all("erp/inventory", {"type": "raw_material"}):
        add_node(rm["sku"], rm.get("description", rm["sku"]), "raw_material",
                 {"below_min": rm.get("below_min"), "on_hand": rm.get("on_hand"), "unit": rm.get("unit")})
        if rm.get("supplier_id"):
            add_edge(rm["sku"], rm["supplier_id"], "supplied_by")

    # Finished goods (products)
    products = c.paginate_all("erp/inventory", {"type": "finished_good"})
    for p in products:
        add_node(p["sku"], p.get("description", p["sku"]), "product",
                 {"below_min": p.get("below_min"), "on_hand": p.get("on_hand"), "unit": p.get("unit")})

    # Product -> raw material (BOM)
    for p in products:
        try:
            bom = c.raw_get("erp/bom", {"sku": p["sku"]}).get("data", [])
        except c.ApiError:
            continue
        for entry in bom:
            for comp in entry.get("components", []):
                raw_sku = comp.get("raw_sku")
                if raw_sku:
                    add_node(raw_sku, comp.get("description", raw_sku), "raw_material", {})
                    add_edge(p["sku"], raw_sku, "uses")

    # Customer -> product (orders)
    for order in c.paginate_all("crm/orders", {}):
        cid = order.get("customer_id")
        for line in order.get("lines", []):
            sku = line.get("sku")
            if sku:
                add_node(sku, line.get("description", sku), "product", {})
                add_edge(cid, sku, "ordered")

    snapshot = {"nodes": list(nodes.values()), "edges": edges}
    _SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    _SNAPSHOT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return snapshot


if __name__ == "__main__":
    snap = build()
    types: dict[str, int] = {}
    for n in snap["nodes"]:
        types[n["type"]] = types.get(n["type"], 0) + 1
    print(f"Built snapshot: {len(snap['nodes'])} nodes {types}, {len(snap['edges'])} edges -> {_SNAPSHOT}")

# BUILD_CONTEXT - shared source of truth

> Every agent (core builder, frontend helper, reviewer) reads this BEFORE working and
> appends to the Status log AFTER working. Do not contradict locked decisions without
> updating this file. Read `AGENTS.md` (project spec) first - it is authoritative and
> the `/ask` contract is FROZEN.

## 1. Locked blueprints (contracts everything depends on)

### 1.1 POST /ask (FROZEN - do not change signature)
- Request: `{ "question": str }` (single field, no auth, Content-Type: application/json).
- Response (HTTP 200 always, even for "not available"):
  ```json
  {
    "answer": "natural language (may contain inline HTML/markdown)",
    "sources": ["crm/opportunities", "DOC-015"],
    "verticale": "crm | erp | calls | kb",
    "artifact_url": null
  }
  ```
- `sources`: endpoint paths used (e.g. `crm/customers`, `calls/CALL-58020/transcript`) and/or KB doc ids (`DOC-015`). Must reflect what the facts came from.
- `verticale`: the dominant source, derived AFTER answering from which tools were used.
- `artifact_url`: absolute URL under `{PUBLIC_BASE_URL}/files/...` ONLY for downloadable files; null otherwise.
- No streaming, no async/job pattern, full response within 30s.

### 1.2 GET /graph (ours, for the UI knowledge graph)
- Returns a cached snapshot, never hits the live APIs on request:
  ```json
  {
    "nodes": [{ "id": "CUST-0132", "label": "Primato Supermercati", "type": "customer", "meta": {} }],
    "edges": [{ "source": "PAS-SPA-500", "target": "RAW-SEM-003", "label": "uses" }]
  }
  ```
- Node `type`: `customer | product | raw_material | supplier`.
- Edge `label`: e.g. `ordered`, `uses` (BOM), `supplies`.
- Snapshot built offline into a JSON file and loaded at startup (keeps efficiency + latency safe).

### 1.3 UI contract (frontend helper)
- Single-page app served from `backend/static/`. Calls `POST /ask` directly (same origin, no CORS).
- Renders: the answer (may include inline HTML), `verticale` badge, clickable source chips.
- Conversation memory is CLIENT-SIDE ONLY: the UI rewrites follow-ups into standalone
  questions before calling `/ask` (the endpoint stays stateless).
- A graph view consumes `GET /graph` (vis-network or cytoscape via CDN, no build step).
- Frontend may build against MOCK responses matching the shapes above until the backend is ready.

## 2. Decisions log (do not re-litigate)
- Architecture: ONE smart tool-calling loop (cap ~5 steps). No separate up-front router guess.
- Build team: lean - core+data owned by lead; one parallel frontend helper; deep review at checkpoints.
- Honesty: verify-OR-broaden before refusing (see section 3). Inline artifacts only (downloadable files only if time remains).
- KB retrieval: load 35 docs WHOLE, BM25 over full text, return `DOC-###` as source. No embeddings for MVP.
- Arithmetic/pagination/entity-existence: done in Python, not the prompt.
- Demo highlight: multi-source chain (call complaint -> returns policy), chips show both sources.
- Small repeated-question cache (helps the automated self-test + efficiency), not for staging the demo.

## 3. Honesty rules (reviewer enforces BOTH directions)
1. Every stated fact MUST appear in fetched data. Never invent. Sources must match facts used.
2. Traps -> specific refusal ("there is no customer named X in the CRM"), never a generic "I don't know".
3. NO refusal without a failed lookup: must actually query + get empty before saying "not available".
4. `resolve_entity()`: normalize (case, spacing, S.p.A./S.r.l.) + `search=` before concluding absence.
   Handles variants like "GranMercato" vs "Gran Mercato".
5. Empty API result -> broaden-and-retry once (filters are exact/case-sensitive) before refusing.
6. Partial data -> answer the answerable part, flag only the missing piece.
7. Over-refusal of an answerable question is a BUG, weighted equal to a hallucination.

## 4. Module map (backend, planned)
- `backend/agent/config.py` - env loading.
- `backend/agent/llm.py` - OpenAI-compatible client; handles empty content / reasoning_content; retry+backoff; 200 fallback.
- `backend/agent/aldente_client.py` - httpx client, auth, get(), paginate_all(), transcript search, resolve_entity(), per-request cache.
- `backend/agent/kb.py` - load 35 whole docs, BM25 index, kb_search(query, k).
- `backend/agent/tools.py` - tool JSON schemas + dispatch.
- `backend/agent/aggregate.py` - deterministic count/sum/group-by.
- `backend/agent/loop.py` - smart tool-calling loop, source tracking, verticale labelling.
- `backend/agent/artifacts.py` - inline HTML deck (binary later).
- `backend/agent/prompts.py` - short system/grounding prompts (calibrated abstention + examples).
- `backend/graph_data.py` - build + load cached {nodes,edges} snapshot.
- `backend/eval/questions.jsonl` + `backend/eval/run_eval.py` - eval set (traps + answerable-but-tricky) + runner.
- `backend/main.py` - wire /ask -> loop, add GET /graph, serve UI. Keep /ask schema, /health, /files intact.

## 5. Status / handoff log (append newest at bottom)
- [lead] Initialized BUILD_CONTEXT.md. Next: Phase 0 env check (models, one API call, KB load, uv sync).
- [lead] Phase 0 DONE. `rank-bm25` installed. MODEL=`qwen3-coder-next` confirmed tool-calling. Mock API live.
  Real schemas: customer uses `company_name` (NOT `name`), `channel`, `city`, `status`, `contact{}`.
  Opportunity: `value_eur`, `stage`, `owner`, `expected_close`. Pagination envelope confirmed `{data, pagination{offset,limit,total}}`.
  Toolset chosen: search_kb, call_api(path,params), get_transcript, resolve_customer, aggregate(op,field,group_by over all pages).
- [lead] BACKEND CORE DONE (Phases 1-2, Checkpoint 1). agent/ package built: config, llm, aldente_client,
  kb, aggregate, tools, prompts, loop, artifacts. /ask wired in main.py. Verified against samples:
  Q1 4 open opps/740k (stable x3), Q2 PEN-500 below min 462, Q3 NordSpesa broken pasta LOT-2026-0658,
  Q4 36mo gluten, Q5 return qualifies, Q6 channel join GDO3.301M/dist1.931M/horeca3.04M, Q7+Q8 traps honest,
  Q10 RAW-SEM-003 Molino San Giorgio not below min, Q11 broken pasta = 9, Q12 8.07 DOC-015 authoritative.
  Q9 HTML deck via build_html_deck tool: grounded, polished (~25s latency - watch budget).
  Fixes made: stage='open' alias (qual+negotiation) for determinism; resolve_customer requires ALL
  query tokens (kills generic-word false positives like Bianchi->Primato); aggregate text_match for
  defect counting across topic+summary; group_by_customer_field for channel joins; stray tool-call sanitizer.
- [lead] GRAPH DONE: graph_data.py builds offline snapshot -> data/graph_snapshot.json (141 nodes:
  66 customer/40 product/20 raw_material/15 supplier, 713 edges). GET /graph loads the file (no live calls).
  Edge labels: customer-"ordered"->product, product-"uses"->raw_material, raw_material-"supplied_by"->supplier.
  Node fields: {id,label,type,meta{...}}. type in {customer,product,raw_material,supplier}.
- [lead] NEXT: delegating FRONTEND to a helper (see section 6). Lead continues with eval set + deploy.
- [lead] EVAL 15/15 PASS (0 false-refusals, avg 5.1s, max 26.8s). eval/questions.jsonl + eval/run_eval.py.
  Backend fixes: loop exits immediately after build_html_deck; policy-qualification prompt (don't over-hedge
  on missing shipment dates); eval false-refusal logic ignores partial-data + affirmative answers.
- [lead] FRONTEND owned by separate Cursor session — backend lead does NOT edit backend/static/.

## 6. Frontend helper brief (backend/static/ only)
Build a polished, conversational single-page UI in `backend/static/` (replace index.html; add css/js as
needed). Same-origin calls, no build step, CDN libs allowed.
- Chat: send {"question": ...} to POST /ask; render `answer` (MAY contain inline HTML like a slide deck -
  render it as HTML, not escaped text), a `verticale` badge, and clickable `sources` chips.
- Conversation memory is CLIENT-SIDE: keep the transcript in JS; for a follow-up, prepend a compact
  "Earlier in this conversation: Q/A ..." preamble to the question string before POSTing (no LLM in the UI).
- Knowledge graph view: fetch GET /graph and render an interactive graph (vis-network or cytoscape via CDN);
  color nodes by `type`, label edges, click a node to show its `meta` and neighbors. Make it look impressive.
- Do NOT modify backend/agent/* or main.py route logic. Endpoints are frozen: /ask, /graph, /health, /files.

# Company Brain

An AI assistant that answers company questions by routing across CRM, ERP, call transcripts, and an internal knowledge base. The app exposes a FastAPI backend, a simple web UI, a graph view, and artifact generation for report-style requests.

## Stack

- FastAPI backend
- Tool-calling LLM orchestration
- Retrieval over local markdown documents
- Static frontend for chat and graph views
- Railway-ready deployment config

## Run locally

```bash
cd backend
cp .env.example .env
uv sync
uv run uvicorn main:app --reload --port 8000
```

Open [http://localhost:8000](http://localhost:8000) for the app and [http://localhost:8000/docs](http://localhost:8000/docs) for the API docs.

## Project layout

```text
backend/
  agent/          Core agent loop, tools, retrieval, helpers
  data/kb/        Knowledge base documents
  eval/           Local evaluation harness
  static/         Chat UI, graph UI, and generated files
  main.py         FastAPI entrypoint
```

## Notes

- Environment variables live in `backend/.env` and are not committed.
- Generated files are served from `backend/static/files/`.
- Docker development files remain in the repo for local fallback usage.

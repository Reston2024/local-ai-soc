# AI-SOC-Brain — Project Conventions for Claude

## Environment
- Python: **3.12** via `.venv/` (`uv` managed) — NOT system Python 3.14
- Node.js: **24 LTS** (for `dashboard/`)
- Activate: `.venv\Scripts\activate` (PowerShell) or `source .venv/bin/activate` (Linux/macOS)
- Run Python: `uv run python`
- Run tests: `uv run pytest tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ tests/ai/ tests/sigma_smoke/ -q`

## Project Layout
```
backend/           FastAPI 0.170 application (Python 3.12)
  main.py          App factory: create_app()
  startup/         Composition root (stores -> workers -> collectors -> routers)
  core/            Config (pydantic-settings), auth, tls, rbac, totp_utils, logging, deps
  stores/          DuckDBStore (events.duckdb), DuckDBVectorStore (vectors.duckdb), SQLiteStore (graph.sqlite3)
  enforcement/     HITL enforcement policy gate (policy.py)
  models/          Pydantic models (NormalizedEvent, etc.)
  services/        Ollama HTTP client, agent tools/runner, MISP/TheHive/SpiderFoot clients, reranker
  api/             Route handlers (health, events, ingest, query, detect, graph, export, privacy, operators, etc.)
ingestion/         Event parsing and normalization pipeline
  parsers/         EVTX, JSON/NDJSON, CSV, osquery, firewall/Suricata parsers
  normalizer.py    Field normalization, severity mapping, prompt-injection scrubbing
  entity_extractor.py  Entity/edge extraction for graph
  loader.py        Batch ingest + DuckDBVectorStore embed coordinator
detections/        Sigma rule matching
  field_map.py     Sigma field -> DuckDB column mapping
  matcher.py       Custom parameterized DuckDB SQL backend for Sigma
correlation/       Event clustering (Union-Find + temporal window)
graph/             Graph schema constants and BFS traversal
prompts/           SHA-256-fingerprinted LLM prompt templates (analyst_qa, copilot, triage, threat_hunt, etc.)
dashboard/         Svelte 5 SPA (Vite 8, TypeScript 5.9, 21 views)
  src/lib/api.ts   Typed API client (sessionStorage token + Sign-In modal auth callback)
config/            .env.example and caddy/Caddyfile for Caddy 2.11 HTTPS proxy
scripts/           Python ops/migration CLIs (bootstrap_operator.py, rebuild_vectors.py) + PowerShell scripts
fixtures/          Test fixture data (NDJSON, EVTX samples)
tests/             pytest test suites (unit, security, scenarios, architecture, ai, sigma_smoke, integration)
data/              Runtime data (gitignored): events.duckdb, vectors.duckdb, graph.sqlite3
logs/              Runtime logs (gitignored)
```

## Key Conventions

### Python
- Imports: `from sigma.collection import SigmaCollection` (NOT `from pySigma`)
- DuckDB events: ALL writes via `store.execute_write(sql, params)` (write queue pattern); reads via `await store.fetch_all(sql)`
- Embedded vectors: use `DuckDBVectorStore` (`stores.vectors` / `backend/stores/vector_store.py`) directly — ChromaDB is removed; NEVER introduce LangChain wrappers
- Auth & TLS: named operators in SQLite (`bcrypt 5.1.0`, no `passlib`), dedicated `SIGNING_SECRET` for `?dl=` tokens, loopback-only `DEV_AUTH_BYPASS`, and fail-closed internal TLS via `backend/core/tls.py` (`resolve_tls_verify`)
- Async: use `asyncio.to_thread()` for all blocking I/O
- Settings: import `from backend.core.config import settings` (module-level singleton)

### TypeScript/Svelte
- Svelte 5 runes: `$state()`, `$derived()`, `$effect()` — NOT legacy stores
- API calls: use `src/lib/api.ts` typed client only (never hardcode tokens)
- Run `npm --prefix dashboard run check && npm --prefix dashboard run build` after dashboard edits

### Testing
- `pytest-asyncio` mode: `auto` (set in `pyproject.toml`)
- Architecture boundaries locked by `tests/architecture/test_boundaries.py` (`stores -> workers -> collectors -> routers`)

### Git
- Commit granularity: one logical change per commit
- Format: `type(scope): message` (`feat`, `fix`, `test`, `chore`, `docs`, `refactor`)

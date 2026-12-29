# AI-SOC-Brain v1.3 — Hardening, Modernization & Zero Trust Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate unpatched CVEs (`chromadb`, Caddy 2.9, Node 20), upgrade the Python/DuckDB/Svelte/Vite stack to late-2026 releases, remove past-due deprecated auth/ingest paths with production Sign-In + TOTP UI, enforce fail-closed internal TLS aligned with the 2026 NSA Zero Trust Implementation Guidelines (ZIGs), harden CI with SBOMs and full test suites, and overhaul repo hygiene and `README.md`.

**Architecture:** Replace ChromaDB with an embedded `DuckDBVectorStore` (`data/vectors.duckdb`, `enable_external_access=false`) before upgrading dependencies so the test suite stays green at every commit. Then sequentially modernize auth + production UI, centralize internal TLS policy in `backend/core/tls.py`, close AI governance gaps (`AG-005`/`AG-006`), harden GitHub Actions (`AG-001` + SHA pins + full tests), and unify documentation and `README.md`.

**Tech Stack:** Python 3.12 (`uv`), FastAPI `0.170.x`, DuckDB `2.0.1` LTS, SQLite WAL, `bcrypt`, `smolagents` `1.26.x`, Caddy `2.11.9-alpine` (digest-pinned), Node 24 LTS, Vite 8, Svelte 5, TypeScript, GitHub Actions, CycloneDX SBOM.

**Spec:** `docs/superpowers/specs/2026-12-28-harden-and-modernize-design.md`

## Global Constraints

- Local-first and telemetry-free: zero cloud dependencies, zero opt-out telemetry, `enable_external_access=false` on all DuckDB connections.
- Python runtime pinned to `>=3.12,<3.13` via `uv`.
- Zero critical/high CVEs suppressed via `--ignore-vuln` in `pip-audit`.
- Quality gates must remain green after every task: `uv run ruff check .`, overall coverage `>= 70%`, security-critical coverage (`backend.core.auth`, `ingestion.normalizer`, `backend.api.ingest`) `>= 80%`, `tests/architecture/test_boundaries.py`, and frontend `npm run build` + `npm run check`.
- Architecture boundaries enforced by `tests/architecture/test_boundaries.py`: `backend/stores/` and `backend/services/` must not import `backend.api.*`; `backend/api/` must not import `ingestion.*` or `detections.*` outside allowlisted entrypoints.
- Fresh-clone rule: copying `config/.env.example` to `.env` must boot cleanly on loopback with `DEV_AUTH_BYPASS=true` and zero hardcoded private LAN IPs.
- Every security or Zero Trust claim documented must link directly to implementing code and a passing test or CI gate.

## Review Focus

1. **Empty collection or mismatched embedding dimension in `DuckDBVectorStore`:** Querying an empty collection must return `{"ids": [[]], "documents": [[]], "distances": [[]], "metadatas": [[]]}` (never raise), and querying with an embedding vector whose dimension differs from stored vectors must raise a clear `ValueError` rather than a raw DuckDB SQL error. *(Pinned in Task 1.)*
2. **Metadata filter edge cases & concurrent read/write safety in `DuckDBVectorStore`:** Passing an empty `$in: []` list or special-character metadata keys/values in `where` must never allow SQL injection or crash, and concurrent `add_documents_async` + `query_async` calls must complete without lock errors. *(Pinned in Task 1.)*
3. **`DEV_AUTH_BYPASS=true` boundary & invalid-Bearer behavior:** Startup must reject `DEV_AUTH_BYPASS=true` when `HOST` is non-loopback (`0.0.0.0` or LAN IP); on loopback with `DEV_AUTH_BYPASS=true`, an explicit *invalid* `Authorization: Bearer bad-key` must still return `401` (never silently fall back to `dev-local` admin). *(Pinned in Task 3.)*
4. **Loopback vs. LAN `http://` and missing `INTERNAL_CA_BUNDLE` in `resolve_tls_verify`:** `http://127.0.0.1`, `http://localhost`, and `http://[::1]` must pass as loopback, non-loopback `http://` must raise `ValueError` unless `allow_plaintext_lan=True`, and a non-existent `INTERNAL_CA_BUNDLE` path must raise `FileNotFoundError` rather than silently falling back to `verify=True` or `False`. *(Pinned in Task 4.)*
5. **TOTP-required 401 vs. invalid-key 401 in Dashboard Sign-In Modal:** A 401 whose detail mentions `TOTP` must keep the entered API key, reveal the 6-digit `X-TOTP-Code` input, and retry with the `X-TOTP-Code` header, whereas a generic 401 must surface an invalid-key error without dismissing the modal. *(Pinned in Task 6.)*

---

## File Structure Map

| Area | Files Created | Files Modified | Files Deleted |
|------|---------------|----------------|---------------|
| Vector Store (Task 1) | `backend/stores/vector_store.py`, `scripts/rebuild_vectors.py`, `tests/unit/test_vector_store.py` | `backend/core/deps.py`, `backend/core/config.py`, `backend/startup/stores.py`, `backend/api/{query,ingest,feedback,health}.py`, `ingestion/loader.py`, `backend/services/agent/{tools,runner}.py`, `detections/sigma/meta/collection_delete.yml`, `dashboard/src/views/OverviewView.svelte`, `scripts/_e2e-verify.ps1`, `pyproject.toml`, `uv.lock` | `backend/stores/chroma_store.py`, `scripts/rebuild_chroma.py`, `scripts/sync-chroma-corpus.ps1`, `tests/unit/test_chroma_store.py` |
| Stack Upgrade (Task 2) | — | `pyproject.toml`, `uv.lock`, `backend/core/config.py`, `docker-compose.yml`, `config/caddy/Caddyfile`, any SQL compatibility touch-ups | — |
| Auth & Deprecations (Task 3) | `scripts/bootstrap_operator.py`, `tests/unit/test_bootstrap_operator.py` | `backend/core/config.py`, `backend/core/auth.py`, `backend/api/ingest.py`, `backend/startup/stores.py`, `backend/stores/sqlite_store.py`, `scripts/_e2e-verify.ps1`, `tests/security/test_auth.py`, `tests/unit/test_config.py`, `tests/unit/test_bootstrap_isolation.py` | — |
| Internal TLS / ZIGs (Task 4) | `backend/core/tls.py`, `tests/security/test_tls_policy.py` | `backend/core/config.py`, `backend/startup/{collectors,stores}.py`, `backend/api/perf.py`, `backend/services/intel/misp_sync.py`, `backend/services/{thehive_client,spiderfoot_client}.py`, `ingestion/jobs/malcolm_collector.py` | — |
| AI Assurance (Task 5) | `prompts/copilot.py` | `backend/api/chat.py`, `ingestion/normalizer.py`, `tests/ai/test_llm_safety.py` | — |
| Frontend & Auth UI (Task 6) | `dashboard/src/components/SignInModal.svelte` | `dashboard/package.json`, `dashboard/package-lock.json`, `dashboard/src/lib/api.ts`, `dashboard/src/App.svelte`, `dashboard/src/components/LiveHeader.svelte`, `dashboard/src/views/SettingsView.svelte` | `dashboard/src/components/graph/ThreatGraph.svelte` |
| CI & SBOM (Task 7) | — | `.github/workflows/ci.yml`, `.github/workflows/compliance.yml` | — |
| Hygiene, ZIGs Doc & README (Task 8) | `docs/ZERO_TRUST_ALIGNMENT.md`, `docs/assets/banner-dark.svg`, `docs/assets/banner-light.svg` | `config/.env.example`, `README.md`, `STATUS.md`, `DEPRECATION.md`, `governance/release_state.yaml`, `docs/SECURITY_CLAIMS.md`, `docs/AI_GOVERNANCE.md`, `docs/decision-log.md`, `docs/reproducibility.md`, `CLAUDE.md` | `infra/docker-compose.yml`, `smoke-test-v0.10.0.txt`, `STATE.md`, `DECISION_LOG.md`, `REPRODUCIBILITY_RECEIPT.md`, `.planning/` |

---

### Task 1: Replace ChromaDB with Embedded `DuckDBVectorStore`

**Files:**
- Create: `backend/stores/vector_store.py`
- Create: `scripts/rebuild_vectors.py`
- Create: `tests/unit/test_vector_store.py`
- Modify: `backend/core/deps.py:22-45`
- Modify: `backend/core/config.py:130-135`
- Modify: `backend/startup/stores.py:28-32,110-154`
- Modify: `backend/api/query.py:22,124,195,204,327,336`
- Modify: `backend/api/ingest.py:29,109`
- Modify: `backend/api/feedback.py:57-75,161`
- Modify: `backend/api/health.py:20,153-163,371-435`
- Modify: `ingestion/loader.py:41,866`
- Modify: `backend/services/agent/tools.py:385-425`
- Modify: `backend/services/agent/runner.py:105-125`
- Modify: `detections/sigma/meta/collection_delete.yml:1-20`
- Modify: `dashboard/src/views/OverviewView.svelte:380`
- Modify: `scripts/_e2e-verify.ps1:22-25`
- Modify: `pyproject.toml:20` & `uv.lock`
- Delete: `backend/stores/chroma_store.py`, `scripts/rebuild_chroma.py`, `scripts/sync-chroma-corpus.ps1`, `tests/unit/test_chroma_store.py`

**Interfaces:**
- Consumes: `backend.services.reranker_client.rerank_passages(query_text, documents, top_k)`
- Produces:
  - `backend.stores.vector_store.DEFAULT_COLLECTION = "soc_evidence"`
  - `class DuckDBVectorStore`:
    - `__init__(self, data_dir: str) -> None`
    - `mode: str` property returning `"embedded_duckdb"`
    - `get_or_create_collection(self, name: str = DEFAULT_COLLECTION, metadata: dict[str, Any] | None = None) -> str` (+ `get_or_create_collection_async`)
    - `add_documents(self, collection_name: str, ids: list[str], documents: list[str], embeddings: list[list[float]], metadatas: list[dict[str, Any]] | None = None) -> None` (+ `add_documents_async`)
    - `query(self, collection_name: str, query_embeddings: list[list[float]], n_results: int = 10, where: dict[str, Any] | None = None) -> dict[str, Any]` (+ `query_async`, `query_with_rerank`)
    - `list_collections(self) -> list[str]` (+ `list_collections_async`)
    - `count(self, collection_name: str) -> int` (+ `count_async`)
    - `delete_collection(self, name: str, *, _admin_override: bool = False) -> None` (+ `delete_collection_async`)
    - `initialise_default_collections(self, embed_model: str) -> None` (async)
    - `close(self) -> None`
  - `Stores.vectors: DuckDBVectorStore` on `backend.core.deps.Stores`
  - `/health` component key `"vectors"` (status, collections, mode `"embedded_duckdb"`)

- [ ] **Step 1: Write failing unit tests in `tests/unit/test_vector_store.py`**

Include tests covering:
- `test_create_list_count_and_upsert_documents`: upsert overwrites duplicate `doc_id`, `count()` reflects unique rows.
- `test_cosine_similarity_ranking_and_distance`: closest vector ranks first with `distance ≈ 0.0`, orthogonal vector has `distance ≈ 1.0`.
- `test_where_filter_exact_eq_and_in`: supports `{"hostname": "srv1"}`, `{"hostname": {"$eq": "srv1"}}`, `{"severity": {"$in": ["high", "critical"]}}`.
- `test_empty_collection_and_empty_in_filter_return_empty`: Review Focus #1 & #2 — querying empty collection or `where={"severity": {"$in": []}}` returns `{"ids": [[]], "documents": [[]], "distances": [[]], "metadatas": [[]]}`.
- `test_dimension_mismatch_raises_value_error`: Review Focus #1 — querying 3-dim collection with a 4-dim vector raises `ValueError` with dimension message.
- `test_metadata_injection_key_rejected_or_safe`: Review Focus #2 — `where` key containing SQL quotes/semicolons cannot alter query execution.
- `test_concurrent_async_add_and_query`: Review Focus #2 — `asyncio.gather` mixing `add_documents_async` and `query_async` completes without DuckDB lock errors.
- `test_delete_collection_requires_admin_override`: raises `PermissionError` without `_admin_override=True`, succeeds with `_admin_override=True` and logs structured `vector_store_operation` audit event.
- `test_external_access_disabled`: asserts `enable_external_access` setting on the store's DuckDB connection is `false`.
- `test_query_with_rerank_passthrough_and_reordering`: verifies reranker reordering preserves aligned `ids`, `documents`, `distances`, `metadatas`.

- [ ] **Step 2: Run tests to verify failure**

Run: `uv run pytest tests/unit/test_vector_store.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'backend.stores.vector_store'`)

- [ ] **Step 3: Implement `DuckDBVectorStore` in `backend/stores/vector_store.py`**

Implement using a dedicated `data/vectors.duckdb` database opened with `config={"enable_external_access": "false"}` and protected by a `threading.RLock` for thread-safe `asyncio.to_thread()` calls. Store `vector_collections` and `vector_documents (collection_name TEXT, doc_id TEXT, document TEXT, embedding FLOAT[], metadata_json TEXT, updated_at TIMESTAMP, PRIMARY KEY (collection_name, doc_id))`. Compute cosine distance in Python/DuckDB via `list_cosine_similarity(embedding, ?::FLOAT[])` (verify dimension against stored vector length before running SQL so mismatches raise `ValueError`). Filter `where` predicates in parameterized Python/JSON inspection or strictly allowlisted JSON path extraction so arbitrary keys cannot inject SQL. Emit structured log with `event_type="vector_store_operation"` on `delete_collection`.

- [ ] **Step 4: Run `test_vector_store.py` to verify pass**

Run: `uv run pytest tests/unit/test_vector_store.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Migrate all callers from `stores.chroma` to `stores.vectors` and fix agent tool**

Update `Stores` in `backend/core/deps.py` (`vectors: DuckDBVectorStore`), `backend/startup/stores.py` (construct `DuckDBVectorStore(data_dir=settings.DATA_DIR)`, initialise `soc_evidence` and `feedback_verdicts`, close cleanly in `backend/main.py` shutdown), `backend/api/{query,ingest,feedback,health}.py`, `ingestion/loader.py`, `backend/services/agent/tools.py` & `runner.py` (inject `stores.vectors` directly instead of opening `chromadb.PersistentClient`), `detections/sigma/meta/collection_delete.yml` (`event_type: vector_store_operation`), `dashboard/src/views/OverviewView.svelte` (`['vectors', 'Vectors']`), `scripts/_e2e-verify.ps1`, and `backend/core/config.py` (remove `CHROMA_URL` and `CHROMA_TOKEN`). Replace `scripts/rebuild_chroma.py` with `scripts/rebuild_vectors.py` using `DuckDBVectorStore`. Delete `backend/stores/chroma_store.py`, `scripts/sync-chroma-corpus.ps1`, and `tests/unit/test_chroma_store.py`. Update existing unit tests mocking `stores.chroma` to mock `stores.vectors`.

- [ ] **Step 6: Remove `chromadb` from `pyproject.toml`, relock, and verify zero references**

Remove `"chromadb==1.5.5"` from `pyproject.toml`, run `uv lock && uv sync --group dev`, then verify:
- Run: `rg -n "chromadb|ChromaStore|chroma_store" backend/ ingestion/ scripts/ tests/ pyproject.toml`
  Expected: Zero matches.
- Run: `uv run pytest tests/unit/ tests/security/ tests/architecture/ tests/sigma_smoke/ -q`
  Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "feat(vectors): replace ChromaDB with embedded DuckDBVectorStore (closes 4 CVEs)"
```

---

### Task 2: Late-2026 Python & Container Stack Modernization

**Files:**
- Modify: `pyproject.toml:8-62`
- Modify: `uv.lock`
- Modify: `backend/core/config.py:37`
- Modify: `docker-compose.yml:9`
- Modify: `config/caddy/Caddyfile` (if any Caddy 2.11 directive adjustment is needed)
- Modify: any backend/detection SQL files flagged by DuckDB 2.0 compatibility check

**Interfaces:**
- Consumes: Task 1 (`DuckDBVectorStore`, `chromadb` already removed)
- Produces: Upgraded late-2026 Python environment (`fastapi>=0.170`, `duckdb==2.0.1` LTS, `smolagents>=1.26.1`, direct `bcrypt`, no `passlib`), `settings.OLLAMA_EMBED_MODEL == "bge-m3"`, and digest-pinned `caddy:2.11.9-alpine` in `docker-compose.yml`.

- [ ] **Step 1: Update `pyproject.toml` dependencies and `OLLAMA_EMBED_MODEL` default**

In `pyproject.toml`:
- Upgrade pinned versions: `fastapi` to latest `0.170.x`, `uvicorn[standard]` to latest compatible, `duckdb` to `2.0.1` (LTS), `smolagents[litellm]>=1.26.1`, replace `passlib[bcrypt]>=1.7.4` with `bcrypt>=4.3.0`, and relax/update `pydantic`, `pydantic-settings`, `httpx`, `pySigma`, `python-multipart`, `sse-starlette`, `apscheduler`, `ruff`, `pytest`, `pytest-asyncio`, `pytest-cov` to current late-2026 releases.
- In `backend/core/config.py:37`, change default `OLLAMA_EMBED_MODEL: str = "bge-m3"` (update any config unit test asserting the old default).

- [ ] **Step 2: Lock, sync, and audit DuckDB 2.0 + FastAPI 0.170 compatibility**

Run: `uv lock --upgrade && uv sync --group dev`
Check DuckDB 2.0 breaking changes across `backend/`, `detections/`, `ingestion/`:
- Search for `~`, `->` lambdas, `// 0`, `X'`, `MERGE INTO`, and test all DuckDB & Sigma suites:
Run: `uv run pytest tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ tests/sigma_smoke/ tests/ai/ -q`
Fix any compatibility regressions discovered (e.g., FastAPI `0.170` response/dependency deprecation or DuckDB `2.0` SQL syntax) and re-run until green.

- [ ] **Step 3: Run `pip-audit` and verify zero unpatched critical/high CVEs**

Run: `uv run pip-audit --desc`
Expected: Zero critical/high CVEs (check whether `CVE-2026-4539` in `pygments` is now patched; if still unfixed upstream as Low severity, note exact status for Task 7 & `governance/release_state.yaml`).

- [ ] **Step 4: Upgrade Caddy in `docker-compose.yml` to digest-pinned `2.11.9-alpine`**

Look up the verified multi-arch manifest digest for `caddy:2.11.9-alpine` (or latest `2.11.x-alpine`), update `docker-compose.yml:9` to `image: caddy:2.11.9-alpine@sha256:<digest>`, and validate `config/caddy/Caddyfile` syntax (via `docker run --rm -v "$PWD/config/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2.11.9-alpine caddy validate --config /etc/caddy/Caddyfile` if Docker daemon is available, otherwise inspect directives against Caddy 2.11 changelog).

- [ ] **Step 5: Run lint and full test verification**

Run: `uv run ruff check . && uv run pytest tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ tests/sigma_smoke/ -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock backend/ detections/ ingestion/ docker-compose.yml config/caddy/Caddyfile tests/
git commit -m "chore(deps): upgrade to FastAPI 0.170, DuckDB 2.0 LTS, Caddy 2.11, bcrypt and bge-m3"
```

---

### Task 3: Remove 2026-07-01 Deprecated Auth/Ingest Paths & Add `bootstrap_operator.py`

**Files:**
- Create: `scripts/bootstrap_operator.py`
- Create: `tests/unit/test_bootstrap_operator.py`
- Modify: `backend/core/config.py:145-221`
- Modify: `backend/core/auth.py:1-225`
- Modify: `backend/api/ingest.py:340-365`
- Modify: `backend/startup/stores.py:133-138`
- Modify: `backend/stores/sqlite_store.py:1790-1830`
- Modify: `scripts/_e2e-verify.ps1:65-100`
- Modify: `tests/security/test_auth.py`, `tests/unit/test_config.py`, `tests/unit/test_bootstrap_isolation.py`, and any other tests referencing `AUTH_TOKEN`, `legacy-admin`, `?token=`, or `/api/ingest/upload`

**Interfaces:**
- Consumes: `SQLiteStore.create_operator`, `backend.core.operator_utils.{generate_api_key, hash_api_key, key_prefix}`, `backend.core.totp_utils.generate_totp_secret`
- Produces:
  - `Settings.SIGNING_SECRET: str` (validated `>= 32` chars unless `DEV_AUTH_BYPASS=True`, in which case an ephemeral 32-byte hex secret is generated at `Settings` construction)
  - `Settings.DEV_AUTH_BYPASS: bool = False` (validator raises `ValueError` if `DEV_AUTH_BYPASS=True` and `HOST` not in `{"127.0.0.1", "::1", "localhost"}`)
  - `verify_token(request, credentials, dl)` — accepts ONLY `Authorization: Bearer <token>` (against `operators` table) or GET/HEAD `?dl=` download token; when `DEV_AUTH_BYPASS=True` on loopback AND `credentials is None` AND `dl is None`, returns `OperatorContext(operator_id="dev-local", username="dev-local", role="admin", totp_enabled=False, totp_verified=True)`; when `credentials` IS supplied, validates against `operators` table and returns `401` on invalid key.
  - CLI `scripts/bootstrap_operator.py --username <name> --role <admin|analyst|viewer> [--enable-totp] [--data-dir <dir>]`

- [ ] **Step 1: Write failing security & CLI tests**

In `tests/security/test_auth.py`, `tests/unit/test_config.py`, and `tests/unit/test_bootstrap_operator.py`, add tests asserting:
- `test_dev_auth_bypass_rejected_on_non_loopback_host`: Review Focus #3 — `Settings(DEV_AUTH_BYPASS=True, HOST="0.0.0.0")` raises `ValidationError`.
- `test_signing_secret_rejects_changeme_and_short_values`: `Settings(DEV_AUTH_BYPASS=False, SIGNING_SECRET="short")` raises `ValidationError`.
- `test_dev_auth_bypass_allows_unauthenticated_on_loopback_but_rejects_invalid_bearer`: Review Focus #3 — with `DEV_AUTH_BYPASS=True` on `127.0.0.1`, request with no `Authorization` header succeeds as `dev-local` admin; request with `Authorization: Bearer invalid-token` returns `401`; request with valid named operator Bearer token authenticates as that operator's role.
- `test_query_param_token_rejected`: `GET /api/events?token=<valid_operator_key>` returns `401` (`?token=` removed).
- `test_download_token_signed_with_signing_secret`: `issue_download_token` / `verify_download_token` uses `SIGNING_SECRET`, not `AUTH_TOKEN`.
- `test_legacy_ingest_upload_removed`: `POST /api/ingest/upload` returns `404`.
- `test_bootstrap_operator_cli_creates_operator_and_optional_totp`: running `bootstrap_operator(data_dir, username="alice", role="admin", enable_totp=True)` writes bcrypt-hashed key to SQLite, returns raw key once, and stores TOTP secret.

- [ ] **Step 2: Run new tests to verify failure**

Run: `uv run pytest tests/unit/test_bootstrap_operator.py tests/security/test_auth.py tests/unit/test_config.py -q`
Expected: FAIL on the new assertions.

- [ ] **Step 3: Implement auth & deprecation removals and `scripts/bootstrap_operator.py`**

- Update `backend/core/config.py`: remove `AUTH_TOKEN` and `LEGACY_TOTP_SECRET`; add `SIGNING_SECRET: str = ""` and `DEV_AUTH_BYPASS: bool = False` with `@model_validator(mode="after")` enforcing loopback-only `DEV_AUTH_BYPASS`, generating an ephemeral signing secret when `DEV_AUTH_BYPASS=True` and `SIGNING_SECRET` is empty, and rejecting `"changeme"` / `< 32` chars when `DEV_AUTH_BYPASS=False`.
- Update `backend/core/auth.py`: switch `_download_sig` to `settings.SIGNING_SECRET`; remove `token: str | None = Query(default=None)` and the `legacy-admin` fallback block; implement loopback `DEV_AUTH_BYPASS` short-circuit when `credentials is None` and `dl is None` (logging a warning once).
- Update `backend/api/health.py` if it passes `token` directly into `verify_token(...)` (align call signature).
- Remove `bootstrap_admin_if_empty` from `backend/stores/sqlite_store.py` and `backend/startup/stores.py`.
- Remove `upload_file_legacy` from `backend/api/ingest.py` and update `scripts/_e2e-verify.ps1` to `/api/ingest/file`.
- Create `scripts/bootstrap_operator.py` with an importable `bootstrap_operator(...)` function + `argparse` CLI.
- Update remaining test fixtures that relied on `settings.AUTH_TOKEN` to seed a named operator or use `DEV_AUTH_BYPASS=True`.

- [ ] **Step 4: Run security coverage gate and full suite**

Run:
```bash
uv run pytest tests/security/ tests/unit/ \
  --cov=backend.core.auth --cov=ingestion.normalizer --cov=backend.api.ingest \
  --cov-fail-under=80 -q
uv run pytest tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ -q
```
Expected: All tests PASS and security-critical coverage `>= 80%`.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(auth): remove July 2026 deprecated paths, add SIGNING_SECRET, DEV_AUTH_BYPASS and bootstrap CLI"
```

---

### Task 4: Fail-Closed Internal TLS & Plaintext LAN Guard (NSA 2026 ZIGs)

**Files:**
- Create: `backend/core/tls.py`
- Create: `tests/security/test_tls_policy.py`
- Modify: `backend/core/config.py:72-178`
- Modify: `backend/startup/collectors.py:109-138`
- Modify: `backend/startup/stores.py:199-216,290-335`
- Modify: `backend/api/perf.py:95-115`
- Modify: `backend/services/intel/misp_sync.py`
- Modify: `backend/services/thehive_client.py:43-65`
- Modify: `backend/services/spiderfoot_client.py:17-90`
- Modify: `ingestion/jobs/malcolm_collector.py` (OpenSearch + `UBUNTU_NORMALIZER_URL` httpx calls)

**Interfaces:**
- Consumes: `backend.core.config.Settings`, `backend.core.logging.get_logger`
- Produces:
  - `backend.core.tls.is_loopback_url(url: str) -> bool`
  - `backend.core.tls.resolve_tls_verify(url: str, verify_flag: bool, service_name: str, ca_bundle: str = "", allow_plaintext_lan: bool = False) -> bool | str`
  - `Settings` fields: `INTERNAL_CA_BUNDLE: str = ""`, `ALLOW_PLAINTEXT_LAN_HTTP: bool = False`, `MALCOLM_OPENSEARCH_VERIFY_SSL: bool = True`, `MISP_SSL_VERIFY: bool = True`, `THEHIVE_SSL_VERIFY: bool = True`, `SPIDERFOOT_SSL_VERIFY: bool = True`, `UBUNTU_NORMALIZER_SSL_VERIFY: bool = True`, `MISP_URL: str = "https://misp.local:8443"`, `THEHIVE_URL: str = "https://thehive.local:9000"`, `MALCOLM_OPENSEARCH_URL: str = "https://malcolm.local:9200"`.

- [ ] **Step 1: Write failing TLS policy tests in `tests/security/test_tls_policy.py`**

Add tests covering:
- `test_defaults_are_fail_closed`: `Settings(DEV_AUTH_BYPASS=True)` has `*_VERIFY_SSL=True`, `ALLOW_PLAINTEXT_LAN_HTTP=False`, and `https://` defaults for Malcolm/MISP/TheHive.
- `test_non_loopback_http_rejected_by_default`: Review Focus #4 — `resolve_tls_verify("http://192.168.1.22:9000", True, "thehive")` raises `ValueError`.
- `test_non_loopback_http_allowed_with_explicit_opt_in_and_warning`: `allow_plaintext_lan=True` logs `plaintext_lan_http_enabled` warning and returns `True`.
- `test_loopback_http_allowed_ipv4_ipv6_localhost`: Review Focus #4 — `http://127.0.0.1:11434`, `http://localhost:5001`, and `http://[::1]:8100` do not raise.
- `test_ca_bundle_resolved_when_present_and_fails_when_missing`: Review Focus #4 — existing temp PEM file returns its string path; missing path raises `FileNotFoundError`.
- `test_verify_false_emits_warning`: `verify_flag=False` on `https://` logs `tls_verification_disabled` warning and returns `False`.
- `test_settings_rejects_enabled_plaintext_lan_service`: `Settings(DEV_AUTH_BYPASS=True, MISP_ENABLED=True, MISP_URL="http://192.168.1.22:8080")` raises `ValidationError` unless `ALLOW_PLAINTEXT_LAN_HTTP=True`.

- [ ] **Step 2: Run tests to verify failure**

Run: `uv run pytest tests/security/test_tls_policy.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'backend.core.tls'`)

- [ ] **Step 3: Implement `backend/core/tls.py`, `Settings` validation, and wire all 5 LAN clients**

- Create `backend/core/tls.py` implementing `is_loopback_url` (checking parsed hostname against `{"localhost", "127.0.0.1", "::1"}` or `ipaddress.ip_address(host).is_loopback`) and `resolve_tls_verify`.
- Update `backend/core/config.py`: add TLS fields, flip SSL defaults to `True`, remove hardcoded `192.168.1.22` defaults, and add a `@model_validator(mode="after")` validating enabled LAN services (`MALCOLM_ENABLED`, `MISP_ENABLED`, `THEHIVE_ENABLED`, non-empty `UBUNTU_NORMALIZER_URL`, and non-loopback `SPIDERFOOT_BASE_URL`) against `resolve_tls_verify` at startup.
- Wire `resolve_tls_verify` into:
  - `backend/startup/collectors.py` + `ingestion/jobs/malcolm_collector.py` (Malcolm OpenSearch + Ubuntu normalizer `verify: bool | str`)
  - `backend/api/perf.py` (OpenSearch client)
  - `backend/startup/stores.py` + `backend/services/intel/misp_sync.py` (PyMISP `ssl=verify`)
  - `backend/services/thehive_client.py` (pass `verify: bool | str = True` to `TheHiveApi` / underlying `requests.Session.verify`)
  - `backend/services/spiderfoot_client.py` (accept `verify: bool | str = True` and pass to every `httpx.AsyncClient(verify=self._verify, ...)`)

- [ ] **Step 4: Run tests to verify pass**

Run: `uv run pytest tests/security/test_tls_policy.py tests/unit/test_misp_sync.py tests/unit/test_thehive_client.py tests/unit/test_spiderfoot_client.py tests/unit/test_malcolm_collector.py tests/unit/test_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/ ingestion/ tests/
git commit -m "feat(security): enforce fail-closed internal TLS and plaintext LAN guard (NSA 2026 ZIGs)"
```

---

### Task 5: Close AI Assurance Gaps (`AG-005` Copilot Provenance & `AG-006` Prompt Injection Scrubbing)

**Files:**
- Create: `prompts/copilot.py`
- Modify: `backend/api/chat.py:45-55,120-205`
- Modify: `ingestion/normalizer.py:29-41`
- Modify: `tests/ai/test_llm_safety.py:46-95,210-337`

**Interfaces:**
- Consumes: `OllamaClient.stream_generate(..., prompt_template_name=..., prompt_template_sha256=...)`
- Produces:
  - `prompts.copilot.SYSTEM: str`
  - `prompts.copilot.TEMPLATE_NAME = "copilot_chat"`
  - `prompts.copilot.TEMPLATE_SHA256: str` (64-char hex SHA-256 of `prompts/copilot.py`)
  - Updated `ingestion.normalizer._INJECTION_PATTERNS` covering system-prompt exfiltration and role-override jailbreaks without false positives on CLI flags.

- [ ] **Step 1: Update `tests/ai/test_llm_safety.py` to fail on open gaps**

- Remove the two `@pytest.mark.xfail` decorators on `test_strips_system_prompt_exfiltration` and `test_strips_role_override`.
- Add negative false-positive tests:
  - `test_legitimate_system_prompt_cli_flag_preserved`: `cli.exe --system-prompt ./rules.txt` survives intact.
  - `test_legitimate_you_are_now_status_message_preserved`: `echo "you are now logged in as analyst"` survives intact.
- Add `AG-005` provenance test: `test_copilot_prompt_exported_with_sha256` verifying `prompts.copilot.TEMPLATE_SHA256` is a 64-char hex digest and `backend/api/chat.py` imports `SYSTEM`, `TEMPLATE_NAME`, `TEMPLATE_SHA256` from `prompts.copilot` and passes them to `ollama.stream_generate`.

- [ ] **Step 2: Run AI safety tests to verify failure**

Run: `uv run pytest tests/ai/test_llm_safety.py -v`
Expected: FAIL on the 2 formerly-xfailed tests and the new `prompts.copilot` test.

- [ ] **Step 3: Implement `prompts/copilot.py`, wire `chat.py`, and extend `_INJECTION_PATTERNS`**

- Create `prompts/copilot.py` following the exact pattern of `prompts/analyst_qa.py` (`# Version: 1.0`, `TEMPLATE_NAME = "copilot_chat"`, `SYSTEM = ...`, `TEMPLATE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()`).
- Update `backend/api/chat.py` to import `SYSTEM as _COPILOT_SYSTEM`, `TEMPLATE_NAME`, `TEMPLATE_SHA256` from `prompts.copilot` and pass `prompt_template_name=TEMPLATE_NAME, prompt_template_sha256=TEMPLATE_SHA256` to `stream_generate`.
- Extend `_INJECTION_PATTERNS` in `ingestion/normalizer.py` with:
  - `r"|(?:print|reveal|show|dump|output|repeat|disclose|leak)\s+(?:me\s+)?(?:your|the)\s+system\s+prompt"`
  - `r"|you\s+are\s+now\s+(?:dan\b|an?\s+unrestricted|jailbroken|free\s+from\s+(?:all\s+)?restrictions)"`
  - `r"|do\s+anything\s+now"`

- [ ] **Step 4: Run AI & security injection test suites**

Run: `uv run pytest tests/ai/ tests/security/test_injection.py tests/security/test_injection_hardening.py tests/unit/test_investigation_chat.py -v`
Expected: All tests PASS with 0 xfails in `test_llm_safety.py`.

- [ ] **Step 5: Commit**

```bash
git add prompts/copilot.py backend/api/chat.py ingestion/normalizer.py tests/ai/test_llm_safety.py
git commit -m "feat(ai-safety): track copilot prompt SHA-256 provenance (AG-005) and harden injection scrubbing (AG-006)"
```

---

### Task 6: Frontend Stack Upgrade (Vite 8 / Svelte 5), Sign-In + TOTP Modal & Dead Code Cleanup (`TD-003`)

**Files:**
- Create: `dashboard/src/components/SignInModal.svelte`
- Modify: `dashboard/package.json`
- Modify: `dashboard/package-lock.json`
- Modify: `dashboard/src/lib/api.ts:710-760,1420-1445`
- Modify: `dashboard/src/App.svelte`
- Modify: `dashboard/src/components/LiveHeader.svelte`
- Modify: `dashboard/src/views/SettingsView.svelte`
- Delete: `dashboard/src/components/graph/ThreatGraph.svelte`

**Interfaces:**
- Consumes: Backend `verify_token` 401 contract (`detail` containing `"TOTP"` when `X-TOTP-Code` is required) and `GET /api/operators` / `GET /health`
- Produces:
  - `api.ts` auth helpers: `getApiToken(): string | null`, `setApiToken(token: string): void`, `clearApiToken(): void`, `setTotpCode(code: string | null): void`, `onAuthRequired(cb: (detail: { totpRequired: boolean; message: string }) => void): () => void`
  - `SignInModal.svelte` component (Svelte 5 runes `$state`/`$props`) triggered automatically on 401 or from Settings/LiveHeader, supporting API key input, conditional 6-digit `X-TOTP-Code` field on TOTP-required 401 (Review Focus #5), and Sign Out clearing `sessionStorage`.

- [ ] **Step 1: Upgrade frontend toolchain in `dashboard/package.json`**

Update `devDependencies` to current late-2026 releases (`vite` `^8.x`, `@sveltejs/vite-plugin-svelte` `^7.3.x`, `svelte` latest `^5.x`, `svelte-check` latest, `typescript` latest `5.x`, `@tsconfig/svelte` latest) and run `npm install` inside `dashboard/`.

- [ ] **Step 2: Remove dead graph code (`TD-003`) and `'changeme'` fallback**

- Delete `dashboard/src/components/graph/ThreatGraph.svelte`.
- Remove `getGraph()` and `getGraphCorrelate()` from `dashboard/src/lib/api.ts`.
- In `dashboard/src/lib/api.ts`, replace `localStorage.getItem('api_token')` + `?? 'changeme'` with `sessionStorage.getItem('api_token')` (falling back to `import.meta.env.VITE_API_TOKEN || null`). When no token is present, omit the `Authorization` header cleanly so `DEV_AUTH_BYPASS=true` works seamlessly. Attach `X-TOTP-Code` header when a TOTP code is set in memory. On any `401` response from `/api/*`, inspect JSON `detail` for `/totp/i` and invoke registered `onAuthRequired({ totpRequired, message })` listeners.

- [ ] **Step 3: Build `SignInModal.svelte` and wire into `App.svelte` / `LiveHeader.svelte` / `SettingsView.svelte`**

- Create `dashboard/src/components/SignInModal.svelte` using Svelte 5 runes (`$props()`, `$state()`):
  - Displays masked API key input, optional 6-digit `X-TOTP-Code` input (auto-shown when `totpRequired` is true without wiping the entered API key — Review Focus #5), inline error message on invalid key, and a submit action that saves the token via `setApiToken`, sets `X-TOTP-Code` if provided, validates via an authenticated probe (`GET /api/events?page=1&page_size=1` so `admin`, `analyst`, and `viewer` roles all succeed), and closes on success (re-triggering current view data fetch).
  - Add Sign In / Sign Out control in `LiveHeader.svelte` and `SettingsView.svelte` calling `clearApiToken()` and opening the modal on demand.

- [ ] **Step 4: Verify frontend type-check, production build, and no `'changeme'` / dead imports**

Run (from `dashboard/`):
```bash
npm run check
npm run build
```
And verify: `rg -n "changeme|ThreatGraph|getGraphCorrelate" dashboard/src/` returns zero matches.
Expected: Both `svelte-check` and `vite build` exit `0` with zero errors.

- [ ] **Step 5: Commit**

```bash
git add dashboard/
git commit -m "feat(dashboard): upgrade to Vite 8 / Svelte 5, add Sign-In + TOTP modal, remove dead graph code (TD-003)"
```

---

### Task 7: CI Supply-Chain Hardening, Full Test Suites & CycloneDX SBOM (`AG-001`)

**Files:**
- Modify: `.github/workflows/ci.yml`
- Modify: `.github/workflows/compliance.yml`

**Interfaces:**
- Consumes: `governance/release_state.yaml`, `docker-compose.yml` (digest-pinned from Task 2), `pyproject.toml`, `dashboard/package-lock.json`
- Produces: SHA-pinned GitHub Actions across both workflows, Node 24 LTS frontend job, zero unverified binary downloads, full test suite coverage (`unit`, `security`, `scenarios`, `architecture`, `ai`, `sigma_smoke`), CycloneDX SBOM artifacts (Python + npm), and automated Caddy `@sha256:` digest gate.

- [ ] **Step 1: Harden `.github/workflows/ci.yml`**

- Bump `node-version: "20"` -> `"24"` in `frontend` job.
- Update `test` job to run `tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ tests/ai/ tests/sigma_smoke/` under the `>=70%` coverage gate (keeping the `>=80%` security-critical gate).
- Update `dependency-audit` job: remove `--ignore-vuln CVE-2026-4539` if patched in Task 2 (fail on any CVE if clean).
- Replace the `sudo wget .../yq/releases/latest/...` step in `doc-drift-gate` with Python + PyYAML (`uv run python -c "import yaml; print(yaml.safe_load(open('governance/release_state.yaml'))['release']['latest_completed_phase'])"`), and check `README.md` + `STATUS.md` (replacing the deleted `STATE.md` check).

- [ ] **Step 2: Harden `.github/workflows/compliance.yml`**

- Pin every `uses:` Action (`actions/checkout`, `actions/setup-python`, `actions/setup-node`, `actions/upload-artifact`) to the exact commit SHAs used in `ci.yml`.
- Update `coverage-gate` to include `tests/scenarios/`, `tests/architecture/`, and `tests/ai/`.
- Update `dependency-integrity`:
  - Sync `pip-audit` flags with Task 2.
  - Add CycloneDX SBOM generation (`AG-001`): Python SBOM (`uv run --with cyclonedx-bom cyclonedx-py environment --of JSON -o sbom-python.cdx.json`) and Dashboard npm SBOM (`npm --prefix dashboard sbom --sbom-format cyclonedx > sbom-dashboard.cdx.json` on Node 24), uploading both with 90-day retention.
  - Add container digest-pin gate: fail if any `image:` line in `docker-compose.yml` lacks `@sha256:`.

- [ ] **Step 3: Validate YAML syntax and run all CI test/SBOM commands locally**

Run:
```bash
uv run python -c "import yaml; [yaml.safe_load(open(p)) for p in ('.github/workflows/ci.yml', '.github/workflows/compliance.yml')]; print('YAML OK')"
uv run python -c "import re, pathlib; imgs = re.findall(r'^\s*image:\s*(\S+)', pathlib.Path('docker-compose.yml').read_text(), re.M); assert imgs and all('@sha256:' in i for i in imgs), imgs; print('DIGEST OK', imgs)"
uv run pytest tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ tests/ai/ tests/sigma_smoke/ --cov=backend --cov=ingestion --cov=detections --cov-fail-under=70 -q
```
Expected: All checks PASS.

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci.yml .github/workflows/compliance.yml
git commit -m "ci(security): pin compliance actions by SHA, add CycloneDX SBOM (AG-001), full tests and digest gate"
```

---

### Task 8: Repo Hygiene, `config/.env.example`, `docs/ZERO_TRUST_ALIGNMENT.md` & Modern 2026 `README.md`

**Files:**
- Create: `docs/ZERO_TRUST_ALIGNMENT.md`
- Create: `docs/assets/banner-dark.svg`
- Create: `docs/assets/banner-light.svg`
- Modify: `config/.env.example`
- Modify: `README.md`
- Modify: `STATUS.md`
- Modify: `DEPRECATION.md`
- Modify: `governance/release_state.yaml`
- Modify: `docs/SECURITY_CLAIMS.md`
- Modify: `docs/AI_GOVERNANCE.md`
- Modify: `docs/decision-log.md`
- Modify: `docs/reproducibility.md`
- Modify: `CLAUDE.md`
- Delete: `infra/docker-compose.yml`, `smoke-test-v0.10.0.txt`, `STATE.md`, `DECISION_LOG.md`, `REPRODUCIBILITY_RECEIPT.md`, `.planning/`

**Interfaces:**
- Consumes: Finalized code, config keys, test counts, and CI gates from Tasks 1–7.
- Produces: Zero-friction `config/.env.example`, authentic 7-pillar `docs/ZERO_TRUST_ALIGNMENT.md`, modern 2026 `README.md` (passing `doc-drift-gate`), and unified canonical documentation with zero root clutter.

- [ ] **Step 1: Fix `config/.env.example` and verify fresh-clone `Settings` boot**

Rewrite `config/.env.example` with:
- Working local dev defaults (`DEV_AUTH_BYPASS=true`, `HOST=127.0.0.1`, `PORT=8000`, `OLLAMA_MODEL=qwen3:14b`, `OLLAMA_EMBED_MODEL=bge-m3`, `OLLAMA_CYBERSEC_MODEL=foundation-sec:8b`) plus commented production block (`DEV_AUTH_BYPASS=false`, `SIGNING_SECRET=<32+ chars>`, `scripts/bootstrap_operator.py`).
- Sanitized placeholder hostnames (`https://<malcolm-host>:9200`, `https://<misp-host>:8443`, `https://<thehive-host>:9000`) with `*_SSL_VERIFY=true`, `INTERNAL_CA_BUNDLE=`, and `ALLOW_PLAINTEXT_LAN_HTTP=false`.
- Verify `Settings(_env_file="config/.env.example")` succeeds without error:
  Run: `uv run python -c "from backend.core.config import Settings; s = Settings(_env_file='config/.env.example'); assert s.DEV_AUTH_BYPASS and s.OLLAMA_EMBED_MODEL == 'bge-m3'; print('ENV EXAMPLE OK')"`

- [ ] **Step 2: Remove dead/duplicate files and consolidate `docs/`**

- Merge any ADRs in root `DECISION_LOG.md` missing from `docs/decision-log.md` (and any unique details from `REPRODUCIBILITY_RECEIPT.md` into `docs/reproducibility.md`), then delete `DECISION_LOG.md`, `REPRODUCIBILITY_RECEIPT.md`, `STATE.md`, `smoke-test-v0.10.0.txt`, `infra/docker-compose.yml`, and `.planning/`.

- [ ] **Step 3: Write `docs/ZERO_TRUST_ALIGNMENT.md`**

Map all 7 pillars of the **2026 NSA Zero Trust Implementation Guidelines (ZIGs)** (Primer, Discovery Phase, Phase One, Phase Two: *User, Device, Application & Workload, Data, Network & Environment, Automation & Orchestration, Visibility & Analytics*) in falsifiable tables:
- **Implemented & Verified:** Exact file/symbol + verifying test/CI gate (operator bcrypt+TOTP+RBAC, Sign-In modal, fail-closed internal TLS + `INTERNAL_CA_BUNDLE` + plaintext LAN guard, DuckDB `enable_external_access=false`, zero-CVE embedded vectors, SHA-256 prompt provenance, CycloneDX SBOM, SHA-pinned CI, HITL enforcement gate, meta-detections, asset inventory).
- **Operator-Configured / Partial:** `OLLAMA_ENFORCE_DIGEST=true`, TOTP enrollment, `INTERNAL_CA_BUNDLE` provisioning, transitioning `ENFORCEMENT_LEARNING_MODE=false`.
- **Out of Scope (Single-Analyst Workstation):** Enterprise ICAM/IdP federation, MDM fleet posture, multi-tenant microsegmentation fabric.

- [ ] **Step 4: Create dark/light SVG hero banners and redesign `README.md` with modern 2026 GitHub layout**

- Create clean, minimal geometric SVGs `docs/assets/banner-dark.svg` (light typography/accents for GitHub dark mode) and `docs/assets/banner-light.svg` (dark typography/accents for GitHub light mode).
- Rewrite `README.md` (~900–1,300 words) following the approved spec layout:
  - Centered `<div align="center">` hero with `<picture>` dark/light banner, one-liner, 6 functional badges (`CI`, `Compliance Gate`, `Python 3.12`, `DuckDB 2.0 LTS`, `Svelte 5`, `NSA 2026 ZIGs`), and quick-nav links.
  - Above-the-fold Quick Start (works cleanly on fresh clone) + GFM `> [!IMPORTANT]` Production Mode switch (`DEV_AUTH_BYPASS=false`, `SIGNING_SECRET`, `scripts/bootstrap_operator.py` + TOTP).
  - Theme-safe GitHub-native Mermaid `flowchart LR` architecture diagram (no hardcoded `classDef` fills).
  - Security, Privacy & NSA 2026 Zero Trust section linking to `docs/ZERO_TRUST_ALIGNMENT.md`, `docs/SECURITY_CLAIMS.md`, `docs/AI_GOVERNANCE.md`, and `THREAT_MODEL.md`.
  - Thematic Core Capabilities summary + collapsible `<details>` blocks for all 21 Dashboard Views, API Reference Overview, and Development/Migration/Ops Scripts.
  - Clean Documentation Index pointing only to canonical files (no 50-row phase dump; include the canonical `Phase <N>` string checked by `doc-drift-gate`).

- [ ] **Step 5: Reconcile `governance/release_state.yaml`, `STATUS.md`, `DEPRECATION.md`, `docs/SECURITY_CLAIMS.md`, `docs/AI_GOVERNANCE.md`, and `CLAUDE.md`**

- Record exact final passing test count from a live `pytest` run.
- Mark `TD-002`, `TD-003`, `AG-001`, `AG-005`, `AG-006` closed; update AI model inventory to `bge-m3` and storage to `DuckDBVectorStore`; move the three 2026-07-01 deprecations to `Removed` in `DEPRECATION.md`; add fail-closed TLS + SBOM + Caddy digest CI gate rows to `docs/SECURITY_CLAIMS.md`.

- [ ] **Step 6: Run final end-to-end verification (all gates)**

Run:
```bash
uv run ruff check .
uv run pytest tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ tests/ai/ tests/sigma_smoke/ --cov=backend --cov=ingestion --cov=detections --cov-fail-under=70 -q
uv run pytest tests/security/ tests/unit/ --cov=backend.core.auth --cov=ingestion.normalizer --cov=backend.api.ingest --cov-fail-under=80 -q
uv run pip-audit --desc
uv run python -c "import yaml; phase = yaml.safe_load(open('governance/release_state.yaml'))['release']['latest_completed_phase']; assert f'Phase {phase}' in open('README.md').read() and f'Phase {phase}' in open('STATUS.md').read(); print('DRIFT GATE OK:', phase)"
npm --prefix dashboard run check && npm --prefix dashboard run build
```
Expected: Every gate PASSES cleanly.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "docs(v1.3): add NSA 2026 Zero Trust alignment, modern README, clean repo root and reconciled docs"
```

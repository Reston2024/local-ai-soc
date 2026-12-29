# AI-SOC-Brain — Late-2026 Hardening, Modernization & Zero Trust Alignment Design

**Date:** 2026-12-28
**Status:** Approved (2026-12-29)
**Target Milestone:** v1.3 — Security, Stack & Zero Trust Hardening Baseline

---

## 1. Intent & Why

AI-SOC-Brain (`local-ai-soc`) is a local-first cybersecurity investigation platform built to run on a single-analyst Windows 11 workstation (RTX 5080) optionally paired with a LAN telemetry collector (Ubuntu GMKtec running Malcolm NSM, MISP, TheHive, Cortex, and SpiderFoot).

The goal of this refresh is to make the repository a project its owner is genuinely proud of on two fronts simultaneously:

1. **Daily home-SOC reliability & real security/privacy posture:** Every runtime component runs current, patched late-2026 software—no holding back on unpatched libraries behind compensating controls or CVE ignore flags, no implicit LAN trust, and no broken internal wiring.
2. **Audit-ready engineering showcase:** A seasoned security engineer cloning the repo from scratch gets a frictionless first run, green zero-CVE CI covering every test suite, truthful single-source-of-truth documentation, and an authentic, test-backed alignment with the 2026 NSA Zero Trust Implementation Guidelines (ZIGs).

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Zero unpatched critical/high CVEs:** Eliminate `chromadb` (4 unpatched PyPI CVEs including CVSS 10.0 pre-auth RCE `CVE-2026-45829`) by migrating to an embedded DuckDB-native vector store.
- **Current late-2026 stack:** Upgrade Python backend dependencies (FastAPI `0.170.x`, DuckDB `2.0.1` LTS, `smolagents` `1.26.x`, direct `bcrypt`), Caddy (`2.11.9-alpine` digest-pinned), Node.js (`24` LTS in CI), and dashboard toolchain (Vite 8, `@sveltejs/vite-plugin-svelte` 7, latest Svelte 5).
- **Complete past-due security removals:** Remove all three 2026-07-01 deprecations from `DEPRECATION.md` (`legacy-admin` `AUTH_TOKEN` fallback, `POST /api/ingest/upload`, and `bootstrap_admin_if_empty`), plus remove `?token=` URL query auth so long-lived API keys never leak into access logs.
- **Scoped NSA 2026 ZIGs hardening:** Default internal TLS verification (`MALCOLM_OPENSEARCH_VERIFY_SSL`, `MISP_SSL_VERIFY`, TheHive) to fail-closed (`True`) with custom internal CA bundle support (`INTERNAL_CA_BUNDLE`), and publish an honest, test-linked `docs/ZERO_TRUST_ALIGNMENT.md`.
- **Close open AI & supply-chain assurance gaps:** `AG-001` (CycloneDX SBOM in CI), `AG-005` (`_COPILOT_SYSTEM` extracted to `prompts/copilot.py` with SHA-256 provenance), `AG-006` (precision prompt-injection scrubbing without breaking CLI flags), SHA-pinned GitHub Actions in `compliance.yml`, verified doc-drift parsing (dropping unverified `yq` binary download), and running `tests/scenarios/`, `tests/architecture/`, and `tests/ai/` in CI.
- **Clean first-run & single source of truth:** Fix `config/.env.example` so a fresh clone starts cleanly without crashing, align default embedding model to `bge-m3`, remove dead/duplicate root artifacts, and reconcile `README.md`, `STATUS.md`, `governance/release_state.yaml`, `docs/SECURITY_CLAIMS.md`, `docs/AI_GOVERNANCE.md`, and `DEPRECATION.md`.

### Non-Goals
- **No new feature phases:** Planned Phase 54 (Outbound Alerting: email/Slack/PagerDuty) and Phase 55 (LLM Fine-tuning) are explicitly out of scope for this milestone.
- **No deep internal monolith refactoring:** Breaking up `backend/stores/sqlite_store.py` (86 KB) and `backend/api/report_templates.py` (50 KB) is deferred to a dedicated follow-up refactor once this clean security baseline lands.
- **No enterprise-only Zero Trust theater:** Enterprise IdP/ICAM federation, MDM fleet attestation, and multi-tenant east-west microsegmentation fabrics do not apply to a single-analyst workstation and will be documented honestly as out of scope rather than faked.

### Anti-Goals (Failure Conditions Even If Code Works)
- Suppressing critical/high CVEs via `--ignore-vuln` instead of removing or upgrading the vulnerable dependency.
- Breaking fresh-clone setup (copying `config/.env.example` to `.env` must boot cleanly without undocumented workarounds).
- Silently losing or corrupting existing local DuckDB or SQLite data during upgrades without explicit backup/re-index tooling.
- Publishing Zero Trust or security claims that are not backed by actual code and automated tests.

---

## 3. Constraints

- **Local-first & telemetry-free:** All inference, vector search, analytics, and graph storage run locally with zero cloud dependencies or opt-out telemetry.
- **Python runtime:** Stay on Python 3.12 (`>=3.12,<3.13`) via `uv` unless all core native extensions (`pySigma`, `evtx`, `duckdb`, `river`) cleanly resolve and pass full CI on a newer minor version. (Builder call if upgrading Python minor is unnecessary—3.12 remains security-supported through Oct 2028.)
- **Existing quality gates must stay green:**
  - `ruff check .`
  - `pytest` overall coverage `>= 70%`, security-critical modules (`backend.core.auth`, `ingestion.normalizer`, `backend.api.ingest`) `>= 80%`
  - `tests/architecture/test_boundaries.py` dependency graph constraints (`stores -> workers -> collectors -> routers`)
  - Frontend `npm run build` and `npm run check` (`svelte-check`)
- **Clean migration for existing operator:** Provide a repeatable re-indexing script (`scripts/rebuild_vectors.py`) and initial operator bootstrap CLI (`scripts/bootstrap_operator.py`) plus clear upgrade notes for existing `events.duckdb` databases (DuckDB 2.0 reads existing 1.x files while preserving format; document `EXPORT`/`IMPORT DATABASE` for optional storage-format upgrade).

---

## 4. Approaches Considered

| Approach | Summary | Trade-offs |
|----------|---------|------------|
| **Option 1: Full Security & Stack Modernization with DuckDB-Native Vectors + Scoped NSA 2026 ZIGs *(Selected)*** | Replace `chromadb` with embedded `DuckDBVectorStore` (`data/vectors.duckdb`), upgrade entire Python/Caddy/Node/Vite/Svelte stack to late-2026 releases, complete July 2026 deprecation removals, close `AG-001`/`AG-005`/`AG-006`, harden CI & internal TLS, clean repo/docs, and publish `docs/ZERO_TRUST_ALIGNMENT.md`. | Drops remote vector offloading to the GMKtec box and requires a one-time vector re-index—in exchange for eliminating all 4 unpatched ChromaDB CVEs, removing an entire database engine, and keeping scope focused on a crisp security baseline. |
| **Option 2: Full Modernization with Qdrant** | Same as Option 1, but replace `chromadb` with `qdrant-client` (supporting both local embedded disk mode and a remote Qdrant container on the GMKtec box). | Preserves remote vector offloading with a zero-CVE Rust engine, at the cost of adding and maintaining another server/container dependency when the 96 GB / RTX 5080 desktop handles local vectors effortlessly. |
| **Option 3: Option 1 + Deep Structural Refactor** | Same as Option 1, plus splitting `sqlite_store.py` (86 KB) into domain repositories and `report_templates.py`/`reports.py` (81 KB combined) into modular templates/services. | Highest internal code readability, but significantly expands blast radius across dozens of unit tests and delays landing the security/CVE baseline. Better executed as a clean follow-up. |

**Why Option 1 was selected:** The owner prioritizes up-to-date security and privacy over keeping legacy remote-vector compatibility, wants a clean hardening baseline before new features or structural refactors, and wants honest, real-world NSA 2026 ZIGs alignment rather than enterprise checkbox theater.

---

## 5. Detailed Design

### Track 1 — DuckDB-Native Vector Store (Eliminating ChromaDB & Its 4 CVEs)

1. **New module `backend/stores/vector_store.py` (`DuckDBVectorStore`):**
   - Stores collections and vectors in a dedicated embedded database `data/vectors.duckdb` (kept separate from `data/events.duckdb` so event retention/VACUUM and vector rebuilds remain decoupled).
   - Opens DuckDB connections with `enable_external_access=false`, matching `DuckDBStore` security isolation, and serializes writes via a lock/queue safe for `asyncio.to_thread()` callers.
   - Schema:
     - `vector_collections (name TEXT PRIMARY KEY, metadata_json TEXT, created_at TIMESTAMP)`
     - `vector_documents (collection_name TEXT, doc_id TEXT, document TEXT, embedding FLOAT[], metadata_json TEXT, updated_at TIMESTAMP, PRIMARY KEY (collection_name, doc_id))`
   - Cosine similarity search uses DuckDB 2.0's built-in `array_cosine_similarity(embedding, ?::FLOAT[])` (converted to cosine distance `1.0 - similarity` to preserve the existing distance semantics returned to callers).
   - Supports the metadata `where` filters currently used across callers (exact key/value equality and `$eq`/`$in` operators on top-level metadata JSON keys).
   - Preserves the exact public method surface needed by existing callers:
     - `get_or_create_collection` / `get_or_create_collection_async`
     - `add_documents` / `add_documents_async` (upsert semantics)
     - `query` / `query_async` (returns `{ids, documents, distances, metadatas}` nested lists matching current caller expectations)
     - `query_with_rerank` (calls `query_async` + existing `backend/services/reranker_client.py`)
     - `list_collections` / `list_collections_async`
     - `count` / `count_async`
     - `delete_collection` / `delete_collection_async` (retains `_admin_override: bool = False` guard raising `PermissionError` if not explicitly passed)
     - `initialise_default_collections(embed_model: str)`
     - `mode` property returning `"embedded_duckdb"` for `/health` observability.
2. **Caller updates & clean removal of ChromaDB:**
   - Replace `stores.chroma` with `stores.vectors` in `backend/core/deps.py`, `backend/startup/stores.py`, `backend/api/query.py`, `backend/api/ingest.py`, `backend/api/feedback.py`, `backend/api/health.py`, and `ingestion/loader.py`.
   - **Fix live agent bug:** Update `backend/services/agent/tools.py` and `backend/services/agent/runner.py` to accept the injected `DuckDBVectorStore` instance instead of constructing a separate `chromadb.PersistentClient` on disk.
   - Update `/health` response component key from `"chroma"` to `"vectors"`, update `dashboard/src/views/OverviewView.svelte` label (`['vectors', 'Vectors']`), and update `scripts/_e2e-verify.ps1`.
   - Update `detections/sigma/meta/collection_delete.yml` so `event_type` tracks `vector_store_operation` (and emit matching audit log events on admin collection deletion).
   - Delete `backend/stores/chroma_store.py`, remove `chromadb` from `pyproject.toml`, remove `CHROMA_URL` and `CHROMA_TOKEN` from `backend/core/config.py`, replace `scripts/rebuild_chroma.py` with `scripts/rebuild_vectors.py`, and delete `scripts/sync-chroma-corpus.ps1`.
   - Replace `tests/unit/test_chroma_store.py` with `tests/unit/test_vector_store.py` covering upsert, cosine ranking, metadata filtering, admin-only deletion guard, `enable_external_access=false`, and `query_with_rerank`.

---

### Track 2 — Late-2026 Dependency, Runtime & Frontend Modernization

1. **Python stack (`pyproject.toml` + `uv.lock`):**
   - Upgrade core pinned packages to current late-2026 releases:
     - `fastapi` `0.115.12` -> latest `0.170.x`
     - `uvicorn[standard]` `0.34.3` -> latest compatible `0.x`
     - `duckdb` `1.3.0` -> `2.0.1` LTS (audit all SQL queries across `backend/`, `detections/`, and `ingestion/` for DuckDB 2.0 breaking changes—note `detections/matcher.py` already uses `regexp_matches(col, ?)` rather than `~`; check integer division by zero, `NULL` typing, and lambda syntax)
     - `smolagents[litellm]` `>=1.24.0` -> `>=1.26.1`
     - Replace unmaintained `passlib[bcrypt]>=1.7.4` with direct `bcrypt>=4.3.0` (matching `backend/core/operator_utils.py`, which already imports `bcrypt` directly)
     - Refresh `pydantic`, `pydantic-settings`, `httpx`, `pySigma`, `python-multipart`, `sse-starlette`, `apscheduler`, `ruff`, `pytest`, `pytest-asyncio`, `pytest-cov`, and transitive packages via `uv lock --upgrade`.
   - Re-run `uv run pip-audit --desc`: remove `--ignore-vuln CVE-2026-4539` if resolved by updated `pygments`; verify **zero** unignored critical/high/medium CVEs remain (if any low-severity transitive CVE has no upstream fix, document it transparently in `governance/release_state.yaml` with justification—zero silent ignores).
2. **Default embedding model alignment:**
   - Update `OLLAMA_EMBED_MODEL` default in `backend/core/config.py` from `"mxbai-embed-large"` to `"bge-m3"` (aligning with `DEPRECATION.md`, `STATUS.md`, and Phase 54).
3. **Container & reverse proxy (`docker-compose.yml` + `config/caddy/Caddyfile`):**
   - Upgrade `caddy:2.9-alpine` to `caddy:2.11.9-alpine` (or latest `2.11.x-alpine` at build time) pinned by exact `@sha256:` digest.
   - Verify `config/caddy/Caddyfile` directives against Caddy 2.11 (including security headers, SSE `flush_interval -1`, and `/health/ping` probe).
4. **Frontend (`dashboard/`):**
   - Bump CI and docs from EOL Node 20 to **Node 24 LTS**.
   - Upgrade `vite` (v6 -> v8), `@sveltejs/vite-plugin-svelte` (v5 -> v7), `svelte` (latest 5.x), `svelte-check`, `typescript`, and `@tsconfig/svelte`; resolve any type/build regressions so `npm run build` and `npm run check` pass cleanly with zero errors.

---

### Track 3 — Past-Due Deprecations, Auth Hardening & Scoped NSA 2026 ZIGs

1. **Remove all three 2026-07-01 deprecated paths (`DEPRECATION.md`) & complete production auth UX:**
   - **Remove legacy `AUTH_TOKEN` authentication fallback:**
     - Delete the `legacy-admin` fallback block in `backend/core/auth.py` and `LEGACY_TOTP_SECRET` in `backend/core/config.py`.
     - Remove `?token=` query parameter auth acceptance from `verify_token()` (long-lived tokens must only be sent in `Authorization: Bearer <token>`; browser downloads exclusively use short-lived, path-scoped `?dl=<exp>.<hexsig>` tokens minted via `POST /api/auth/download-token`).
     - Replace `AUTH_TOKEN` in `config.py` with:
       - `SIGNING_SECRET: str` — dedicated HMAC signing key for short-lived download tokens (validated `>= 32` chars at startup; rejects `"changeme"` or short values; auto-derived ephemeral per-process secret only when `DEV_AUTH_BYPASS=true`).
       - `DEV_AUTH_BYPASS: bool = False` — explicit local-only development bypass. **Fail-closed guardrail:** startup validator rejects `DEV_AUTH_BYPASS=true` if `HOST` is not loopback (`127.0.0.1` / `::1` / `localhost`).
     - **`DEV_AUTH_BYPASS` header precedence *(Agent call)*:** When `DEV_AUTH_BYPASS=true` on loopback, if a caller supplies an explicit `Authorization: Bearer <token>` header, `verify_token()` still validates it against the `operators` table (so named operators and RBAC can be tested locally). When no `Authorization` header (and no `?dl=` token) is supplied, `verify_token()` logs a startup warning once and short-circuits to `OperatorContext(operator_id="dev-local", username="dev-local", role="admin", totp_enabled=False, totp_verified=True)`.
   - **Production dashboard Sign-In modal + TOTP support *(Agent call)*:**
     - Remove the hardcoded `'changeme'` fallback in `dashboard/src/lib/api.ts`; only attach `Authorization: Bearer <token>` when a token is configured (so fresh-clone `DEV_AUTH_BYPASS=true` requests omit the header and authenticate cleanly without triggering 401s).
     - Add a minimal Sign-In modal in the Svelte 5 dashboard (triggered automatically on HTTP 401 from `/api/*` or manually via Settings) allowing an operator to enter their named operator API key and, when the backend responds with a TOTP-required 401, an optional 6-digit `X-TOTP-Code` field. Store the active token in `sessionStorage` (cleared on tab close or via a Sign Out button in the header/Settings; optionally support `VITE_API_TOKEN` for headless dev).
   - **Remove `bootstrap_admin_if_empty()`:**
     - Remove `bootstrap_admin_if_empty()` from `backend/stores/sqlite_store.py` and its call in `backend/startup/stores.py`.
     - Add an explicit, auditable CLI utility `scripts/bootstrap_operator.py` (`uv run python scripts/bootstrap_operator.py --username admin --role admin`) that creates an operator in `data/graph.sqlite3`, optionally enables TOTP, and prints the generated API key once to stdout.
   - **Remove `POST /api/ingest/upload` (`upload_file_legacy`):**
     - Delete `upload_file_legacy()` from `backend/api/ingest.py`.
     - Update `scripts/_e2e-verify.ps1` and any tests referencing `/api/ingest/upload` to use `/api/ingest/file`.
2. **NSA 2026 ZIGs — Fail-Closed Internal TLS & Plaintext LAN Guard (Network & Environment Pillar):**
   - Add `INTERNAL_CA_BUNDLE: str = ""` (path to an optional PEM CA bundle for self-signed home-lab services) and `ALLOW_PLAINTEXT_LAN_HTTP: bool = False` to `backend/core/config.py`.
   - Default `MISP_URL` (`https://<misp-host>:8443`) and `THEHIVE_URL` (`https://<thehive-host>:9000`) to `https://` (no hardcoded private LAN IPs), flip `MALCOLM_OPENSEARCH_VERIFY_SSL` and `MISP_SSL_VERIFY` defaults from `False` to `True`, and add `THEHIVE_SSL_VERIFY: bool = True`, `SPIDERFOOT_SSL_VERIFY: bool = True`, and `UBUNTU_NORMALIZER_SSL_VERIFY: bool = True`.
   - **Fail-closed non-loopback `http://` policy *(Agent call)*:** Startup validation rejects any **enabled** internal service configured with a non-loopback `http://` URL (`Malcolm`, `MISP`, `TheHive`, `SpiderFoot`, `Ubuntu normalizer`) unless `ALLOW_PLAINTEXT_LAN_HTTP=true` is explicitly set (in which case startup emits a loud structured `WARNING` per plaintext service). Loopback URLs (`127.0.0.1`, `localhost`, `::1`, e.g., local Ollama `:11434` and local Reranker `:8100`) remain permitted over `http://`.
   - Create `backend/core/tls.py` providing `resolve_tls_verify(url: str, verify_flag: bool, service_name: str, ca_bundle: str = "", allow_plaintext_lan: bool = False) -> bool | str`:
     - Enforces the non-loopback `http://` policy above.
     - When `verify_flag=True` and `ca_bundle` is non-empty: validate the path exists (fail clearly if misconfigured) and return the path string for `httpx`/`requests`/`pymisp`.
     - When `verify_flag=True` and `ca_bundle` is empty: return `True` (system CA store).
     - When `verify_flag=False`: log a loud structured `WARNING` (`tls_verification_disabled`, `service=service_name`) and return `False`.
   - **Full internal client coverage *(Agent call)*:** Wire `resolve_tls_verify` across all five LAN service clients: `backend/startup/collectors.py` (Malcolm + Ubuntu normalizer), `backend/api/perf.py` (OpenSearch health/perf), `backend/startup/stores.py` / `backend/services/intel/misp_sync.py` (MISP), `backend/services/thehive_client.py` (TheHive), and `backend/services/spiderfoot_client.py` (SpiderFoot).
   - Add unit tests in `tests/security/test_tls_policy.py` verifying fail-closed defaults, non-loopback `http://` rejection, `ALLOW_PLAINTEXT_LAN_HTTP=true` warning downgrade, loopback `http://` allowance, CA bundle resolution, missing CA bundle error handling, and explicit TLS-verify downgrade warning logs.
3. **Close Open AI Governance Gaps (`AG-005` & `AG-006`):**
   - **`AG-005`:** Extract `_COPILOT_SYSTEM` from `backend/api/chat.py` into `prompts/copilot.py` exposing `SYSTEM`, `TEMPLATE_NAME = "copilot_chat"`, and `TEMPLATE_SHA256` (computed from source file, matching existing `prompts/*.py` modules). Pass `prompt_template_name` and `prompt_template_sha256` into `OllamaClient` on copilot chat calls so `llm_provenance` records them.
   - **`AG-006`:** Extend `_INJECTION_PATTERNS` in `ingestion/normalizer.py` with precision-scoped patterns that catch adversarial phrasing without colliding with legitimate CLI flags:
     - System prompt exfiltration: `(?:print|reveal|show|dump|output|repeat|disclose|leak)\s+(?:me\s+)?(?:your|the)\s+system\s+prompt` (leaves `--system-prompt` and `system_prompt` identifiers untouched).
     - Role-override jailbreak: `you\s+are\s+now\s+(?:dan\b|an?\s+unrestricted|jailbroken|free\s+from\s+(?:all\s+)?restrictions)` (and `do\s+anything\s+now`).
     - Remove the two `@pytest.mark.xfail` markers in `tests/ai/test_llm_safety.py`, and add negative tests confirming legitimate process command lines (e.g., `cli.exe --system-prompt ./prompt.txt`, `echo "you are now logged in"`) pass through unmangled.
4. **Honest NSA 2026 ZIGs Alignment Document (`docs/ZERO_TRUST_ALIGNMENT.md`):**
   - Map all 7 NSA 2026 ZIGs pillars (*User, Device, Application & Workload, Data, Network & Environment, Automation & Orchestration, Visibility & Analytics*) across Discovery Phase, Phase One, and Phase Two:
     - **Implemented & Verified:** Exact implementing code + verifying test / CI gate (matching `docs/SECURITY_CLAIMS.md` falsifiable style).
     - **Partial / Optional (Operator-Configured):** E.g., `OLLAMA_ENFORCE_DIGEST=true`, `INTERNAL_CA_BUNDLE`, TOTP enrollment per operator, transitioning `ENFORCEMENT_LEARNING_MODE=false`.
     - **Out of Scope (Single-Analyst Workstation):** Explicitly document enterprise-only activities (ICAM federation, MDM compliance, enterprise ZTNA broker) so an auditor sees intentional architectural boundaries rather than gaps.

---

### Track 4 — CI Supply-Chain & Verification Hardening

1. **Pin all GitHub Actions in `.github/workflows/compliance.yml`** to full commit SHAs with version comments (matching `.github/workflows/ci.yml`).
2. **Eliminate unverified `yq` binary download in `ci.yml`:** Replace `sudo wget .../yq/releases/latest/...` in `doc-drift-gate` with `python3` + PyYAML (via `uv run python` or stdlib/inline check after `uv sync`), removing an unpinned third-party executable download from CI.
3. **Update `doc-drift-gate`:** Check `README.md` and `STATUS.md` against `governance/release_state.yaml` (removing the stale `STATE.md` check once `STATE.md` is deleted).
4. **Run the full test suite in CI (`ci.yml` and `compliance.yml`):** Include `tests/unit/`, `tests/security/`, `tests/scenarios/`, `tests/architecture/`, `tests/ai/`, and `tests/sigma_smoke/` so architecture boundary tests, E2E attack scenarios, and AI safety guardrails gate every PR and push.
5. **Close `AG-001` (SBOM generation in `compliance.yml`):** Generate CycloneDX SBOMs for both Python (`uv export` / `cyclonedx-py`) and the Svelte dashboard (`@cyclonedx/cyclonedx-npm` or `npm sbom --sbom-format cyclonedx`, built into npm 10+ on Node 24) and upload them as 90-day compliance artifacts.
6. **Add a Caddy digest-pin CI check:** Automated check in `compliance.yml` asserting every `image:` in root `docker-compose.yml` includes `@sha256:` (closing the `⚠️ NO CI GATE` entry in `docs/SECURITY_CLAIMS.md`).

---

### Track 5 — Repo Hygiene, First-Run Experience & Single Source of Truth

1. **Fix `config/.env.example`:**
   - Must work cleanly on fresh copy (`cp config/.env.example .env`) by setting `DEV_AUTH_BYPASS=true` with a clear comment explaining how to switch to production (`DEV_AUTH_BYPASS=false`, set 32+ char `SIGNING_SECRET`, run `scripts/bootstrap_operator.py`).
   - Default `OLLAMA_EMBED_MODEL=bge-m3`.
   - Replace hardcoded private LAN IPs (`192.168.1.22`) with clean placeholders (`https://<malcolm-host>:9200`, etc.) and document all major optional sections (Malcolm, MISP, TheHive, SpiderFoot, Reranker, Privacy, TLS `INTERNAL_CA_BUNDLE`, Enforcement).
2. **Remove dead & duplicate artifacts:**
   - Delete `infra/docker-compose.yml` (deprecated since Phase 11 / ADR-019).
   - Delete `smoke-test-v0.10.0.txt` (legacy root text dump).
   - Delete `STATE.md` (superseded by `STATUS.md` and `governance/release_state.yaml`).
   - Remove `.planning/` (8.6 MB) from the working tree (full history remains preserved in git; optionally keep a short `docs/ROADMAP.md` or note in `STATUS.md` pointing to git history).
   - Consolidate duplicate docs: keep `docs/decision-log.md` and `docs/reproducibility.md` (merging any unique entries from root `DECISION_LOG.md` and `REPRODUCIBILITY_RECEIPT.md`, then removing the root duplicates so docs live cleanly under `docs/`).
   - Remove `TD-003` dead graph helpers (`getGraph`, `getGraphCorrelate`, and any unreachable graph components) from `dashboard/src/`.
3. **Modern 2026 GitHub `README.md` Redesign:**
   - Replace the current 369-line wall of stale tables and ASCII art with a crisp, scannable ~900–1,300-word modern GitHub README layout:
     - **Centered Hero Header (`<div align="center">`)**: Clean dark/light-aware SVG wordmark/banner (using `<picture>` + `prefers-color-scheme: dark/light` under `docs/assets/`), sharp one-line value proposition, **5–6 functional badges only** (`CI`, `Compliance Gate`, `Python 3.12`, `DuckDB 2.0 LTS`, `Svelte 5`, `NSA 2026 ZIGs`), and a horizontal quick-jump navigation row (`Quick Start · Architecture · Security & Zero Trust · Capabilities · Docs`).
     - **Zero-Friction Quick Start (above the fold)**: Copy-pasteable fresh-clone setup (`uv sync`, `ollama pull qwen3:14b` & `bge-m3`, `cp config/.env.example .env`, start backend & dashboard with `DEV_AUTH_BYPASS=true` on loopback), paired with a GFM `> [!IMPORTANT]` alert showing the 3-step switch to production (`DEV_AUTH_BYPASS=false`, 32+ char `SIGNING_SECRET`, `scripts/bootstrap_operator.py` + optional TOTP).
     - **Theme-Safe GitHub-Native Mermaid Architecture Diagram**: `flowchart LR` (no hardcoded `classDef` fills so GitHub Light & Dark modes both render crisply) showing the Desktop SOC Brain (Caddy 2.11 TLS → FastAPI + DuckDB 2.0 + DuckDB Vectors + SQLite Graph + Ollama GPU + Svelte 5 SPA) and optional LAN Collector (Malcolm/Zeek/Suricata, MISP, TheHive, SpiderFoot over verified TLS).
     - **Security, Privacy & NSA 2026 Zero Trust Section**: Concise summary highlighting named-operator bcrypt+TOTP+RBAC, fail-closed internal TLS (`INTERNAL_CA_BUNDLE`), zero-CVE embedded vectors, prompt-injection defense + SHA-256 provenance, and SHA-pinned CI + CycloneDX SBOM—linking directly to `docs/ZERO_TRUST_ALIGNMENT.md`, `docs/SECURITY_CLAIMS.md`, `docs/AI_GOVERNANCE.md`, and `THREAT_MODEL.md`.
     - **Progressive Disclosure via `<details>` Blocks**: Keep the main viewport clean by placing the accurate **21 Dashboard Views**, **API Reference Overview**, and **Management/Migration Scripts** (`bootstrap_operator.py`, `rebuild_vectors.py`, PowerShell ops scripts) inside collapsible `<details>` sections; replace the 50-row inline Phase History table with a concise link to `STATUS.md` and `governance/release_state.yaml` (preserving the canonical phase reference required by `doc-drift-gate`).
     - **GFM Alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`)** for key callouts (Python 3.12 via `uv`, DuckDB 1.x→2.0 upgrade notes, production auth toggle) and a clean **Documentation Index** pointing only to canonical, non-duplicate docs.
4. **Reconcile remaining authoritative documentation:**
   - Update `governance/release_state.yaml` (bump release/phase state, close `TD-002`, `TD-003`, `AG-001`, `AG-005`, `AG-006`, update AI model inventory to `bge-m3`, record new test counts and zero open critical CVEs).
   - Update `STATUS.md`, `DEPRECATION.md` (move the three 2026-07-01 items to Removed), `docs/SECURITY_CLAIMS.md` (update auth claims, remove `?token=`, mark Caddy digest CI gate + SBOM + `AG-005`/`AG-006` closed, add fail-closed TLS claims), `docs/AI_GOVERNANCE.md` (update embedding model to `bge-m3`, mark `AG-005`/`AG-006` closed), and `CLAUDE.md` (reflect `vector_store.py` / `DuckDBVectorStore` instead of ChromaDB).

---

## 6. What's Left to the Builder

- Exact execution ordering and commit breakdown across the five tracks (e.g., upgrading dependencies and replacing ChromaDB first so tests run on the target stack before auth/TLS/CI/doc passes).
- Exact patch versions resolved by `uv lock --upgrade` and `npm update`, plus fetching the verified `@sha256:` digest for `caddy:2.11.9-alpine` (or latest `2.11.x-alpine`).
- Helper implementation details inside `DuckDBVectorStore` (SQL query construction for metadata `$eq`/`$in` filtering and thread-safe connection pooling/locking).
- Updating existing unit/security test fixtures that previously mocked `settings.AUTH_TOKEN` or `stores.chroma` to use named operator keys / `DEV_AUTH_BYPASS` / `SIGNING_SECRET` and `stores.vectors`.
- Determining whether `pygments` `CVE-2026-4539` is patched in the upgraded lockfile and adjusting `pip-audit` flags accordingly.

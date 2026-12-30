# Security Claims — Implementation & Test Traceability

This document maps every security claim made in `README.md`, `STATUS.md`, and
`docs/ZERO_TRUST_ALIGNMENT.md` to the code that implements it and the automated
test or CI gate that verifies it.
Purpose: make every security claim falsifiable. If a claim lacks an automated
test, it is explicitly marked **UNTESTED**, **IMPLICIT**, or **PARTIAL**.

**Last updated:** 2026-12-29 (`v1.3.0`)  
**Reference:** `governance/release_state.yaml` (`schema_version: "1.0"`)

---

## Authentication & Access Control

| Claim | Implementing Code | Verifying Test | Status |
|-------|-------------------|----------------|--------|
| Bearer token required on all `/api/*` routes | `backend/core/auth.py` `verify_token()` | `tests/security/test_auth.py::test_sensitive_routes_require_auth` | ✅ TESTED |
| Missing or wrong Bearer token → 401 | `backend/core/auth.py` `verify_token()` | `tests/security/test_auth.py::test_missing_token_returns_401`, `test_wrong_token_returns_401` | ✅ TESTED |
| Non-Bearer scheme (Basic, Digest) or empty Bearer → 401 | `backend/core/auth.py` `HTTPBearer(auto_error=False)` + `has_auth_header` guard | `tests/security/test_auth.py::test_non_bearer_scheme_returns_401`, `test_empty_bearer_value_returns_401` | ✅ TESTED |
| Legacy `?token=` query param auth rejected (never accepted) | `backend/core/auth.py` `verify_token()` (parameter removed) | `tests/security/test_auth.py::test_query_param_token_rejected`, `tests/security/test_download_token.py::test_legacy_query_token_rejected` | ✅ TESTED |
| Short-lived (120s) path-scoped `?dl=` download tokens signed with `SIGNING_SECRET` (`>= 32` chars), `GET`/`HEAD` only | `backend/core/auth.py` `issue_download_token()`, `verify_download_token()`; `backend/api/download_token.py` | `tests/security/test_download_token.py`, `tests/security/test_auth.py::test_download_token_signed_with_signing_secret` | ✅ TESTED |
| Weak/default `SIGNING_SECRET` rejected at startup; `DEV_AUTH_BYPASS=True` restricted strictly to loopback `HOST` | `backend/core/config.py` `validate_auth_settings()` | `tests/unit/test_config.py`, `tests/security/test_auth_hardening.py::test_default_token_rejected`, `tests/security/test_auth.py::test_dev_auth_bypass_allows_unauthenticated_on_loopback_but_rejects_invalid_bearer` | ✅ TESTED |
| Named operators stored with direct `bcrypt` (`5.1.0`); explicit CLI bootstrap (`bootstrap_admin_if_empty` removed) | `backend/core/operator_utils.py` `hash_api_key()`; `scripts/bootstrap_operator.py` | `tests/unit/test_operator_store.py`, `tests/unit/test_bootstrap_operator.py` | ✅ TESTED |
| RBAC roles (`admin`/`analyst`/`viewer`) enforced on routes | `backend/core/rbac.py` `require_role()` | `tests/unit/test_rbac.py` | ✅ TESTED |
| TOTP enforcement (`X-TOTP-Code`) + persistent SQLite replay protection across restarts | `backend/core/auth.py`, `backend/core/totp_utils.py` `verify_totp()` | `tests/unit/test_totp.py`, `tests/security/test_auth_hardening.py::test_totp_replay_after_restart`, `tests/security/test_auth.py::test_totp_enabled_operator_missing_header_returns_exact_401_detail` | ✅ TESTED |
| Constant-time comparison & dummy bcrypt verify (no timing oracle) | `backend/core/auth.py` `hmac.compare_digest()` + `verify_api_key(raw, _dummy_hash)` | No dedicated statistical timing test | ⚠️ IMPLICIT |
| Legacy `POST /api/ingest/upload` route removed | `backend/api/ingest.py` | `tests/security/test_auth.py::test_legacy_ingest_upload_removed` | ✅ TESTED |
| `/health` endpoint publicly accessible (no auth, sanitized errors) | `backend/api/health.py` | `tests/security/test_auth.py::test_health_endpoint_no_auth_required`, `tests/security/test_health_auth.py` | ✅ TESTED |

---

## Network & Internal TLS (NSA 2026 ZIGs)

| Claim | Implementing Code | Verifying Test | Status |
|-------|-------------------|----------------|--------|
| All 5 LAN clients (`Malcolm`, `MISP`, `TheHive`, `SpiderFoot`, `Ubuntu normalizer`) default to `*_SSL_VERIFY=True` and fail closed on non-loopback plaintext `http://` (Malcolm, MISP, and TheHive default to `https://`; SpiderFoot defaults to loopback `http://localhost:5001`; Ubuntu normalizer is blank/disabled by default) | `backend/core/config.py`, `backend/core/tls.py` | `tests/security/test_tls_policy.py::test_defaults_are_fail_closed` | ✅ TESTED |
| Non-loopback plaintext `http://` rejected at startup unless `ALLOW_PLAINTEXT_LAN_HTTP=True` (logs structured warning) | `backend/core/tls.py` `resolve_tls_verify()`, `backend/core/config.py` `validate_tls_settings()` | `tests/security/test_tls_policy.py::test_non_loopback_http_rejected_by_default`, `test_non_loopback_http_allowed_with_explicit_opt_in_and_warning`, `test_settings_rejects_enabled_plaintext_lan_service` | ✅ TESTED |
| Loopback `http://` (`127.0.0.1`, `::1`, `localhost`) permitted for local Ollama/Reranker | `backend/core/tls.py` `is_loopback_url()` | `tests/security/test_tls_policy.py::test_loopback_http_allowed_ipv4_ipv6_localhost` | ✅ TESTED |
| Private CA bundle (`INTERNAL_CA_BUNDLE`) propagated to all LAN clients and fails fast if missing | `backend/core/tls.py`, `backend/startup/collectors.py`, `backend/api/perf.py`, `backend/services/intel/misp_sync.py`, `backend/services/thehive_client.py`, `backend/services/spiderfoot_client.py` | `tests/security/test_tls_policy.py::test_ca_bundle_resolved_when_present_and_fails_when_missing`, `test_lan_clients_propagate_ca_bundle_and_guard_plaintext`, `test_settings_rejects_missing_ca_bundle` | ✅ TESTED |
| Explicit `*_SSL_VERIFY=False` downgrade logs structured `tls_verification_disabled` warning | `backend/core/tls.py` `resolve_tls_verify()` | `tests/security/test_tls_policy.py::test_verify_false_emits_warning` | ✅ TESTED |

---

## Injection Defense

| Claim | Implementing Code | Verifying Test | Status |
|-------|-------------------|----------------|--------|
| Prompt injection patterns stripped from ingest fields (including exfiltration & role-override jailbreaks without breaking CLI flags) | `ingestion/normalizer.py` `_scrub_injection()`, `_INJECTION_PATTERNS` | `tests/security/test_injection.py::test_injection_patterns_stripped`, `tests/ai/test_llm_safety.py::TestScrubInjection` (0 xfails) | ✅ TESTED |
| Base64-encoded injection payloads decoded and stripped | `ingestion/normalizer.py` — base64 decode in `_scrub_injection()` | `tests/security/test_injection_hardening.py::test_base64_bypass_scrubbed` | ✅ TESTED |
| Chat question sanitized before LLM prompt construction | `backend/api/chat.py` — calls `_scrub_injection(body.question)` | `tests/security/test_injection_hardening.py::test_chat_question_scrubbed`, `tests/ai/test_llm_safety.py::TestChatApiPipelineContract` | ✅ TESTED |
| Sigma field values parameterized (no SQL injection) | `detections/matcher.py` `rule_to_sql_with_params()` — uses `?` placeholders | `tests/security/test_sigma_hardening.py` | ✅ TESTED |
| File upload path traversal rejected | `backend/api/ingest.py` — extension allowlist `.evtx`, `.json`, `.ndjson`, `.jsonl`, `.csv` | `tests/security/test_injection.py::test_path_traversal_rejected` | ✅ TESTED |

---

## Data Isolation & Storage Security

| Claim | Implementing Code | Verifying Test | Status |
|-------|-------------------|----------------|--------|
| DuckDB external access disabled (`events.duckdb` and embedded `vectors.duckdb`) | `backend/stores/duckdb_store.py`, `backend/stores/vector_store.py` — `enable_external_access=false` on all connections | `tests/unit/test_duckdb_store.py`, `tests/unit/test_vector_store.py` | ✅ TESTED |
| DuckDB writes serialized safely (no concurrent write races) | `backend/stores/duckdb_store.py` `execute_write()`; `backend/stores/vector_store.py` write lock | `tests/unit/test_duckdb_store.py`, `tests/unit/test_vector_store.py` | ✅ TESTED |
| Vector collection deletion guarded by `_admin_override=True` + Sigma meta-rule | `backend/stores/vector_store.py` `delete_collection()`, `detections/sigma/meta/collection_delete.yml` | `tests/unit/test_vector_store.py`, `tests/sigma_smoke/test_meta_rules.py` | ✅ TESTED |
| 0-rule guard on `POST /api/detect/run` (returns HTTP 422 if 0 Sigma rules loaded) + Sigma YAML parse smoke tests in CI | `backend/api/detect.py` (`POST /api/detect/run`), `detections/matcher.py` (Sigma rule loading/compilation) | `tests/unit/test_sigma_guard.py`, `tests/sigma_smoke/` | ✅ TESTED |

---

## LLM / AI Security

| Claim | Implementing Code | Verifying Test | Status |
|-------|-------------------|----------------|--------|
| All Ollama calls logged to `logs/llm_audit.jsonl` | `backend/services/ollama_client.py` `_audit_log()` | `tests/unit/test_ollama_audit.py` | ✅ TESTED |
| LLM responses include grounding score & provenance | `backend/stores/sqlite_store.py` (`record_llm_provenance()`), `backend/services/ollama_client.py`, `backend/api/provenance.py` | `tests/unit/test_llm_provenance.py` | ✅ TESTED |
| Citation verification on analyst QA responses | `backend/api/query.py` `verify_citations()` | `tests/unit/test_explain_api.py`, `tests/ai/test_llm_safety.py::TestVerifyCitations` | ✅ TESTED |
| Ollama model digest verified on startup | `backend/services/ollama_client.py` `verify_model_digest()`, `backend/core/config.py` | `tests/unit/test_ollama_client.py` | ✅ TESTED |
| No hallucinated citations (live negative LLM probe) | `backend/api/query.py` | Unit citation verifier tested; no live LLM negative probe | ⚠️ UNTESTED |
| Prompt injection in event fields cannot alter live LLM behavior | `ingestion/normalizer.py` + `backend/api/chat.py` | Unit scrubbing + precision patterns tested; no live LLM probe | ⚠️ PARTIAL |
| `analyst_qa` system prompt prohibits fabrication & separates evidence/question trust domains | `prompts/analyst_qa.py` `SYSTEM`, `build_prompt()` | `tests/ai/test_llm_safety.py::TestAnalystQaSystemPrompt`, `TestAnalystQaBuildPrompt` | ✅ TESTED |
| Copilot chat system prompt SHA-256 fingerprinted & tracked in `llm_provenance` (`AG-005`) | `prompts/copilot.py` (`SYSTEM`, `TEMPLATE_NAME="copilot_chat"`, `TEMPLATE_SHA256`), `backend/api/chat.py` | `tests/ai/test_llm_safety.py::TestCopilotSystemPrompt`, `TestChatApiPipelineContract` | ✅ TESTED |
| System-prompt exfiltration & role-override jailbreak patterns stripped without breaking CLI flags (`AG-006`) | `ingestion/normalizer.py` `_INJECTION_PATTERNS` | `tests/ai/test_llm_safety.py::TestScrubInjection` (0 xfails) | ✅ TESTED |

---

## Supply Chain & Build

| Claim | Implementing Code | Verifying Test / Gate | Status |
|-------|-------------------|-----------------------|--------|
| Caddy container image (`2.11.9-alpine`) digest-pinned (`@sha256:`) | `docker-compose.yml` | `.github/workflows/compliance.yml` (`Verify container images are digest-pinned`) | ✅ CI GATE |
| All GitHub Actions pinned to full commit SHAs (no unverified binary downloads) | `.github/workflows/ci.yml`, `.github/workflows/compliance.yml` | Workflow inspection + `doc-drift-gate` (PyYAML via `uv run python`) | ✅ CI GATE |
| Dependencies scanned for CVEs on every push (0 critical/high CVEs; ChromaDB removed) | `.github/workflows/ci.yml` `dependency-audit`, `.github/workflows/compliance.yml` `dependency-integrity` | `pip-audit --desc --ignore-vuln CVE-2026-137940` (1 moderate upstream-unfixed advisory in transitive `pillow==13.0.0`, unreachable `PIL.ImageMath` path) | ✅ CI GATE |
| CycloneDX SBOMs generated for Python (CDX 1.6) & Dashboard npm (CDX 1.5) (`AG-001`) | `.github/workflows/compliance.yml` `dependency-integrity` | 90-day SBOM artifacts (`sbom-python.cdx.json`, `sbom-dashboard.cdx.json`) | ✅ CI GATE |
| `uv.lock` consistency enforced | `.github/workflows/compliance.yml` `dependency-integrity` | `uv sync --group dev` | ✅ CI GATE |
| Secrets scanned on every push | `.github/workflows/ci.yml` `secret-scan` | `gitleaks/gitleaks-action` (SHA-pinned) | ✅ CI GATE |
| All 6 test suites (`unit`, `security`, `scenarios`, `architecture`, `ai`, `sigma_smoke`) run in CI | `.github/workflows/ci.yml`, `.github/workflows/compliance.yml` | `test` + `coverage-gate` jobs (`>= 80%` security-critical coverage enforced) | ✅ CI GATE |
| No SLSA artifact provenance signing | — | — | ❌ GAP (`AG-002`, optional) |

---

## Privacy / Monitoring

| Claim | Implementing Code | Verifying Test | Status |
|-------|-------------------|----------------|--------|
| EasyPrivacy blocklist loaded | `backend/services/intel/privacy_blocklist.py` `_parse_easyprivacy()` | `tests/unit/test_privacy_blocklist.py::test_parse_easyprivacy_extracts_domains` | ✅ TESTED |
| Disconnect.me blocklist loaded | `backend/services/intel/privacy_blocklist.py` `_parse_disconnect()` | `tests/unit/test_privacy_blocklist.py::test_parse_disconnect_extracts_all_categories` | ✅ TESTED |
| Tracker domain lookup functional | `PrivacyBlocklistStore.is_tracker()` | `tests/unit/test_privacy_blocklist.py::test_store_upsert_and_lookup` | ✅ TESTED |
| All privacy API endpoints require authentication | `backend/api/privacy.py` — `APIRouter(dependencies=[Depends(verify_token)])` | `tests/security/test_auth.py::test_sensitive_routes_require_auth` | ✅ TESTED |

---

## Gaps Summary

| Gap ID | Description | Risk | Roadmap | Status |
|--------|-------------|------|---------|--------|
| AG-001 | CycloneDX SBOM generation for Python & npm | Medium | v1.3 (`compliance.yml`) | ✅ Closed 2026-12-29 |
| AG-002 | No SLSA artifact signing | Low (homelab deployment) | Optional | Open |
| AG-003 | AI_GOVERNANCE.md / model inventory | Medium | B-2 | ✅ Closed 2026-04-19 |
| AG-004 | End-to-end attack scenario tests | Medium | B-3 | ✅ Closed 2026-04-19 |
| AG-005 | Copilot prompt SHA-256 provenance (`prompts/copilot.py`) | Low | v1.3 | ✅ Closed 2026-12-29 |
| AG-006 | Precision exfiltration & role-override injection patterns | Medium | v1.3 | ✅ Closed 2026-12-29 |
| IMPLICIT-001 | Timing oracle protection not directly benchmarked | Low (`hmac.compare_digest` + dummy bcrypt) | Accept | Open |
| PARTIAL-001 | LLM injection: unit scrubbing tested, no live LLM probe | Medium | Eval harness | Open |
| UNTESTED-001 | Live negative hallucination probe against running LLM | Medium | Eval harness | Open |

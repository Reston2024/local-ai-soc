# NSA 2026 Zero Trust Implementation Guidelines (ZIGs) Alignment

**Version:** 1.3.0  
**Last Updated:** 2026-12-29  
**Reference Framework:** NSA Zero Trust Implementation Guidelines (2026 — Primer, Discovery Phase, Phase One, Phase Two)  
**Scope:** Single-analyst local-first Windows 11 SOC workstation + optional LAN telemetry collector (Malcolm NSM / MISP / TheHive / SpiderFoot)

---

## Philosophy & Honesty Boundary

AI-SOC-Brain applies Zero Trust principles—*never trust, always verify; assume breach; minimize blast radius*—wherever they materially harden a local-first single-analyst SOC. Every control marked **Implemented & Verified** below points to exact source code and an automated test or CI gate. Enterprise-only controls that have no honest counterpart on a single workstation (e.g., IdP federation, MDM fleet attestation, multi-tenant microsegmentation fabric) are explicitly classified **Out of Scope** rather than claimed as partial compliance.

### Alignment Legend

| Badge | Meaning |
|-------|---------|
| **Implemented & Verified** | Active by default in code and verified by an automated pytest test or CI gate. |
| **Operator-Configured / Partial** | Implemented in code, but requires explicit operator opt-in/provisioning at runtime or has a documented follow-up scope boundary. |
| **Out of Scope** | Enterprise-only ZIGs activity that does not apply to a single-analyst workstation architecture. |

---

## 7-Pillar Coverage Matrix (NSA 2026 ZIGs: Discovery, Phase 1 & Phase 2)

### 1. User Pillar

*ZIGs focus: Strong phishing-resistant/MFA identity, least-privilege role enforcement, elimination of shared static credentials, and session/credential hygiene.*

| ZIGs Phase / Capability | Control in AI-SOC-Brain | Implementing Code | Verifying Test / CI Gate | Status |
|-------------------------|-------------------------|-------------------|--------------------------|--------|
| **Phase 1 — Named Operator Identity** | Per-operator API keys stored as direct `bcrypt` (`5.1.0`) hashes indexed by prefix; constant-time dummy verification prevents timing/enumeration oracles; legacy shared `AUTH_TOKEN` (`legacy-admin`), `LEGACY_TOTP_SECRET`, and `bootstrap_admin_if_empty()` removed | `backend/core/auth.py` (`verify_token`), `backend/core/operator_utils.py` (`hash_api_key`, `verify_api_key`), `scripts/bootstrap_operator.py` | `tests/security/test_auth.py`, `tests/unit/test_operator_store.py`, `tests/unit/test_bootstrap_operator.py` | **Implemented & Verified** |
| **Phase 1 — Least-Privilege RBAC** | Three-tier RBAC (`admin`, `analyst`, `viewer`) enforced on route dependencies; short-lived `?dl=` download tokens run as least-privilege `analyst` principal on `GET`/`HEAD` only | `backend/core/rbac.py` (`require_role`, `OperatorContext`), `backend/core/auth.py` (`verify_download_token`) | `tests/unit/test_rbac.py`, `tests/security/test_download_token.py` | **Implemented & Verified** |
| **Phase 1 — Credential Transport Hygiene** | Long-lived `?token=` URL query auth removed so API keys never leak into proxy logs or referrers; dedicated `SIGNING_SECRET` (`>= 32` chars) mints 120s path-scoped `?dl=` download tokens; loopback-only `DEV_AUTH_BYPASS` rejected on non-loopback `HOST` | `backend/core/auth.py` (`issue_download_token`, `verify_download_token`), `backend/core/config.py` (`validate_auth_settings`) | `tests/security/test_auth.py::test_query_param_token_rejected`, `tests/security/test_download_token.py`, `tests/unit/test_config.py` | **Implemented & Verified** |
| **Phase 1 — Multi-Factor Authentication (TOTP) & Replay Protection** | RFC 6238 TOTP enforcement via `X-TOTP-Code` with L1 in-memory + L2 persistent SQLite `system_kv` replay protection across restarts; Svelte 5 `SignInModal.svelte` prompts for API key + conditional 6-digit TOTP code (`sessionStorage` + Sign Out) | `backend/core/totp_utils.py` (`verify_totp`), `backend/core/auth.py`, `dashboard/src/components/SignInModal.svelte`, `dashboard/src/lib/api.ts` | `tests/unit/test_totp.py`, `tests/security/test_auth_hardening.py::test_totp_replay_after_restart`, `tests/security/test_auth.py::test_totp_enabled_operator_missing_header_returns_exact_401_detail` | **Operator-Configured / Partial** *(Operator must enroll TOTP via `--enable-totp` or `/api/operators`. Replay protection is enforced per-request on `X-TOTP-Code`; multi-request browser TOTP session-exchange tokens are a planned follow-up.)* |
| **Phase 2 — Enterprise ICAM / IdP Federation & Continuous Risk-Based Access** | SAML/OIDC federation, centralized PAM, UEBA-driven dynamic session revocation | — | — | **Out of Scope** *(Single-analyst local workstation)* |

---

### 2. Device Pillar

*ZIGs focus: Asset discovery/inventory, host posture hygiene, and restricting local service exposure.*

| ZIGs Phase / Capability | Control in AI-SOC-Brain | Implementing Code | Verifying Test / CI Gate | Status |
|-------------------------|-------------------------|-------------------|--------------------------|--------|
| **Discovery — Asset Discovery & Inventory** | Continuous asset discovery derived from ingested telemetry (hosts, IPs, network segments, firewall zones) with dedicated API and `AssetsView.svelte` | `backend/api/assets.py`, `backend/stores/sqlite_store.py`, `dashboard/src/views/AssetsView.svelte` | `tests/unit/test_asset_store.py`, `tests/unit/test_assets_api.py` | **Implemented & Verified** |
| **Phase 1 — Host Telemetry & Local Attack-Surface Reduction** | Windows Event Log live collector (`WINEVENT_ENABLED=True`), optional `osquery` collector, and host hardening scripts (`configure-acls.ps1` for `data/` NTFS ACLs, `configure-firewall.ps1` blocking Ollama `:11434` from non-loopback) | `backend/startup/collectors.py`, `scripts/configure-acls.ps1`, `scripts/configure-firewall.ps1`, `scripts/verify-firewall.ps1` | `tests/unit/test_config.py`, manual Windows host verification (`scripts/status.ps1`) | **Operator-Configured / Partial** *(PowerShell host hardening scripts must be run once by the Windows operator)* |
| **Phase 2 — Enterprise MDM / Hardware Attestation / Fleet Posture Scoring** | TPM-backed device certificates, EDR compliance gates per connecting client, managed fleet enrollment | — | — | **Out of Scope** *(Single-analyst workstation; no multi-endpoint managed fleet)* |

---

### 3. Application & Workload Pillar

*ZIGs focus: Secure software supply chain, dependency hygiene, input/query safety, workload isolation, and hardened runtime configuration.*

| ZIGs Phase / Capability | Control in AI-SOC-Brain | Implementing Code | Verifying Test / CI Gate | Status |
|-------------------------|-------------------------|-------------------|--------------------------|--------|
| **Discovery / Phase 1 — Software Bill of Materials (SBOM) & Dependency Audit** | Automated CycloneDX SBOM generation for Python (CDX 1.6) and Svelte dashboard npm (CDX 1.5) uploaded as 90-day artifacts; Python `pip-audit` runs in CI (0 critical/high CVEs; ChromaDB removed) with `uv.lock` consistency check (`npm audit` 0 vulns verified locally on release) | `.github/workflows/compliance.yml` (`dependency-integrity`), `.github/workflows/ci.yml` (`dependency-audit`) | `compliance.yml` CI gate (`AG-001`), `ci.yml` CI gate (`dependency-audit`); local `npm audit` release check | **Implemented & Verified** |
| **Phase 1 — Immutable Build & Container Supply Chain** | Every GitHub Action in `ci.yml` and `compliance.yml` pinned to full commit SHA; `caddy:2.11.9-alpine` pinned by `@sha256:` digest in `docker-compose.yml` with automated CI assertion; unverified third-party `yq` download eliminated | `.github/workflows/ci.yml`, `.github/workflows/compliance.yml`, `docker-compose.yml` | `compliance.yml` (`Verify container images are digest-pinned`), `ci.yml` (`doc-drift-gate`) | **Implemented & Verified** |
| **Phase 1 — Architectural Boundary & Query/Input Hardening** | Strict dependency boundary enforcement (`stores -> workers -> collectors -> routers`), parameterized Sigma-to-DuckDB SQL (`?` placeholders), file-upload extension allowlist & path-traversal rejection, and HTTP security headers (CSP, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`) via Caddy | `backend/startup/`, `detections/matcher.py`, `backend/api/ingest.py`, `config/caddy/Caddyfile` | `tests/architecture/test_boundaries.py`, `tests/security/test_sigma_hardening.py`, `tests/security/test_injection.py` | **Implemented & Verified** |
| **Phase 1 — AI Workload & Prompt Provenance Hardening** | Precision prompt-injection scrubbing (Unicode NFC + base64 decode + exfiltration/jailbreak patterns without breaking legitimate CLI flags), system/user trust-domain separation, SHA-256 prompt template fingerprinting across all 7 templates including `prompts/copilot.py`, and citation verification | `ingestion/normalizer.py` (`_scrub_injection`), `prompts/copilot.py`, `prompts/analyst_qa.py`, `backend/api/chat.py`, `backend/api/query.py` | `tests/ai/test_llm_safety.py` (0 xfails; `AG-005` & `AG-006` closed), `tests/security/test_injection_hardening.py` | **Implemented & Verified** |
| **Phase 2 — AI Model Digest Verification** | `OllamaClient.verify_model_digest()` verifies model SHA-256 digests on startup and can hard-fail on mismatch (`OLLAMA_ENFORCE_DIGEST=True`) | `backend/services/ollama_client.py`, `backend/core/config.py` | `tests/unit/test_ollama_client.py` | **Operator-Configured / Partial** *(Defaults to `OLLAMA_ENFORCE_DIGEST=False` until operator pins local digests in `.env`)* |
| **Phase 2 — Multi-Tenant Workload Identity (SPIFFE/SPIRE) & Signed SLSA Builds** | Short-lived workload SVIDs, SLSA build provenance attestation (`AG-002`) | — | — | **Out of Scope** *(Single-node local deployment; `AG-002` tracked as optional)* |

---

### 4. Data Pillar

*ZIGs focus: Data isolation, least-privilege access to stores, cryptographic integrity/provenance, retention controls, and local-first privacy.*

| ZIGs Phase / Capability | Control in AI-SOC-Brain | Implementing Code | Verifying Test / CI Gate | Status |
|-------------------------|-------------------------|-------------------|--------------------------|--------|
| **Phase 1 — Embedded Database Lockdown (`enable_external_access=false`)** | Both `DuckDBStore` (`data/events.duckdb`) and embedded `DuckDBVectorStore` (`data/vectors.duckdb`) enforce `SET enable_external_access = false` on every connection (blocking `COPY TO`, `httpfs`, and arbitrary file exfiltration) and serialize writes safely | `backend/stores/duckdb_store.py`, `backend/stores/vector_store.py` | `tests/unit/test_duckdb_store.py`, `tests/unit/test_vector_store.py` | **Implemented & Verified** |
| **Phase 1 — Destructive Operation ACL & Audit** | Vector collection deletion requires explicit `_admin_override=True` (raising `PermissionError` otherwise) and aligns with `detections/sigma/meta/collection_delete.yml` (`vector_store_operation`) | `backend/stores/vector_store.py` (`delete_collection`), `detections/sigma/meta/collection_delete.yml` | `tests/unit/test_vector_store.py`, `tests/sigma_smoke/test_meta_rules.py` | **Implemented & Verified** |
| **Phase 1 — Cryptographic Evidence Provenance & Retention** | SHA-256 evidence hashing and chain-of-custody receipts persisted in SQLite WAL; daily DuckDB event retention purge + optional `VACUUM` (`RETENTION_DAYS=90`, `VACUUM_ENABLED=True`) | `backend/api/provenance.py`, `backend/stores/sqlite_store.py`, `backend/core/config.py` | `tests/unit/test_ingest_provenance.py`, `tests/unit/test_detection_provenance.py`, `tests/unit/test_provenance_api.py` | **Implemented & Verified** |
| **Phase 1 — Local-First Privacy & Tracker Monitoring** | Zero cloud LLM or telemetry egress (all inference on `127.0.0.1:11434`); optional OSINT enrichment sends only IOCs when API keys are configured; EasyPrivacy + Disconnect.me tracker monitoring (Phase 53) behind authenticated routes | `backend/services/intel/privacy_blocklist.py`, `backend/api/privacy.py`, `backend/services/ollama_client.py` | `tests/unit/test_privacy_blocklist.py`, `tests/security/test_auth.py` | **Implemented & Verified** |
| **Phase 2 — Enterprise DLP / DRM / KMS-Backed Field-Level Encryption** | Central KMS key rotation, automated enterprise DLP tagging across SaaS repositories | — | — | **Out of Scope** *(Operator relies on OS full-disk encryption e.g. BitLocker/LUKS and NTFS ACLs via `scripts/configure-acls.ps1`)* |

---

### 5. Network & Environment Pillar

*ZIGs focus: Eliminate implicit LAN trust, encrypt and authenticate all internal east-west traffic, fail closed on plaintext transport, and restrict ingress.*

| ZIGs Phase / Capability | Control in AI-SOC-Brain | Implementing Code | Verifying Test / CI Gate | Status |
|-------------------------|-------------------------|-------------------|--------------------------|--------|
| **Phase 1 — Fail-Closed Internal TLS & Plaintext LAN Guard** | Centralized TLS policy defaults all 5 LAN clients (`Malcolm OpenSearch`, `Ubuntu Normalizer`, `MISP`, `TheHive`, `SpiderFoot`) to `*_SSL_VERIFY=True` and fails closed on non-loopback plaintext `http://` (Malcolm, MISP, and TheHive default to `https://`; SpiderFoot defaults to loopback `http://localhost:5001`; Ubuntu normalizer is blank/disabled by default); startup validator rejects any enabled non-loopback `http://` service unless `ALLOW_PLAINTEXT_LAN_HTTP=True` (which logs a structured warning); loopback `http://` (local Ollama / Reranker) remains permitted | `backend/core/tls.py` (`resolve_tls_verify`, `is_loopback_url`), `backend/core/config.py` (`validate_tls_settings`), `backend/startup/collectors.py`, `backend/api/perf.py`, `backend/services/intel/misp_sync.py`, `backend/services/thehive_client.py`, `backend/services/spiderfoot_client.py` | `tests/security/test_tls_policy.py` (11 tests covering defaults, plaintext rejection, opt-in warning, loopback allowance, CA bundle propagation) | **Implemented & Verified** |
| **Phase 1 — Reverse Proxy TLS Termination & Loopback Binding** | Backend defaults to `HOST=127.0.0.1`; Caddy `2.11.9-alpine` terminates HTTPS with security headers and SSE streaming support; `DEV_AUTH_BYPASS=True` is hard-rejected on non-loopback bind addresses | `config/caddy/Caddyfile`, `docker-compose.yml`, `backend/core/config.py` | `tests/unit/test_config.py`, `tests/security/test_auth.py` | **Implemented & Verified** |
| **Phase 1 — Private Home-Lab PKI (`INTERNAL_CA_BUNDLE`)** | Operators running self-signed LAN services point `INTERNAL_CA_BUNDLE=/path/to/ca.pem` so every internal TLS client validates certificates against their private CA (startup fails clearly if the file is missing) | `backend/core/tls.py`, `backend/core/config.py` | `tests/security/test_tls_policy.py::test_ca_bundle_resolved_when_present_and_fails_when_missing`, `test_settings_rejects_missing_ca_bundle` | **Operator-Configured / Partial** *(Requires operator to provision their LAN CA PEM file and set `INTERNAL_CA_BUNDLE` in `.env`)* |
| **Phase 2 — Enterprise ZTNA Broker / Software-Defined Microsegmentation Fabric** | Dynamic per-flow SDN/mTLS mesh across multi-zone enterprise VPCs | — | — | **Out of Scope** *(Single workstation + optional two-box home LAN behind IPFire)* |

---

### 6. Automation & Orchestration Pillar

*ZIGs focus: Guardrailed SOAR execution, human-in-the-loop (HITL) enforcement gates, auditable playbooks, and continuous CI compliance enforcement.*

| ZIGs Phase / Capability | Control in AI-SOC-Brain | Implementing Code | Verifying Test / CI Gate | Status |
|-------------------------|-------------------------|-------------------|--------------------------|--------|
| **Phase 1 — Human-in-the-Loop (HITL) Enforcement Policy Gate** | Conservative NIST SP 800-61r2 defaults: `ENFORCEMENT_LEARNING_MODE=True` (observe-only) and `ENFORCEMENT_REQUIRE_APPROVAL=True`, plus confidence floor (`0.85`), rolling rate limit (`3/hr`), and RFC-1918 safelist CIDRs | `backend/enforcement/policy.py` (`EnforcementPolicy`), `backend/core/config.py` | `tests/unit/test_enforcement_policy.py` | **Implemented & Verified** *(Operator explicitly flips `ENFORCEMENT_LEARNING_MODE=False` after baseline validation)* |
| **Phase 1 — Analyst-Gated SOAR Playbooks & Recommendation Artifact Store** | 30 built-in IR playbooks (CISA/NIST/DART/community) with step-by-step analyst confirmation, SSE progress streaming, JSON-schema-validated AI recommendations (`contracts/recommendation.schema.json`), and firewall execution receipts | `backend/api/playbooks.py`, `backend/api/recommendations.py`, `backend/api/receipts.py`, `contracts/recommendation.schema.json` | `tests/unit/test_playbook_execution.py`, `tests/unit/test_playbook_provenance.py` | **Implemented & Verified** |
| **Phase 1 — Automated Continuous Compliance CI Gates** | `ci.yml` runs on `main`, `feature/**`, and `fix/**` (and PRs to `main`), while `compliance.yml` runs on pushes/PRs to `main` — enforcing `ruff`, all 6 pytest suites (`unit`, `security`, `scenarios`, `architecture`, `ai`, `sigma_smoke`), `>= 70%` repo coverage and `>= 80%` security-critical coverage gates, `pip-audit`, `gitleaks`, Caddy digest gate, CycloneDX SBOMs, `doc-drift-gate`, and frontend `svelte-check` + Vite build | `.github/workflows/ci.yml`, `.github/workflows/compliance.yml` | GitHub Actions (`CI` + `Regulated Compliance Gate`) | **Implemented & Verified** |
| **Phase 2 — Autonomous Multi-System Policy Orchestration Engine** | Cross-enterprise automated quarantine across IAM, EDR, and cloud control planes | — | — | **Out of Scope** *(Intentionally human-gated single-analyst SOC)* |

---

### 7. Visibility & Analytics Pillar

*ZIGs focus: Comprehensive telemetry ingestion, behavioral baselining, detection engineering, self-monitoring (meta-detections), and tamper-evident audit trails.*

| ZIGs Phase / Capability | Control in AI-SOC-Brain | Implementing Code | Verifying Test / CI Gate | Status |
|-------------------------|-------------------------|-------------------|--------------------------|--------|
| **Discovery / Phase 1 — Multi-Source Telemetry & Sigma v2 Detection** | Normalized ingestion (EVTX, JSON/NDJSON, CSV, osquery, Windows Event Log, IPFire syslog/Suricata EVE, Malcolm/Zeek) evaluated by `pySigma 2.5.0` rules + Sigma v2 correlation rules (port scan, brute force, beaconing, chains), guarded by a 0-rule HTTP 422 check on `POST /api/detect/run` and validated end-to-end against 7 APT/attack scenarios | `ingestion/normalizer.py`, `detections/matcher.py`, `backend/api/detect.py` (`POST /api/detect/run` 0-rule guard), `correlation/` | `tests/scenarios/test_attack_scenarios.py`, `tests/sigma_smoke/`, `tests/unit/test_sigma_guard.py` | **Implemented & Verified** |
| **Phase 1 — Platform Self-Monitoring (Meta-Detections) & Audit Trails** | Dedicated Sigma meta-rules monitor authentication failure bursts, LLM token spikes, and vector-store collection deletions; structured JSON logging with daily rotation (`TimedRotatingFileHandler`), `logs/llm_audit.jsonl`, DuckDB `llm_calls`, and SQLite `llm_provenance` | `detections/sigma/meta/auth_failure_burst.yml`, `detections/sigma/meta/llm_token_spike.yml`, `detections/sigma/meta/collection_delete.yml`, `backend/services/ollama_client.py` | `tests/sigma_smoke/test_meta_rules.py`, `tests/unit/test_ollama_audit.py`, `tests/unit/test_llm_provenance.py` | **Implemented & Verified** |
| **Phase 2 — Streaming Behavioral Analytics & Graph Attack-Path Analysis** | Online per-entity anomaly scoring (`river`) with trend sparklines, SQLite entity graph + Cytoscape fCoSE attack paths, MITRE ATT&CK coverage matrix, and Atomic Red Team validation tracking | `backend/api/anomaly.py`, `backend/api/graph.py`, `backend/api/attack.py`, `backend/api/atomics.py` | `tests/unit/` (anomaly, graph, attack coverage, atomics suites) | **Implemented & Verified** |
| **Phase 2 — Enterprise SIEM Federation & Immutable WORM Off-Box Log Sink** | Multi-region SIEM federation and cloud WORM audit replication | — | — | **Out of Scope** *(Optional local backup via `scripts/backup-soc-brain.ps1`)* |

---

## Operator Hardening Checklist (Transitioning From Dev to Production)

1. Set `DEV_AUTH_BYPASS=false` and generate a 32+ char `SIGNING_SECRET` in `.env`.
2. Provision a named admin operator with TOTP MFA:
   ```bash
   uv run python scripts/bootstrap_operator.py --username admin --role admin --enable-totp
   ```
3. Pin local Ollama model digests (`OLLAMA_MODEL_DIGEST`, `OLLAMA_EMBEDDING_DIGEST`) and set `OLLAMA_ENFORCE_DIGEST=true`.
4. If connecting a LAN Malcolm/MISP/TheHive/SpiderFoot host with a private CA, place the root CA PEM on disk and set `INTERNAL_CA_BUNDLE=/path/to/ca.pem` (keep `ALLOW_PLAINTEXT_LAN_HTTP=false` and all `*_SSL_VERIFY=true`).
5. On Windows, run `scripts/configure-acls.ps1` and `scripts/configure-firewall.ps1` to lock down `data/` permissions and block external access to Ollama `:11434`.
6. Keep `ENFORCEMENT_LEARNING_MODE=true` during the initial 30-day baseline before transitioning to human-approved active enforcement (`ENFORCEMENT_LEARNING_MODE=false`, `ENFORCEMENT_REQUIRE_APPROVAL=true`).

---

## Related Authoritative Documents

- [Security Claims & Test Traceability](SECURITY_CLAIMS.md)
- [AI Governance Policy](AI_GOVERNANCE.md)
- [Threat Model](../THREAT_MODEL.md)
- [Architecture Decision Log](decision-log.md)
- [Reproducibility & SBOM Baseline](reproducibility.md)

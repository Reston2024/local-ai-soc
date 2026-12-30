# STATUS.md — Single Source of Truth

**Last Updated:** 2026-12-29  
**Release:** `v1.3.0` — Security, Stack & Zero Trust Hardening Baseline  
**Canonical Phase:** **Phase 53** (Privacy Monitoring) complete — synchronized with [`governance/release_state.yaml`](governance/release_state.yaml)

---

## Milestone Summary

| Milestone | Scope | Status | Date | Highlights |
|-----------|-------|--------|------|------------|
| **v1.0** | Phases 1–30 | ✅ COMPLETE | 2026-04-08 | Core SOC platform, Sigma/DuckDB, graph correlation, SOAR, RBAC, Caddy TLS |
| **v1.1** | Phases 31–46 | ✅ COMPLETE | 2026-04-13 | Malcolm NSM, Zeek SPAN, hunting, IOC feeds, assets, River anomaly, agentic investigation, 30 playbooks |
| **v1.2** | Phases 47–53 | ✅ COMPLETE | 2026-04-19 | SPA routing, Hayabusa, Chainsaw, MISP, SpiderFoot, TheHive, Privacy Monitoring (Phase 53), `bge-m3` + Reranker |
| **v1.3** | Hardening & Modernization | ✅ COMPLETE | 2026-12-29 | Zero-CVE embedded `DuckDBVectorStore` (ChromaDB removed), DuckDB 2.0.1 LTS / FastAPI 0.170.3 / Vite 8 / Svelte 5.63, deprecation removals + Sign-In modal, fail-closed internal TLS, NSA 2026 ZIGs alignment, CycloneDX SBOMs (`AG-001`), `AG-005`/`AG-006` closed |

---

## Key Metrics (Verified 2026-12-29)

| Metric | Value | Notes |
|--------|-------|-------|
| **Test suites passing** | `1,438 passed`, `3 skipped`, `16 xpassed`, `0 failed`, `0 xfailed` | All 6 suites: `unit`, `security`, `scenarios`, `architecture`, `ai`, `sigma_smoke` |
| **Security-critical coverage** | `91.19%` (`>= 80%` gate ✅) | `backend.core.auth` 94%, `ingestion.normalizer` 93%, `backend.api.ingest` 87% |
| **Repo-wide coverage** | `66.11%` (target `70%` — pre-existing legacy debt) | Newly added v1.3 modules are 92–95% covered; legacy coverage expansion tracked as `TD-004` |
| **`pip-audit` CVEs** | `0` critical/high CVEs | `CVE-2026-4539` fixed in `pygments==2.21.1`; all 4 ChromaDB CVEs eliminated; 1 moderate upstream-unfixed advisory `CVE-2026-137940` (`pillow==13.0.0`, unreachable `PIL.ImageMath` path) documented in `governance/release_state.yaml` |
| **`npm audit`** | `0` vulnerabilities | Node 24 LTS, Vite `8.4.6`, Svelte `5.63.1`, TypeScript `5.9.3` |
| **CycloneDX SBOMs (`AG-001`)** | Python (CDX 1.6, 148 components) + Dashboard npm (CDX 1.5, 126 components) | Generated and uploaded as 90-day artifacts in `.github/workflows/compliance.yml` |
| **Dashboard views** | `21` Svelte 5 views | Includes `SignInModal.svelte` (API key + conditional 6-digit `X-TOTP-Code`) |
| **Canonical completed phase** | **Phase 53** (Privacy Monitoring) | Planned next: Phase 54 (Outbound Alerting), Phase 55 (LLM Fine-tuning) |

---

## Phase Completion Log

### v1.0 — Foundation (Phases 1–30)

| Phase | Name | Status | Date |
|-------|------|--------|------|
| 1 | Foundation — FastAPI, DuckDB, SQLite, vector store | ✅ | 2026-03-15 |
| 2 | Ingestion — EVTX/JSON/CSV/osquery parsers | ✅ | 2026-03-15 |
| 3 | Detection + RAG — Sigma/pySigma, semantic RAG | ✅ | 2026-03-15 |
| 4 | Graph + Correlation — SQLite graph, Union-Find | ✅ | 2026-03-16 |
| 5 | Dashboard — Svelte 5 SPA | ✅ | 2026-03-16 |
| 6 | Hardening — Caddy HTTPS, type safety, coverage | ✅ | 2026-03-16 |
| 7 | Investigation Engine — RAG, timeline, attack chain | ✅ | 2026-03-16 |
| 8 | SOC Brain — full investigation platform, APT fixture | ✅ | 2026-03-17 |
| 9 | Intelligence — risk scorer, anomaly rules, LLM explanations | ✅ | 2026-03-22 |
| 10 | Compliance Hardening — Bearer auth, audit logging, CI, ACLs | ✅ | 2026-03-24 |
| 11 | Cleanup + Coverage — `backend/src/` deleted | ✅ | 2026-03-26 |
| 12 | API Hardening — parser coverage, API security | ✅ | 2026-03-27 |
| 13 | SOC Metrics + KPIs — metrics API, dashboard KPI widgets | ✅ | 2026-03-28 |
| 14 | LLMOps + AI Copilot — evaluation harness, investigation chat | ✅ | 2026-03-28 |
| 15 | Attack Graph UI — Cytoscape.js fCoSE, risk scoring, MITRE overlay | ✅ | 2026-03-29 |
| 16 | Security Hardening — auth, citation verification, injection scrubbing | ✅ | 2026-03-31 |
| 17 | SOAR & Playbook Engine — NIST IR playbooks, SSE, PlaybooksView | ✅ | 2026-03-31 |
| 18 | Reporting & Compliance — PDF, MITRE heatmap, NIST CSF 2.0 | ✅ | 2026-04-01 |
| 19 | Identity & RBAC — operator table, bcrypt, role-based guards | ✅ | 2026-04-01 |
| 20 | Schema Standardisation — ECS/OCSF alignment, NormalizedEvent | ✅ | 2026-04-02 |
| 21 | Evidence Provenance — SHA-256 hashing, chain-of-custody audit | ✅ | 2026-04-02 |
| 22 | AI Lifecycle Hardening — model drift, grounding scores, LLMOps | ✅ | 2026-04-03 |
| 23 | Firewall Telemetry — IPFire syslog + Suricata EVE parsers | ✅ | 2026-04-03 |
| 23.5 | Security Hardening — 18 expert panel findings closed | ✅ | 2026-04-05 |
| 24 | Recommendation Artifact Store — approve/dispatch pipeline | ✅ | 2026-04-05 |
| 25 | Receipt Ingestion — firewall receipts → case state propagation | ✅ | 2026-04-06 |
| 26 | Graph Schema Versioning — `firewall_zone`, `network_segment` entities | ✅ | 2026-04-06 |
| 27 | Malcolm NSM Integration — MalcolmCollector, OpenSearch polling | ✅ | 2026-04-07 |
| 28 | Dashboard Integration Fixes — RAG SSE, event search, routing | ✅ | 2026-04-08 |
| 29 | Missing Phase Verifiers — phase verification audit | ✅ | 2026-04-08 |
| 30 | Final Security + Sign-Off — Sigma guard, Caddy digest pin | ✅ | 2026-04-08 |

### v1.1 — Live Telemetry & Intelligence (Phases 31–46)

| Phase | Name | Status | Date |
|-------|------|--------|------|
| 31 | Malcolm Real Telemetry — EVE JSON expanded, all types | ✅ | 2026-04-09 |
| 32 | Real Threat Hunting — HuntingView API, live DuckDB queries | ✅ | 2026-04-09 |
| 33 | Real Threat Intelligence — IOC feed ingestion, enrichment | ✅ | 2026-04-09 |
| 34 | Asset Inventory — asset discovery, inventory API + view | ✅ | 2026-04-10 |
| 35 | SOC Completeness — auto-triage, coverage gaps, SOC score | ✅ | 2026-04-10 |
| 36 | Zeek Full Telemetry — SPAN port active (Netgear GS308E), Zeek live | ✅ | 2026-04-10 |
| 37 | Analyst Report Templates — structured incident report PDF | ✅ | 2026-04-11 |
| 38 | CISA Playbook Content — 15 CISA advisory playbooks | ✅ | 2026-04-11 |
| 39 | MITRE CAR Analytics — CAR analytic rule integration | ✅ | 2026-04-12 |
| 40 | Atomic Red Team Validation — ART test execution + coverage | ✅ | 2026-04-12 |
| 41 | Threat Map Overhaul — geographic IP map, live pins | ✅ | 2026-04-12 |
| 42 | Streaming Behavioral Profiles — per-entity baseline, anomaly score | ✅ | 2026-04-12 |
| 43 | Sigma v2 Correlation Rules — chain detection, YAML-driven | ✅ | 2026-04-13 |
| 44 | Analyst Feedback Loop — River ML, feedback API, verdict KPIs | ✅ | 2026-04-13 |
| 45 | Agentic Investigation — `smolagents` + Ollama, 7-tool pipeline | ✅ | 2026-04-13 |
| 46 | 30-Playbook Library Expansion — CISA/NIST expanded set | ✅ | 2026-04-13 |

### v1.2 — Extended Integrations & Privacy (Phases 47–53)

| Phase | Name | Status | Date |
|-------|------|--------|------|
| 47 | SPA Routing Hardened — Caddy + backend catch-all | ✅ | 2026-04-14 |
| 48 | Hayabusa EVTX Threat Hunting — binary integration, scan API | ✅ | 2026-04-14 |
| 49 | Chainsaw Windows Event Log Analysis — rule-based EVTX hunting | ✅ | 2026-04-15 |
| 50 | MISP Threat Intelligence — IOC sync & enrichment | ✅ | 2026-04-16 |
| 51 | SpiderFoot OSINT Investigation — scan API & InvestigationView | ✅ | 2026-04-16 |
| 52 | TheHive Case Management — Cortex, MISP connector, auto-cases | ✅ | 2026-04-17 |
| 53 | **Phase 53 — Privacy Monitoring** — EasyPrivacy + Disconnect.me blocklist (49,931 domains), HTTP/DNS tracker detection, `PrivacyView.svelte`, `bge-m3` + Reranker integration | ✅ | 2026-04-19 |

### Planned Next Phases

| Phase | Name | Status |
|-------|------|--------|
| 54 | Outbound Alerting (email/Slack/PagerDuty) | 🔲 Planned |
| 55 | LLM Fine-tuning (`foundation-sec:8b`) | 🔲 Planned |

---

## Runtime Components & Optional LAN Integrations

| Component | Mode | Endpoint / Storage | Notes |
|-----------|------|--------------------|-------|
| DuckDB Event Store | Embedded (`2.0.1` LTS) | `data/events.duckdb` | `enable_external_access=false`, write queue |
| `DuckDBVectorStore` | Embedded (`2.0.1` LTS) | `data/vectors.duckdb` | Replaces ChromaDB (0 CVEs); `array_cosine_similarity` + `_admin_override` guard |
| SQLite Graph & Auth | Embedded (WAL) | `data/graph.sqlite3` | Entities, detections, operators (`bcrypt 5.1.0`), TOTP L2 replay cache, provenance |
| Ollama Local AI | Native GPU | `http://127.0.0.1:11434` | `qwen3:14b`, `foundation-sec:8b`, `bge-m3` |
| Passage Reranker | Optional microservice | `http://127.0.0.1:8100` | `BAAI/bge-reranker-v2-m3` (`scripts/start_reranker.py`) |
| Caddy Reverse Proxy | Docker (digest-pinned) | `https://localhost` | `caddy:2.11.9-alpine@sha256:003a9780...` |
| Malcolm NSM / OpenSearch | Optional LAN (TLS) | `https://<malcolm-host>:9200` | Fail-closed TLS (`INTERNAL_CA_BUNDLE`) |
| MISP / TheHive / SpiderFoot | Optional LAN (TLS) | `https://<collector-host>:*` | Fail-closed TLS (`*_SSL_VERIFY=true`) |

---

## Compliance & Zero Trust Alignment

| Framework | Coverage | Authoritative Document |
|-----------|----------|------------------------|
| **NSA 2026 ZIGs (7 Pillars)** | Discovery + Phase 1/2 falsifiable mapping | [`docs/ZERO_TRUST_ALIGNMENT.md`](docs/ZERO_TRUST_ALIGNMENT.md) |
| **Security Claims Traceability** | Every claim mapped to code, test, or CI gate | [`docs/SECURITY_CLAIMS.md`](docs/SECURITY_CLAIMS.md) |
| **AI Governance / NIST AI RMF** | 4-model inventory, SHA-256 prompt templates, HITL gates, kill-switch | [`docs/AI_GOVERNANCE.md`](docs/AI_GOVERNANCE.md) |
| **NIST SP 800-53 Rev 5.2.0 / CSF 2.0 / 800-61r2** | CI gates (`compliance.yml`), Sigma/SOAR/reporting, HITL enforcement gate | [`docs/reproducibility.md`](docs/reproducibility.md) |

---

## Known Tech Debt & Open Follow-Ups (Non-Blocking)

| Item | Tracking | Notes |
|------|----------|-------|
| Pre-existing legacy repo-wide coverage (`66.11%` vs `70%`) | `TD-004` | New v1.3 modules are 92–95% covered and security-critical modules are `91.19% >= 80%`; legacy module tests + monolith decomposition (`sqlite_store.py`, `report_templates.py`) planned next |
| Multi-request browser TOTP session-exchange tokens | `TD-005` | Per-request `X-TOTP-Code` with persistent replay protection is enforced today |
| Optional SLSA build provenance signing | `AG-002` | Low priority for local single-analyst deployment |
| Live end-to-end LLM adversarial / hallucination eval probe | `PARTIAL-001` / `UNTESTED-001` | Unit guardrails pass (0 xfails); live Ollama eval harness follow-up |
| Historical phase planning archive | Git history | `.planning/` (8.6 MB) was removed from the working tree in v1.3; full phase plan/verification history remains preserved in git history |

---

## Reproducibility

See [`docs/reproducibility.md`](docs/reproducibility.md) for pinned dependency versions, CycloneDX SBOM generation commands, and DuckDB `1.x` → `2.0` upgrade instructions.

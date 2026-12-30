<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
  <img alt="AI-SOC-Brain — Local-First Cybersecurity Investigation Platform" src="docs/assets/banner-light.svg" width="880">
</picture>

<p><strong>Single-analyst, local-first AI cybersecurity investigation platform — zero cloud, zero telemetry, end-to-end verified.</strong></p>

<p>
  <a href="https://github.com/Reston2024/local-ai-soc/actions/workflows/ci.yml"><img src="https://github.com/Reston2024/local-ai-soc/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/Reston2024/local-ai-soc/actions/workflows/compliance.yml"><img src="https://github.com/Reston2024/local-ai-soc/actions/workflows/compliance.yml/badge.svg" alt="Compliance Gate"></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/DuckDB-2.0%20LTS-FFF000?logo=duckdb&logoColor=black" alt="DuckDB 2.0 LTS">
  <img src="https://img.shields.io/badge/Svelte-5-FF3E00?logo=svelte&logoColor=white" alt="Svelte 5">
  <a href="docs/ZERO_TRUST_ALIGNMENT.md"><img src="https://img.shields.io/badge/NSA%202026%20ZIGs-7%20Pillars-0F766E" alt="NSA 2026 ZIGs"></a>
</p>

<p>
  <a href="#quick-start">Quick Start</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#security-privacy--nsa-2026-zero-trust">Security &amp; Zero Trust</a> ·
  <a href="#core-capabilities">Capabilities</a> ·
  <a href="#documentation">Documentation</a>
</p>

</div>

---

**Release:** `v1.3.0` (Security, Stack & Zero Trust Hardening Baseline) — **Phase 53** (Privacy Monitoring) complete. Canonical state and metrics live in [`STATUS.md`](STATUS.md) and [`governance/release_state.yaml`](governance/release_state.yaml).

---

## Quick Start

> [!NOTE]
> Requires **Python 3.12** via `uv` (`>=3.12,<3.13`; Python 3.14 breaks PyO3 deps `pySigma`/`evtx`) and **Node.js 24 LTS** for the dashboard.

```bash
# 1. Clone and install dependencies
git clone https://github.com/Reston2024/local-ai-soc.git AI-SOC-Brain
cd AI-SOC-Brain
uv python install 3.12 && uv sync --group dev

# 2. Pull local Ollama models
ollama pull qwen3:14b && ollama pull bge-m3 && ollama pull foundation-sec:8b

# 3. Copy loopback dev config (boots cleanly with DEV_AUTH_BYPASS=true on 127.0.0.1)
cp config/.env.example .env

# 4. Start FastAPI backend (:8000) and Svelte 5 dashboard (:5173)
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
npm --prefix dashboard install && npm --prefix dashboard run dev
```

Open **`http://localhost:5173/app/`**, then ingest sample events and run Sigma detections:

```bash
curl -X POST http://127.0.0.1:8000/api/ingest/file -F "file=@fixtures/ndjson/sample_events.ndjson"
curl -X POST http://127.0.0.1:8000/api/detect/run
```

> [!IMPORTANT]
> **Production Mode:** `DEV_AUTH_BYPASS=true` is rejected on non-loopback `HOST`. Before production or Caddy HTTPS (`scripts\start.cmd` → `https://localhost`):
> 1. Set `DEV_AUTH_BYPASS=false` and a 32+ char `SIGNING_SECRET` (`python -c "import secrets; print(secrets.token_hex(32))"`).
> 2. Create a named admin operator: `uv run python scripts/bootstrap_operator.py --username admin --role admin --enable-totp`.
> 3. Authenticate in the dashboard Sign-In modal with your API key (and 6-digit `X-TOTP-Code` when TOTP is enabled).

---

## Architecture

All inference, columnar analytics, embedded vectors, Sigma detection, and attack-graph correlation run locally. An optional LAN collector (Malcolm NSM, MISP, TheHive, SpiderFoot) feeds telemetry and enrichment over verified TLS.

```mermaid
flowchart LR
    subgraph LAN["Optional LAN Collector (Verified TLS)"]
        MAL["Malcolm NSM<br/>OpenSearch · Suricata · Zeek"]
        INT["Intel &amp; Case Ops<br/>MISP · TheHive · SpiderFoot"]
    end

    subgraph DESK["Workstation — AI-SOC-Brain (Local-First)"]
        CADDY["Caddy 2.11.9-alpine<br/>HTTPS · CSP · SSE"]
        SPA["Svelte 5 SPA<br/>21 Views · Sign-In"]
        API["FastAPI 0.170<br/>RBAC · TOTP · Sigma · SOAR"]
        EVT["DuckDB 2.0.1 LTS<br/>data/events.duckdb"]
        VEC["DuckDBVectorStore<br/>data/vectors.duckdb"]
        SQL["SQLite WAL<br/>data/graph.db"]
        OLL["Local Ollama GPU<br/>qwen3:14b · foundation-sec:8b · bge-m3"]
    end

    MAL -- "HTTPS (fail-closed)" --> API
    INT -- "HTTPS (fail-closed)" --> API
    SPA --> CADDY --> API
    API --> EVT
    API --> VEC
    API --> SQL
    API --> OLL
```

> [!TIP]
> **Upgrading from v1.2 / ChromaDB:** ChromaDB is removed and replaced by embedded `DuckDBVectorStore` (`data/vectors.duckdb`). DuckDB `2.0.1` reads existing `1.x` `events.duckdb` files cleanly; run `uv run python scripts/rebuild_vectors.py` once to rebuild `bge-m3` vectors (see [`docs/reproducibility.md`](docs/reproducibility.md) for optional DuckDB 2.0 compaction).

---

## Security, Privacy & NSA 2026 Zero Trust

AI-SOC-Brain maps controls transparently against all **7 pillars** of the **2026 NSA Zero Trust Implementation Guidelines (ZIGs)**—separating verified defaults, operator-configured controls, and out-of-scope enterprise features.

- **Identity & Access:** Named-operator `bcrypt` (`5.1.0`) API keys, 3-tier RBAC (`admin`/`analyst`/`viewer`), RFC 6238 TOTP (`X-TOTP-Code`) with SQLite replay protection, short-lived path-scoped `?dl=` tokens (`SIGNING_SECRET`), and Svelte 5 Sign-In modal. Legacy `AUTH_TOKEN`, `?token=`, and `bootstrap_admin_if_empty()` are removed.
- **Fail-Closed Internal TLS:** All 5 LAN clients (`Malcolm`, `MISP`, `TheHive`, `SpiderFoot`, `Ubuntu normalizer`) default to `*_SSL_VERIFY=true` and fail closed on non-loopback plaintext `http://` via `backend/core/tls.py` (with Malcolm, MISP, and TheHive defaulting to `https://`, SpiderFoot defaulting to loopback `http://localhost:5001`, Ubuntu normalizer blank/disabled by default, and `INTERNAL_CA_BUNDLE` supported for private home-lab CAs).
- **Hardened Embedded Data:** `DuckDBStore` and `DuckDBVectorStore` enforce `enable_external_access=false`; collection deletion requires `_admin_override=True` and triggers Sigma meta-detection tracking.
- **AI Safety & Supply Chain:** Prompt-injection scrubbing (Unicode NFC + base64 + exfiltration/jailbreak patterns), SHA-256 prompt provenance across all 7 templates (`prompts/copilot.py`), citation checks, optional model digest pinning, SHA-pinned CI workflows, digest-pinned Caddy, CycloneDX SBOMs (Python + npm), `pip-audit` (0 critical/high CVEs), `gitleaks`, and 6 pytest suites (`1,461 passed`, `71.51%` repo coverage, `91.19%` security-module coverage).

[**Zero Trust Alignment (7 Pillars)**](docs/ZERO_TRUST_ALIGNMENT.md) · [**Security Claims & Tests**](docs/SECURITY_CLAIMS.md) · [**AI Governance**](docs/AI_GOVERNANCE.md) · [**Threat Model**](THREAT_MODEL.md)

---

## Core Capabilities

- **Telemetry & Detection:** EVTX, JSON/NDJSON, CSV, osquery, Windows Event Log, IPFire syslog, Suricata EVE, Malcolm/Zeek; `pySigma 2.5.0` DuckDB backend + Sigma v2 correlation; Hayabusa & Chainsaw hunting; MITRE CAR & Atomic Red Team tracking.
- **Investigation & Local AI:** Union-Find clustering, Cytoscape fCoSE attack graph, SHA-256 evidence provenance, RAG Q&A (`qwen3:14b` + `bge-m3` + optional `BAAI/bge-reranker-v2-m3`), copilot chat (`foundation-sec:8b`), 7-tool `smolagents` agent, River behavioral anomaly scoring, and TP/FP feedback loop.
- **Response, Intel & Privacy:** 30 analyst-gated SOAR playbooks (CISA/NIST/DART), HITL enforcement policy gate, WeasyPrint PDF & MITRE heatmaps, MISP/TheHive/SpiderFoot integrations, Threat Map, and EasyPrivacy + Disconnect.me tracker monitoring.

<details>
<summary><strong>All 21 Dashboard Views (Svelte 5 SPA)</strong></summary>

| Group | View | Component | Scope |
|-------|------|-----------|-------|
| Monitor | Overview | `OverviewView.svelte` | Posture score, service health (`vectors`), KPIs |
| Monitor | Detections | `DetectionsView.svelte` | Sigma/correlation alerts, CAR, AI triage, TP/FP |
| Monitor | Events | `EventsView.svelte` | Full-text & field DuckDB event search |
| Monitor | Assets | `AssetsView.svelte` | Auto-discovered host/IP/segment inventory |
| Monitor | Privacy | `PrivacyView.svelte` | EasyPrivacy & Disconnect.me tracker monitoring |
| Investigate | Investigation | `InvestigationView.svelte` | Timeline, causality, copilot chat, OSINT, TheHive |
| Investigate | Attack Graph | `GraphView.svelte` | Cytoscape fCoSE graph, risk scores, Dijkstra paths |
| Investigate | Provenance | `ProvenanceView.svelte` | Evidence chain-of-custody & LLM provenance |
| Intelligence | Threat Intel | `ThreatIntelView.svelte` | MISP IOC sync, matching, OSINT enrichment |
| Intelligence | ATT&CK Coverage | `AttackCoverageView.svelte` | MITRE ATT&CK tactic/technique matrix |
| Intelligence | Hunting | `HuntingView.svelte` | Live DuckDB hunts, Hayabusa & Chainsaw EVTX scans |
| Intelligence | Threat Map | `MapView.svelte` | Geolocated Leaflet threat map |
| Intelligence | Atomics | `AtomicsView.svelte` | Atomic Red Team validation catalog |
| Intelligence | Anomaly Profiles | `AnomalyView.svelte` | River behavioral baselines & sparklines |
| Respond | Playbooks | `PlaybooksView.svelte` | 30 IR playbooks with analyst-gated SSE runs |
| Respond | Recommendations | `RecommendationsView.svelte` | Schema-validated AI recommendation queue |
| Respond | Reports | `ReportsView.svelte` | PDF reports, MITRE heatmap, NIST CSF 2.0, TheHive |
| Platform | Performance | `PerformanceView.svelte` | Backend, DuckDB, Ollama GPU, OpenSearch metrics |
| Platform | AI Query | `QueryView.svelte` | Streaming RAG Q&A with citation verification |
| Platform | Ingest | `IngestView.svelte` | File upload (`.evtx/.json/.ndjson/.csv`) & jobs |
| Platform | Settings | `SettingsView.svelte` | Operators (RBAC/TOTP), auth session, collectors |

</details>

<details>
<summary><strong>API Reference Overview</strong></summary>

All `/api/*` routes require `Authorization: Bearer <operator-key>` (+ `X-TOTP-Code` if TOTP enabled). Downloads use `?dl=` tokens from `POST /api/auth/download-token`. Only `/health/ping` (liveness) and `/health` (minimal `{status, timestamp}` unauthenticated) are accessible without auth.

| Domain | Endpoints |
|--------|-----------|
| Health & Auth | `GET /health/ping`, `GET /health`, `POST /api/auth/download-token`, `GET/POST/DELETE /api/operators` (+ `/rotate-key`, `/totp`) |
| Ingest & Events | `POST /api/ingest`, `POST /api/ingest/file`, `GET /api/ingest/status/{job_id}`, `GET/POST /api/events`, `POST /api/events/search`, `GET /api/export` |
| Detection & ML | `POST /api/detect/run`, `GET /api/detect`, `GET /api/correlate`, `GET /api/anomaly/score`, `GET /api/anomaly/trend`, `POST /api/feedback`, `GET /api/feedback/similar` |
| Investigation & AI | `POST /api/investigate`, `POST /api/investigate/auto`, `GET/POST /api/investigations`, `POST /api/investigations/{id}/chat`, `POST /api/query/ask/stream`, `POST /api/explain`, `POST /api/triage/run` |
| Graph & Intel | `GET /api/graph/global`, `GET /api/graph/{investigation_id}`, `GET /api/graph/traverse/{entity_id}`, `GET /api/causality`, `GET /api/top-threats`, `GET /api/assets`, `GET /api/privacy/*` |
| SOAR & Audit | `GET/POST /api/playbooks`, `POST /api/playbooks/{id}/run/{inv_id}`, `GET /api/playbook-runs/{run_id}/stream`, `GET/POST /api/recommendations`, `POST /api/receipts`, `GET /api/metrics`, `GET /api/provenance/*` |

Full inventory: [`docs/manifest.md`](docs/manifest.md).

</details>

<details>
<summary><strong>Development, Migration &amp; Ops Scripts</strong></summary>

```bash
uv run ruff check .
uv run pytest tests/unit/ tests/security/ tests/scenarios/ tests/architecture/ tests/ai/ tests/sigma_smoke/ -q
npm --prefix dashboard run check && npm --prefix dashboard run build
```

| Script | Purpose |
|--------|---------|
| `scripts/bootstrap_operator.py` | Create named operator (`--enable-totp` optional), print API key once |
| `scripts/rebuild_vectors.py` | Rebuild `data/vectors.duckdb` embeddings (`bge-m3`) |
| `scripts/start_reranker.py` | Start optional `BAAI/bge-reranker-v2-m3` service (`:8100`) |
| `scripts/start.cmd` / `stop.cmd` / `status.cmd` | Manage FastAPI + digest-pinned Caddy on Windows |
| `scripts/configure-acls.ps1` / `configure-firewall.ps1` | Harden `data/` ACLs and block non-loopback Ollama `:11434` |
| `scripts/backup-soc-brain.ps1` | Backup DuckDB, SQLite, and config files |

</details>

---

## Documentation

| Document | Scope |
|----------|-------|
| [STATUS.md](STATUS.md) · [governance/release_state.yaml](governance/release_state.yaml) | Canonical release state, phase history, metrics, assurance gaps |
| [docs/ZERO_TRUST_ALIGNMENT.md](docs/ZERO_TRUST_ALIGNMENT.md) | Honest 7-pillar NSA 2026 ZIGs mapping |
| [docs/SECURITY_CLAIMS.md](docs/SECURITY_CLAIMS.md) | Falsifiable security claims → code, tests, CI gates |
| [docs/AI_GOVERNANCE.md](docs/AI_GOVERNANCE.md) | Model inventory, SHA-256 prompt versioning, defense layers, kill-switch |
| [THREAT_MODEL.md](THREAT_MODEL.md) · [ARCHITECTURE.md](ARCHITECTURE.md) | Threat model & two-box system architecture |
| [docs/decision-log.md](docs/decision-log.md) · [docs/reproducibility.md](docs/reproducibility.md) | ADRs (`ADR-001`–`ADR-035`), pinned versions, SBOMs, DuckDB 2.0 guide |
| [DEPRECATION.md](DEPRECATION.md) · [docs/HARDWARE-SETUP.md](docs/HARDWARE-SETUP.md) | Completed removals & LAN collector hardware guide |

---

## License

Private — single-analyst internal security tooling.

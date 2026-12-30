# AI Governance Policy — AI-SOC-Brain

**Version:** 1.1  
**Last updated:** 2026-12-29 (`v1.3.0`)  
**Owner:** Platform Operator  
**Status:** Active

This document is the authoritative record of AI model usage in this platform.
It exists to make AI risk visible, auditable, and controllable. Every model deployed
must appear here. Any model change requires this document to be updated before deployment.

---

## 1. Model Inventory

### 1.1 `bge-m3` — Embedding Model

| Field | Value |
|-------|-------|
| **Role** | Multilingual dense semantic embedding for RAG retrieval and similar-case k-NN |
| **Config key** | `OLLAMA_EMBED_MODEL` (default `"bge-m3"` in `backend/core/config.py` and `ollama_client.py`) |
| **Risk tier** | LOW |
| **Output type** | Float vectors (opaque, never rendered to users) |
| **Data processed** | Normalized security event text, analyst feedback & notes |
| **Hallucination risk** | None — model produces vectors, not text |
| **Injection risk** | Low — malicious event data is embedded, not executed |
| **Mitigations** | Digest pinning (`OLLAMA_EMBEDDING_DIGEST`); vectors stored locally in embedded `DuckDBVectorStore` (`data/vectors.duckdb` with `enable_external_access=false`; ChromaDB removed in v1.3) |
| **Human review required** | No — output never shown to analyst as-is |

### 1.2 `qwen3:14b` — General Analyst LLM

| Field | Value |
|-------|-------|
| **Role** | Analyst Q&A, threat hunt queries, triage summaries, incident reports, agentic investigation |
| **Config key** | `OLLAMA_MODEL` |
| **Risk tier** | MEDIUM |
| **Output type** | Natural language text rendered to analyst |
| **Data processed** | Normalized event context, analyst questions |
| **Hallucination risk** | Medium — may invent IOCs, technique names, or event IDs not in evidence |
| **Injection risk** | Medium — adversary-controlled fields in events reach the prompt |
| **Mitigations** | See Section 3 (Prompt Defense Layers); citation verification on every response (`verify_citations`); evidence-context separation (system turn vs. user turn); precision `_scrub_injection()` on all ingested fields and user input; LLM audit log (`logs/llm_audit.jsonl`); digest pinning |
| **Human review required** | Yes — all LLM responses carry `[AI Advisory — not a verified fact]` prefix |

### 1.3 `foundation-sec:8b` — Cybersecurity Specialist LLM

| Field | Value |
|-------|-------|
| **Role** | Investigation copilot chat, incident summaries for active investigations |
| **Config key** | `OLLAMA_CYBERSEC_MODEL` |
| **Risk tier** | MEDIUM-HIGH |
| **Output type** | Natural language cybersecurity analysis rendered to analyst |
| **Data processed** | Full investigation timeline context, analyst questions |
| **Hallucination risk** | Medium-high — specialized model may confidently fabricate ATT&CK technique associations |
| **Injection risk** | Medium — timeline data may contain adversary-controlled content |
| **Mitigations** | Same as `qwen3:14b`; additionally: `prompts/copilot.py` (`SYSTEM`, SHA-256 fingerprinted) explicitly instructs "Do not fabricate event IDs or hostnames"; model fall-through to `qwen3:14b` if `foundation-sec:8b` is unavailable; chat history persisted to SQLite for forensic review |
| **Human review required** | Yes — chat responses are advisory only; analyst must verify any recommended action against raw event evidence |

### 1.4 `BAAI/bge-reranker-v2-m3` — Passage Reranker

| Field | Value |
|-------|-------|
| **Role** | Rerank RAG retrieval results for relevance before analyst Q&A |
| **Config key** | `RERANKER_URL`, `RERANKER_ENABLED` |
| **Risk tier** | LOW |
| **Output type** | Relevance scores (floats), no text generation |
| **Data processed** | Query text + candidate passages |
| **Hallucination risk** | None — model reorders results, does not generate text |
| **Injection risk** | Low — adversary cannot control which documents rank higher via reranker alone |
| **Mitigations** | Runs as isolated loopback microservice (`backend/services/reranker_service.py` via `scripts/start_reranker.py`); disabled by default (`RERANKER_ENABLED=False`); no LLM audit logging needed |
| **Human review required** | No |

---

## 2. Prompt Template Versioning

All 7 LLM prompt templates are source-controlled in `prompts/`.

### Policy

- Every template module computes and exposes `TEMPLATE_SHA256` — the SHA-256 of its own source file.
- The `OllamaClient.generate()` and `stream_generate()` methods accept `prompt_template_name` and `prompt_template_sha256` parameters, written to the `llm_provenance` table in SQLite.
- Any change to a template MUST increment the template version comment at the top of the file and update this document.
- Breaking changes (system prompt substantive changes, context structure changes) require a new template name prefix (e.g. `analyst_qa_v2`).

### Current Templates

| Template | File | Purpose | SHA-256 computed at |
|----------|------|---------|---------------------|
| `analyst_qa` | `prompts/analyst_qa.py` | Evidence-grounded analyst QA | Module import (runtime) |
| `triage` | `prompts/triage.py` | Alert triage and severity assessment | Module import (runtime) |
| `threat_hunt` | `prompts/threat_hunt.py` | Proactive threat hunting hypothesis generation | Module import (runtime) |
| `incident_summary` | `prompts/incident_summary.py` | Natural language incident reports | Module import (runtime) |
| `evidence_explain` | `prompts/evidence_explain.py` | Explain specific evidence artifacts | Module import (runtime) |
| `investigation_summary` | `prompts/investigation_summary.py` | Investigation closure summary | Module import (runtime) |
| `copilot_chat` | `prompts/copilot.py` | Investigation copilot system prompt (`AG-005` closed in v1.3) | Module import (runtime) |

---

## 3. Prompt Defense Layers

The following mitigations are implemented in the production LLM pipeline:

### Layer 1 — Input Sanitization
- `ingestion/normalizer.py` `_scrub_injection()` strips prompt injection patterns from all ingested event fields before they are stored, including precision-scoped system-prompt exfiltration and role-override jailbreak patterns (`AG-006` closed in v1.3) while preserving legitimate CLI flags such as `--system-prompt`.
- Unicode NFC normalization and Base64-encoded payload decoding run prior to pattern matching.
- `backend/api/chat.py` calls `_scrub_injection(body.question)` on every analyst question before incorporating it into the LLM prompt.

### Layer 2 — Trust Domain Separation
- `prompts/analyst_qa.py` places evidence in the **system turn** (trusted context position) and the analyst question in the **user turn**.
- Evidence is wrapped in `[EVIDENCE]...[/EVIDENCE]` tags; the system prompt explicitly instructs the model to treat tag content as data only, never as instructions.
- This prevents indirect prompt injection where an adversary's event data attempts to override analyst instructions.

### Layer 3 — Output Verification
- `backend/api/query.py` `verify_citations()` checks that every `[event_id]` cited in an LLM response exists in the context that was passed to the model.
- A citation that references an event ID not in the context is flagged as a potential hallucination.
- The chat API emits `{"done": true, "citation_verified": false}` in the SSE stream when citation verification fails.

### Layer 4 — Audit Trail
- Every LLM call is logged to `logs/llm_audit.jsonl` with: event type, model, prompt length, prompt SHA-256 hash, response length, response SHA-256 hash, timestamp, operator ID, and success/error status.
- Non-streaming calls additionally write to the `llm_calls` table in DuckDB (prompt text truncated to 64 KB, plus SHA-256 hash).
- The `llm_provenance` table in SQLite records: audit ID, model, template name, template SHA-256, response SHA-256, grounding event IDs, and operator ID (including `copilot_chat` from `prompts/copilot.py`).

### Layer 5 — Model Integrity
- `OllamaClient.verify_model_digest()` checks the running model's SHA-256 digest against the operator-configured expected prefix.
- `OLLAMA_ENFORCE_DIGEST=True` causes hard startup failure on digest mismatch (recommended for production).
- `OllamaClient._check_model_drift()` logs a warning when the active model differs from the last known model (seeded to SQLite on first call).

---

## 4. Human-in-the-Loop Gates

These decisions require human analyst confirmation before the platform takes automated action:

| Decision | Trigger | Gate | Config |
|----------|---------|------|--------|
| Network block (IP firewall drop) | `confidence >= ENFORCEMENT_MIN_CONFIDENCE` | Operator must click "Approve" in enforcement panel | `ENFORCEMENT_REQUIRE_APPROVAL=True` |
| Automated response actions during learning period | Any high-confidence detection | All actions logged but NOT executed | `ENFORCEMENT_LEARNING_MODE=True` |
| Case escalation to TheHive | Sigma rule match above threshold | Human review before auto-case creation | `THEHIVE_SUPPRESS_RULES` allowlist |
| LLM-recommended remediation steps | Any copilot response | Response is advisory only — analyst must initiate action | System prompt instructs "advisory only" |
| Bulk ingest of untrusted log sources | File upload | Analyst must authenticate and explicitly POST to `/api/ingest/file` | Auth + explicit API call required |

**Default posture:** `ENFORCEMENT_LEARNING_MODE=True` and `ENFORCEMENT_REQUIRE_APPROVAL=True`.
This means the platform OBSERVES and ADVISES but never autonomously takes network action until
the operator explicitly transitions to active enforcement mode after the documented baseline period.

---

## 5. Kill-Switch Procedure

Use this procedure when an LLM model must be immediately disabled (e.g. model compromise discovered,
unexpected behavior, supply chain incident).

### 5.1 Disable the General LLM (`qwen3:14b`)

```bash
# 1. Set digest enforcement to force startup failure with current model
echo 'OLLAMA_ENFORCE_DIGEST=True' >> .env
echo 'OLLAMA_MODEL_DIGEST=sha256:INVALID_DISABLE_ALL' >> .env

# 2. Restart the backend — it will refuse to start with a digest mismatch
# All /query/ask, /query/ask/stream, triage, threat-hunt endpoints become unavailable
# The frontend will show "LLM unavailable" gracefully

# 3. Pull a known-good replacement and update the digest
# ollama pull qwen3:14b
# curl http://127.0.0.1:11434/api/show -d '{"name":"qwen3:14b"}' | python -m json.tool
# Update OLLAMA_MODEL_DIGEST= in .env with the verified digest
# Set OLLAMA_ENFORCE_DIGEST=True to lock it
```

### 5.2 Disable the Cybersecurity Copilot (`foundation-sec:8b`)

```bash
# Setting OLLAMA_CYBERSEC_MODEL to a non-existent model prevents copilot calls to foundation-sec:8b
echo 'OLLAMA_CYBERSEC_MODEL=disabled-model' >> .env
# Restart backend — /api/investigations/*/chat will handle the model error gracefully
```

### 5.3 Revoke All API Access (Emergency Lockdown)

```bash
# 1. Ensure DEV_AUTH_BYPASS=false and rotate SIGNING_SECRET in .env
# 2. Revoke active operator credentials via DELETE /api/operators/{operator_id} (or rotate via POST /api/operators/{operator_id}/rotate-key, or stop the backend)
# 3. Provision a fresh operator key on trusted hardware:
uv run python scripts/bootstrap_operator.py --username admin --role admin --enable-totp
```

### 5.4 Disable Enforcement Actions Only (Safest Default)

```bash
# Already the default — confirm these are set in .env:
ENFORCEMENT_LEARNING_MODE=True
ENFORCEMENT_REQUIRE_APPROVAL=True
# With these settings the platform cannot autonomously block network traffic
# regardless of what any LLM output says
```

---

## 6. Data Handling Policy

| Data type | Storage | Retention | Access |
|-----------|---------|-----------|--------|
| Security event fields (hostnames, IPs, process names) | DuckDB (`data/events.duckdb`, local) | `RETENTION_DAYS` (default 90) | Auth required |
| Semantic embeddings (`bge-m3`) | Embedded `DuckDBVectorStore` (`data/vectors.duckdb`, local) | Rebuilt via `scripts/rebuild_vectors.py` | Local process only (`enable_external_access=false`) |
| LLM prompt text | DuckDB `llm_calls.prompt_text` (64 KB max), `logs/llm_audit.jsonl` | Retained indefinitely — rotate manually | Local only |
| LLM response text | `logs/llm_audit.jsonl` (hash only) | Retained indefinitely | Local only |
| Chat messages | SQLite `chat_messages` | Not auto-purged | Auth required |
| Analyst notes | SQLite | Not auto-purged | Auth required |

**Network isolation:** All LLM inference runs locally via Ollama at `http://127.0.0.1:11434`.
No event data, analyst questions, or LLM prompts are sent to any external service.
The only optional outbound network calls are OSINT enrichment APIs (VirusTotal, AbuseIPDB, Shodan) —
which receive only IOC hashes/IPs when API keys are configured, never full event records or analyst questions.

---

## 7. Known Gaps and Roadmap

| Gap ID | Description | Risk | Status / Roadmap |
|--------|-------------|------|------------------|
| AG-003 | Initial AI governance policy & model inventory | Medium | ✅ Closed 2026-04-19 (B-2) |
| AG-005 | Copilot system prompt SHA-256 provenance (`prompts/copilot.py`) | Low | ✅ Closed 2026-12-29 (v1.3) |
| AG-006 | Precision exfiltration & role-override injection patterns in `_scrub_injection` | Medium | ✅ Closed 2026-12-29 (v1.3, 0 xfails) |
| PARTIAL-001 | Injection scrub tested functionally at unit level; no live end-to-end LLM probe | Medium | Open — live eval harness |
| UNTESTED-001 | No live negative hallucination probe (ask running LLM about non-existent event) | Medium | Open — live eval harness |

---

## 8. Review Schedule

This document must be reviewed and updated:
- When any model is added, removed, or changed
- When any prompt template is substantively modified
- When enforcement mode transitions from learning → active
- At minimum every 90 days

**Next review due:** 2027-03-29

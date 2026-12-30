# DEPRECATION.md — AI-SOC-Brain

This file tracks deprecated API paths, configuration options, and behaviours
scheduled for removal, along with historical removals and migration paths.

**Last Updated:** 2026-12-29 (`v1.3.0`)

---

## Active Deprecations

*None currently scheduled.* All 2026-07-01 deprecations were completed and removed in `v1.3.0` (2026-12-29).

---

## Removed (Historical)

| Item | Removed | Replacement / Migration |
|------|---------|-------------------------|
| Legacy admin auth path (`AUTH_TOKEN` direct match, `legacy-admin`, `LEGACY_TOTP_SECRET`) | `v1.3.0` (2026-12-29) | Named operators in SQLite (`bcrypt 5.1.0` + optional RFC 6238 TOTP) via `scripts/bootstrap_operator.py` or `POST /api/operators`; dedicated `SIGNING_SECRET` (`>= 32` chars) for download tokens; loopback-only `DEV_AUTH_BYPASS` for local dev |
| `?token=` query parameter authentication | `v1.3.0` (2026-12-29) | `Authorization: Bearer <operator-key>` for API calls; short-lived (120s) path-scoped `?dl=<exp>.<hexsig>` tokens minted via `POST /api/auth/download-token` for browser downloads |
| Legacy ingest upload endpoint (`POST /api/ingest/upload` / `upload_file_legacy()`) | `v1.3.0` (2026-12-29) | `POST /api/ingest/file` (identical request/response contract) |
| Legacy admin bootstrap (`bootstrap_admin_if_empty()`) | `v1.3.0` (2026-12-29) | Explicit auditable CLI: `uv run python scripts/bootstrap_operator.py --username admin --role admin --totp` |
| `chromadb` vector store (`backend/stores/chroma_store.py`, `CHROMA_URL`, `CHROMA_TOKEN`, `scripts/rebuild_chroma.py`, `scripts/sync-chroma-corpus.ps1`) | `v1.3.0` (2026-12-29) | Embedded `DuckDBVectorStore` (`backend/stores/vector_store.py`, `data/vectors.duckdb`); run `uv run python scripts/rebuild_vectors.py` to rebuild embeddings |
| `passlib[bcrypt]` dependency | `v1.3.0` (2026-12-29) | Direct `bcrypt` (`5.1.0`) in `backend/core/operator_utils.py` |
| `mxbai-embed-large` default embedding model | Phase 54 / `v1.3.0` (2026-12-29) | `bge-m3` via Ollama (`OLLAMA_EMBED_MODEL=bge-m3` default in `config.py` and `config/.env.example`) |
| `STATE.md`, `smoke-test-v0.10.0.txt`, `infra/docker-compose.yml`, root `DECISION_LOG.md` & `REPRODUCIBILITY_RECEIPT.md` | `v1.3.0` (2026-12-29) | Superseded by `STATUS.md`, `governance/release_state.yaml`, root `docker-compose.yml`, `docs/decision-log.md`, and `docs/reproducibility.md` |
| `backend/src/` package alias | Phase 11 (2026-03-26) | Replaced by `backend/` direct imports |

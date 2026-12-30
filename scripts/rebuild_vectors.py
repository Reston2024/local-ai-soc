"""
Rebuild embedded DuckDB vector store collections from source data using bge-m3 embeddings.

Run after `ollama pull bge-m3` to re-embed all soc_evidence and
feedback_verdicts collections with the configured embedding model.

WARNING: This script deletes and re-embeds vector collections.
Back up data before running. In --dry-run mode, only collection
counts are logged; no data is modified.

MANUAL PREREQUISITE before full run:
    ollama pull bge-m3
    # Verify: ollama list | grep bge-m3
    # Smoke-test: curl http://127.0.0.1:11434/api/embeddings \
    #   -d '{"model":"bge-m3","prompt":"test"}' | python -m json.tool

Usage:
    uv run python scripts/rebuild_vectors.py --dry-run   # inspect counts only
    uv run python scripts/rebuild_vectors.py             # delete + re-embed
"""
from __future__ import annotations

import argparse
import asyncio
import sqlite3
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path so backend/ is importable.
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from backend.core.config import settings  # noqa: E402
from backend.core.logging import get_logger  # noqa: E402
from backend.services.ollama_client import OllamaClient  # noqa: E402
from backend.stores.duckdb_store import DuckDBStore  # noqa: E402
from backend.stores.vector_store import DuckDBVectorStore  # noqa: E402

log = get_logger(__name__)

BATCH_SIZE = 100
COLLECTIONS = ["soc_evidence", "feedback_verdicts"]


def _get_vector_store() -> DuckDBVectorStore:
    return DuckDBVectorStore(data_dir=settings.DATA_DIR)


async def _rebuild_soc_evidence(
    vectors: DuckDBVectorStore,
    duckdb: DuckDBStore,
    ollama: OllamaClient,
    dry_run: bool,
) -> int:
    """Rebuild the soc_evidence collection from normalized_events."""
    count = await vectors.count_async("soc_evidence")
    log.info("soc_evidence current count", count=count)

    if dry_run:
        log.info("Dry run — skipping deletion and re-embedding", collection="soc_evidence")
        return count

    # Delete existing collection
    try:
        await vectors.delete_collection_async("soc_evidence", _admin_override=True)
        log.info("Deleted collection", collection="soc_evidence")
    except Exception as exc:
        log.warning("Collection did not exist — creating fresh", collection="soc_evidence", error=str(exc))

    await vectors.get_or_create_collection_async(
        "soc_evidence",
        metadata={"embed_model": settings.OLLAMA_EMBED_MODEL, "distance_metric": "cosine"},
    )

    # Fetch events from DuckDB
    sql = "SELECT event_id, raw_event FROM normalized_events LIMIT 10000"
    try:
        rows = await duckdb.fetch_all(sql)
    except Exception as exc:
        log.warning("DuckDB fetch failed — no events to embed", error=str(exc))
        rows = []

    if not rows:
        log.info("No events found in DuckDB — soc_evidence will be empty", collection="soc_evidence")
        return 0

    log.info("Embedding events", total=len(rows))

    total_added = 0
    for batch_start in range(0, len(rows), BATCH_SIZE):
        batch = rows[batch_start:batch_start + BATCH_SIZE]
        # Skip rows with NULL/empty raw_event — models return empty vecs for empty input
        filtered = [(str(row[0]), str(row[1])) for row in batch if row[1]]
        if not filtered:
            continue
        ids = [r[0] for r in filtered]
        texts = [r[1] for r in filtered]

        try:
            embeddings = await ollama.embed_batch(texts)
            # Drop any items where the model returned an empty vector
            valid = [(i, t, e) for i, t, e in zip(ids, texts, embeddings) if e]
            if not valid:
                continue
            ids_v, texts_v, embeddings_v = zip(*valid)
            await vectors.add_documents_async(
                collection_name="soc_evidence",
                ids=list(ids_v),
                documents=list(texts_v),
                embeddings=list(embeddings_v),
            )
            total_added += len(ids_v)
            log.info(
                "Progress",
                collection="soc_evidence",
                added=total_added,
                total=len(rows),
            )
        except Exception as exc:
            log.error("Batch embed failed", batch_start=batch_start, error=str(exc))

    return total_added


async def _rebuild_feedback_verdicts(
    vectors: DuckDBVectorStore,
    ollama: OllamaClient,
    dry_run: bool,
) -> int:
    """Rebuild the feedback_verdicts collection from SQLite feedback table."""
    count = await vectors.count_async("feedback_verdicts")
    log.info("feedback_verdicts current count", count=count)

    if dry_run:
        log.info("Dry run — skipping deletion and re-embedding", collection="feedback_verdicts")
        return count

    # Delete existing collection
    try:
        await vectors.delete_collection_async("feedback_verdicts", _admin_override=True)
        log.info("Deleted collection", collection="feedback_verdicts")
    except Exception as exc:
        log.warning("Collection did not exist — creating fresh", collection="feedback_verdicts", error=str(exc))

    await vectors.get_or_create_collection_async(
        "feedback_verdicts",
        metadata={"embed_model": settings.OLLAMA_EMBED_MODEL, "distance_metric": "cosine"},
    )

    # Fetch feedback joined with detections from SQLite (graph.db)
    sqlite_path = Path(settings.DATA_DIR) / "graph.db"
    rows: list[tuple[str, str, dict[str, Any]]] = []
    if sqlite_path.exists():
        try:
            conn = sqlite3.connect(str(sqlite_path))
            try:
                cur = conn.execute(
                    """
                    SELECT f.detection_id, f.verdict, d.rule_id, d.rule_name, d.severity, f.created_at
                    FROM feedback f
                    LEFT JOIN detections d ON f.detection_id = d.id
                    LIMIT 10000
                    """
                )
                fb_rows = cur.fetchall()
                for detection_id, verdict, rule_id, rule_name, severity, created_at in fb_rows:
                    doc = f"{rule_name or rule_id or 'detection'} severity={severity}"
                    meta = {
                        "detection_id": str(detection_id),
                        "verdict": str(verdict),
                        "rule_id": str(rule_id or ""),
                        "rule_name": str(rule_name or ""),
                        "severity": str(severity if severity not in (None, "") else 2),
                        "created_at": str(created_at or ""),
                    }
                    rows.append((str(detection_id), doc, meta))
            except Exception as exc:
                log.warning("SQLite feedback query failed", error=str(exc))
            finally:
                conn.close()
        except Exception as exc:
            log.warning("SQLite connect failed", path=str(sqlite_path), error=str(exc))

    if not rows:
        log.info("No feedback found in SQLite — feedback_verdicts will be empty")
        return 0

    log.info("Embedding feedback verdicts", total=len(rows))

    total_added = 0
    for batch_start in range(0, len(rows), BATCH_SIZE):
        batch = rows[batch_start:batch_start + BATCH_SIZE]
        filtered = [(row[0], row[1], row[2]) for row in batch if row[1]]
        if not filtered:
            continue
        ids = [r[0] for r in filtered]
        texts = [r[1] for r in filtered]
        metas = [r[2] for r in filtered]

        try:
            embeddings = await ollama.embed_batch(texts)
            valid = [(i, t, e, m) for i, t, e, m in zip(ids, texts, embeddings, metas) if e]
            if not valid:
                continue
            ids_v, texts_v, embeddings_v, metas_v = zip(*valid)
            await vectors.add_documents_async(
                collection_name="feedback_verdicts",
                ids=list(ids_v),
                documents=list(texts_v),
                embeddings=list(embeddings_v),
                metadatas=list(metas_v),
            )
            total_added += len(ids_v)
            log.info("Progress", collection="feedback_verdicts", added=total_added, total=len(rows))
        except Exception as exc:
            log.error("Batch embed failed", batch_start=batch_start, error=str(exc))

    return total_added


async def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Rebuild embedded DuckDB vector collections using configured embeddings.\n"
            "PREREQUISITE: ollama pull bge-m3 must be run first."
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log current collection counts and exit without modifying any data.",
    )
    args = parser.parse_args(argv)

    mode = "DRY RUN" if args.dry_run else "FULL REBUILD"
    log.info("rebuild_vectors starting", mode=mode, embed_model=settings.OLLAMA_EMBED_MODEL)

    vectors_db_path = Path(settings.DATA_DIR) / "vectors.duckdb"
    if args.dry_run and not vectors_db_path.exists():
        log.info(
            "Dry run — vectors.duckdb does not exist yet; reporting 0 existing vectors",
            db_path=str(vectors_db_path),
        )
        print("\nRebuild complete: soc_evidence=0 records, feedback_verdicts=0 records")
        log.info(
            "rebuild_vectors complete",
            soc_evidence=0,
            feedback_verdicts=0,
            mode=mode,
        )
        return

    vectors = _get_vector_store()
    ollama = OllamaClient(base_url=settings.OLLAMA_HOST, embed_model=settings.OLLAMA_EMBED_MODEL)

    # Initialize DuckDB for event fetching (full run only)
    duckdb: Any = None
    worker_task: Any = None
    if not args.dry_run:
        duckdb = DuckDBStore(settings.DATA_DIR)
        worker_task = duckdb.start_write_worker()
        await duckdb.initialise_schema()

    try:
        evidence_count = await _rebuild_soc_evidence(vectors, duckdb, ollama, args.dry_run)
        feedback_count = await _rebuild_feedback_verdicts(vectors, ollama, args.dry_run)

        if not args.dry_run:
            final_evidence = await vectors.count_async("soc_evidence")
            final_feedback = await vectors.count_async("feedback_verdicts")
        else:
            final_evidence = evidence_count
            final_feedback = feedback_count
    finally:
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
        if duckdb is not None:
            await duckdb.close()
        vectors.close()
        await ollama.close()

    print(f"\nRebuild complete: soc_evidence={final_evidence} records, feedback_verdicts={final_feedback} records")
    log.info(
        "rebuild_vectors complete",
        soc_evidence=final_evidence,
        feedback_verdicts=final_feedback,
        mode=mode,
    )


if __name__ == "__main__":
    asyncio.run(main())

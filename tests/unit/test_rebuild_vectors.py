"""Unit tests for scripts/rebuild_vectors.py."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.stores.sqlite_store import SQLiteStore
from backend.stores.vector_store import DuckDBVectorStore

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_rebuild_feedback_verdicts_reads_graph_db_and_rebuilds_metadatas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_rebuild_feedback_verdicts reads feedback JOIN detections from graph.db and preserves metadata."""
    import scripts.rebuild_vectors as rv

    monkeypatch.setattr(rv.settings, "DATA_DIR", str(tmp_path))

    # Populate real SQLiteStore (graph.db) with detections and feedback verdicts
    sql_store = SQLiteStore(data_dir=str(tmp_path))
    try:
        sql_store.insert_detection(
            detection_id="det-001",
            rule_id="sigma-ps-01",
            rule_name="Suspicious PowerShell Download",
            severity="high",
            matched_event_ids=["ev-1"],
        )
        sql_store.upsert_feedback("det-001", "TP")
        # Feedback verdict without a matching detection row (tests LEFT JOIN fallback)
        sql_store.upsert_feedback("det-orphan", "FP")
    finally:
        sql_store.close()

    assert (tmp_path / "graph.db").exists()

    vectors = DuckDBVectorStore(data_dir=str(tmp_path))
    try:
        # Seed a stale vector so we verify delete + rebuild actually replaces it
        vectors.add_documents(
            collection_name="feedback_verdicts",
            ids=["stale-id"],
            documents=["stale doc"],
            embeddings=[[0.0, 1.0, 0.0]],
            metadatas=[{"verdict": "FP"}],
        )

        mock_ollama = MagicMock()
        mock_ollama.embed_batch = AsyncMock(
            side_effect=lambda texts: [[1.0, 0.0, 0.0] for _ in texts]
        )

        rebuilt = await rv._rebuild_feedback_verdicts(vectors, mock_ollama, dry_run=False)
        assert rebuilt == 2
        assert vectors.count("feedback_verdicts") == 2

        res = vectors.query(
            collection_name="feedback_verdicts",
            query_embeddings=[[1.0, 0.0, 0.0]],
            n_results=10,
        )
        ids = res["ids"][0]
        docs = res["documents"][0]
        metas = res["metadatas"][0]
        by_id = {doc_id: (doc, meta) for doc_id, doc, meta in zip(ids, docs, metas)}

        assert "stale-id" not in by_id
        assert set(by_id.keys()) == {"det-001", "det-orphan"}

        doc_1, meta_1 = by_id["det-001"]
        assert "Suspicious PowerShell Download" in doc_1
        assert meta_1["detection_id"] == "det-001"
        assert meta_1["verdict"] == "TP"
        assert meta_1["rule_id"] == "sigma-ps-01"
        assert meta_1["rule_name"] == "Suspicious PowerShell Download"
        assert meta_1["severity"] == "high"
        assert meta_1["created_at"]

        doc_orphan, meta_orphan = by_id["det-orphan"]
        assert "detection" in doc_orphan
        assert meta_orphan["verdict"] == "FP"
        assert meta_orphan["rule_id"] == ""
        assert meta_orphan["rule_name"] == ""
        assert meta_orphan["severity"] == "2"
    finally:
        vectors.close()


@pytest.mark.asyncio
async def test_rebuild_vectors_dry_run_does_not_create_vectors_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--dry-run on a fresh DATA_DIR must report 0 vectors without creating vectors.duckdb."""
    import scripts.rebuild_vectors as rv

    monkeypatch.setattr(rv.settings, "DATA_DIR", str(tmp_path))

    vectors_db = tmp_path / "vectors.duckdb"
    assert not vectors_db.exists()

    await rv.main(["--dry-run"])

    assert not vectors_db.exists(), "--dry-run must remain read-only and not create vectors.duckdb"
    out = capsys.readouterr().out
    assert "soc_evidence=0 records" in out
    assert "feedback_verdicts=0 records" in out

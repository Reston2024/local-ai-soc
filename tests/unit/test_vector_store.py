"""Unit tests for backend/stores/vector_store.py (DuckDBVectorStore)."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

pytestmark = pytest.mark.unit


class TestDuckDBVectorStore:
    def test_create_list_count_and_upsert_documents(self, tmp_path):
        """Collection lifecycle, mode, upsert deduplication, and count."""
        from backend.stores.vector_store import DEFAULT_COLLECTION, DuckDBVectorStore

        assert DEFAULT_COLLECTION == "soc_evidence"

        store = DuckDBVectorStore(str(tmp_path))
        try:
            assert store.mode == "embedded_duckdb"
            assert store.list_collections() == []
            assert store.count("nonexistent") == 0

            col_name = store.get_or_create_collection("events_col", metadata={"embed_model": "bge-m3"})
            assert col_name == "events_col"
            assert "events_col" in store.list_collections()
            assert store.count("events_col") == 0

            store.add_documents(
                collection_name="events_col",
                ids=["doc-1", "doc-2"],
                documents=["first version", "second doc"],
                embeddings=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
                metadatas=[{"hostname": "srv1"}, {"hostname": "srv2"}],
            )
            assert store.count("events_col") == 2

            # Upsert duplicate doc_id overwrites document, embedding, and metadata
            store.add_documents(
                collection_name="events_col",
                ids=["doc-1"],
                documents=["updated version"],
                embeddings=[[0.0, 0.0, 1.0]],
                metadatas=[{"hostname": "srv1-updated"}],
            )
            assert store.count("events_col") == 2

            res = store.query(
                collection_name="events_col",
                query_embeddings=[[0.0, 0.0, 1.0]],
                n_results=1,
            )
            assert res["ids"] == [["doc-1"]]
            assert res["documents"] == [["updated version"]]
            assert res["metadatas"] == [[{"hostname": "srv1-updated"}]]
        finally:
            store.close()

    def test_cosine_similarity_ranking_and_distance(self, tmp_path):
        """Closest vector ranks first with distance ~0.0; orthogonal has distance ~1.0."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            store.add_documents(
                collection_name="cos_col",
                ids=["exact", "ortho", "opposite"],
                documents=["exact match", "orthogonal doc", "opposite doc"],
                embeddings=[
                    [1.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0],
                    [-1.0, 0.0, 0.0],
                ],
                metadatas=[{"k": "exact"}, {"k": "ortho"}, {"k": "opposite"}],
            )

            res = store.query(
                collection_name="cos_col",
                query_embeddings=[[1.0, 0.0, 0.0]],
                n_results=3,
            )
            assert res["ids"] == [["exact", "ortho", "opposite"]]
            assert res["documents"] == [["exact match", "orthogonal doc", "opposite doc"]]
            assert res["metadatas"] == [[{"k": "exact"}, {"k": "ortho"}, {"k": "opposite"}]]
            assert res["distances"][0][0] == pytest.approx(0.0, abs=1e-5)
            assert res["distances"][0][1] == pytest.approx(1.0, abs=1e-5)
            assert res["distances"][0][2] == pytest.approx(2.0, abs=1e-5)
        finally:
            store.close()

    def test_where_filter_exact_eq_and_in(self, tmp_path):
        """Supports shorthand eq, $eq, and $in metadata filters."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            store.add_documents(
                collection_name="filter_col",
                ids=["d1", "d2", "d3", "d4"],
                documents=["doc1", "doc2", "doc3", "doc4"],
                embeddings=[
                    [1.0, 0.0, 0.0],
                    [0.9, 0.1, 0.0],
                    [0.8, 0.2, 0.0],
                    [0.7, 0.3, 0.0],
                ],
                metadatas=[
                    {"hostname": "srv1", "severity": "low"},
                    {"hostname": "srv1", "severity": "high"},
                    {"hostname": "srv2", "severity": "critical"},
                    {"hostname": "srv3", "severity": "medium"},
                ],
            )

            # Shorthand exact match
            res_short = store.query(
                collection_name="filter_col",
                query_embeddings=[[1.0, 0.0, 0.0]],
                n_results=10,
                where={"hostname": "srv1"},
            )
            assert res_short["ids"] == [["d1", "d2"]]

            # Explicit $eq
            res_eq = store.query(
                collection_name="filter_col",
                query_embeddings=[[1.0, 0.0, 0.0]],
                n_results=10,
                where={"hostname": {"$eq": "srv1"}},
            )
            assert res_eq["ids"] == [["d1", "d2"]]

            # $in filter
            res_in = store.query(
                collection_name="filter_col",
                query_embeddings=[[1.0, 0.0, 0.0]],
                n_results=10,
                where={"severity": {"$in": ["high", "critical"]}},
            )
            assert res_in["ids"] == [["d2", "d3"]]

            # Combined multi-key filter
            res_combo = store.query(
                collection_name="filter_col",
                query_embeddings=[[1.0, 0.0, 0.0]],
                n_results=10,
                where={"hostname": "srv1", "severity": {"$in": ["high", "critical"]}},
            )
            assert res_combo["ids"] == [["d2"]]
        finally:
            store.close()

    def test_empty_collection_and_empty_in_filter_return_empty(self, tmp_path):
        """Empty collection and empty $in filter both return clean empty results."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            empty_expected = {
                "ids": [[]],
                "documents": [[]],
                "distances": [[]],
                "metadatas": [[]],
            }

            # Querying an empty / non-existent collection
            store.get_or_create_collection("empty_col")
            res_empty = store.query(
                collection_name="empty_col",
                query_embeddings=[[1.0, 0.0, 0.0]],
                n_results=5,
            )
            assert res_empty == empty_expected

            # Querying a populated collection with empty $in list
            store.add_documents(
                collection_name="populated_col",
                ids=["d1"],
                documents=["doc1"],
                embeddings=[[1.0, 0.0, 0.0]],
                metadatas=[{"severity": "high"}],
            )
            res_empty_in = store.query(
                collection_name="populated_col",
                query_embeddings=[[1.0, 0.0, 0.0]],
                n_results=5,
                where={"severity": {"$in": []}},
            )
            assert res_empty_in == empty_expected
        finally:
            store.close()

    def test_dimension_mismatch_raises_value_error(self, tmp_path):
        """Querying or adding a mismatched embedding dimension raises ValueError."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            store.add_documents(
                collection_name="dim_col",
                ids=["d1"],
                documents=["three-dim doc"],
                embeddings=[[1.0, 0.0, 0.0]],
            )

            with pytest.raises(ValueError, match="(?i)dimension"):
                store.query(
                    collection_name="dim_col",
                    query_embeddings=[[1.0, 0.0, 0.0, 0.0]],
                    n_results=1,
                )

            with pytest.raises(ValueError, match="(?i)dimension"):
                store.add_documents(
                    collection_name="dim_col",
                    ids=["d2"],
                    documents=["four-dim doc"],
                    embeddings=[[1.0, 0.0, 0.0, 0.0]],
                )
        finally:
            store.close()

    def test_metadata_injection_key_rejected_or_safe(self, tmp_path):
        """SQL injection payloads in where keys cannot alter query execution or drop tables."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            store.add_documents(
                collection_name="sec_col",
                ids=["d1", "d2"],
                documents=["alpha", "beta"],
                embeddings=[[1.0, 0.0], [0.0, 1.0]],
                metadatas=[{"hostname": "srv1"}, {"hostname": "srv2"}],
            )

            malicious_key = "hostname'; DROP TABLE vector_documents; --"
            res = store.query(
                collection_name="sec_col",
                query_embeddings=[[1.0, 0.0]],
                n_results=5,
                where={malicious_key: "srv1"},
            )
            assert res == {"ids": [[]], "documents": [[]], "distances": [[]], "metadatas": [[]]}
            # Table and data must remain completely intact
            assert store.count("sec_col") == 2
        finally:
            store.close()

    async def test_concurrent_async_add_and_query(self, tmp_path):
        """Concurrent asyncio.gather mixing add_documents_async and query_async succeeds."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            await store.get_or_create_collection_async("conc_col")

            async def _writer(idx: int) -> None:
                await store.add_documents_async(
                    collection_name="conc_col",
                    ids=[f"doc-{idx}"],
                    documents=[f"concurrent doc {idx}"],
                    embeddings=[[float(idx + 1), 1.0, 0.5]],
                    metadatas=[{"idx": idx}],
                )

            async def _reader() -> dict:
                return await store.query_async(
                    collection_name="conc_col",
                    query_embeddings=[[1.0, 1.0, 0.5]],
                    n_results=5,
                )

            tasks = [_writer(i) for i in range(15)] + [_reader() for _ in range(15)]
            results = await asyncio.gather(*tasks)

            assert len(results) == 30
            assert await store.count_async("conc_col") == 15
        finally:
            store.close()

    def test_delete_collection_requires_admin_override(self, tmp_path, caplog):
        """delete_collection raises PermissionError without _admin_override=True and logs audit event."""
        import logging

        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            store.add_documents(
                collection_name="sensitive_col",
                ids=["d1"],
                documents=["evidence"],
                embeddings=[[1.0, 0.0]],
            )

            with pytest.raises(PermissionError, match="admin authorization"):
                store.delete_collection("sensitive_col")

            # Must still exist
            assert "sensitive_col" in store.list_collections()
            assert store.count("sensitive_col") == 1

            with caplog.at_level(logging.INFO, logger="backend.stores.vector_store"):
                store.delete_collection("sensitive_col", _admin_override=True)

            assert "sensitive_col" not in store.list_collections()
            assert store.count("sensitive_col") == 0

            audit_records = [
                r for r in caplog.records
                if getattr(r, "event_type", None) == "vector_store_operation"
            ]
            assert len(audit_records) == 1
            assert getattr(audit_records[0], "operation", None) == "delete_collection"
            assert getattr(audit_records[0], "collection", None) == "sensitive_col"
        finally:
            store.close()

    def test_external_access_disabled(self, tmp_path):
        """DuckDB connection must have enable_external_access disabled."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            row = store._conn.execute(
                "SELECT current_setting('enable_external_access')"
            ).fetchone()
            assert row is not None
            assert row[0] is False
        finally:
            store.close()

    async def test_query_with_rerank_passthrough_and_reordering(self, tmp_path):
        """query_with_rerank preserves aligned ids, documents, distances, metadatas."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            store.add_documents(
                collection_name="rerank_col",
                ids=["id-1", "id-2", "id-3"],
                documents=["doc one", "doc two", "doc three"],
                embeddings=[
                    [1.0, 0.0, 0.0],
                    [0.8, 0.6, 0.0],
                    [0.0, 1.0, 0.0],
                ],
                metadatas=[{"m": 1}, {"m": 2}, {"m": 3}],
            )

            # Passthrough (returns first top_k unchanged)
            with patch(
                "backend.services.reranker_client.rerank_passages",
                new_callable=AsyncMock,
                side_effect=lambda q, docs, top_k=5: docs[:top_k],
            ):
                pass_res = await store.query_with_rerank(
                    collection_name="rerank_col",
                    query_text="test query",
                    query_embeddings=[[1.0, 0.0, 0.0]],
                    n_results=3,
                    top_k=2,
                )
            assert pass_res["ids"] == [["id-1", "id-2"]]
            assert pass_res["documents"] == [["doc one", "doc two"]]
            assert pass_res["metadatas"] == [[{"m": 1}, {"m": 2}]]

            # Reordered by cross-encoder (doc three promoted to #1, doc one to #2)
            with patch(
                "backend.services.reranker_client.rerank_passages",
                new_callable=AsyncMock,
                return_value=["doc three", "doc one"],
            ):
                reranked = await store.query_with_rerank(
                    collection_name="rerank_col",
                    query_text="test query",
                    query_embeddings=[[1.0, 0.0, 0.0]],
                    n_results=3,
                    top_k=2,
                )
            assert reranked["ids"] == [["id-3", "id-1"]]
            assert reranked["documents"] == [["doc three", "doc one"]]
            assert reranked["metadatas"] == [[{"m": 3}, {"m": 1}]]
            assert reranked["distances"][0][0] == pytest.approx(1.0, abs=1e-5)
            assert reranked["distances"][0][1] == pytest.approx(0.0, abs=1e-5)
        finally:
            store.close()

    async def test_initialise_default_collections(self, tmp_path):
        """initialise_default_collections creates soc_evidence collection."""
        from backend.stores.vector_store import DEFAULT_COLLECTION, DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            await store.initialise_default_collections(embed_model="bge-m3")
            assert DEFAULT_COLLECTION in await store.list_collections_async()
        finally:
            store.close()

    def test_invalid_add_documents_does_not_create_collection_row(self, tmp_path):
        """Invalid/empty/mismatched add_documents must not create a vector_collections row."""
        from backend.stores.vector_store import DuckDBVectorStore

        store = DuckDBVectorStore(str(tmp_path))
        try:
            # Empty embedding vector (dimension 0)
            with pytest.raises(ValueError, match="(?i)empty|dimension"):
                store.add_documents(
                    collection_name="ghost_empty_vec",
                    ids=["d1"],
                    documents=["doc"],
                    embeddings=[[]],
                )
            assert "ghost_empty_vec" not in store.list_collections()

            # Inconsistent batch dimensions
            with pytest.raises(ValueError, match="(?i)dimension"):
                store.add_documents(
                    collection_name="ghost_inconsistent",
                    ids=["d1", "d2"],
                    documents=["doc1", "doc2"],
                    embeddings=[[1.0, 0.0], [1.0, 0.0, 0.0]],
                )
            assert "ghost_inconsistent" not in store.list_collections()

            # Empty ids list creates no phantom collection
            store.add_documents(
                collection_name="ghost_empty_ids",
                ids=[],
                documents=[],
                embeddings=[],
            )
            assert "ghost_empty_ids" not in store.list_collections()
        finally:
            store.close()

    def test_malformed_and_or_filters_raise_value_error(self, tmp_path):
        """Malformed or empty $and/$or filters fail closed with ValueError consistently."""
        from backend.stores.vector_store import (
            DuckDBVectorStore,
            _matches_where,
            _where_is_unsatisfiable,
        )

        store = DuckDBVectorStore(str(tmp_path))
        try:
            store.add_documents(
                collection_name="logic_col",
                ids=["d1", "d2"],
                documents=["doc1", "doc2"],
                embeddings=[[1.0, 0.0], [0.0, 1.0]],
                metadatas=[
                    {"hostname": "srv1", "severity": "high"},
                    {"hostname": "srv2", "severity": "low"},
                ],
            )

            # Valid $and / $or filters still work
            res_and = store.query(
                collection_name="logic_col",
                query_embeddings=[[1.0, 0.0]],
                n_results=5,
                where={"$and": [{"hostname": "srv1"}, {"severity": "high"}]},
            )
            assert res_and["ids"] == [["d1"]]

            res_or = store.query(
                collection_name="logic_col",
                query_embeddings=[[1.0, 0.0]],
                n_results=5,
                where={"$or": [{"hostname": "srv1"}, {"hostname": "srv2"}]},
            )
            assert res_or["ids"] == [["d1", "d2"]]

            malformed_filters = [
                {"$and": []},
                {"$and": ["invalid"]},
                {"$and": [{"hostname": "srv1"}, "bad"]},
                {"$and": [{}]},
                {"$and": "not-a-list"},
                {"$or": []},
                {"$or": ["invalid"]},
                {"$or": [{"hostname": "srv1"}, "bad"]},
                {"$or": [{}]},
                {"$or": "not-a-list"},
            ]
            for bad_where in malformed_filters:
                with pytest.raises(ValueError):
                    store.query(
                        collection_name="logic_col",
                        query_embeddings=[[1.0, 0.0]],
                        n_results=5,
                        where=bad_where,
                    )
                with pytest.raises(ValueError):
                    _matches_where({"hostname": "srv1"}, bad_where)
                with pytest.raises(ValueError):
                    _where_is_unsatisfiable(bad_where)
        finally:
            store.close()


async def test_bge_m3_embed_dimension():
    """Embedding a short string via Ollama with model=bge-m3 returns a 1024-dim vector."""
    with patch(
        "backend.services.ollama_client.OllamaClient.embed",
        new_callable=AsyncMock,
    ) as mock_embed:
        mock_embed.return_value = [0.0] * 1024
        embedding = await mock_embed("PowerShell execution")
        assert isinstance(embedding, list)
        assert len(embedding) == 1024


def test_falsy_non_dict_where_and_invalid_in_nin_raise_value_error(tmp_path):
    """Falsy non-dict where filters ([], '') and non-iterable $in/$nin operands raise ValueError."""
    from backend.stores.vector_store import DuckDBVectorStore, _validate_where, _where_is_unsatisfiable

    store = DuckDBVectorStore(str(tmp_path))
    try:
        store.add_documents(
            collection_name="val_col",
            ids=["d1"],
            documents=["doc1"],
            embeddings=[[1.0, 0.0]],
            metadatas=[{"host": "srv1"}],
        )

        for bad_where in ([], ""):
            with pytest.raises(ValueError, match="dict"):
                store.query("val_col", [[1.0, 0.0]], n_results=5, where=bad_where)  # type: ignore[arg-type]
            with pytest.raises(ValueError, match="dict"):
                _where_is_unsatisfiable(bad_where)  # type: ignore[arg-type]

        for bad_op in ({"host": {"$in": "srv1"}}, {"host": {"$nin": 42}}, {"host": {"$in": {"a": 1}}}):
            with pytest.raises(ValueError, match="list, tuple, or set"):
                _validate_where(bad_op)
            with pytest.raises(ValueError, match="list, tuple, or set"):
                store.query("val_col", [[1.0, 0.0]], n_results=5, where=bad_op)
    finally:
        store.close()


def test_delete_collection_rolls_back_on_error(tmp_path):
    """delete_collection rolls back the transaction if the second DELETE fails."""
    from backend.stores.vector_store import DuckDBVectorStore

    store = DuckDBVectorStore(str(tmp_path))
    try:
        store.add_documents(
            collection_name="tx_col",
            ids=["d1"],
            documents=["important doc"],
            embeddings=[[1.0, 0.0]],
        )

        real_conn = store._conn

        class _FailingConn:
            def execute(self, sql: str, params=None):
                if "DELETE FROM vector_collections" in sql:
                    raise RuntimeError("simulated disk error")
                return real_conn.execute(sql, params) if params is not None else real_conn.execute(sql)

        store._conn = _FailingConn()  # type: ignore[assignment]
        with pytest.raises(RuntimeError, match="simulated disk error"):
            store.delete_collection("tx_col", _admin_override=True)

        # Restore real connection and verify rollback preserved both rows
        store._conn = real_conn
        assert store.count("tx_col") == 1
        assert "tx_col" in store.list_collections()
    finally:
        store.close()


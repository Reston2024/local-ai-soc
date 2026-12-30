"""
Embedded DuckDB vector store.

Stores document embeddings and metadata in a dedicated `{data_dir}/vectors.duckdb`
database with `enable_external_access=false`. All DuckDB operations are serialized
through a `threading.RLock` so concurrent `asyncio.to_thread()` calls are safe.

Cosine similarity is computed in DuckDB via `list_cosine_similarity(embedding, ?::FLOAT[])`
on variable-length `FLOAT[]` columns (compatible with DuckDB 1.3 and 2.0 LTS).
Metadata `where` filters are evaluated in Python over parsed JSON so untrusted
filter keys or values can never inject SQL.
"""
from __future__ import annotations

import asyncio
import json
import math
import threading
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from backend.core.logging import get_logger

log = get_logger(__name__)

DEFAULT_COLLECTION = "soc_evidence"

_CREATE_COLLECTIONS_SQL = """
CREATE TABLE IF NOT EXISTS vector_collections (
    name          TEXT PRIMARY KEY,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at    TIMESTAMP NOT NULL
)
"""

_CREATE_DOCUMENTS_SQL = """
CREATE TABLE IF NOT EXISTS vector_documents (
    collection_name TEXT NOT NULL,
    doc_id          TEXT NOT NULL,
    document        TEXT NOT NULL,
    embedding       FLOAT[] NOT NULL,
    metadata_json   TEXT NOT NULL DEFAULT '{}',
    updated_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (collection_name, doc_id)
)
"""

_CREATE_DOCUMENTS_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_vector_documents_collection
ON vector_documents (collection_name)
"""

_UPSERT_DOCUMENT_SQL = """
INSERT INTO vector_documents (
    collection_name, doc_id, document, embedding, metadata_json, updated_at
) VALUES (?, ?, ?, ?::FLOAT[], ?, ?)
ON CONFLICT (collection_name, doc_id) DO UPDATE SET
    document = EXCLUDED.document,
    embedding = EXCLUDED.embedding,
    metadata_json = EXCLUDED.metadata_json,
    updated_at = EXCLUDED.updated_at
"""


def _utc_now_naive() -> datetime:
    """Return a timezone-naive UTC datetime for DuckDB TIMESTAMP columns."""
    return datetime.now(tz=timezone.utc).replace(tzinfo=None)


_SUPPORTED_WHERE_OPS = frozenset({"$eq", "$ne", "$in", "$nin"})


def _validate_where(where: dict[str, Any]) -> None:
    """Validate a metadata filter dict, raising ValueError on malformed predicates."""
    if not isinstance(where, dict):
        raise ValueError("where filter must be a dict")
    for key, condition in where.items():
        if key in ("$and", "$or"):
            if not isinstance(condition, list) or not condition:
                raise ValueError(f"{key} filter must be a non-empty list of filter dicts")
            for sub in condition:
                if not isinstance(sub, dict) or not sub:
                    raise ValueError(f"{key} filter entries must be non-empty dicts")
                _validate_where(sub)
        elif isinstance(condition, dict):
            if not condition:
                raise ValueError(f"Operator dict for metadata key {key!r} must not be empty")
            for op, op_val in condition.items():
                if op not in _SUPPORTED_WHERE_OPS:
                    raise ValueError(f"Unsupported metadata filter operator: {op!r}")
                if op in ("$in", "$nin") and not isinstance(op_val, (list, tuple, set)):
                    raise ValueError(f"{op} filter value must be a list, tuple, or set")


def _where_is_unsatisfiable(where: dict[str, Any] | None) -> bool:
    """Fast-path check for trivially unsatisfiable where predicates (e.g. empty $in)."""
    if where is None:
        return False
    _validate_where(where)
    if not where:
        return False
    for key, condition in where.items():
        if key == "$and":
            if any(_where_is_unsatisfiable(sub) for sub in condition):
                return True
        elif key == "$or":
            if all(_where_is_unsatisfiable(sub) for sub in condition):
                return True
        elif isinstance(condition, dict) and "$in" in condition:
            in_vals = condition["$in"]
            if not isinstance(in_vals, (list, tuple, set)) or len(in_vals) == 0:
                return True
    return False


def _matches_where(metadata: dict[str, Any], where: dict[str, Any]) -> bool:
    """Evaluate a Chroma-style metadata filter dict against a document's metadata."""
    _validate_where(where)
    for key, condition in where.items():
        if key == "$and":
            if not all(_matches_where(metadata, sub) for sub in condition):
                return False
            continue
        if key == "$or":
            if not any(_matches_where(metadata, sub) for sub in condition):
                return False
            continue

        value = metadata.get(key)
        if isinstance(condition, dict):
            for op, expected in condition.items():
                if op == "$eq":
                    if value != expected:
                        return False
                elif op == "$ne":
                    if value == expected:
                        return False
                elif op == "$in":
                    if not isinstance(expected, (list, tuple, set)) or value not in expected:
                        return False
                elif op == "$nin":
                    if isinstance(expected, (list, tuple, set)) and value in expected:
                        return False
                else:
                    raise ValueError(f"Unsupported metadata filter operator: {op!r}")
        else:
            if value != condition:
                return False
    return True


def _empty_query_result(num_queries: int) -> dict[str, Any]:
    """Return an empty Chroma-shaped query result for `num_queries` query vectors."""
    return {
        "ids": [[] for _ in range(num_queries)],
        "documents": [[] for _ in range(num_queries)],
        "distances": [[] for _ in range(num_queries)],
        "metadatas": [[] for _ in range(num_queries)],
    }


class DuckDBVectorStore:
    """Embedded vector store backed by a dedicated DuckDB database file."""

    def __init__(self, data_dir: str) -> None:
        self._data_dir = Path(data_dir)
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = str(self._data_dir / "vectors.duckdb")
        self._lock = threading.RLock()
        self._closed = False
        self._conn = duckdb.connect(
            self._db_path,
            config={"enable_external_access": "false"},
        )
        self._init_schema()
        log.info("Vector store initialised (embedded DuckDB)", db_path=self._db_path)

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(_CREATE_COLLECTIONS_SQL)
            self._conn.execute(_CREATE_DOCUMENTS_SQL)
            self._conn.execute(_CREATE_DOCUMENTS_INDEX_SQL)

    @property
    def mode(self) -> str:
        """Return storage mode string surfaced in /health."""
        return "embedded_duckdb"

    # ------------------------------------------------------------------
    # Collection management
    # ------------------------------------------------------------------

    def get_or_create_collection(
        self,
        name: str = DEFAULT_COLLECTION,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Return an existing collection name or create it if absent."""
        meta_json = json.dumps(metadata or {}, separators=(",", ":"))
        now = _utc_now_naive()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO vector_collections (name, metadata_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT (name) DO NOTHING
                """,
                [name, meta_json, now],
            )
        log.debug("Collection ready", collection=name)
        return name

    async def get_or_create_collection_async(
        self,
        name: str = DEFAULT_COLLECTION,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Async wrapper around get_or_create_collection."""
        return await asyncio.to_thread(self.get_or_create_collection, name, metadata)

    # ------------------------------------------------------------------
    # Document ingestion
    # ------------------------------------------------------------------

    def add_documents(
        self,
        collection_name: str,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        """Upsert documents with pre-computed embeddings into a collection."""
        if not (len(ids) == len(documents) == len(embeddings)):
            raise ValueError(
                f"Mismatched input lengths: ids={len(ids)}, documents={len(documents)}, embeddings={len(embeddings)}"
            )
        if metadatas is not None and len(metadatas) != len(ids):
            raise ValueError(
                f"Mismatched metadatas length: expected {len(ids)}, got {len(metadatas)}"
            )

        if not ids:
            return

        # Validate batch embedding dimensions before touching DuckDB
        batch_dim = len(embeddings[0])
        if batch_dim == 0:
            raise ValueError("Embedding vectors must not be empty (dimension 0)")
        for emb in embeddings:
            if len(emb) != batch_dim:
                raise ValueError(
                    f"Inconsistent embedding dimension in batch: expected {batch_dim}, got {len(emb)}"
                )

        # Deduplicate duplicate doc_ids within the same batch (keep last)
        deduped: dict[str, tuple[str, list[float], dict[str, Any]]] = {}
        for idx, doc_id in enumerate(ids):
            meta = metadatas[idx] if metadatas is not None and metadatas[idx] is not None else {}
            deduped[doc_id] = (documents[idx], [float(x) for x in embeddings[idx]], meta)

        now = _utc_now_naive()
        rows = [
            [
                collection_name,
                doc_id,
                doc_text,
                emb,
                json.dumps(meta, separators=(",", ":")),
                now,
            ]
            for doc_id, (doc_text, emb, meta) in deduped.items()
        ]

        with self._lock:
            existing = self._conn.execute(
                "SELECT len(embedding) FROM vector_documents WHERE collection_name = ? LIMIT 1",
                [collection_name],
            ).fetchone()
            if existing is not None and existing[0] != batch_dim:
                raise ValueError(
                    f"Embedding dimension mismatch for collection {collection_name!r}: "
                    f"expected {existing[0]}, got {batch_dim}"
                )
            self._conn.execute(
                """
                INSERT INTO vector_collections (name, metadata_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT (name) DO NOTHING
                """,
                [collection_name, "{}", now],
            )
            self._conn.executemany(_UPSERT_DOCUMENT_SQL, rows)

        log.debug(
            "Documents upserted to vector store",
            collection=collection_name,
            count=len(rows),
        )

    async def add_documents_async(
        self,
        collection_name: str,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        """Async wrapper around add_documents."""
        await asyncio.to_thread(
            self.add_documents,
            collection_name,
            ids,
            documents,
            embeddings,
            metadatas,
        )

    # ------------------------------------------------------------------
    # Similarity search
    # ------------------------------------------------------------------

    def query(
        self,
        collection_name: str,
        query_embeddings: list[list[float]],
        n_results: int = 10,
        where: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Perform nearest-neighbour cosine search against a collection."""
        if where is not None:
            _validate_where(where)
        if not query_embeddings:
            return _empty_query_result(0)
        if n_results <= 0:
            return _empty_query_result(len(query_embeddings))

        with self._lock:
            dim_row = self._conn.execute(
                "SELECT len(embedding) FROM vector_documents WHERE collection_name = ? LIMIT 1",
                [collection_name],
            ).fetchone()

            if dim_row is None:
                return _empty_query_result(len(query_embeddings))

            expected_dim: int = int(dim_row[0])
            for q_vec in query_embeddings:
                if len(q_vec) != expected_dim:
                    raise ValueError(
                        f"Query embedding dimension mismatch for collection {collection_name!r}: "
                        f"expected {expected_dim}, got {len(q_vec)}"
                    )

            if _where_is_unsatisfiable(where):
                return _empty_query_result(len(query_embeddings))

            all_ids: list[list[str]] = []
            all_docs: list[list[str]] = []
            all_dists: list[list[float]] = []
            all_metas: list[list[dict[str, Any]]] = []

            for q_vec in query_embeddings:
                q_floats = [float(x) for x in q_vec]
                q_ids: list[str] = []
                q_docs: list[str] = []
                q_dists: list[float] = []
                q_metas: list[dict[str, Any]] = []

                if not where:
                    rows = self._conn.execute(
                        """
                        SELECT doc_id, document, metadata_json,
                               COALESCE(1.0 - list_cosine_similarity(embedding, ?::FLOAT[]), 1.0) AS distance
                        FROM vector_documents
                        WHERE collection_name = ?
                        ORDER BY distance ASC NULLS LAST, doc_id ASC
                        LIMIT ?
                        """,
                        [q_floats, collection_name, n_results],
                    ).fetchall()
                    for doc_id, doc_text, meta_json, dist in rows:
                        q_ids.append(doc_id)
                        q_docs.append(doc_text)
                        q_dists.append(
                            1.0 if (dist is None or math.isnan(dist)) else float(dist)
                        )
                        q_metas.append(json.loads(meta_json) if meta_json else {})
                else:
                    # Never interpolate `where` keys or values into SQL.
                    # Stream ordered candidates and evaluate metadata predicates in Python.
                    cursor = self._conn.execute(
                        """
                        SELECT doc_id, document, metadata_json,
                               COALESCE(1.0 - list_cosine_similarity(embedding, ?::FLOAT[]), 1.0) AS distance
                        FROM vector_documents
                        WHERE collection_name = ?
                        ORDER BY distance ASC NULLS LAST, doc_id ASC
                        """,
                        [q_floats, collection_name],
                    )
                    while len(q_ids) < n_results:
                        chunk = cursor.fetchmany(256)
                        if not chunk:
                            break
                        for doc_id, doc_text, meta_json, dist in chunk:
                            meta = json.loads(meta_json) if meta_json else {}
                            if _matches_where(meta, where):
                                q_ids.append(doc_id)
                                q_docs.append(doc_text)
                                q_dists.append(
                                    1.0 if (dist is None or math.isnan(dist)) else float(dist)
                                )
                                q_metas.append(meta)
                                if len(q_ids) >= n_results:
                                    break

                all_ids.append(q_ids)
                all_docs.append(q_docs)
                all_dists.append(q_dists)
                all_metas.append(q_metas)

        log.debug(
            "Vector store query complete",
            collection=collection_name,
            n_results=n_results,
        )
        return {
            "ids": all_ids,
            "documents": all_docs,
            "distances": all_dists,
            "metadatas": all_metas,
        }

    async def query_async(
        self,
        collection_name: str,
        query_embeddings: list[list[float]],
        n_results: int = 10,
        where: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Async wrapper around query."""
        return await asyncio.to_thread(
            self.query,
            collection_name,
            query_embeddings,
            n_results,
            where,
        )

    async def query_with_rerank(
        self,
        collection_name: str,
        query_text: str,
        query_embeddings: list[list[float]],
        n_results: int = 20,
        where: dict[str, Any] | None = None,
        top_k: int | None = None,
    ) -> dict[str, Any]:
        """
        Perform nearest-neighbour search and optionally rerank results.

        Retrieves `n_results` candidates from the vector store, then calls the
        reranker microservice to reorder by cross-encoder score, returning the
        top `top_k` results with aligned ids, documents, distances, and metadatas.
        """
        from backend.core.config import settings  # noqa: PLC0415
        from backend.services.reranker_client import rerank_passages  # noqa: PLC0415

        effective_top_k = top_k if top_k is not None else settings.RERANKER_TOP_K

        results = await self.query_async(
            collection_name,
            query_embeddings,
            n_results=n_results,
            where=where,
        )

        documents: list[str] = (results.get("documents") or [[]])[0]
        ids: list[str] = (results.get("ids") or [[]])[0]
        distances: list[float] = (results.get("distances") or [[]])[0]
        metadatas: list[Any] = (results.get("metadatas") or [[]])[0]

        if not documents:
            return results

        reranked_passages = await rerank_passages(query_text, documents, top_k=effective_top_k)

        doc_to_indices: dict[str, deque[int]] = defaultdict(deque)
        for idx, doc in enumerate(documents):
            doc_to_indices[doc].append(idx)

        reordered_ids: list[str] = []
        reordered_docs: list[str] = []
        reordered_distances: list[float] = []
        reordered_metadatas: list[Any] = []

        for passage in reranked_passages:
            indices = doc_to_indices.get(passage)
            if not indices:
                continue
            orig_idx = indices.popleft()
            reordered_docs.append(documents[orig_idx])
            reordered_ids.append(ids[orig_idx] if orig_idx < len(ids) else "")
            reordered_distances.append(distances[orig_idx] if orig_idx < len(distances) else 0.0)
            reordered_metadatas.append(metadatas[orig_idx] if orig_idx < len(metadatas) else {})

        return {
            "ids": [reordered_ids],
            "documents": [reordered_docs],
            "distances": [reordered_distances],
            "metadatas": [reordered_metadatas],
        }

    # ------------------------------------------------------------------
    # Admin / introspection
    # ------------------------------------------------------------------

    def list_collections(self) -> list[str]:
        """Return a sorted list of collection names."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT name FROM vector_collections ORDER BY name ASC"
            ).fetchall()
        return [row[0] for row in rows]

    async def list_collections_async(self) -> list[str]:
        """Async wrapper around list_collections."""
        return await asyncio.to_thread(self.list_collections)

    def count(self, collection_name: str) -> int:
        """Return the number of documents in a collection."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM vector_documents WHERE collection_name = ?",
                [collection_name],
            ).fetchone()
        return int(row[0]) if row else 0

    async def count_async(self, collection_name: str) -> int:
        """Async wrapper around count."""
        return await asyncio.to_thread(self.count, collection_name)

    # ------------------------------------------------------------------
    # Destructive operations (admin-gated)
    # ------------------------------------------------------------------

    def delete_collection(self, name: str, *, _admin_override: bool = False) -> None:
        """Delete a vector collection. Only callable with explicit `_admin_override=True`."""
        if not _admin_override:
            raise PermissionError(
                "Collection deletion requires explicit admin authorization. "
                "Pass _admin_override=True only from admin-gated API endpoints."
            )
        with self._lock:
            self._conn.execute("BEGIN TRANSACTION")
            try:
                self._conn.execute(
                    "DELETE FROM vector_documents WHERE collection_name = ?",
                    [name],
                )
                self._conn.execute(
                    "DELETE FROM vector_collections WHERE name = ?",
                    [name],
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
        log.info(
            "Collection deleted (admin action)",
            event_type="vector_store_operation",
            operation="delete_collection",
            collection=name,
        )

    async def delete_collection_async(
        self, name: str, *, _admin_override: bool = False
    ) -> None:
        """Async wrapper around delete_collection."""
        await asyncio.to_thread(self.delete_collection, name, _admin_override=_admin_override)

    # ------------------------------------------------------------------
    # Initialisation & lifecycle
    # ------------------------------------------------------------------

    async def initialise_default_collections(self, embed_model: str) -> None:
        """Ensure the default SOC evidence collection exists with metadata."""
        await self.get_or_create_collection_async(
            DEFAULT_COLLECTION,
            metadata={"embed_model": embed_model, "distance_metric": "cosine"},
        )
        log.info(
            "Default vector collection ready",
            collection=DEFAULT_COLLECTION,
            embed_model=embed_model,
        )

    def close(self) -> None:
        """Close the underlying DuckDB connection cleanly (idempotent)."""
        with self._lock:
            if not self._closed:
                self._conn.close()
                self._closed = True
                log.info("Vector store closed", db_path=self._db_path)

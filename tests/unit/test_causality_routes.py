"""Unit tests for backend/causality/causality_routes.py endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.causality.causality_routes import _EVENT_COLUMNS, causality_router
from backend.stores.sqlite_store import SQLiteStore

pytestmark = pytest.mark.unit


def _make_event_tuple(**overrides) -> tuple:
    base = {col: None for col in _EVENT_COLUMNS}
    base.update(
        {
            "event_id": "ev-001",
            "timestamp": datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc),
            "ingested_at": datetime(2026, 4, 10, 12, 1, tzinfo=timezone.utc),
            "source_type": "evtx",
            "hostname": "ws-01",
            "username": "alice",
            "process_name": "powershell.exe",
            "src_ip": "10.0.0.5",
            "dst_ip": "198.51.100.10",
            "domain": "c2.example.net",
            "event_type": "process_create",
            "severity": "high",
            "attack_technique": "T1059.001",
        }
    )
    base.update(overrides)
    return tuple(base[col] for col in _EVENT_COLUMNS)


def _build_client(sqlite_store: SQLiteStore, duckdb_mock: MagicMock) -> TestClient:
    app = FastAPI()
    app.state.stores = SimpleNamespace(sqlite=sqlite_store, duckdb=duckdb_mock)
    app.include_router(causality_router, prefix="/api")
    return TestClient(app)


def test_causality_graph_and_attack_chain_with_detection_and_fallback():
    store = SQLiteStore(":memory:")
    try:
        store.insert_detection(
            detection_id="alert-1",
            rule_id="sigma-ps",
            rule_name="PowerShell Exec",
            severity="high",
            matched_event_ids=["ev-001"],
            explanation="Encoded command",
        )
        duckdb = MagicMock()
        duckdb.fetch_all = AsyncMock(return_value=[_make_event_tuple()])
        client = _build_client(store, duckdb)

        fake_graph = {
            "alert_id": "alert-1",
            "nodes": [{"id": "host:ws-01"}],
            "edges": [{"source": "host:ws-01", "target": "proc:powershell.exe"}],
            "attack_paths": [],
            "chain": ["ev-001"],
            "techniques": ["T1059.001"],
            "score": 80,
            "first_event": "2026-04-10T12:00:00+00:00",
            "last_event": "2026-04-10T12:00:00+00:00",
        }

        with patch("backend.causality.causality_routes._build_causality", return_value=fake_graph):
            r_graph = client.get("/api/causality/graph/alert-1")
            assert r_graph.status_code == 200
            assert r_graph.json()["score"] == 80

            r_chain = client.get("/api/causality/attack_chain/alert-1")
            assert r_chain.status_code == 200
            assert r_chain.json()["techniques"] == ["T1059.001"]

        # Empty result fallback for unknown alert
        with patch("backend.causality.causality_routes._build_causality", return_value=None):
            r_empty = client.get("/api/causality/graph/missing-alert")
            assert r_empty.status_code == 200
            assert r_empty.json()["nodes"] == []

            r_empty_chain = client.get("/api/causality/attack_chain/missing-alert")
            assert r_empty_chain.status_code == 200
            assert r_empty_chain.json()["chain"] == []
    finally:
        store.close()


def test_causality_entity_lookup_valid_and_invalid_inputs():
    store = SQLiteStore(":memory:")
    try:
        duckdb = MagicMock()
        duckdb.fetch_all = AsyncMock(return_value=[_make_event_tuple()])
        client = _build_client(store, duckdb)

        r_ok = client.get("/api/causality/entity/host:ws-01")
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["type"] == "host"
        assert body["value"] == "ws-01"
        assert body["related_event_count"] == 1
        assert body["first_seen"].startswith("2026-04-10T12:00:00")

        r_bad_fmt = client.get("/api/causality/entity/no-colon-here")
        assert r_bad_fmt.status_code == 400

        r_bad_type = client.get("/api/causality/entity/unknown_type:foo")
        assert r_bad_type.status_code == 400
    finally:
        store.close()


def test_causality_query_filters_and_pagination():
    store = SQLiteStore(":memory:")
    try:
        duckdb = MagicMock()
        duckdb.fetch_all = AsyncMock(
            side_effect=[
                [(1,)],
                [_make_event_tuple()],
            ]
        )
        client = _build_client(store, duckdb)

        resp = client.post(
            "/api/causality/query",
            json={
                "q": "ws-01",
                "severity": "high",
                "technique": "T1059",
                "limit": 10,
                "offset": 0,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        assert len(body["events"]) == 1
        assert body["events"][0]["hostname"] == "ws-01"
    finally:
        store.close()


def test_causality_investigation_summary_success_and_404():
    store = SQLiteStore(":memory:")
    try:
        store.insert_detection(
            detection_id="alert-sum",
            rule_id="sigma-1",
            rule_name="Test Rule",
            severity="critical",
            matched_event_ids=["ev-001"],
            explanation="Suspicious activity",
        )
        duckdb = MagicMock()
        duckdb.fetch_all = AsyncMock(return_value=[_make_event_tuple()])
        client = _build_client(store, duckdb)

        # Missing alert -> 404
        r_404 = client.post("/api/causality/investigate/nonexistent/summary")
        assert r_404.status_code == 404

        fake_graph = {
            "first_event": "2026-04-10T12:00:00Z",
            "last_event": "2026-04-10T12:05:00Z",
            "techniques": ["T1059.001"],
            "nodes": [],
            "chain": [],
            "score": 90,
        }
        mock_http_resp = MagicMock(status_code=200)
        mock_http_resp.json.return_value = {"response": "Confirmed PowerShell C2 activity."}
        mock_http_client = AsyncMock()
        mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
        mock_http_client.__aexit__ = AsyncMock(return_value=False)
        mock_http_client.post = AsyncMock(return_value=mock_http_resp)

        with (
            patch("backend.causality.causality_routes._build_causality", return_value=fake_graph),
            patch("backend.causality.causality_routes._format_summary_prompt", return_value="prompt"),
            patch("httpx.AsyncClient", return_value=mock_http_client),
        ):
            r_ok = client.post("/api/causality/investigate/alert-sum/summary")

        assert r_ok.status_code == 200
        assert r_ok.json()["summary"] == "Confirmed PowerShell C2 activity."
        assert r_ok.json()["score"] == 90

        # Graceful fallback when Ollama raises connection error
        mock_http_client.post = AsyncMock(side_effect=RuntimeError("offline"))
        with (
            patch("backend.causality.causality_routes._build_causality", return_value=fake_graph),
            patch("backend.causality.causality_routes._format_summary_prompt", return_value="prompt"),
            patch("httpx.AsyncClient", return_value=mock_http_client),
        ):
            r_err = client.post("/api/causality/investigate/alert-sum/summary")
        assert r_err.status_code == 200
        assert "LLM unavailable" in r_err.json()["summary"]
    finally:
        store.close()

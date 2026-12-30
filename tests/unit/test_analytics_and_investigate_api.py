"""Unit tests for backend/api/analytics.py and backend/api/investigate.py."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.analytics import router as analytics_router
from backend.api.investigate import _describe_event
from backend.api.investigate import router as investigate_router
from backend.stores.sqlite_store import SQLiteStore

pytestmark = pytest.mark.unit


def _build_client(sqlite_store: SQLiteStore, duckdb_mock: MagicMock) -> TestClient:
    app = FastAPI()
    app.state.stores = SimpleNamespace(sqlite=sqlite_store, duckdb=duckdb_mock)
    app.include_router(analytics_router)
    app.include_router(investigate_router, prefix="/api")
    return TestClient(app)


def test_analytics_mitre_coverage_merges_detections_and_playbooks():
    store = SQLiteStore(":memory:")
    try:
        store.insert_detection(
            detection_id="det-a1",
            rule_id="sigma-ps",
            rule_name="PS Exec",
            severity="high",
            matched_event_ids=["ev-1"],
            attack_technique="T1059.001",
            attack_tactic="execution",
        )
        store.insert_detection(
            detection_id="det-a2",
            rule_id="sigma-weird",
            rule_name="Custom Tactic",
            severity="low",
            matched_event_ids=["ev-2"],
            attack_technique="T9999",
            attack_tactic="nonexistent-tactic",
        )
        store._conn.execute(
            """
            INSERT INTO playbooks
                (playbook_id, name, description, trigger_conditions, steps, version, is_builtin, created_at)
            VALUES ('pb-exec', 'PS IR', 'desc', '["T1059.001", "T1003", "not-a-tech"]', '[]', '1.0', 1, '2026-04-01')
            """
        )
        store._conn.commit()

        duckdb = MagicMock()
        client = _build_client(store, duckdb)

        resp = client.get("/api/analytics/mitre-coverage")
        assert resp.status_code == 200
        body = resp.json()
        assert "execution" in body["tactics"]
        cov = body["coverage"]
        assert cov["execution"]["T1059.001"]["status"] == "detected"
        assert set(cov["execution"]["T1059.001"]["sources"]) == {"detected", "playbook_covered"}
        assert cov["other"]["T1003"]["status"] == "playbook_covered"
        assert cov["other"]["T9999"]["status"] == "detected"
    finally:
        store.close()


def test_analytics_kpi_trends_single_multi_invalid_and_table_missing():
    store = SQLiteStore(":memory:")
    try:
        duckdb = MagicMock()
        duckdb.fetch_all = AsyncMock(
            side_effect=[
                [("2026-04-01", 12.5), ("2026-04-02", 9.0)],
                [("2026-04-01", 12.5, 45.0)],
                RuntimeError("table daily_kpi_snapshots does not exist"),
                RuntimeError("table daily_kpi_snapshots does not exist"),
            ]
        )
        client = _build_client(store, duckdb)

        # Single metric
        r1 = client.get("/api/analytics/trends?metric=mttd&days=30")
        assert r1.status_code == 200
        assert r1.json() == {
            "metric": "mttd",
            "data": [
                {"date": "2026-04-01", "value": 12.5},
                {"date": "2026-04-02", "value": 9.0},
            ],
        }

        # Multi metric
        r2 = client.get("/api/analytics/trends?metric=mttd,mttr&days=400")
        assert r2.status_code == 200
        assert r2.json()["mttr"] == [{"date": "2026-04-01", "value": 45.0}]

        # Invalid metric -> 400
        r_bad = client.get("/api/analytics/trends?metric=bogus_metric")
        assert r_bad.status_code == 400

        # Missing table graceful fallback (single + multi)
        r_empty_1 = client.get("/api/analytics/trends?metric=mttd")
        assert r_empty_1.status_code == 200
        assert r_empty_1.json() == {"metric": "mttd", "data": []}

        r_empty_2 = client.get("/api/analytics/trends?metric=mttd,mttr")
        assert r_empty_2.status_code == 200
        assert r_empty_2.json() == {"mttd": [], "mttr": []}
    finally:
        store.close()


def test_describe_event_covers_all_event_types():
    assert "cmd.exe spawned powershell.exe" in _describe_event(
        {
            "event_type": "process_create",
            "parent_process_name": "cmd.exe",
            "process_name": "powershell.exe",
            "hostname": "h1",
        }
    )
    assert "Process created: whoami.exe" in _describe_event(
        {"event_type": "process_create", "process_name": "whoami.exe", "hostname": "h1"}
    )
    assert "connected to 198.51.100.7:443" in _describe_event(
        {
            "event_type": "network_connection",
            "process_name": "curl.exe",
            "dst_ip": "198.51.100.7",
            "dst_port": 443,
            "hostname": "h1",
        }
    )
    assert "wrote file C:\\temp\\a.exe" in _describe_event(
        {"event_type": "file_create", "process_name": "ps.exe", "file_path": "C:\\temp\\a.exe", "hostname": "h1"}
    )
    assert "wrote registry key HKLM\\Run" in _describe_event(
        {"event_type": "registry_write", "process_name": "reg.exe", "file_path": "HKLM\\Run", "hostname": "h1"}
    )
    assert "accessed lsass.exe" in _describe_event(
        {"event_type": "process_access", "process_name": "procdump.exe", "file_path": "lsass.exe", "hostname": "h1"}
    )
    assert "Authentication failed for admin" in _describe_event(
        {"event_type": "auth_failure", "username": "admin", "hostname": "dc01"}
    )
    assert "dns: svchost.exe on h1" == _describe_event(
        {"event_type": "dns", "process_name": "svchost.exe", "hostname": "h1"}
    )


def test_start_investigation_by_detection_builds_graph_timeline_and_chain():
    store = SQLiteStore(":memory:")
    try:
        store.insert_detection(
            detection_id="det-inv-1",
            rule_id="sigma-ps",
            rule_name="PowerShell C2",
            severity="critical",
            matched_event_ids=["ev-1", "ev-2"],
            attack_technique="T1059.001",
            attack_tactic="execution",
        )
        ts1 = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
        ts2 = datetime(2026, 4, 10, 12, 1, tzinfo=timezone.utc)
        sample_events = [
            {
                "event_id": "ev-1",
                "timestamp": ts1,
                "hostname": "ws-01",
                "username": "alice",
                "process_name": "powershell.exe",
                "process_id": 1234,
                "parent_process_name": "cmd.exe",
                "file_path": "C:\\Users\\Public\\payload.ps1",
                "command_line": "powershell -enc AAA",
                "event_type": "process_create",
                "severity": "critical",
                "attack_technique": "T1059.001",
                "attack_tactic": "execution",
            },
            {
                "event_id": "ev-2",
                "timestamp": ts2,
                "hostname": "ws-01",
                "username": "alice",
                "process_name": "powershell.exe",
                "dst_ip": "198.51.100.9",
                "dst_port": 443,
                "domain": "c2.evil.test",
                "event_type": "network_connection",
                "severity": "high",
                "attack_technique": "T1071.001",
                "attack_tactic": "command-and-control",
            },
            {
                "event_id": "ev-3",
                "timestamp": ts2,
                "hostname": "ws-01",
                "process_name": "powershell.exe",
                "file_path": "C:\\temp\\drop.exe",
                "event_type": "file_create",
                "severity": "medium",
            },
            {
                "event_id": "ev-4",
                "timestamp": ts2,
                "hostname": "ws-01",
                "process_name": "procdump.exe",
                "file_path": "lsass.exe",
                "event_type": "process_access",
                "severity": "high",
            },
        ]
        duckdb = MagicMock()
        duckdb.fetch_df = AsyncMock(return_value=sample_events)
        client = _build_client(store, duckdb)

        with patch("correlation.clustering.cluster_events_by_entity", AsyncMock(return_value=[])):
            resp = client.post("/api/investigate", json={"detection_id": "det-inv-1"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["detection"]["id"] == "det-inv-1"
        assert len(body["events"]) == 4
        assert len(body["timeline"]) == 4
        assert len(body["attack_chain"]) == 4
        assert len(body["techniques"]) == 2
        assert len(body["graph"]["elements"]["nodes"]) >= 6
        assert len(body["graph"]["elements"]["edges"]) >= 4
        assert "4 events across 1 host(s)" in body["summary"]

        # Entity-id fallback path
        with patch("correlation.clustering.cluster_events_by_entity", AsyncMock(return_value=[])):
            r_ent = client.post("/api/investigate", json={"entity_id": "ws-01"})
        assert r_ent.status_code == 200
        assert len(r_ent.json()["events"]) == 4
    finally:
        store.close()

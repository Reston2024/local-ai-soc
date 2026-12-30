"""Unit tests for backend/api/report_templates.py route handlers."""
from __future__ import annotations

import base64
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.report_templates import router as report_templates_router
from backend.stores.sqlite_store import SQLiteStore

pytestmark = pytest.mark.unit


def _build_client(sqlite_store: SQLiteStore, duckdb_mock: MagicMock | None = None) -> TestClient:
    app = FastAPI()
    duckdb = duckdb_mock or MagicMock()
    if duckdb_mock is None:
        duckdb.fetch_all = AsyncMock(return_value=[])
    app.state.stores = SimpleNamespace(sqlite=sqlite_store, duckdb=duckdb)
    app.include_router(report_templates_router)
    return TestClient(app)


def _seed_sqlite_for_templates(store: SQLiteStore) -> None:
    """Populate realistic tables read by report_templates routes."""
    conn = store._conn
    conn.execute(
        """
        INSERT INTO investigation_cases (case_id, title, description, case_status, created_at, updated_at)
        VALUES ('case-001', 'Credential Theft on DC01', 'LSASS access', 'open', '2026-04-10T10:00:00Z',
                '2026-04-10T11:00:00Z'),
               ('case-002', 'Closed Phishing Case', 'Resolved', 'closed', '2026-04-09T10:00:00Z',
                '2026-04-09T12:00:00Z')
        """
    )
    conn.execute(
        "INSERT INTO cases (id, name, description, status, created_at) "
        "VALUES ('case-001', 'Credential Theft on DC01', 'LSASS access', 'active', '2026-04-10T10:00:00Z')"
    )
    store.insert_detection(
        detection_id="det-001",
        rule_id="sigma-lsass",
        rule_name="LSASS Memory Read",
        severity="critical",
        matched_event_ids=["ev-1"],
        attack_technique="T1003.001",
        attack_tactic="credential-access",
        case_id="case-001",
    )
    conn.execute(
        """
        INSERT INTO playbooks
            (playbook_id, name, description, trigger_conditions, steps, version, is_builtin, created_at)
        VALUES ('pb-001', 'Credential Compromise IR', 'Contain account', '["T1003"]',
                '[{"name":"Reset Kerberos"}]', '1.0', 1, '2026-04-01T00:00:00Z')
        """
    )
    conn.execute(
        """
        INSERT INTO playbook_runs (run_id, playbook_id, investigation_id, status, started_at,
                                   completed_at, steps_completed, analyst_notes)
        VALUES ('run-001', 'pb-001', 'case-001', 'completed', '2026-04-10T10:05:00Z',
                '2026-04-10T10:15:00Z', '[{"step_name":"Reset Kerberos","status":"done","output":"ok"}]',
                'Completed cleanly')
        """
    )
    conn.execute(
        """
        INSERT INTO triage_results (run_id, severity_summary, result_text, detection_count, model_name, created_at)
        VALUES ('tr-001', '1 critical', 'Immediate containment recommended', 1, 'qwen3:14b', '2026-04-10T10:02:00Z')
        """
    )
    conn.execute(
        """
        INSERT INTO ioc_hits (event_timestamp, hostname, src_ip, dst_ip, ioc_value, ioc_type,
                              ioc_source, risk_score, actor_tag, malware_family, matched_at)
        VALUES ('2026-04-10T10:00:00Z', 'dc01', '10.0.0.5', '198.51.100.7', '198.51.100.7', 'ip',
                'feodo', 90, 'APT28', 'CobaltStrike', '2026-04-10T10:01:00Z')
        """
    )
    conn.execute(
        """
        INSERT INTO ioc_store (ioc_value, ioc_type, bare_ip, confidence, first_seen, last_seen,
                               malware_family, actor_tag, feed_source, ioc_status, created_at, updated_at)
        VALUES ('198.51.100.7', 'ip', '198.51.100.7', 95, '2026-04-01', '2026-04-10',
                'CobaltStrike', 'APT28', 'misp', 'active', '2026-04-01', '2026-04-10')
        """
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS attack_groups "
        "(stix_id TEXT PRIMARY KEY, name TEXT, group_id TEXT, description TEXT)"
    )
    conn.execute(
        "INSERT INTO attack_groups VALUES ('intrusion-set--1', 'APT28', 'G0007', 'Threat actor group')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS attack_techniques (technique_id TEXT PRIMARY KEY, name TEXT, tactic TEXT)"
    )
    conn.execute(
        "INSERT INTO attack_techniques VALUES ('T1003.001', 'LSASS Memory', 'credential-access')"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS detection_techniques (detection_id TEXT, technique_id TEXT)"
    )
    conn.execute("INSERT INTO detection_techniques VALUES ('det-001', 'T1003.001')")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS attack_group_techniques (stix_group_id TEXT, technique_id TEXT)"
    )
    conn.execute("INSERT INTO attack_group_techniques VALUES ('intrusion-set--1', 'T1003.001')")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS asset_store (ip TEXT, hostname TEXT, tag TEXT, risk_score REAL)"
    )
    conn.execute("INSERT INTO asset_store VALUES ('10.0.0.5', 'dc01', 'domain_controller', 85.0)")
    conn.commit()


def test_template_meta_returns_counts_and_dropdown_lists():
    store = SQLiteStore(":memory:")
    try:
        _seed_sqlite_for_templates(store)
        client = _build_client(store)

        resp = client.get("/api/reports/template/meta")
        assert resp.status_code == 200
        body = resp.json()
        assert body["investigations"] == 2
        assert body["closed_cases"] == 1
        assert body["playbook_runs"] == 1
        assert body["actors"] == 1
        assert body["actor_list"][0]["name"] == "APT28"
        assert len(body["case_list"]) == 2
        assert len(body["run_list"]) == 1
    finally:
        store.close()


def test_session_log_report_persists_pdf_and_uses_duckdb_counts():
    store = SQLiteStore(":memory:")
    try:
        _seed_sqlite_for_templates(store)
        duckdb = MagicMock()
        duckdb.fetch_all = AsyncMock(
            side_effect=[
                [(42,)],
                [("process_create", 30), ("dns", 12)],
                [("evtx", 30), ("zeek", 12)],
            ]
        )
        client = _build_client(store, duckdb_mock=duckdb)

        captured_html: list[str] = []

        def _fake_pdf(html: str) -> bytes:
            captured_html.append(html)
            return b"%PDF-1.4 fake-session-log"

        with patch("backend.api.report_templates._render_pdf", side_effect=_fake_pdf):
            resp = client.post("/api/reports/template/session-log")

        assert resp.status_code == 201
        data = resp.json()
        assert data["type"] == "template_session_log"
        assert "Daily Session Log" in data["title"]
        assert "process_create" in captured_html[0]
        assert "42" in captured_html[0]

        saved = store.get_report(data["id"])
        assert saved is not None
        payload = json.loads(saved["content_json"])
        assert base64.b64decode(payload["pdf_b64"]) == b"%PDF-1.4 fake-session-log"
    finally:
        store.close()


def test_incident_playbook_pir_ti_and_severity_reports():
    store = SQLiteStore(":memory:")
    try:
        _seed_sqlite_for_templates(store)
        client = _build_client(store)

        rendered: list[str] = []

        def _fake_pdf(html: str) -> bytes:
            rendered.append(html)
            return b"%PDF-1.4 test"

        with patch("backend.api.report_templates._render_pdf", side_effect=_fake_pdf):
            # 1. Incident report (existing + missing case)
            r_inc = client.post("/api/reports/template/incident/case-001")
            assert r_inc.status_code == 201
            assert r_inc.json()["type"] == "template_incident"
            assert "Credential Theft on DC01" in r_inc.json()["title"]

            r_inc_missing = client.post("/api/reports/template/incident/case-missing")
            assert r_inc_missing.status_code == 201

            # 2. Playbook execution log report
            r_pb = client.post("/api/reports/template/playbook-log/run-001")
            assert r_pb.status_code == 201
            assert r_pb.json()["type"] == "template_playbook_log"
            assert "pb-001" in r_pb.json()["title"]

            # 3. Post-Incident Review (PIR) report
            r_pir = client.post("/api/reports/template/pir/case-001")
            assert r_pir.status_code == 201
            assert r_pir.json()["type"] == "template_pir"

            # 4. Threat Intelligence Bulletin (exact + prefix match + blank)
            r_ti = client.post("/api/reports/template/ti-bulletin", json={"actor_name": "APT28"})
            assert r_ti.status_code == 201
            assert r_ti.json()["type"] == "template_ti_bulletin"
            assert "APT28" in r_ti.json()["title"]

            r_ti_prefix = client.post("/api/reports/template/ti-bulletin", json={"actor_name": "apt2"})
            assert r_ti_prefix.status_code == 201

            r_ti_blank = client.post("/api/reports/template/ti-bulletin", json={})
            assert r_ti_blank.status_code == 201
            assert "Unknown" in r_ti_blank.json()["title"]

            # 5. Severity Reference Card
            r_sev = client.post("/api/reports/template/severity-ref")
            assert r_sev.status_code == 201
            assert r_sev.json()["type"] == "template_severity_ref"

        assert len(rendered) == 8
        assert any("LSASS Memory" in html for html in rendered)
        assert any("198.51.100.7" in html for html in rendered)
        assert any("Severity Reference Card" in html for html in rendered)
    finally:
        store.close()

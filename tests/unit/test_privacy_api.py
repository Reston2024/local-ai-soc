"""Unit tests for backend/api/privacy.py scanner and endpoints."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.privacy import (
    _is_tracker,
    _query_http_events,
    run_privacy_scan,
)
from backend.api.privacy import router as privacy_router
from backend.core.auth import verify_token
from backend.core.rbac import OperatorContext
from backend.stores.sqlite_store import SQLiteStore

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# PRIV-09 & PRIV-10: Original bare-app graceful degradation tests
# ---------------------------------------------------------------------------


def _make_privacy_client() -> TestClient:
    """Build a TestClient with the privacy router mounted and auth bypassed."""
    app = FastAPI()
    app.include_router(privacy_router)
    ctx = OperatorContext(operator_id="test", username="test", role="analyst")
    app.dependency_overrides[verify_token] = lambda: ctx
    return TestClient(app, raise_server_exceptions=False)


def test_hits_endpoint_returns_list():
    """GET /api/privacy/hits returns 200 with JSON body containing a 'hits' list (PRIV-09)."""
    client = _make_privacy_client()
    response = client.get("/api/privacy/hits")
    assert response.status_code == 200
    data = response.json()
    assert "hits" in data
    assert isinstance(data["hits"], list)


def test_feeds_endpoint_returns_status():
    """GET /api/privacy/feeds returns 200 with JSON body containing a 'feeds' list (PRIV-10)."""
    client = _make_privacy_client()
    response = client.get("/api/privacy/feeds")
    assert response.status_code == 200
    data = response.json()
    assert "feeds" in data
    assert isinstance(data["feeds"], list)
    for entry in data["feeds"]:
        assert "feed" in entry
        assert "last_sync" in entry
        assert "domain_count" in entry


class _FakePrivacyStore:
    def __init__(self, trackers: set[str]) -> None:
        self._trackers = trackers

    def is_tracker(self, domain: str) -> bool:
        return domain in self._trackers

    def get_feed_status(self) -> list[dict]:
        return [{"name": "easyprivacy", "domains": len(self._trackers)}]

    def get_domain_count(self) -> int:
        return len(self._trackers)


def _build_app(sqlite_store: SQLiteStore, privacy_store=None, duckdb=None) -> tuple[FastAPI, TestClient]:
    app = FastAPI()
    app.state.stores = SimpleNamespace(sqlite=sqlite_store, duckdb=duckdb or MagicMock())
    app.state.privacy_store = privacy_store
    app.include_router(privacy_router)
    return app, TestClient(app)


def test_query_http_events_and_is_tracker_helpers():
    mock_conn = MagicMock()
    mock_conn.description = [("event_id",), ("domain",)]
    mock_conn.execute.return_value.fetchall.return_value = [("ev-1", "tracker.example")]
    duckdb = MagicMock()
    duckdb.get_read_conn.return_value = mock_conn

    rows = _query_http_events(duckdb, "SELECT * FROM normalized_events WHERE len > ?", 4096)
    assert rows == [{"event_id": "ev-1", "domain": "tracker.example"}]
    mock_conn.close.assert_called_once()

    pstore = _FakePrivacyStore({"tracker.example"})
    assert _is_tracker(pstore, "tracker.example") is True
    assert _is_tracker(pstore, "benign.example") is False

    bad_store = MagicMock()
    bad_store.is_tracker.side_effect = RuntimeError("db error")
    assert _is_tracker(bad_store, "tracker.example") is False


def test_run_privacy_scan_detects_cookie_pixel_and_deduped_dns():
    store = SQLiteStore(":memory:")
    try:
        pstore = _FakePrivacyStore({"track.evil.com"})
        app, _ = _build_app(store, privacy_store=pstore)

        def _fake_query(_duckdb, sql: str, _threshold: int):
            if "http_request_body_len" in sql:
                return [
                    {"event_id": "ev-c1", "domain": "track.evil.com", "http_request_body_len": 8192},
                    {"event_id": "ev-c2", "domain": "safe.org", "http_request_body_len": 9000},
                ]
            if "http_resp_mime_type" in sql:
                return [
                    {
                        "event_id": "ev-p1",
                        "domain": "track.evil.com",
                        "http_response_body_len": 43,
                        "http_resp_mime_type": "image/gif",
                    }
                ]
            if "dns_query" in sql:
                return [
                    {"event_id": "ev-d1", "src_ip": "10.0.0.5", "dns_query": "track.evil.com."},
                    {"event_id": "ev-d2", "src_ip": "10.0.0.5", "dns_query": "track.evil.com"},
                    {"event_id": "ev-d3", "src_ip": "10.0.0.5", "dns_query": "clean.example.com"},
                ]
            return []

        with patch("backend.api.privacy._query_http_events", side_effect=_fake_query):
            findings = run_privacy_scan(app)

        hit_types = [f["hit_type"] for f in findings]
        assert hit_types == ["cookie_exfil", "tracking_pixel", "dns_tracker"]

        # Missing app.state returns [] safely
        empty_app = SimpleNamespace(state=SimpleNamespace())
        assert run_privacy_scan(empty_app) == []
    finally:
        store.close()


def test_privacy_endpoints_hits_feeds_scan_and_event_views():
    store = SQLiteStore(":memory:")
    try:
        store.insert_detection(
            detection_id="pdet-1",
            rule_id="privacy-dns_tracker",
            rule_name="Privacy: Tracker DNS Query",
            severity="medium",
            matched_event_ids=["ev-d1"],
            entity_key="track.evil.com",
            detection_source="privacy",
        )
        pstore = _FakePrivacyStore({"track.evil.com"})
        _, client = _build_app(store, privacy_store=pstore)

        r_hits = client.get("/api/privacy/hits")
        assert r_hits.status_code == 200
        assert len(r_hits.json()["hits"]) == 1
        assert r_hits.json()["hits"][0]["entity_key"] == "track.evil.com"

        r_feeds = client.get("/api/privacy/feeds")
        assert r_feeds.status_code == 200
        assert r_feeds.json()["domain_count"] == 1

        with patch("backend.api.privacy._query_http_events", return_value=[]):
            r_scan = client.post("/api/privacy/scan")
        assert r_scan.status_code == 200
        assert r_scan.json()["triggered"] is True

        http_rows = [
            {
                "event_id": "ev-h1",
                "src_ip": "10.0.0.5",
                "domain": "track.evil.com",
                "http_uri": "/pixel.gif",
                "http_method": "GET",
                "http_status_code": 200,
                "http_user_agent": "Mozilla",
                "http_request_body_len": 0,
                "http_response_body_len": 43,
                "http_resp_mime_type": "image/gif",
                "timestamp": "2026-04-10T10:00:00Z",
            }
        ]
        with patch("backend.api.privacy._query_http_events", return_value=http_rows):
            r_http = client.get("/api/privacy/http-events")
        assert r_http.status_code == 200
        assert r_http.json()["tracker_count"] == 1

        dns_rows = [
            {
                "event_id": "ev-d1",
                "src_ip": "10.0.0.5",
                "dns_query": "track.evil.com.",
                "dns_query_type": "A",
                "dns_answers": "1.2.3.4",
                "timestamp": "2026-04-10T10:00:00Z",
            }
        ]
        with patch("backend.api.privacy._query_http_events", return_value=dns_rows):
            r_dns = client.get("/api/privacy/dns-events")
        assert r_dns.status_code == 200
        assert r_dns.json()["tracker_count"] == 1

        tls_rows = [
            {
                "event_id": "ev-t1",
                "src_ip": "10.0.0.5",
                "dst_ip": "198.51.100.7",
                "dst_port": 443,
                "tls_version": "TLSv1.3",
                "tls_ja3": "abc123",
                "timestamp": "2026-04-10T10:00:00Z",
            }
        ]
        with patch("backend.api.privacy._query_http_events", return_value=tls_rows):
            r_tls = client.get("/api/privacy/tls-events")
            r_ssl = client.get("/api/privacy/ssl-events")
        assert r_tls.status_code == 200
        assert r_tls.json()["total"] == 1
        assert r_ssl.status_code == 200
        assert r_ssl.json()["total"] == 1

        # privacy_store=None returns empty feeds cleanly
        _, client_none = _build_app(store, privacy_store=None)
        assert client_none.get("/api/privacy/feeds").json() == {"feeds": []}
    finally:
        store.close()

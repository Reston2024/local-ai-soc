"""
Authentication security tests.

Covers: missing token, wrong token, named operator Bearer auth, TOTP 401 contract,
DEV_AUTH_BYPASS loopback behavior, ?token= removal, SIGNING_SECRET download tokens,
/api/ingest/upload removal, multiple protected routes, oversized payload rejection.

Requirements: P10-T01, P19-T03, P23.5-T01, P23.5-T02, v1.3 Task 3
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from backend.core.operator_utils import generate_api_key, hash_api_key, key_prefix
from backend.stores.sqlite_store import SQLiteStore

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _auth_settings(
    *,
    signing_secret: str = "s" * 32,
    dev_auth_bypass: bool = False,
    host: str = "127.0.0.1",
):
    return SimpleNamespace(
        SIGNING_SECRET=signing_secret,
        DEV_AUTH_BYPASS=dev_auth_bypass,
        HOST=host,
    )


def _client_with_auth(
    monkeypatch,
    *,
    sqlite_store: SQLiteStore | None = None,
    dev_auth_bypass: bool = False,
    host: str = "127.0.0.1",
    signing_secret: str = "s" * 32,
):
    """TestClient with explicit auth settings (no legacy AUTH_TOKEN)."""
    from backend.main import create_app

    monkeypatch.setattr(
        "backend.core.auth.settings",
        _auth_settings(
            signing_secret=signing_secret,
            dev_auth_bypass=dev_auth_bypass,
            host=host,
        ),
    )
    app = create_app()
    if sqlite_store is not None:
        stores = MagicMock()
        stores.sqlite = sqlite_store
        stores.duckdb = MagicMock()
        stores.duckdb.fetch_all = AsyncMock(return_value=[])
        stores.duckdb.fetch_df = AsyncMock(return_value=[])
        stores.vectors = MagicMock()
        app.state.stores = stores
        app.state.ollama = MagicMock()
    return app, TestClient(app, raise_server_exceptions=False)


def _seed_operator(
    store: SQLiteStore,
    *,
    operator_id: str = "op-1",
    username: str = "alice",
    role: str = "analyst",
    totp_secret: str | None = None,
) -> str:
    raw = generate_api_key()
    store.create_operator(
        operator_id=operator_id,
        username=username,
        hashed_key=hash_api_key(raw),
        key_prefix=key_prefix(raw),
        role=role,
    )
    if totp_secret:
        store.set_totp_secret(operator_id, totp_secret)
    return raw


# ---------------------------------------------------------------------------
# Health & unauthenticated denial tests
# ---------------------------------------------------------------------------

def test_health_endpoint_no_auth_required(monkeypatch):
    """GET /health must not return 401 — it is unauthenticated even when auth is enforced."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=False)
    resp = client.get("/health")
    assert resp.status_code != 401
    assert resp.status_code != 403


def test_events_endpoint_requires_auth_when_bypass_disabled(monkeypatch):
    """GET /api/events must return 401 when DEV_AUTH_BYPASS=False and no credentials supplied."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=False)
    resp = client.get("/api/events")
    assert resp.status_code == 401


def test_missing_token_returns_401(monkeypatch):
    """Request with no Authorization header returns 401."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=False)
    resp = client.get("/api/events")
    assert resp.status_code == 401


def test_wrong_token_returns_401(monkeypatch):
    """Request with an unknown Bearer token returns 401."""
    store = SQLiteStore(":memory:")
    try:
        _, client = _client_with_auth(monkeypatch, sqlite_store=store, dev_auth_bypass=False)
        resp = client.get("/api/events", headers={"Authorization": "Bearer wrong-token-value"})
        assert resp.status_code == 401
    finally:
        store.close()


def test_empty_bearer_value_returns_401(monkeypatch):
    """Authorization: Bearer  (empty credentials after Bearer) -> 401/403."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=False)
    resp = client.get("/api/events", headers={"Authorization": "Bearer "})
    assert resp.status_code in (401, 403)


def test_non_bearer_scheme_returns_401(monkeypatch):
    """Authorization: Basic dXNlcjpwYXNz -> 401/403 (wrong scheme)."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=False)
    cred = base64.b64encode(b"user:pass").decode()
    resp = client.get("/api/events", headers={"Authorization": f"Basic {cred}"})
    assert resp.status_code in (401, 403)


# ---------------------------------------------------------------------------
# Review Focus #3: DEV_AUTH_BYPASS loopback behavior
# ---------------------------------------------------------------------------

def test_dev_auth_bypass_allows_unauthenticated_on_loopback_but_rejects_invalid_bearer(monkeypatch):
    """Review Focus #3:
    - DEV_AUTH_BYPASS=True on 127.0.0.1 with no Authorization header succeeds as dev-local admin.
    - Supplying Authorization: Bearer invalid-token still returns 401 (never bypassed).
    - Supplying a valid named operator Bearer token authenticates as that operator's role.
    """
    from backend.core.auth import verify_token
    from backend.core.rbac import OperatorContext

    store = SQLiteStore(":memory:")
    try:
        analyst_key = _seed_operator(
            store, operator_id="op-analyst-1", username="analyst1", role="analyst"
        )
        app, client = _client_with_auth(
            monkeypatch,
            sqlite_store=store,
            dev_auth_bypass=True,
            host="127.0.0.1",
        )

        @app.get("/api/_test_whoami")
        async def _whoami(ctx: OperatorContext = Depends(verify_token)):
            return {
                "operator_id": ctx.operator_id,
                "username": ctx.username,
                "role": ctx.role,
                "totp_enabled": ctx.totp_enabled,
                "totp_verified": ctx.totp_verified,
            }

        # 1. No Authorization header -> dev-local admin
        resp_unauth = client.get("/api/_test_whoami")
        assert resp_unauth.status_code == 200
        assert resp_unauth.json() == {
            "operator_id": "dev-local",
            "username": "dev-local",
            "role": "admin",
            "totp_enabled": False,
            "totp_verified": True,
        }

        # 2. Invalid Bearer token -> 401 (explicit credentials are never bypassed)
        resp_bad = client.get(
            "/api/_test_whoami",
            headers={"Authorization": "Bearer invalid-token"},
        )
        assert resp_bad.status_code == 401

        # 3. Valid named operator Bearer token -> authenticates as that operator's role
        resp_op = client.get(
            "/api/_test_whoami",
            headers={"Authorization": f"Bearer {analyst_key}"},
        )
        assert resp_op.status_code == 200
        assert resp_op.json()["operator_id"] == "op-analyst-1"
        assert resp_op.json()["username"] == "analyst1"
        assert resp_op.json()["role"] == "analyst"

        # 4. Non-Bearer Authorization header is NOT bypassed
        cred = base64.b64encode(b"user:pass").decode()
        resp_basic = client.get(
            "/api/_test_whoami",
            headers={"Authorization": f"Basic {cred}"},
        )
        assert resp_basic.status_code == 401
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Removed ?token= query parameter
# ---------------------------------------------------------------------------

def test_query_param_token_rejected(monkeypatch):
    """GET /api/events?token=<valid_operator_key> returns 401 (?token= removed)."""
    store = SQLiteStore(":memory:")
    try:
        valid_key = _seed_operator(store, operator_id="op-q", username="qop", role="admin")
        _, client = _client_with_auth(monkeypatch, sqlite_store=store, dev_auth_bypass=False)

        # Query param ?token= must be rejected even with a valid operator key
        resp_qp = client.get(f"/api/events?token={valid_key}")
        assert resp_qp.status_code == 401

        # Same valid key via Authorization: Bearer succeeds past auth
        resp_hdr = client.get("/api/events", headers={"Authorization": f"Bearer {valid_key}"})
        assert resp_hdr.status_code != 401
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Download token signed with SIGNING_SECRET (not AUTH_TOKEN)
# ---------------------------------------------------------------------------

def test_download_token_signed_with_signing_secret(monkeypatch):
    """issue_download_token / verify_download_token uses SIGNING_SECRET, not AUTH_TOKEN."""
    from backend.core.auth import issue_download_token, verify_download_token

    secret = "z" * 40
    monkeypatch.setattr(
        "backend.core.auth.settings",
        _auth_settings(signing_secret=secret, dev_auth_bypass=False),
    )
    monkeypatch.setattr("backend.core.auth._now", lambda: 2_000_000)

    tok = issue_download_token("/api/events")
    exp, sig = tok.split(".")
    assert exp == "2000120"
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        b"/api/events|2000120",
        hashlib.sha256,
    ).hexdigest()
    assert sig == expected_sig
    assert verify_download_token(tok, "/api/events") is True
    assert verify_download_token(tok, "/api/detect") is False

    # Rotating SIGNING_SECRET invalidates tokens minted under the old secret
    monkeypatch.setattr(
        "backend.core.auth.settings",
        _auth_settings(signing_secret="y" * 40, dev_auth_bypass=False),
    )
    assert verify_download_token(tok, "/api/events") is False


# ---------------------------------------------------------------------------
# TOTP 401 contract (required by Task 6 dashboard Sign-In modal)
# ---------------------------------------------------------------------------

def test_totp_enabled_operator_missing_header_returns_exact_401_detail(monkeypatch):
    """Operator with totp_secret set and no X-TOTP-Code header gets exact 401 detail."""
    store = SQLiteStore(":memory:")
    try:
        key = _seed_operator(
            store,
            operator_id="op-totp",
            username="totpuser",
            role="admin",
            totp_secret="JBSWY3DPEHPK3PXP",
        )
        _, client = _client_with_auth(monkeypatch, sqlite_store=store, dev_auth_bypass=False)
        resp = client.get("/api/events", headers={"Authorization": f"Bearer {key}"})
        assert resp.status_code == 401
        assert resp.json()["detail"] == "TOTP code required (X-TOTP-Code header)"
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Removed legacy /api/ingest/upload endpoint
# ---------------------------------------------------------------------------

def test_legacy_ingest_upload_removed(monkeypatch):
    """POST /api/ingest/upload was removed and must return 404."""
    store = SQLiteStore(":memory:")
    try:
        key = _seed_operator(store, operator_id="op-ing", username="ingester", role="admin")
        _, client = _client_with_auth(monkeypatch, sqlite_store=store, dev_auth_bypass=False)
        csv_content = b"event_id,event_type\nevt-1,process_create\n"
        resp = client.post(
            "/api/ingest/upload",
            files={"file": ("events.csv", io.BytesIO(csv_content), "text/csv")},
            headers={"Authorization": f"Bearer {key}"},
        )
        assert resp.status_code == 404
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Multiple sensitive routes
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("method,path", [
    ("GET",  "/api/events"),
    ("GET",  "/api/detect"),
    ("POST", "/api/score"),
    ("POST", "/api/query/ask"),
    ("GET",  "/api/privacy/hits"),
    ("GET",  "/api/privacy/feeds"),
    ("GET",  "/api/privacy/http-events"),
    ("GET",  "/api/privacy/dns-events"),
    ("POST", "/api/ingest/events"),
    ("GET",  "/api/operators"),
    ("GET",  "/api/playbooks"),
    ("GET",  "/api/export/events/csv"),
])
def test_sensitive_routes_require_auth(method, path, monkeypatch):
    """Spot-check that all sensitive API routes enforce the auth guard."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=False)
    call = getattr(client, method.lower())
    resp = call(path)
    assert resp.status_code == 401, (
        f"[{method}] {path!r} returned {resp.status_code} without auth — "
        "verify_token dependency may be missing"
    )


# ---------------------------------------------------------------------------
# Oversized payload rejection
# ---------------------------------------------------------------------------

def test_oversized_json_payload_rejected(monkeypatch):
    """Ingest endpoint must reject payloads larger than the configured limit."""
    store = SQLiteStore(":memory:")
    try:
        key = _seed_operator(store, operator_id="op-big", username="bigop", role="admin")
        _, client = _client_with_auth(monkeypatch, sqlite_store=store, dev_auth_bypass=False)
        large_body = '{"events": [' + ','.join(['{"x": "' + 'A' * 1000 + '"}'] * 1500) + ']}'
        resp = client.post(
            "/api/ingest/events",
            content=large_body,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
        )
        assert resp.status_code != 200, (
            f"Oversized payload was accepted (200) — ingest endpoint must reject it: "
            f"body size={len(large_body)} bytes"
        )
    finally:
        store.close()


def test_whitespace_authorization_header_never_triggers_dev_bypass(monkeypatch):
    """Whitespace-only Authorization header must be rejected with 401 even under DEV_AUTH_BYPASS."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=True, host="127.0.0.1")
    resp = client.get("/api/events", headers={"Authorization": "   "})
    assert resp.status_code == 401


def test_uppercase_localhost_allowed_under_dev_bypass(monkeypatch):
    """Case-insensitive loopback host check accepts HOST='LOCALHOST' under DEV_AUTH_BYPASS."""
    _, client = _client_with_auth(monkeypatch, dev_auth_bypass=True, host="LOCALHOST")
    resp = client.get("/api/events")
    assert resp.status_code != 401



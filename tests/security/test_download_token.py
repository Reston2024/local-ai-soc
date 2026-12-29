"""Short-lived path-scoped download tokens (POST /api/auth/download-token + ?dl=)."""
from __future__ import annotations

import hashlib
import hmac
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.core.operator_utils import generate_api_key, hash_api_key, key_prefix
from backend.stores.sqlite_store import SQLiteStore

SIGNING_SECRET = "s" * 40
PATH = "/api/events"


@pytest.fixture
def auth_client(monkeypatch):
    """Return (TestClient, operator_api_key) backed by an in-memory SQLiteStore."""
    store = SQLiteStore(":memory:")
    raw_key = generate_api_key()
    store.create_operator(
        operator_id="op-dl-1",
        username="dluser",
        hashed_key=hash_api_key(raw_key),
        key_prefix=key_prefix(raw_key),
        role="analyst",
    )

    monkeypatch.setattr(
        "backend.core.auth.settings",
        SimpleNamespace(SIGNING_SECRET=SIGNING_SECRET, DEV_AUTH_BYPASS=False, HOST="127.0.0.1"),
    )
    from backend.main import create_app

    app = create_app()
    stores = MagicMock()
    stores.sqlite = store
    app.state.stores = stores
    app.state.ollama = MagicMock()
    try:
        yield TestClient(app, raise_server_exceptions=False), raw_key
    finally:
        store.close()


def _issue(client, token: str, path: str = PATH):
    resp = client.post(
        "/api/auth/download-token",
        json={"path": path},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_issue_requires_auth(auth_client):
    client, _ = auth_client
    assert client.post("/api/auth/download-token", json={"path": PATH}).status_code == 401


def test_issue_contract_shape(auth_client, monkeypatch):
    client, token = auth_client
    monkeypatch.setattr("backend.core.auth._now", lambda: 1_000_000)
    data = _issue(client, token, PATH + "?format=csv")
    assert data["expires_in"] == 120
    exp, sig = data["token"].split(".")
    assert exp == "1000120"
    expected = hmac.new(
        SIGNING_SECRET.encode(), f"{PATH}|1000120".encode(), hashlib.sha256
    ).hexdigest()
    assert sig == expected  # query string stripped before signing; signed with SIGNING_SECRET


@pytest.mark.parametrize("bad", ["/health", "api/events", "https://evil/api/x", "/apix"])
def test_issue_rejects_non_api_path(auth_client, bad):
    client, token = auth_client
    resp = client.post(
        "/api/auth/download-token",
        json={"path": bad},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400


def test_dl_on_matching_path_passes_auth(auth_client):
    client, token = auth_client
    tok = _issue(client, token)["token"]
    assert client.get(f"{PATH}?dl={tok}").status_code != 401


def test_dl_on_wrong_path_401(auth_client):
    client, token = auth_client
    tok = _issue(client, token)["token"]
    assert client.get(f"/api/detect?dl={tok}").status_code == 401


def test_dl_expired_401(auth_client, monkeypatch):
    client, token = auth_client
    monkeypatch.setattr("backend.core.auth._now", lambda: 1_000_000)
    tok = _issue(client, token)["token"]
    monkeypatch.setattr("backend.core.auth._now", lambda: 1_000_121)
    assert client.get(f"{PATH}?dl={tok}").status_code == 401


def test_dl_tampered_sig_401(auth_client):
    client, token = auth_client
    exp, sig = _issue(client, token)["token"].split(".")
    flipped = ("0" if sig[0] != "0" else "1") + sig[1:]
    assert client.get(f"{PATH}?dl={exp}.{flipped}").status_code == 401


def test_dl_tampered_exp_401(auth_client):
    client, token = auth_client
    exp, sig = _issue(client, token)["token"].split(".")
    assert client.get(f"{PATH}?dl={int(exp) + 1}.{sig}").status_code == 401


@pytest.mark.parametrize("junk", ["", "abc", "123", ".abc", "12.éé"])
def test_dl_malformed_401(auth_client, junk):
    client, _ = auth_client
    assert client.get(f"{PATH}", params={"dl": junk}).status_code == 401


def test_dl_not_accepted_for_post(auth_client):
    client, token = auth_client
    tok = _issue(client, token, "/api/feedback")["token"]
    resp = client.post(f"/api/feedback?dl={tok}", json={"detection_id": "d", "verdict": "TP"})
    assert resp.status_code == 401


def test_legacy_query_token_rejected(auth_client):
    """?token= query parameter was removed — valid operator key in ?token= returns 401."""
    client, token = auth_client
    assert client.get(f"{PATH}?token={token}").status_code == 401

"""Health endpoint auth model: /health/ping open, /health/network auth, /health minimal when anonymous."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.core.operator_utils import generate_api_key, hash_api_key, key_prefix


@pytest.fixture
def health_client(monkeypatch):
    raw_token = generate_api_key()
    operator_row = {
        "operator_id": "op-health-1",
        "username": "healthop",
        "hashed_key": hash_api_key(raw_token),
        "key_prefix": key_prefix(raw_token),
        "role": "analyst",
        "totp_secret": None,
        "is_active": 1,
    }

    monkeypatch.setattr(
        "backend.core.auth.settings",
        SimpleNamespace(SIGNING_SECRET="s" * 32, DEV_AUTH_BYPASS=False, HOST="127.0.0.1"),
    )
    from backend.main import create_app

    app = create_app()
    stores = MagicMock()
    stores.duckdb.fetch_all = AsyncMock(return_value=[(1,)])
    stores.vectors.list_collections_async = AsyncMock(return_value=[])
    stores.vectors.mode = "embedded_duckdb"
    stores.sqlite._conn.execute.return_value.fetchone.return_value = (0,)
    stores.sqlite.health_check = MagicMock(return_value={})
    stores.sqlite.get_operator_by_prefix.side_effect = (
        lambda p: operator_row if p == operator_row["key_prefix"] else None
    )
    stores.sqlite.update_last_seen = MagicMock()
    app.state.stores = stores
    app.state.ollama = MagicMock()
    app.state.ollama.health_check = AsyncMock(return_value=False)
    return TestClient(app, raise_server_exceptions=False), raw_token


def test_health_ping_is_open(health_client):
    client, _ = health_client
    resp = client.get("/health/ping")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_health_network_requires_auth(health_client):
    client, _ = health_client
    assert client.get("/health/network").status_code == 401


def test_health_network_with_token(health_client):
    client, token = health_client
    resp = client.get("/health/network", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert "devices" in resp.json()


def test_health_anonymous_is_minimal(health_client):
    client, _ = health_client
    resp = client.get("/health")
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert set(body) == {"status", "timestamp"}


def test_health_authenticated_has_components(health_client):
    client, token = health_client
    resp = client.get("/health", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code in (200, 503)
    assert "components" in resp.json()


def test_health_wrong_token_is_minimal(health_client):
    client, _ = health_client
    resp = client.get("/health", headers={"Authorization": "Bearer nope"})
    assert "components" not in resp.json()


def test_health_query_param_token_is_minimal(health_client):
    """?token= is removed; passing a valid operator key via ?token= gets minimal anonymous response."""
    client, token = health_client
    resp = client.get(f"/health?token={token}")
    assert "components" not in resp.json()

"""/api/feedback must enforce verify_token (was mounted without auth)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.core.operator_utils import generate_api_key, hash_api_key, key_prefix
from backend.stores.sqlite_store import SQLiteStore

BODY = {"detection_id": "det-1", "verdict": "TP"}


@pytest.fixture
def feedback_client(monkeypatch):
    store = SQLiteStore(":memory:")
    raw_key = generate_api_key()
    store.create_operator(
        operator_id="op-fb-1",
        username="fbuser",
        hashed_key=hash_api_key(raw_key),
        key_prefix=key_prefix(raw_key),
        role="analyst",
    )

    monkeypatch.setattr(
        "backend.core.auth.settings",
        SimpleNamespace(SIGNING_SECRET="s" * 32, DEV_AUTH_BYPASS=False, HOST="127.0.0.1"),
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


def test_feedback_post_requires_auth(feedback_client):
    client, _ = feedback_client
    assert client.post("/api/feedback", json=BODY).status_code == 401


def test_feedback_similar_requires_auth(feedback_client):
    client, _ = feedback_client
    assert client.get("/api/feedback/similar?detection_id=det-1").status_code == 401


def test_feedback_post_with_token_passes_auth(feedback_client):
    client, token = feedback_client
    resp = client.post("/api/feedback", json=BODY, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code != 401


def test_feedback_similar_with_token_passes_auth(feedback_client):
    client, token = feedback_client
    resp = client.get(
        "/api/feedback/similar?detection_id=det-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code != 401

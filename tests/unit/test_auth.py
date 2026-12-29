"""
Tests for backend/core/auth.py — verify_token multi-operator auth, TOTP, download tokens,
and loopback DEV_AUTH_BYPASS.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pyotp
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from backend.core.rbac import OperatorContext


def _mock_request(operator_row=None, headers=None, method="GET", path="/api/events"):
    """Build a mock Request whose sqlite store returns operator_row for any prefix lookup."""
    mock_request = MagicMock()
    mock_request.app.state.stores.sqlite.get_operator_by_prefix.return_value = operator_row
    mock_request.app.state.stores.sqlite.update_last_seen = MagicMock()
    mock_request.app.state.stores.sqlite.get_kv.return_value = None
    mock_request.app.state.stores.sqlite.set_kv = MagicMock()
    mock_request.state = MagicMock()
    mock_request.method = method
    mock_request.url.path = path
    hdrs = {k.lower(): v for k, v in (headers or {}).items()}
    mock_request.headers.get.side_effect = lambda key, default=None: hdrs.get(key.lower(), default)
    return mock_request


def _settings(*, dev_auth_bypass=False, host="127.0.0.1", signing_secret="s" * 32):
    return SimpleNamespace(
        DEV_AUTH_BYPASS=dev_auth_bypass,
        HOST=host,
        SIGNING_SECRET=signing_secret,
    )


# ---------------------------------------------------------------------------
# Core verify_token unit tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_valid_token_passes():
    """A token matching a valid operator row succeeds without TOTP (operator has no totp_secret)."""
    from backend.core.operator_utils import hash_api_key

    raw = "valid-operator-token-1234abcd"
    hashed = hash_api_key(raw)
    operator_row = {
        "operator_id": "op-test",
        "username": "testuser",
        "hashed_key": hashed,
        "role": "analyst",
        "totp_secret": None,
        "is_active": 1,
    }
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
        from backend.core.auth import verify_token

        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=raw)
        req = _mock_request(operator_row=operator_row)
        result = await verify_token(request=req, credentials=creds)
        assert isinstance(result, OperatorContext)
        assert result.operator_id == "op-test"
        assert result.totp_enabled is False
        assert result.totp_verified is True


@pytest.mark.asyncio
async def test_missing_token_returns_401():
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
        from backend.core.auth import verify_token

        req = _mock_request(operator_row=None)
        with pytest.raises(HTTPException) as exc_info:
            await verify_token(request=req, credentials=None)
        assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_wrong_token_returns_401():
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
        from backend.core.auth import verify_token

        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="wrongtoken")
        req = _mock_request(operator_row=None)
        with pytest.raises(HTTPException) as exc_info:
            await verify_token(request=req, credentials=creds)
        assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_prefix_match_wrong_key_returns_401():
    """Matching key_prefix with wrong full key must return 401."""
    from backend.core.operator_utils import hash_api_key

    operator_row = {
        "operator_id": "op-collide",
        "username": "alice",
        "hashed_key": hash_api_key("samepref-real-key-123456"),
        "role": "admin",
        "totp_secret": None,
        "is_active": 1,
    }
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
        from backend.core.auth import verify_token

        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="samepref-wrong-key-999999")
        req = _mock_request(operator_row=operator_row)
        with pytest.raises(HTTPException) as exc_info:
            await verify_token(request=req, credentials=creds)
        assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_dev_auth_bypass_loopback_returns_dev_local_admin():
    """DEV_AUTH_BYPASS=True on loopback with no credentials returns dev-local admin."""
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=True, host="127.0.0.1")):
        from backend.core.auth import verify_token

        req = _mock_request(operator_row=None)
        result = await verify_token(request=req, credentials=None)
        assert result.operator_id == "dev-local"
        assert result.username == "dev-local"
        assert result.role == "admin"
        assert result.totp_enabled is False
        assert result.totp_verified is True
        assert req.state.operator is result


@pytest.mark.asyncio
async def test_dev_auth_bypass_non_loopback_rejected():
    """Even if settings were mutated to non-loopback, verify_token refuses DEV_AUTH_BYPASS."""
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=True, host="0.0.0.0")):
        from backend.core.auth import verify_token

        req = _mock_request(operator_row=None)
        with pytest.raises(HTTPException) as exc_info:
            await verify_token(request=req, credentials=None)
        assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_dev_auth_bypass_still_rejects_invalid_bearer():
    """When DEV_AUTH_BYPASS=True and credentials are supplied, invalid credentials raise 401."""
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=True, host="127.0.0.1")):
        from backend.core.auth import verify_token

        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="invalid-token")
        req = _mock_request(operator_row=None)
        with pytest.raises(HTTPException) as exc_info:
            await verify_token(request=req, credentials=creds)
        assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_dev_auth_bypass_still_rejects_invalid_dl_token():
    """When DEV_AUTH_BYPASS=True and ?dl= is supplied, an invalid ?dl= raises 401."""
    with patch("backend.core.auth.settings", _settings(dev_auth_bypass=True, host="127.0.0.1")):
        from backend.core.auth import verify_token

        req = _mock_request(operator_row=None)
        with pytest.raises(HTTPException) as exc_info:
            await verify_token(request=req, credentials=None, dl="invalid.token")
        assert exc_info.value.status_code == 401


# ---------------------------------------------------------------------------
# Operator lookup & TOTP tests
# ---------------------------------------------------------------------------

class TestOperatorLookup:
    @pytest.mark.asyncio
    async def test_operator_lookup_valid(self):
        """verify_token returns OperatorContext for a valid named operator key."""
        from backend.core.operator_utils import hash_api_key

        raw = "abcdefgh-real-key-1234"
        hashed = hash_api_key(raw)
        operator_row = {
            "operator_id": "op-uuid-123",
            "username": "alice",
            "hashed_key": hashed,
            "role": "analyst",
            "totp_secret": None,
            "is_active": 1,
        }

        with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
            from backend.core.auth import verify_token

            creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=raw)
            req = _mock_request(operator_row=operator_row)
            result = await verify_token(request=req, credentials=creds)

        assert isinstance(result, OperatorContext)
        assert result.operator_id == "op-uuid-123"
        assert result.username == "alice"
        assert result.role == "analyst"

    @pytest.mark.asyncio
    async def test_operator_totp_valid_and_invalid(self):
        """Operator with totp_secret passes with valid X-TOTP-Code and fails with bad code."""
        from backend.core.operator_utils import hash_api_key
        from backend.core.totp_utils import _seen_totp

        _seen_totp.clear()
        secret = pyotp.random_base32()
        code = pyotp.TOTP(secret).now()
        raw = "totp-operator-key-12345678"
        operator_row = {
            "operator_id": "op-totp-valid",
            "username": "totpalice",
            "hashed_key": hash_api_key(raw),
            "role": "admin",
            "totp_secret": secret,
            "is_active": 1,
        }

        with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
            from backend.core.auth import verify_token

            creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=raw)
            req_ok = _mock_request(operator_row=operator_row, headers={"X-TOTP-Code": code})
            ctx = await verify_token(request=req_ok, credentials=creds)
            assert ctx.totp_enabled is True
            assert ctx.totp_verified is True

            # Replayed code must fail with 401
            req_replay = _mock_request(operator_row=operator_row, headers={"X-TOTP-Code": code})
            with pytest.raises(HTTPException) as exc_info:
                await verify_token(request=req_replay, credentials=creds)
            assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_state_injection(self):
        """After verify_token via operator table, request.state.operator is an OperatorContext."""
        from backend.core.operator_utils import hash_api_key

        raw = "operator-state-inject-test-xyz"
        hashed = hash_api_key(raw)
        operator_row = {
            "operator_id": "op-state-test",
            "username": "stateuser",
            "hashed_key": hashed,
            "role": "analyst",
            "totp_secret": None,
            "is_active": 1,
        }
        with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
            from backend.core.auth import verify_token

            creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=raw)
            req = _mock_request(operator_row=operator_row)
            result = await verify_token(request=req, credentials=creds)

        assert req.state.operator is result
        assert isinstance(req.state.operator, OperatorContext)
        assert result.operator_id == "op-state-test"

    @pytest.mark.asyncio
    async def test_no_token_401(self):
        """No bearer token and no ?dl= raises HTTPException(401) when bypass is disabled."""
        with patch("backend.core.auth.settings", _settings(dev_auth_bypass=False)):
            from backend.core.auth import verify_token

            req = _mock_request(operator_row=None)
            with pytest.raises(HTTPException) as exc_info:
                await verify_token(request=req, credentials=None)
            assert exc_info.value.status_code == 401


class TestAuditAttribution:
    @pytest.mark.asyncio
    async def test_operator_id_in_audit(self):
        """OllamaClient.generate() emits operator_id in llm_audit log extra."""
        import logging
        from unittest.mock import AsyncMock

        from backend.services.ollama_client import OllamaClient

        audit_records = []

        class _Capture(logging.Handler):
            def emit(self, record):
                audit_records.append(record)

        audit_logger = logging.getLogger("llm_audit")
        audit_logger.setLevel(logging.DEBUG)
        handler = _Capture()
        audit_logger.addHandler(handler)

        try:
            client = OllamaClient()
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            mock_resp.json.return_value = {"response": "test answer"}

            with patch.object(client._client, "post", new_callable=AsyncMock) as mock_post:
                mock_post.return_value = mock_resp
                await client.generate("test prompt", operator_id="op-uuid-123")
        finally:
            audit_logger.removeHandler(handler)
            await client.close()

        start_records = [r for r in audit_records if getattr(r, "event_type", None) == "llm_generate"]
        assert len(start_records) >= 1
        assert any(getattr(r, "operator_id", None) == "op-uuid-123" for r in start_records)

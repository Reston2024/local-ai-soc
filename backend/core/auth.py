"""Bearer token authentication dependency for FastAPI routes.

Multi-operator authentication against the SQLite ``operators`` table, plus
short-lived HMAC-signed download tokens (``?dl=``) and an explicit loopback-only
``DEV_AUTH_BYPASS`` mode for local development.

Lookup order:
1. If no Bearer credentials are supplied:
   a. If ``?dl=`` is supplied on GET/HEAD and verifies under ``SIGNING_SECRET`` ->
      return least-privilege ``download-token`` analyst ``OperatorContext``.
   b. If no ``Authorization`` header and no ``?dl=`` param were supplied AND
      ``settings.DEV_AUTH_BYPASS is True`` on a loopback ``HOST`` ->
      return ``dev-local`` admin ``OperatorContext`` (logging a warning once).
   c. Otherwise raise ``HTTPException(401)``.
2. If Bearer credentials ARE supplied (even when ``DEV_AUTH_BYPASS=True``):
   a. Prefix-based operator lookup in SQLite ``operators`` table.
   b. If operator found and bcrypt verify passes -> enforce TOTP if configured,
      update ``last_seen``, return ``OperatorContext``.
   c. If no operator found -> constant-time dummy verify (prevent timing oracle).
   d. Otherwise raise ``HTTPException(401)``.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import time

from fastapi import HTTPException, Query, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.core.config import settings
from backend.core.logging import get_logger
from backend.core.operator_utils import _dummy_hash, key_prefix, verify_api_key
from backend.core.rbac import OperatorContext

log = get_logger(__name__)
_bearer = HTTPBearer(auto_error=False)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
_dev_bypass_warned: bool = False


# ---------------------------------------------------------------------------
# Short-lived, path-scoped download tokens (?dl=<exp>.<hexsig>)
# ---------------------------------------------------------------------------
DOWNLOAD_TOKEN_TTL = 120  # seconds


def _now() -> int:
    """Current unix time in whole seconds (indirected so tests can monkeypatch)."""
    return int(time.time())


def _signing_key_bytes() -> bytes:
    raw_secret = getattr(settings, "SIGNING_SECRET", "")
    key_str = raw_secret.strip() if isinstance(raw_secret, str) else ""
    if not key_str:
        raise ValueError("SIGNING_SECRET is not configured")
    return key_str.encode("utf-8")


def _download_sig(path: str, exp: int) -> str:
    key = _signing_key_bytes()
    return hmac.new(key, f"{path}|{exp}".encode("utf-8"), hashlib.sha256).hexdigest()


def issue_download_token(path: str) -> str:
    """Return '<exp>.<hexsig>' binding *path* (no query string) for DOWNLOAD_TOKEN_TTL seconds."""
    exp = _now() + DOWNLOAD_TOKEN_TTL
    return f"{exp}.{_download_sig(path, exp)}"


def verify_download_token(dl: str, path: str) -> bool:
    """True when *dl* is unexpired and its HMAC matches *path*."""
    raw_secret = getattr(settings, "SIGNING_SECRET", "")
    if not isinstance(raw_secret, str) or not raw_secret.strip():
        return False
    exp_str, sep, sig = dl.partition(".")
    if not sep or not exp_str.isdigit() or not sig:
        return False
    exp = int(exp_str)
    now = _now()
    if exp < now or exp > now + DOWNLOAD_TOKEN_TTL:
        return False
    # Compare as bytes — str compare_digest raises TypeError on non-ASCII input.
    return hmac.compare_digest(
        sig.encode("utf-8"), _download_sig(path, exp).encode("utf-8")
    )


def _lookup_operator_sync(sqlite_store, prefix: str):
    """Synchronous operator lookup — wraps get_operator_by_prefix."""
    return sqlite_store.get_operator_by_prefix(prefix)


def _touch_last_seen_sync(sqlite_store, operator_id: str) -> None:
    """Synchronous last-seen update."""
    sqlite_store.update_last_seen(operator_id)


async def verify_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer),
    dl: str | None = Query(default=None),
) -> OperatorContext:
    """FastAPI dependency: validate ``Authorization: Bearer <token>`` or GET/HEAD ``?dl=``.

    When ``DEV_AUTH_BYPASS=True`` on a loopback host and neither credentials nor
    ``?dl=`` were provided, returns a ``dev-local`` admin ``OperatorContext``.
    Explicit credentials are ALWAYS validated against the ``operators`` table.
    """
    global _dev_bypass_warned

    if credentials is None:
        # Short-lived download token (?dl=) — only when no Bearer header supplied.
        # Scoped to one path and to safe (read-only) methods; the principal is a
        # least-privilege analyst context so a dl minted by an analyst can never
        # reach admin-only routes.
        if isinstance(dl, str):
            if (
                request.method in ("GET", "HEAD")
                and verify_download_token(dl, request.url.path)
            ):
                ctx = OperatorContext(
                    operator_id="download-token",
                    username="download-token",
                    role="analyst",
                    totp_enabled=False,
                    totp_verified=True,
                )
                request.state.operator = ctx
                return ctx
            raise HTTPException(status_code=401, detail="Unauthorized")

        # Never bypass if the caller sent a non-Bearer or malformed Authorization header.
        auth_hdr = request.headers.get("authorization") if hasattr(request, "headers") else None
        has_auth_header = isinstance(auth_hdr, str) and bool(auth_hdr.strip())

        host = getattr(settings, "HOST", "")
        is_loopback = isinstance(host, str) and host.strip() in _LOOPBACK_HOSTS
        if (
            not has_auth_header
            and getattr(settings, "DEV_AUTH_BYPASS", False) is True
            and is_loopback
        ):
            if not _dev_bypass_warned:
                _dev_bypass_warned = True
                log.warning(
                    "DEV_AUTH_BYPASS is enabled on loopback host — "
                    "unauthenticated requests are authenticated as dev-local admin",
                    host=host,
                )
            ctx = OperatorContext(
                operator_id="dev-local",
                username="dev-local",
                role="admin",
                totp_enabled=False,
                totp_verified=True,
            )
            request.state.operator = ctx
            return ctx

        raise HTTPException(status_code=401, detail="Unauthorized")

    raw = credentials.credentials

    # --- Named operator lookup (prefix-based) ---
    sqlite_store = None
    try:
        sqlite_store = request.app.state.stores.sqlite
        prefix = key_prefix(raw)
        row = await asyncio.to_thread(_lookup_operator_sync, sqlite_store, prefix)
    except Exception:
        row = None

    if row is not None:
        if verify_api_key(raw, row["hashed_key"]):
            # TOTP enforcement (only when operator has totp_secret configured)
            if row.get("totp_secret"):
                ctx = OperatorContext(
                    operator_id=row["operator_id"],
                    username=row["username"],
                    role=row["role"],
                    totp_enabled=True,
                    totp_verified=False,  # set True only after code verifies
                )
                totp_code = request.headers.get("X-TOTP-Code")
                if not totp_code:
                    raise HTTPException(
                        status_code=401,
                        detail="TOTP code required (X-TOTP-Code header)",
                    )
                from backend.core.totp_utils import verify_totp

                if not verify_totp(row["totp_secret"], totp_code, row["operator_id"], sqlite_store):
                    raise HTTPException(status_code=401, detail="Invalid or replayed TOTP code")
                ctx.totp_verified = True
            else:
                ctx = OperatorContext(
                    operator_id=row["operator_id"],
                    username=row["username"],
                    role=row["role"],
                    totp_enabled=False,
                    totp_verified=True,
                )
            # Async-safe fire-and-forget last_seen update
            try:
                await asyncio.to_thread(_touch_last_seen_sync, sqlite_store, row["operator_id"])
            except Exception:
                pass
            request.state.operator = ctx
            return ctx
    else:
        # Constant-time dummy verify to prevent timing oracle
        verify_api_key(raw, _dummy_hash)

    raise HTTPException(status_code=401, detail="Unauthorized")

"""Unit tests for scripts/bootstrap_operator.py CLI and bootstrap_operator()."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from backend.core.operator_utils import key_prefix, verify_api_key
from backend.stores.sqlite_store import SQLiteStore

pytestmark = pytest.mark.unit


def test_bootstrap_operator_cli_creates_operator_and_optional_totp(tmp_path: Path):
    """bootstrap_operator writes bcrypt-hashed key to SQLite, returns raw key once, and stores TOTP secret."""
    from scripts.bootstrap_operator import bootstrap_operator

    result = bootstrap_operator(
        tmp_path,
        username="alice",
        role="admin",
        enable_totp=True,
    )

    assert result["username"] == "alice"
    assert result["role"] == "admin"
    assert result["operator_id"]
    raw_key = result["api_key"]
    assert isinstance(raw_key, str) and len(raw_key) >= 32
    assert result["totp_secret"] and len(result["totp_secret"]) >= 16
    assert result["provisioning_uri"].startswith("otpauth://totp/")

    store = SQLiteStore(data_dir=str(tmp_path))
    try:
        row = store.get_operator_by_prefix(key_prefix(raw_key))
        assert row is not None
        assert row["operator_id"] == result["operator_id"]
        assert row["username"] == "alice"
        assert row["role"] == "admin"
        assert row["hashed_key"].startswith("$2b$")
        assert row["hashed_key"] != raw_key
        assert verify_api_key(raw_key, row["hashed_key"]) is True
        assert row["totp_secret"] == result["totp_secret"]
    finally:
        store.close()


def test_bootstrap_operator_without_totp_leaves_totp_none(tmp_path: Path):
    """When enable_totp=False, operator is created with totp_secret=None."""
    from scripts.bootstrap_operator import bootstrap_operator

    result = bootstrap_operator(
        tmp_path,
        username="bob",
        role="analyst",
        enable_totp=False,
    )

    assert result["totp_secret"] is None
    assert result["provisioning_uri"] is None
    assert result["role"] == "analyst"

    store = SQLiteStore(data_dir=str(tmp_path))
    try:
        row = store.get_operator_by_prefix(key_prefix(result["api_key"]))
        assert row is not None
        assert row["username"] == "bob"
        assert row["role"] == "analyst"
        assert row["totp_secret"] is None
    finally:
        store.close()


def test_bootstrap_operator_supports_viewer_role_and_rejects_invalid_role(tmp_path: Path):
    """Viewer role is accepted; unknown roles raise ValueError."""
    from scripts.bootstrap_operator import bootstrap_operator

    viewer = bootstrap_operator(tmp_path, username="carol", role="viewer")
    assert viewer["role"] == "viewer"

    with pytest.raises(ValueError, match="role"):
        bootstrap_operator(tmp_path, username="dave", role="superuser")


def test_bootstrap_operator_rejects_duplicate_username(tmp_path: Path):
    """Creating two operators with the same username raises sqlite3.IntegrityError."""
    from scripts.bootstrap_operator import bootstrap_operator

    bootstrap_operator(tmp_path, username="eve", role="admin")
    with pytest.raises(sqlite3.IntegrityError):
        bootstrap_operator(tmp_path, username="eve", role="admin")


def test_bootstrap_operator_cli_main_prints_key_and_exits_zero(tmp_path: Path, capsys):
    """CLI main() parses arguments, creates the operator, and prints raw key + TOTP."""
    from scripts.bootstrap_operator import main

    rc = main([
        "--username", "cliadmin",
        "--role", "admin",
        "--enable-totp",
        "--data-dir", str(tmp_path),
    ])
    assert rc == 0
    captured = capsys.readouterr()
    assert "cliadmin" in captured.out
    assert "API Key" in captured.out
    assert "TOTP Secret" in captured.out
    assert "otpauth://totp/" in captured.out

    # Duplicate via CLI returns non-zero exit code without traceback
    rc_dup = main([
        "--username", "cliadmin",
        "--role", "admin",
        "--data-dir", str(tmp_path),
    ])
    assert rc_dup != 0


def test_bootstrap_operator_cli_totp_alias_matches_enable_totp(tmp_path: Path, capsys):
    """Both --enable-totp and --totp alias enable TOTP identically via CLI main()."""
    from scripts.bootstrap_operator import main

    rc_long = main([
        "--username", "op_long",
        "--role", "admin",
        "--enable-totp",
        "--data-dir", str(tmp_path),
    ])
    assert rc_long == 0
    out_long = capsys.readouterr().out
    assert "TOTP Secret" in out_long

    rc_short = main([
        "--username", "op_short",
        "--role", "admin",
        "--totp",
        "--data-dir", str(tmp_path),
    ])
    assert rc_short == 0
    out_short = capsys.readouterr().out
    assert "TOTP Secret" in out_short

    store = SQLiteStore(data_dir=str(tmp_path))
    try:
        rows = {r["username"]: r for r in store._conn.execute("SELECT * FROM operators").fetchall()}
        assert rows["op_long"]["totp_secret"]
        assert rows["op_short"]["totp_secret"]
    finally:
        store.close()


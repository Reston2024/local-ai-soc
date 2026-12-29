"""
Tests for Phase 19-01: operators DDL, bcrypt utils, OperatorContext, and Pydantic models.

TestOperatorDDL  — SQLiteStore schema has operators table + indexes
TestBcrypt       — hash_api_key / verify_api_key correctness
TestBootstrap    — bootstrap_admin_if_empty idempotency
TestOperatorContext — OperatorContext dataclass defaults
"""

from backend.core.operator_utils import generate_api_key, hash_api_key, key_prefix, verify_api_key
from backend.core.rbac import OperatorContext
from backend.stores.sqlite_store import SQLiteStore

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _memory_store() -> SQLiteStore:
    """Return an in-memory SQLiteStore for isolated tests."""
    return SQLiteStore(":memory:")


# ---------------------------------------------------------------------------
# TestOperatorDDL
# ---------------------------------------------------------------------------

class TestOperatorDDL:
    def test_operators_table_exists(self):
        """Opens in-memory SQLiteStore; asserts 'operators' in table list."""
        store = _memory_store()
        row = store._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='operators'"
        ).fetchone()
        assert row is not None, "operators table should exist"

    def test_key_prefix_index_exists(self):
        store = _memory_store()
        row = store._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_operators_key_prefix'"
        ).fetchone()
        assert row is not None, "idx_operators_key_prefix index should exist"


# ---------------------------------------------------------------------------
# TestBcrypt
# ---------------------------------------------------------------------------

class TestBcrypt:
    def test_hash_produces_bcrypt(self):
        """hash_api_key returns string starting with '$2b$'."""
        hashed = hash_api_key("abc")
        assert hashed.startswith("$2b$"), "bcrypt hashes must start with $2b$"

    def test_verify_correct_key(self):
        raw = "correct-key-12345"
        hashed = hash_api_key(raw)
        assert verify_api_key(raw, hashed) is True

    def test_verify_wrong_key_returns_false(self):
        hashed = hash_api_key("right")
        assert verify_api_key("wrong", hashed) is False


# ---------------------------------------------------------------------------
# TestOperatorStoreCRUD
# ---------------------------------------------------------------------------

class TestOperatorStoreCRUD:
    def test_bootstrap_admin_if_empty_removed(self):
        store = _memory_store()
        assert not hasattr(store, "bootstrap_admin_if_empty")

    def test_create_and_lookup_operator(self):
        store = _memory_store()
        raw = generate_api_key()
        hashed = hash_api_key(raw)
        prefix = key_prefix(raw)
        store.create_operator("op-1", "alice", hashed, prefix, role="admin")
        row = store.get_operator_by_prefix(prefix)
        assert row is not None
        assert row["operator_id"] == "op-1"
        assert row["username"] == "alice"
        assert verify_api_key(raw, row["hashed_key"]) is True


# ---------------------------------------------------------------------------
# TestOperatorContext (basic dataclass sanity)
# ---------------------------------------------------------------------------

class TestOperatorContext:
    def test_defaults(self):
        ctx = OperatorContext(operator_id="x", username="alice", role="analyst")
        assert ctx.totp_verified is True
        assert ctx.totp_enabled is False

    def test_fields(self):
        ctx = OperatorContext(operator_id="op-1", username="bob", role="admin")
        assert ctx.operator_id == "op-1"
        assert ctx.username == "bob"
        assert ctx.role == "admin"

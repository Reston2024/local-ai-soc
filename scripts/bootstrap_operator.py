"""CLI to bootstrap a named operator in SQLite.

Usage:
    uv run python scripts/bootstrap_operator.py --username alice --role admin [--enable-totp] [--data-dir data]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Any

# Ensure project root is importable when executed as a standalone script
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.core.operator_utils import generate_api_key, hash_api_key, key_prefix  # noqa: E402
from backend.core.totp_utils import generate_totp_secret, get_provisioning_uri  # noqa: E402
from backend.stores.sqlite_store import SQLiteStore  # noqa: E402

VALID_ROLES = ("admin", "analyst", "viewer")


def bootstrap_operator(
    data_dir: str | Path,
    username: str,
    role: str = "admin",
    enable_totp: bool = False,
) -> dict[str, Any]:
    """Create a named operator in ``<data_dir>/graph.db`` and return its raw API key once.

    Args:
        data_dir: Directory containing (or to contain) ``graph.db``.
        username: Unique operator username (3-64 characters).
        role: Operator role (``admin``, ``analyst``, or ``viewer``).
        enable_totp: When True, generate and store a base32 TOTP secret.

    Returns:
        Dict containing ``operator_id``, ``username``, ``role``, ``api_key``,
        ``key_prefix``, ``totp_secret``, and ``provisioning_uri``.
    """
    clean_username = username.strip()
    if len(clean_username) < 3 or len(clean_username) > 64:
        raise ValueError("username must be between 3 and 64 characters")
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role {role!r}; must be one of {VALID_ROLES}")

    operator_id = str(uuid.uuid4())
    raw_key = generate_api_key()
    hashed = hash_api_key(raw_key)
    prefix = key_prefix(raw_key)

    store = SQLiteStore(data_dir=str(data_dir))
    try:
        store.create_operator(
            operator_id=operator_id,
            username=clean_username,
            hashed_key=hashed,
            key_prefix=prefix,
            role=role,
        )
        totp_secret: str | None = None
        provisioning_uri: str | None = None
        if enable_totp:
            totp_secret = generate_totp_secret()
            store.set_totp_secret(operator_id, totp_secret)
            provisioning_uri = get_provisioning_uri(totp_secret, clean_username)
    finally:
        store.close()

    return {
        "operator_id": operator_id,
        "username": clean_username,
        "role": role,
        "api_key": raw_key,
        "key_prefix": prefix,
        "totp_secret": totp_secret,
        "provisioning_uri": provisioning_uri,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bootstrap a named AI-SOC-Brain operator in SQLite."
    )
    parser.add_argument("--username", required=True, help="Unique operator username (3-64 chars)")
    parser.add_argument(
        "--role",
        choices=VALID_ROLES,
        default="admin",
        help="Operator role (default: admin)",
    )
    parser.add_argument(
        "--enable-totp",
        "--totp",
        action="store_true",
        default=False,
        help="Generate and enable a TOTP MFA secret for this operator",
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("DATA_DIR", "data"),
        help="Data directory containing graph.db (default: $DATA_DIR or 'data')",
    )
    args = parser.parse_args(argv)

    try:
        result = bootstrap_operator(
            data_dir=args.data_dir,
            username=args.username,
            role=args.role,
            enable_totp=args.enable_totp,
        )
    except (ValueError, sqlite3.IntegrityError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Created operator '{result['username']}' (role={result['role']})")
    print(f"  Operator ID : {result['operator_id']}")
    print(f"  API Key     : {result['api_key']}")
    print("  (Store this API key securely — it is bcrypt-hashed in SQLite and will not be shown again.)")
    if result["totp_secret"]:
        print(f"  TOTP Secret : {result['totp_secret']}")
        print(f"  TOTP URI    : {result['provisioning_uri']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

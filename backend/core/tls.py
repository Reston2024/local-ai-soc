"""
Fail-closed internal TLS & plaintext LAN guard (NSA 2026 ZIGs).

Centralises TLS verification policy for all internal LAN clients:
- Malcolm OpenSearch & Ubuntu normalizer
- MISP threat-intelligence sync
- TheHive case management
- SpiderFoot OSINT client

Policy:
1. Loopback ``http://`` URLs (``localhost``, ``127.0.0.0/8``, ``::1``) are permitted.
2. Non-loopback ``http://`` URLs raise ``ValueError`` by default unless
   ``allow_plaintext_lan=True``, which downgrades to a structured
   ``plaintext_lan_http_enabled`` warning.
3. ``https://`` URLs with ``verify_flag=False`` emit a structured
   ``tls_verification_disabled`` warning and return ``False``.
4. ``https://`` URLs with ``verify_flag=True`` resolve ``ca_bundle`` (raising
   ``FileNotFoundError`` if the configured PEM path does not exist) or return
   ``True`` to use the system trust store.
"""
from __future__ import annotations

import ipaddress
from pathlib import Path
from urllib.parse import urlparse

from backend.core.logging import get_logger

log = get_logger(__name__)

_LOOPBACK_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1"})


def is_loopback_url(url: str) -> bool:
    """Return True if *url* targets a loopback host (localhost, 127.0.0.0/8, ::1)."""
    if not url:
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False
    if host in _LOOPBACK_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def resolve_tls_verify(
    url: str,
    verify_flag: bool,
    service_name: str,
    ca_bundle: str = "",
    allow_plaintext_lan: bool = False,
) -> bool | str:
    """Resolve the TLS ``verify`` / ``ssl`` argument for an internal client.

    Returns ``True`` (system CA bundle), a string path to ``ca_bundle``, or
    ``False`` (verification disabled with a warning). Raises ``ValueError`` for
    disallowed plaintext non-loopback ``http://`` URLs and ``FileNotFoundError``
    when ``ca_bundle`` points to a missing file.
    """
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()

    if scheme == "http":
        if is_loopback_url(url):
            return True
        if not allow_plaintext_lan:
            raise ValueError(
                f"Plaintext http:// to non-loopback host is prohibited for {service_name} "
                f"({url!r}). Use https:// (with INTERNAL_CA_BUNDLE for private CAs) or "
                "set ALLOW_PLAINTEXT_LAN_HTTP=true to explicitly opt in."
            )
        log.warning(
            "plaintext_lan_http_enabled",
            service=service_name,
            url=url,
        )
        return True

    if scheme != "https":
        raise ValueError(
            f"Unsupported URL scheme {scheme!r} for {service_name} ({url!r}); "
            "expected 'https' or loopback 'http'."
        )

    if not parsed.hostname:
        raise ValueError(
            f"Missing hostname in https:// URL for {service_name} ({url!r})."
        )

    if not verify_flag:
        log.warning(
            "tls_verification_disabled",
            service=service_name,
            url=url,
        )
        return False

    bundle = ca_bundle.strip()
    if bundle:
        bundle_path = Path(bundle)
        if not bundle_path.is_file():
            raise FileNotFoundError(
                f"INTERNAL_CA_BUNDLE not found for {service_name}: {bundle}"
            )
        return str(bundle_path)

    return True

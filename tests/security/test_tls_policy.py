"""Security tests for fail-closed internal TLS & plaintext LAN guard (NSA 2026 ZIGs)."""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError

from backend.core.config import Settings
from backend.core.tls import is_loopback_url, resolve_tls_verify


def test_defaults_are_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default Settings must be fail-closed for all internal LAN services."""
    for var in (
        "INTERNAL_CA_BUNDLE",
        "ALLOW_PLAINTEXT_LAN_HTTP",
        "MALCOLM_OPENSEARCH_VERIFY_SSL",
        "MISP_SSL_VERIFY",
        "THEHIVE_SSL_VERIFY",
        "SPIDERFOOT_SSL_VERIFY",
        "UBUNTU_NORMALIZER_SSL_VERIFY",
        "MALCOLM_OPENSEARCH_URL",
        "MISP_URL",
        "THEHIVE_URL",
    ):
        monkeypatch.delenv(var, raising=False)

    s = Settings(_env_file=None, DEV_AUTH_BYPASS=True)

    assert s.INTERNAL_CA_BUNDLE == ""
    assert s.ALLOW_PLAINTEXT_LAN_HTTP is False
    assert s.MALCOLM_OPENSEARCH_VERIFY_SSL is True
    assert s.MISP_SSL_VERIFY is True
    assert s.THEHIVE_SSL_VERIFY is True
    assert s.SPIDERFOOT_SSL_VERIFY is True
    assert s.UBUNTU_NORMALIZER_SSL_VERIFY is True
    assert s.MALCOLM_OPENSEARCH_URL == "https://malcolm.local:9200"
    assert s.MISP_URL == "https://misp.local:8443"
    assert s.THEHIVE_URL == "https://thehive.local:9000"
    assert s.MALCOLM_OPENSEARCH_URL.startswith("https://")
    assert s.MISP_URL.startswith("https://")
    assert s.THEHIVE_URL.startswith("https://")


def test_non_loopback_http_rejected_by_default() -> None:
    """Review Focus #4: plaintext http:// to a non-loopback host is rejected by default."""
    with pytest.raises(ValueError, match="plaintext|http://"):
        resolve_tls_verify("http://192.168.1.22:9000", True, "thehive")

    with pytest.raises(ValueError, match="plaintext|http://"):
        resolve_tls_verify("http://misp.local:8080", True, "misp")


def test_non_loopback_http_allowed_with_explicit_opt_in_and_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Explicit allow_plaintext_lan=True downgrades rejection to a warning and returns True."""
    with caplog.at_level(logging.WARNING, logger="backend.core.tls"):
        result = resolve_tls_verify(
            "http://192.168.1.22:9000",
            True,
            "thehive",
            allow_plaintext_lan=True,
        )

    assert result is True
    assert any("plaintext_lan_http_enabled" in rec.getMessage() for rec in caplog.records)


def test_loopback_http_allowed_ipv4_ipv6_localhost() -> None:
    """Review Focus #4: IPv4, IPv6, and localhost loopback http:// URLs are permitted."""
    loopback_urls = (
        "http://127.0.0.1:11434",
        "http://localhost:5001",
        "http://[::1]:8100",
        "http://127.0.0.2:9000",
    )
    for url in loopback_urls:
        assert is_loopback_url(url) is True
        assert resolve_tls_verify(url, True, "loopback_svc") is True

    assert is_loopback_url("http://192.168.1.22:9000") is False
    assert is_loopback_url("https://malcolm.local:9200") is False
    assert is_loopback_url("") is False


def test_ca_bundle_resolved_when_present_and_fails_when_missing(tmp_path: Path) -> None:
    """Review Focus #4: existing PEM bundle returns its path; missing path raises FileNotFoundError."""
    ca_file = tmp_path / "internal-ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")

    resolved = resolve_tls_verify(
        "https://malcolm.local:9200",
        True,
        "malcolm_opensearch",
        ca_bundle=str(ca_file),
    )
    assert resolved == str(ca_file)

    missing_path = str(tmp_path / "does-not-exist.pem")
    with pytest.raises(FileNotFoundError):
        resolve_tls_verify(
            "https://malcolm.local:9200",
            True,
            "malcolm_opensearch",
            ca_bundle=missing_path,
        )


def test_verify_false_emits_warning(caplog: pytest.LogCaptureFixture) -> None:
    """verify_flag=False on https:// logs tls_verification_disabled warning and returns False."""
    with caplog.at_level(logging.WARNING, logger="backend.core.tls"):
        result = resolve_tls_verify("https://malcolm.local:9200", False, "malcolm_opensearch")

    assert result is False
    assert any("tls_verification_disabled" in rec.getMessage() for rec in caplog.records)


def test_settings_rejects_enabled_plaintext_lan_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enabled LAN services with plaintext http:// URL fail Settings validation unless opted in."""
    monkeypatch.delenv("ALLOW_PLAINTEXT_LAN_HTTP", raising=False)
    monkeypatch.delenv("INTERNAL_CA_BUNDLE", raising=False)

    # MISP enabled with plaintext LAN URL -> rejected
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DEV_AUTH_BYPASS=True,
            MISP_ENABLED=True,
            MISP_URL="http://192.168.1.22:8080",
        )

    # Allowed when explicitly opted in
    allowed = Settings(
        _env_file=None,
        DEV_AUTH_BYPASS=True,
        MISP_ENABLED=True,
        MISP_URL="http://192.168.1.22:8080",
        ALLOW_PLAINTEXT_LAN_HTTP=True,
    )
    assert allowed.MISP_ENABLED is True
    assert allowed.ALLOW_PLAINTEXT_LAN_HTTP is True

    # Disabled service with plaintext URL does not block startup
    disabled = Settings(
        _env_file=None,
        DEV_AUTH_BYPASS=True,
        MISP_ENABLED=False,
        MISP_URL="http://192.168.1.22:8080",
    )
    assert disabled.MISP_ENABLED is False

    # Other enabled LAN services also reject plaintext non-loopback HTTP
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DEV_AUTH_BYPASS=True,
            MALCOLM_ENABLED=True,
            MALCOLM_OPENSEARCH_URL="http://192.168.1.22:9200",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DEV_AUTH_BYPASS=True,
            THEHIVE_ENABLED=True,
            THEHIVE_URL="http://192.168.1.22:9000",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DEV_AUTH_BYPASS=True,
            UBUNTU_NORMALIZER_URL="http://192.168.1.22:8080",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DEV_AUTH_BYPASS=True,
            SPIDERFOOT_BASE_URL="http://192.168.1.22:5001",
        )


def test_lan_clients_propagate_ca_bundle_and_guard_plaintext(tmp_path: Path) -> None:
    """All LAN clients enforce plaintext guard and propagate resolved CA bundle path."""
    from backend.services.intel.misp_sync import MispSyncService
    from backend.services.spiderfoot_client import SpiderFootClient
    from backend.services.thehive_client import TheHiveClient
    from ingestion.jobs.malcolm_collector import MalcolmCollector

    ca_file = tmp_path / "lan-ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    ca_path = str(ca_file)

    # 1. MISP
    with pytest.raises(ValueError):
        MispSyncService("http://192.168.1.22:8080", "key")
    misp_svc = MispSyncService("https://misp.local:8443", "key", ssl=ca_path)
    assert misp_svc._ssl == ca_path

    # 2. TheHive
    with pytest.raises(ValueError):
        TheHiveClient(url="http://192.168.1.22:9000", api_key="key")
    with patch("backend.services.thehive_client.TheHiveApi") as mock_hive_api:
        TheHiveClient(url="https://thehive.local:9000", api_key="key", verify=ca_path)
        mock_hive_api.assert_called_once_with(
            url="https://thehive.local:9000",
            apikey="key",
            verify=ca_path,
        )

    # 3. SpiderFoot
    with pytest.raises(ValueError):
        SpiderFootClient(base_url="http://192.168.1.22:5001")
    sf = SpiderFootClient(base_url="https://spiderfoot.local:5001", verify=ca_path)
    assert sf._verify == ca_path

    # 4. Malcolm OpenSearch + Ubuntu Normalizer
    with pytest.raises(ValueError):
        MalcolmCollector(opensearch_url="http://192.168.1.22:9200")
    with pytest.raises(ValueError):
        MalcolmCollector(ubuntu_normalizer_url="http://192.168.1.22:8080")
    mc = MalcolmCollector(
        opensearch_url="https://malcolm.local:9200",
        verify_ssl=ca_path,
        ubuntu_normalizer_url="https://normalizer.local:8080",
        ubuntu_normalizer_verify_ssl=ca_path,
    )
    assert mc._verify_ssl == ca_path
    assert mc._ubuntu_normalizer_verify_ssl == ca_path


@pytest.mark.asyncio
async def test_perf_gmktec_metrics_uses_resolved_tls_verify(tmp_path: Path) -> None:
    """backend/api/perf.py resolves TLS verify via resolve_tls_verify and passes it to httpx."""
    from backend.api import perf

    ca_file = tmp_path / "perf-ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")

    fake_settings = Settings(
        _env_file=None,
        DEV_AUTH_BYPASS=True,
        MALCOLM_ENABLED=True,
        MALCOLM_OPENSEARCH_URL="https://malcolm.local:9200",
        MALCOLM_OPENSEARCH_VERIFY_SSL=True,
        INTERNAL_CA_BUNDLE=str(ca_file),
    )

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json = MagicMock(return_value={"nodes": {}})

    mock_ctx = AsyncMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_ctx)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_ctx.get = AsyncMock(return_value=mock_resp)

    with (
        patch.object(perf, "settings", fake_settings),
        patch("backend.api.perf.httpx.AsyncClient", return_value=mock_ctx) as mock_client_cls,
    ):
        await perf._gmktec_metrics()

    assert mock_client_cls.call_args.kwargs["verify"] == str(ca_file)


def test_settings_rejects_missing_ca_bundle(tmp_path: Path) -> None:
    """Settings fails validation at startup if INTERNAL_CA_BUNDLE does not exist."""
    missing = str(tmp_path / "missing-ca.pem")
    with pytest.raises(ValidationError, match="INTERNAL_CA_BUNDLE"):
        Settings(_env_file=None, DEV_AUTH_BYPASS=True, INTERNAL_CA_BUNDLE=missing)


@pytest.mark.asyncio
async def test_spiderfoot_and_malcolm_pass_verify_to_httpx(tmp_path: Path) -> None:
    """SpiderFootClient and MalcolmCollector pass resolved CA bundle to httpx calls."""
    from backend.services.spiderfoot_client import SpiderFootClient
    from ingestion.jobs.malcolm_collector import MalcolmCollector

    ca_file = tmp_path / "transport-ca.pem"
    ca_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")
    ca_path = str(ca_file)

    # SpiderFoot passes verify=self._verify to httpx.AsyncClient
    sf = SpiderFootClient(base_url="https://spiderfoot.local:5001", verify=ca_path)
    mock_sf_resp = MagicMock(status_code=200)
    mock_ctx = AsyncMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_ctx)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_ctx.get = AsyncMock(return_value=mock_sf_resp)
    with patch("backend.services.spiderfoot_client.httpx.AsyncClient", return_value=mock_ctx) as mock_sf_cls:
        assert await sf.ping() is True
    assert mock_sf_cls.call_args.kwargs["verify"] == ca_path

    # Malcolm OpenSearch + Ubuntu normalizer pass resolved verify to httpx.post / httpx.get
    mock_sqlite = MagicMock()
    mock_sqlite.get_kv = MagicMock(return_value="0")
    mock_sqlite.set_kv = MagicMock()
    mc = MalcolmCollector(
        sqlite_store=mock_sqlite,
        opensearch_url="https://malcolm.local:9200",
        verify_ssl=ca_path,
        ubuntu_normalizer_url="https://normalizer.local:8080",
        ubuntu_normalizer_verify_ssl=ca_path,
    )
    mock_post_resp = MagicMock()
    mock_post_resp.raise_for_status = MagicMock()
    mock_post_resp.json = MagicMock(return_value={"hits": {"hits": []}})
    with patch("ingestion.jobs.malcolm_collector.httpx.post", return_value=mock_post_resp) as mock_post:
        mc._http_search("arkime_sessions3-*", {"query": {}})
    assert mock_post.call_args.kwargs["verify"] == ca_path

    mock_get_resp = MagicMock(text="")
    mock_get_resp.raise_for_status = MagicMock()
    with patch("ingestion.jobs.malcolm_collector.httpx.get", return_value=mock_get_resp) as mock_get:
        await mc._poll_ubuntu_normalizer()
    assert mock_get.call_args.kwargs["verify"] == ca_path


def test_hostless_https_url_rejected() -> None:
    """Hostless https:// URLs must raise ValueError in resolve_tls_verify()."""
    with pytest.raises(ValueError, match="Missing hostname"):
        resolve_tls_verify("https://", True, "misp")

    with pytest.raises(ValueError, match="Missing hostname"):
        resolve_tls_verify("https:///path-only", True, "thehive")



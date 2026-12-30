"""Unit tests for backend/core/config.py Settings class."""
import pytest

pytestmark = pytest.mark.unit


_DUMMY_SECRET = "a" * 32  # satisfies SIGNING_SECRET minimum-length validator


def test_cybersec_model_default(monkeypatch):
    """OLLAMA_CYBERSEC_MODEL code-default should be foundation-sec:8b (isolated from .env)."""
    monkeypatch.delenv("OLLAMA_CYBERSEC_MODEL", raising=False)
    monkeypatch.delenv("DEV_AUTH_BYPASS", raising=False)
    monkeypatch.setenv("SIGNING_SECRET", _DUMMY_SECRET)
    from backend.core.config import Settings

    s = Settings(_env_file=None)
    assert s.OLLAMA_CYBERSEC_MODEL == "foundation-sec:8b"


def test_cybersec_model_override(monkeypatch):
    """OLLAMA_CYBERSEC_MODEL can be overridden via environment variable."""
    monkeypatch.setenv("OLLAMA_CYBERSEC_MODEL", "custom:model")
    monkeypatch.setenv("DEV_AUTH_BYPASS", "true")

    from importlib import reload

    import backend.core.config as config_module
    reload(config_module)
    s = config_module.Settings(_env_file=None)

    assert s.OLLAMA_CYBERSEC_MODEL == "custom:model"


def test_existing_model_unchanged(monkeypatch):
    """Regression: OLLAMA_MODEL code-default must remain qwen3:14b (isolated from .env)."""
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("DEV_AUTH_BYPASS", raising=False)
    monkeypatch.setenv("SIGNING_SECRET", _DUMMY_SECRET)
    from backend.core.config import Settings

    s = Settings(_env_file=None)
    assert s.OLLAMA_MODEL == "qwen3:14b"


def test_embed_model_default(monkeypatch):
    """OLLAMA_EMBED_MODEL code-default should be bge-m3 (isolated from .env)."""
    monkeypatch.delenv("OLLAMA_EMBED_MODEL", raising=False)
    monkeypatch.delenv("DEV_AUTH_BYPASS", raising=False)
    monkeypatch.setenv("SIGNING_SECRET", _DUMMY_SECRET)
    from backend.core.config import Settings

    s = Settings(_env_file=None)
    assert s.OLLAMA_EMBED_MODEL == "bge-m3"


def test_dev_auth_bypass_rejected_on_non_loopback_host(monkeypatch):
    """Review Focus #3: DEV_AUTH_BYPASS=True is rejected on any non-loopback HOST."""
    from pydantic import ValidationError

    from backend.core.config import Settings

    monkeypatch.delenv("SIGNING_SECRET", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, DEV_AUTH_BYPASS=True, HOST="0.0.0.0")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, DEV_AUTH_BYPASS=True, HOST="192.168.1.50")

    for host in ("127.0.0.1", "::1", "localhost"):
        s = Settings(_env_file=None, DEV_AUTH_BYPASS=True, HOST=host)
        assert s.DEV_AUTH_BYPASS is True
        assert s.HOST == host
        # Ephemeral 32-byte hex signing secret generated when SIGNING_SECRET is empty
        assert len(s.SIGNING_SECRET) == 64


def test_signing_secret_rejects_changeme_and_short_values(monkeypatch):
    """When DEV_AUTH_BYPASS=False, SIGNING_SECRET must be >= 32 chars and not 'changeme'."""
    from pydantic import ValidationError

    from backend.core.config import Settings

    monkeypatch.delenv("SIGNING_SECRET", raising=False)
    monkeypatch.delenv("DEV_AUTH_BYPASS", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, DEV_AUTH_BYPASS=False, SIGNING_SECRET="short")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, DEV_AUTH_BYPASS=False, SIGNING_SECRET="changeme")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, DEV_AUTH_BYPASS=False, SIGNING_SECRET="")

    valid = Settings(_env_file=None, DEV_AUTH_BYPASS=False, SIGNING_SECRET="s" * 32)
    assert valid.SIGNING_SECRET == "s" * 32
    assert valid.DEV_AUTH_BYPASS is False
    assert not hasattr(valid, "AUTH_TOKEN")
    assert not hasattr(valid, "LEGACY_TOTP_SECRET")


def test_dev_auth_bypass_normalizes_host_case_and_validates_explicit_secret(monkeypatch):
    """DEV_AUTH_BYPASS accepts case-insensitive 'LOCALHOST' and still rejects weak explicit SIGNING_SECRET."""
    from pydantic import ValidationError

    from backend.core.config import Settings

    monkeypatch.delenv("SIGNING_SECRET", raising=False)

    s_upper = Settings(_env_file=None, DEV_AUTH_BYPASS=True, HOST="LOCALHOST")
    assert s_upper.DEV_AUTH_BYPASS is True
    assert len(s_upper.SIGNING_SECRET) == 64

    with pytest.raises(ValidationError, match="changeme"):
        Settings(_env_file=None, DEV_AUTH_BYPASS=True, HOST="127.0.0.1", SIGNING_SECRET="changeme")

    with pytest.raises(ValidationError, match="too short"):
        Settings(_env_file=None, DEV_AUTH_BYPASS=True, HOST="127.0.0.1", SIGNING_SECRET="short-secret")

    s_strong = Settings(_env_file=None, DEV_AUTH_BYPASS=True, HOST="127.0.0.1", SIGNING_SECRET="x" * 32)
    assert s_strong.SIGNING_SECRET == "x" * 32


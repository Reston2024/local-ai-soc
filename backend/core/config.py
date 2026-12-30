"""
Application configuration loaded from environment / .env file.

Uses pydantic-settings for type-validated settings with .env file support.
"""

import secrets
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.core.tls import is_loopback_url, resolve_tls_verify

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


class Settings(BaseSettings):
    """
    Central application settings.

    All values can be overridden via environment variables or a .env file
    in the project root.  Field names are case-insensitive at load time.

    OLLAMA_HOST is normalised so a bare IP/hostname coming from the shell
    (e.g. OLLAMA_HOST=0.0.0.0 set by ``ollama serve``) does not silently
    override the correct .env URL.  The validator adds the http:// scheme
    and default port 11434 when they are absent.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Storage
    DATA_DIR: str = "data"

    # Ollama
    OLLAMA_HOST: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "qwen3:14b"
    OLLAMA_EMBED_MODEL: str = "bge-m3"
    # Cybersecurity-specialised model (ADR-020) — used for investigation/triage prompts
    # Falls back to OLLAMA_MODEL if foundation-sec:8b is not pulled
    OLLAMA_CYBERSEC_MODEL: str = "foundation-sec:8b"

    # Model digest pinning (E6-03) — prevents silent model substitution attacks.
    # Set the expected sha256 digest prefix (first 12+ chars) of the configured model.
    # Get the current digest:
    #   curl http://localhost:11434/api/show -d '{"name":"qwen3:14b"}' | python -m json.tool
    # OLLAMA_MODEL_DIGEST=sha256:abc123...  # First 12 chars of digest
    # OLLAMA_EMBEDDING_DIGEST=sha256:...    # Digest for embedding model
    # OLLAMA_ENFORCE_DIGEST=False           # Set True in production to hard-fail on mismatch
    OLLAMA_MODEL_DIGEST: str = ""          # Expected sha256 digest prefix for OLLAMA_MODEL
    OLLAMA_EMBEDDING_DIGEST: str = ""      # Expected sha256 digest prefix for OLLAMA_EMBED_MODEL
    OLLAMA_ENFORCE_DIGEST: bool = False    # If True, raise RuntimeError on digest mismatch

    # Logging
    LOG_LEVEL: str = "INFO"

    # osquery live telemetry collector
    OSQUERY_ENABLED: bool = False  # Default OFF — set True in .env when osquery is installed
    OSQUERY_LOG_PATH: str = r"C:\Program Files\osquery\log\osqueryd.results.log"
    OSQUERY_POLL_INTERVAL: int = 5  # seconds between log checks

    # Firewall telemetry collector (IPFire syslog + Suricata EVE JSON)
    FIREWALL_ENABLED: bool = False          # Default OFF — set True in .env when IPFire is connected
    FIREWALL_SYSLOG_PATH: str = "/var/log/remote/ipfire/messages"
    FIREWALL_EVE_PATH: str = "/var/log/remote/ipfire/suricata/eve.json"
    FIREWALL_SYSLOG_HOST: str = "0.0.0.0"  # Reserved for future UDP listener
    FIREWALL_SYSLOG_PORT: int = 514         # Reserved for future UDP listener
    FIREWALL_HEARTBEAT_THRESHOLD_SECONDS: int = 120   # connected → degraded threshold
    FIREWALL_OFFLINE_THRESHOLD_SECONDS: int = 300     # degraded → offline threshold
    FIREWALL_POLL_INTERVAL: int = 5                   # seconds between file checks
    FIREWALL_CONSECUTIVE_FAILURE_LIMIT: int = 5       # failures before alert

    # Malcolm NSM OpenSearch collector (Phase 27)
    MALCOLM_ENABLED: bool = False  # Default OFF — set True in .env when Malcolm is on LAN
    MALCOLM_OPENSEARCH_URL: str = "https://malcolm.local:9200"
    MALCOLM_OPENSEARCH_USER: str = "malcolm_internal"
    MALCOLM_OPENSEARCH_PASS: str = ""  # Set MALCOLM_OPENSEARCH_PASS in .env — never hardcode
    MALCOLM_OPENSEARCH_VERIFY_SSL: bool = True  # Fail-closed; set INTERNAL_CA_BUNDLE for private CA
    MALCOLM_POLL_INTERVAL: int = 30  # seconds between OpenSearch polls

    # Windows Event Log live collection (Sysmon + Security + PowerShell + WMI)
    WINEVENT_ENABLED: bool = True   # ON by default — works on any Windows host
    WINEVENT_POLL_INTERVAL: int = 30  # seconds between Get-WinEvent polls

    # IPFire enforcement (SSH-based iptables block actions)
    # Set IPFIRE_ENABLED=true once SSH key is provisioned on IPFire
    IPFIRE_ENABLED: bool = False   # OFF until SSH key configured
    IPFIRE_HOST: str = "192.168.1.1"
    IPFIRE_SSH_PORT: int = 22
    IPFIRE_SSH_USER: str = "root"
    IPFIRE_SSH_KEY: str = ""  # e.g. C:/Users/Admin/.ssh/id_ed25519_ipfire

    # Phase 40 — Enforcement Policy Gate (response control)
    # Conservative defaults per NIST SP 800-61r2 §3.1 and CISA SOAR guidance.
    # Learning mode ON by default for first 30 days — observe without executing.
    # Transition plan:
    #   Days  1–30: ENFORCEMENT_LEARNING_MODE=true  (observe only)
    #   Days 31–60: ENFORCEMENT_LEARNING_MODE=false, ENFORCEMENT_REQUIRE_APPROVAL=true (human-in-loop)
    #   Day  60+:   Selective automation after documented signal validation
    ENFORCEMENT_LEARNING_MODE: bool = True       # NIST 800-61r2 §3.1 baseline period
    ENFORCEMENT_MIN_CONFIDENCE: float = 0.85     # 85% — conservative per CISA SOAR guidance
    ENFORCEMENT_RATE_LIMIT: int = 3              # conservative cap during baseline period
    ENFORCEMENT_RATE_WINDOW_SEC: int = 3600      # rolling window = 1 hour
    ENFORCEMENT_SAFELIST_CIDRS: str = ""         # comma-sep CIDRs; blank = use RFC-1918 defaults
    ENFORCEMENT_REQUIRE_APPROVAL: bool = True    # always require human confirm

    # Ubuntu normalization pipeline (Phase 31)
    # Set UBUNTU_NORMALIZER_URL=https://normalizer.local:8080 in .env to enable.
    # Empty string = Ubuntu poll disabled (default for systems without Ubuntu N150).
    UBUNTU_NORMALIZER_URL: str = ""          # e.g. "https://normalizer.local:8080"
    UBUNTU_NORMALIZER_SSL_VERIFY: bool = True
    UBUNTU_NORMALIZER_POLL_INTERVAL: int = 60  # seconds between Ubuntu polls

    # Phase 32 — OSINT API keys (all optional — graceful skip if unset)
    ABUSEIPDB_API_KEY: str = ""
    VT_API_KEY: str = ""          # VirusTotal
    SHODAN_API_KEY: str = ""
    GEOIP_DB_PATH: str = "data/GeoLite2-City.mmdb"

    # Map — home LAN node pin (optional override for IP geolocation inaccuracy)
    # Set these in .env to fix the LAN node to your exact location.
    # Leave unset to auto-detect via external IP geolocation (accurate to ISP hub level).
    HOME_LAT: float | None = None   # e.g. HOME_LAT=47.6062
    HOME_LON: float | None = None   # e.g. HOME_LON=-122.3321

    # Network device monitoring — TCP reachability checks shown in dashboard sidebar
    # Each value is "host:port". Empty string = disabled (dot hidden).
    MONITOR_ROUTER_HOST: str = ""       # e.g. "192.168.0.1:80"
    MONITOR_FIREWALL_HOST: str = ""     # e.g. "192.168.1.1:444"
    MONITOR_GMKTEC_HOST: str = ""       # e.g. "192.168.1.22:9200"

    # Phase 42: Streaming behavioral profiles
    ANOMALY_THRESHOLD: float = 0.7     # Score above this triggers synthetic detection
    ANOMALY_MODEL_DIR: str = "data/anomaly_models"  # Per-entity model storage
    ANOMALY_DEDUP_WINDOW_MINUTES: int = 60  # Suppress duplicate anomaly detections within window

    # Phase 43: Correlation engine (port scan, brute force, beaconing)
    CORRELATION_LOOKBACK_HOURS: int = 2          # Window of events to analyze
    CORRELATION_DEDUP_WINDOW_MINUTES: int = 60   # Suppress repeat correlation alerts

    # Authentication & download-token signing
    # SIGNING_SECRET signs short-lived download tokens (?dl=). Must be >= 32 chars
    # when DEV_AUTH_BYPASS=False. When DEV_AUTH_BYPASS=True on a loopback HOST and
    # SIGNING_SECRET is empty, an ephemeral 32-byte hex secret is generated at
    # Settings construction time.
    SIGNING_SECRET: str = ""
    DEV_AUTH_BYPASS: bool = False

    # Internal TLS & Plaintext LAN Guard (NSA 2026 ZIGs)
    # Provide INTERNAL_CA_BUNDLE=/path/to/ca.pem for private LAN CAs.
    # Plaintext http:// to non-loopback hosts is rejected unless ALLOW_PLAINTEXT_LAN_HTTP=True.
    INTERNAL_CA_BUNDLE: str = ""
    ALLOW_PLAINTEXT_LAN_HTTP: bool = False

    # Phase 51: SpiderFoot OSINT investigation platform
    SPIDERFOOT_BASE_URL: str = "http://localhost:5001"
    SPIDERFOOT_SSL_VERIFY: bool = True

    # Phase 50: MISP Threat Intelligence
    MISP_ENABLED: bool = False            # OFF until MISP is deployed on GMKtec
    MISP_URL: str = "https://misp.local:8443"
    MISP_KEY: str = ""                    # 40-char hex API key from MISP web UI
    MISP_SSL_VERIFY: bool = True          # Fail-closed; set INTERNAL_CA_BUNDLE for private CA
    MISP_SYNC_INTERVAL_SEC: int = 21600   # 6-hour sync cycle
    MISP_SYNC_LAST_HOURS: int = 24        # Pull attrs updated in last N hours

    # Phase 52: TheHive Case Management
    THEHIVE_URL: str = "https://thehive.local:9000"
    THEHIVE_API_KEY: str = ""                 # Set in .env when TheHive deployed
    THEHIVE_ENABLED: bool = False             # Set True when TheHive running on GMKtec
    THEHIVE_SSL_VERIFY: bool = True           # Fail-closed; set INTERNAL_CA_BUNDLE for private CA
    THEHIVE_SUPPRESS_RULES: list[str] = []   # Rule IDs that skip auto-case creation

    # Phase 54: Reranker microservice (bge-reranker-v2-m3)
    RERANKER_URL: str = ""          # e.g. "http://127.0.0.1:8100" — empty disables reranking
    RERANKER_TOP_K: int = 5         # number of passages to return after reranking
    RERANKER_ENABLED: bool = False  # set True once reranker service is confirmed running

    # Phase 53: Privacy monitoring
    PRIVACY_BLOCKLIST_REFRESH_INTERVAL_SEC: int = 86400   # 24 hours
    PRIVACY_COOKIE_EXFIL_THRESHOLD_BYTES: int = 4096
    PRIVACY_PIXEL_MAX_BODY_BYTES: int = 200
    PRIVACY_ENABLED: bool = True

    # DuckDB event retention + VACUUM (R-13)
    # RETENTION_DAYS controls how long events live in DuckDB before the daily
    # purge deletes them. VACUUM_ENABLED gates whether VACUUM runs after a
    # successful purge to reclaim space.
    RETENTION_DAYS: int = 90
    VACUUM_ENABLED: bool = True

    # Server
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    @model_validator(mode="after")
    def validate_auth_settings(self) -> "Settings":
        """Enforce loopback-only DEV_AUTH_BYPASS and strong SIGNING_SECRET.

        Raises ValueError so pydantic wraps it in ValidationError at Settings()
        construction time — never at request time.
        """
        if self.DEV_AUTH_BYPASS:
            if self.HOST.strip().lower() not in _LOOPBACK_HOSTS:
                raise ValueError(
                    f"DEV_AUTH_BYPASS=True is only permitted on loopback hosts "
                    f"({', '.join(sorted(_LOOPBACK_HOSTS))}), got HOST={self.HOST!r}."
                )
            secret = self.SIGNING_SECRET.strip()
            if not secret:
                self.SIGNING_SECRET = secrets.token_hex(32)
                return self
            if secret == "changeme":
                raise ValueError(
                    "SIGNING_SECRET is set to 'changeme'. "
                    "Either leave SIGNING_SECRET empty in DEV_AUTH_BYPASS mode or generate a strong secret: "
                    "python -c \"import secrets; print(secrets.token_hex(32))\""
                )
            if len(secret) < 32:
                raise ValueError(
                    f"SIGNING_SECRET is too short ({len(secret)} chars). "
                    "Minimum 32 characters required (or leave empty in DEV_AUTH_BYPASS mode)."
                )
            return self

        secret = self.SIGNING_SECRET.strip()
        if not secret or secret == "changeme":
            raise ValueError(
                "SIGNING_SECRET is missing or set to 'changeme'. "
                "Generate a strong secret: python -c \"import secrets; print(secrets.token_hex(32))\" "
                "and set SIGNING_SECRET=<secret> in your .env file."
            )
        if len(secret) < 32:
            raise ValueError(
                f"SIGNING_SECRET is too short ({len(secret)} chars). "
                "Minimum 32 characters required. "
                "Generate: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return self

    @model_validator(mode="after")
    def validate_tls_settings(self) -> "Settings":
        """Validate internal TLS & plaintext LAN policy for enabled LAN services."""
        bundle = self.INTERNAL_CA_BUNDLE.strip()
        if bundle and not Path(bundle).is_file():
            raise ValueError(f"INTERNAL_CA_BUNDLE not found: {bundle}")

        enabled_lan_services: list[tuple[str, bool, str]] = []
        if self.MALCOLM_ENABLED:
            enabled_lan_services.append(
                (self.MALCOLM_OPENSEARCH_URL, self.MALCOLM_OPENSEARCH_VERIFY_SSL, "malcolm_opensearch")
            )
        if self.MISP_ENABLED:
            enabled_lan_services.append(
                (self.MISP_URL, self.MISP_SSL_VERIFY, "misp")
            )
        if self.THEHIVE_ENABLED:
            enabled_lan_services.append(
                (self.THEHIVE_URL, self.THEHIVE_SSL_VERIFY, "thehive")
            )
        if self.UBUNTU_NORMALIZER_URL.strip():
            enabled_lan_services.append(
                (self.UBUNTU_NORMALIZER_URL, self.UBUNTU_NORMALIZER_SSL_VERIFY, "ubuntu_normalizer")
            )
        if self.SPIDERFOOT_BASE_URL.strip() and not is_loopback_url(self.SPIDERFOOT_BASE_URL):
            enabled_lan_services.append(
                (self.SPIDERFOOT_BASE_URL, self.SPIDERFOOT_SSL_VERIFY, "spiderfoot")
            )

        for url, verify_flag, service_name in enabled_lan_services:
            try:
                resolve_tls_verify(
                    url,
                    verify_flag,
                    service_name,
                    ca_bundle=self.INTERNAL_CA_BUNDLE,
                    allow_plaintext_lan=self.ALLOW_PLAINTEXT_LAN_HTTP,
                )
            except FileNotFoundError as exc:
                raise ValueError(str(exc)) from exc

        return self

    @field_validator("OLLAMA_HOST", mode="before")
    @classmethod
    def normalize_ollama_host(cls, v: object) -> str:
        """
        Ensure OLLAMA_HOST is a full HTTP URL.

        Handles the common case where the shell environment has
        ``OLLAMA_HOST=0.0.0.0`` (set by ``ollama serve``) which is a
        server-side bind address, not a valid client URL.

        Rules:
        - Value already starts with http:// or https:// → pass through
        - Bare "0.0.0.0" (any-interface bind address) → use loopback
        - Any other bare host/IP → add http:// scheme and :11434 port
        """
        raw = str(v).strip()
        if raw.startswith(("http://", "https://")):
            return raw
        # Strip any trailing slash that might appear
        host = raw.rstrip("/")
        # 0.0.0.0 is a server bind address meaning "all interfaces".
        # For a client URL this is meaningless — translate to loopback.
        if host in ("0.0.0.0", "::"):
            host = "127.0.0.1"
        # Add port if not already present
        if ":" not in host:
            host = f"{host}:11434"
        return f"http://{host}"


# Module-level singleton so importers can do: from backend.core.config import settings
settings = Settings()

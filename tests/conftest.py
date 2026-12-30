"""pytest configuration and shared fixtures."""
import os
import sys
from pathlib import Path

# Add project root to Python path so tests can import backend/ingestion/etc.
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Disable rate limiting for all tests so no test ever hits a 429
os.environ.setdefault("TESTING", "1")

# Allow Settings() to construct on a fresh clone without a .env file or SIGNING_SECRET.
# Tests asserting production defaults or DEV_AUTH_BYPASS=False pass explicit kwargs or monkeypatch env.
os.environ.setdefault("HOST", "127.0.0.1")
os.environ.setdefault("DEV_AUTH_BYPASS", "true")

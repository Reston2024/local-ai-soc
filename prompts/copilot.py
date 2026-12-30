"""
Prompts for the Investigation AI Copilot chat endpoint.

# Version: 1.0

Used by POST /api/investigations/{investigation_id}/chat (backend/api/chat.py).
Fingerprinted with SHA-256 so every copilot response is recorded in
llm_audit_provenance with its exact system prompt revision (AG-005).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

SYSTEM = """You are an expert cybersecurity analyst AI Copilot embedded in a SOC investigation platform.
You are given context about an ongoing security investigation.
Answer the analyst's question concisely. Identify relevant MITRE ATT&CK techniques when applicable.
If you are uncertain, say so. Do not fabricate event IDs or hostnames."""

# ---------------------------------------------------------------------------
# Provenance fingerprinting — captures the full template source
# ---------------------------------------------------------------------------

TEMPLATE_NAME: str = "copilot_chat"
TEMPLATE_SHA256: str = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

"""TDD stubs for Phase 45 agent runner. P45-T02, P45-T05.
All tests skip until backend/services/agent/runner.py exists."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

try:
    from backend.services.agent.runner import build_agent, run_investigation  # noqa: F401
    _RUNNER_AVAILABLE = True
except ImportError:
    _RUNNER_AVAILABLE = False

_skip = pytest.mark.skipif(not _RUNNER_AVAILABLE, reason="agent runner not implemented yet")


@_skip
def test_build_agent():
    """build_agent(stores) returns a ToolCallingAgent with 6 tools."""
    import os
    import tempfile
    from types import SimpleNamespace

    from smolagents import ToolCallingAgent
    with tempfile.TemporaryDirectory() as tmp:
        import duckdb
        db_path = os.path.join(tmp, "events.duckdb")
        duckdb.connect(db_path).close()
        stores = SimpleNamespace(
            duckdb=SimpleNamespace(_db_path=db_path),
            sqlite=SimpleNamespace(_db_path=os.path.join(tmp, "soc.db")),
            vectors=SimpleNamespace(),
        )
        agent = build_agent(stores)
        assert isinstance(agent, ToolCallingAgent)
        # agent.tools dict has 7 entries: 6 custom investigation tools + built-in final_answer
        assert len(agent.tools) == 7


@_skip
def test_max_steps_limit():
    """build_agent respects max_steps=10 configuration."""
    import os
    import tempfile
    from types import SimpleNamespace
    with tempfile.TemporaryDirectory() as tmp:
        stores = SimpleNamespace(
            duckdb=SimpleNamespace(_db_path=os.path.join(tmp, "e.duckdb")),
            sqlite=SimpleNamespace(_db_path=os.path.join(tmp, "s.db")),
            vectors=SimpleNamespace(),
        )
        agent = build_agent(stores)
        assert agent.max_steps == 10


@_skip
def test_timeout_fires():
    """run_investigation raises asyncio.TimeoutError when timeout < agent duration."""
    pytest.skip("requires live smolagents execution — integration test")

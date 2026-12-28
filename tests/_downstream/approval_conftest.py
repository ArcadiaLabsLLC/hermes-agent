"""Fork-owned half of ``tests/approval/conftest.py``, attached by the root ``conftest.py`` when pytest registers it."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_link_looked_for_in_the_real_home(monkeypatch):
    """These tests only judge the text of commands on ``~/.hermes``, which must not be looked into. Links to a saved key
    are proven in tests/agent_runtime/test_saved_keys_ask.py."""
    monkeypatch.setattr("agent_runtime.tool_guards.saved_keys._where_it_leads", lambda path: None)

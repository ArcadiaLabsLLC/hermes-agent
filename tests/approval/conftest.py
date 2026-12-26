"""Shared fixtures for tests/approval/.

These tests lived in tests/tools/ and ran under its autouse fixtures, which keep the host's Chromium download,
browser-harness install, shared socket dirs and Bot Desktop out of every test. pytest registers the fixtures this
module imports, so both folders share one definition.
"""

import pytest

from tests.tools.conftest import (
    _clear_web_result_cache,
    _materialize_mcp_sdk_symbols,
    _no_chromium_download,
    _no_host_bot_desktop_autostart,
    _no_host_browser_use_cli,
    _no_shared_temp_socket_dirs,
)


@pytest.fixture(autouse=True)
def _no_link_looked_for_in_the_real_home(monkeypatch):
    """These tests only judge the text of commands on ``~/.hermes``, which must not be looked into. fork: links to a saved key
    are proven in tests/agent_runtime/test_saved_keys_ask.py."""
    monkeypatch.setattr("agent_runtime.tool_guards.saved_keys._where_it_leads", lambda path: None)

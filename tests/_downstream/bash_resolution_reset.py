"""Every test starts with an empty production bash memo (``agent_runtime/tool_guards/bash_resolution_memo.py``).

The memo lives as long as upstream's rebound ``terminal_backends.local._find_bash``, so for the process; a test that fakes ``pm.shell``'s probe or a candidate's file must
not be handed the bash an earlier test resolved. Within one test the memo stands, as in production.
"""

from __future__ import annotations

import sys

import pytest


@pytest.fixture(autouse=True)
def _bash_resolution_reset():
    local = sys.modules.get("terminal_backends.local")
    clear = getattr(getattr(local, "_find_bash", None), "cache_clear", None)
    if clear is not None:
        clear()

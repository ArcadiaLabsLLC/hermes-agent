"""The mcp door's consumer effects that no other test pins (close-out, RT-PKG-YOUR-MCP-SERVERS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: a resident admission scope is re-registered when its config, session or
listed tools change (``test_mcp_admission_resident_scope.py``); a separator-style difference in a configured
launcher_qa block is not drift (``test_launcher_qa_template_drift.py::test_separator_style_is_not_drift``);
per-server process env overrides reach upstream's MCP spawn (``tests/tools/test_mcp_env_overrides.py``).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from agent_runtime import mcp


def test_every_name_the_door_offers_resolves_from_its_module():
    """Killing mutation: point ``MCP_TOOLSET_PREFIX`` at ``agent_runtime.mcp.lane`` in the door's name table
    -> reading the name raises, red."""

    missing = [name for name in mcp.__all__ if not hasattr(mcp, name)]
    assert missing == []


def test_a_run_keeps_only_the_mcp_toolsets_it_was_admitted():
    """Killing mutation: ``scope_toolsets_to_admission`` keeps every ``mcp-*`` toolset (drop the ``in keep``
    test) -> another agent's admitted server reaches this run's tool scope, red."""

    other = f"{mcp.MCP_TOOLSET_PREFIX}other_agents_server"
    mine = f"{mcp.MCP_TOOLSET_PREFIX}launcher_qa"

    scoped = mcp.scope_toolsets_to_admission(["terminal", other, "file"], admitted_servers=["launcher_qa"])

    assert other not in scoped
    assert mine in scoped
    assert scoped[:2] == ["terminal", "file"]


def test_importing_the_door_loads_none_of_its_modules():
    """Killing mutation: an eager ``from agent_runtime.mcp.admission import registration`` at the door's top
    -> upstream's MCP config import pays for the admission package, red."""

    probe = "import sys, agent_runtime.mcp; print(sorted(m for m in sys.modules if m.startswith('agent_runtime.mcp.')))"
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True, cwd=Path(__file__).resolve().parents[2]).stdout.strip()

    assert out == "[]"

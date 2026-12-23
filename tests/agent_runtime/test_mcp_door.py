"""The mcp door's consumer effects that no other test pins (close-out, RT-PKG-YOUR-MCP-SERVERS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: a resident admission scope is re-registered when its config, session or
listed tools change (``test_mcp_admission_resident_scope.py``);
per-server process env overrides reach upstream's MCP spawn (``tests/tools/test_mcp_env_overrides.py``).
"""

from __future__ import annotations

from agent_runtime import mcp


def test_a_run_keeps_only_the_mcp_toolsets_it_was_admitted():
    """Killing mutation: ``scope_toolsets_to_admission`` keeps every ``mcp-*`` toolset (drop the ``in keep``
    test) -> another agent's admitted server reaches this run's tool scope, red."""

    other = f"{mcp.MCP_TOOLSET_PREFIX}other_agents_server"
    mine = f"{mcp.MCP_TOOLSET_PREFIX}launcher_qa"

    scoped = mcp.scope_toolsets_to_admission(["terminal", other, "file"], admitted_servers=["launcher_qa"])

    assert other not in scoped
    assert mine in scoped
    assert scoped[:2] == ["terminal", "file"]

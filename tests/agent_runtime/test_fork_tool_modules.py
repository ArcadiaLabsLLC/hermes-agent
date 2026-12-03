"""The fork's self-registering tools still load after upstream's fixed builtin list (v0.23.6)."""

from __future__ import annotations

from pathlib import Path

from agent_runtime.plugin_doors.fork_tools import FORK_TOOL_MODULES, import_fork_tool_modules
from scripts.check_tool_discovery import discovery_problems, listed_tool_modules

_ROOT = Path(__file__).resolve().parents[2]


def test_the_plugin_list_is_every_tools_module_upstreams_list_leaves_out():
    """A new fork module under tools/ that registers at import must join FORK_TOOL_MODULES."""
    listed = listed_tool_modules(_ROOT / "tools" / "registry.py")
    problems = discovery_problems(_ROOT / "tools", listed)
    unlisted = sorted(p.split(":", 1)[0] for p in problems if "is not in tools.registry._TOOL_MODULES" in p)
    assert unlisted == sorted(FORK_TOOL_MODULES)


def test_importing_them_registers_the_fork_tools():
    from tools.registry import registry

    assert import_fork_tool_modules() == list(FORK_TOOL_MODULES)
    names = set(registry.get_all_tool_names())
    assert {"board_card_add", "board_cards", "course_checkout"} <= names

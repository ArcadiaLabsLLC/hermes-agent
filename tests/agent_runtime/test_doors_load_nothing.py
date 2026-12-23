"""Importing one of these doors loads no module of its feature: upstream's own start imports them (the tool schemas, the
MCP config, the plugin's hooks), so an eager import here is paid at every start. That a door's names resolve is the
landing's door-row check (``scripts/god_file_door_rows.py``)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DOORS = ("console", "mcp", "observability", "office")


def test_a_door_loads_a_module_only_when_its_name_is_read():
    # MUTATION: an eager ``from agent_runtime.console.drafts.settings import SuggestionSettings`` in the console door.
    child = (f"import sys\nfor d in {DOORS!r}: __import__('agent_runtime.' + d)\n"
             f"print([m for m in sorted(sys.modules) if m.startswith(tuple(f'agent_runtime.{{d}}.' for d in {DOORS!r}))])\n"
             "sys.modules['agent_runtime.console'].SuggestionSettings\n"
             "print('agent_runtime.console.drafts.settings' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", child], cwd=Path(__file__).resolve().parents[2], capture_output=True,
                          text=True, timeout=60)
    assert done.stdout.split("\n")[:2] == ["[]", "True"], done.stdout + done.stderr[-2000:]

"""What a consumer gets through ``agent_runtime.office``, the feature's one door.

Each test reads the doors only (a workspace is made through the store door, as the CLI makes one). Each
carries the mutation that turns it red (``tests/mutation_claims.json``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _run_fresh(script: str, tmp_path: Path) -> dict:
    """``script`` in a fresh interpreter at the repo root; its last stdout line is JSON."""

    env = {**os.environ, "HERMES_HOME": str(tmp_path / "home"), "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-c", textwrap.dedent(script)], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


# MUTATION: the office door imports its prefabs module eagerly (``import agent_runtime.office.prefabs`` at its end)
# -> the bare import already holds a module of the feature.
def test_the_door_loads_a_module_only_when_its_name_is_read(tmp_path):
    seen = _run_fresh("""
        import json, sys
        import agent_runtime.office as office
        mine = lambda: sorted(m for m in sys.modules if m.startswith(("agent_runtime.office.",)))
        at_import = mine()
        office.PrefabStore
        print(json.dumps({"at_import": at_import, "after_read": mine()}))
    """, tmp_path)

    assert seen["at_import"] == []
    assert "agent_runtime.office.prefabs" in seen["after_read"]

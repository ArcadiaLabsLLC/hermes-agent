"""A serve finds its engine packs whatever argv started it.

``harness serve recover --restart`` starts the replacement serve on a fresh argv that never
read the core's ``hermes-engine-packs.pth``; before the serve joined ``HERMES_ENGINE_PACKS``
itself, every speech load after a restart was refused ``engine_missing``
(RT-FU-A-RESTARTED-SERVE-STILL-FINDS-ITS-SPEECH-ENGINE). This boots a real serve on such an
argv and asks it which engines it uses.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.install_roots.engine_door import ENGINE_PACKS_ENV
from tests.agent_runtime._no_window import no_window
from tests.agent_runtime.engine_packs import engines  # noqa: F401  (fixture)

pytestmark = [pytest.mark.e2e_child, pytest.mark.live_system_guard_bypass, pytest.mark.timeout(120)]

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_a_serve_started_without_the_pth_uses_the_engine_pack_it_was_handed(engines, tmp_path):  # noqa: F811
    # MUTATION: drop `join_engine_packs()` from `_cmd_serve` -> it names no engine.
    site_dir = engines.install("speech", {"w_engine.py": ""})
    home = tmp_path / "home"
    for path in (home, tmp_path / "local", tmp_path / "runtime"):
        path.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "HERMES_AGENT_RUNTIME_ROOT": str(tmp_path / "runtime"), "HERMES_HOME": str(home),
        "LOCALAPPDATA": str(tmp_path / "local"), "HOME": str(home), "USERPROFILE": str(home),
        "PYTHONPATH": str(REPO_ROOT), "PYTHONUNBUFFERED": "1",
        # A pack that is gone (removed since the first serve listed it) is skipped, not fatal.
        ENGINE_PACKS_ENV: os.pathsep.join([str(tmp_path / "removed" / "site-packages"),
                                                  str(site_dir)]),
    })
    process = subprocess.Popen(
        [sys.executable, "-m", "hermes_cli.main", "harness", "serve", "--ndjson", "--no-socket"],
        cwd=str(REPO_ROOT), creationflags=no_window(), env=env, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
    try:
        for line in process.stdout:
            if '"ready"' in line:
                process.stdin.write('{"jsonrpc": "2.0", "id": 1, "method": "runtime.engines.in_use", "params": {}}\n')
                process.stdin.flush()
            elif (said := json.loads(line)).get("id") == 1:
                break
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    [serve] = said["result"]["processes"]
    assert (serve["engines"], serve["problems"]) == ({"speech": str(site_dir)}, {})

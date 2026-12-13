"""A serve finds its engine packs whatever argv started it.

``harness serve recover --restart`` starts the replacement serve on a fresh argv that never
read the core's ``hermes-engine-packs.pth``; before the serve joined ``HERMES_ENGINE_PACKS``
itself, every speech load after a restart was refused ``engine_missing``
(RT-FU-A-RESTARTED-SERVE-STILL-FINDS-ITS-SPEECH-ENGINE). This boots a real serve on such an
argv and watches it import a module only the pack holds.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.providers import packs
from tests.agent_runtime._no_window import no_window

pytestmark = [pytest.mark.e2e_child, pytest.mark.live_system_guard_bypass, pytest.mark.timeout(300)]

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_a_serve_started_without_the_pth_imports_a_module_only_its_engine_pack_holds(tmp_path):
    # MUTATION: drop `join_engine_packs()` from `_cmd_serve` -> the marker is never written (red
    # 2026-12-12). MUTATION: `join_engine_packs` stops at the first listed folder
    # (`listed[:1]`) -> the missing folder listed first hides the real pack (red 2026-12-12).
    marker = tmp_path / "joined"
    site_dir = tmp_path / "speech" / "site-packages"
    site_dir.mkdir(parents=True)
    (site_dir / "hmspeech_pack_only.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('imported')\n", encoding="utf-8")
    # A .pth line runs only when site joins the folder; it imports the pack-only module.
    (site_dir / "hmspeech_pack_only.pth").write_text("import hmspeech_pack_only\n", encoding="utf-8")
    home = tmp_path / "home"
    for path in (home, tmp_path / "local", tmp_path / "runtime"):
        path.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "HERMES_AGENT_RUNTIME_ROOT": str(tmp_path / "runtime"), "HERMES_HOME": str(home),
        "LOCALAPPDATA": str(tmp_path / "local"), "HOME": str(home), "USERPROFILE": str(home),
        "PYTHONPATH": str(REPO_ROOT), "PYTHONUNBUFFERED": "1",
        # A pack that is gone (removed since the first serve listed it) is skipped, not fatal.
        packs.ENGINE_PACKS_ENV: os.pathsep.join([str(tmp_path / "removed" / "site-packages"),
                                                  str(site_dir)]),
    })
    process = subprocess.Popen(
        [sys.executable, "-m", "hermes_cli.main", "harness", "serve", "--ndjson", "--no-socket"],
        cwd=str(REPO_ROOT), creationflags=no_window(), env=env, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
    try:
        for line in process.stdout:
            if '"ready"' in line:
                break
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    assert marker.read_text(encoding="utf-8") == "imported"

"""An embedded runtime's exit must not import under a held import lock.

Close a real chat writer while a daemon thread holds the global import lock.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

_CHILD = r"""
import _imp, os, sys, threading
import agent_runtime.serve_process.in_memory  # the embedded transport the host app loads
from agent_runtime.chat_binding import default_persona_session_db
writer = default_persona_session_db()
held = threading.Event()
def hold():
    _imp.acquire_lock()  # a daemon thread frozen mid-import at exit
    held.set()
    threading.Event().wait()
threading.Thread(target=hold, daemon=True).start()
held.wait()
writer.close()
print("RELEASED", flush=True)
os._exit(0)
"""


def test_an_embedded_writer_closes_under_the_import_lock():
    try:
        proc = subprocess.run([sys.executable, "-c", _CHILD], cwd=REPO_ROOT, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=20, check=False)
    except subprocess.TimeoutExpired as exc:  # the hang itself
        raise AssertionError("Writer release waited on a held import lock") from exc
    assert proc.returncode == 0 and "RELEASED" in proc.stdout, proc.stderr[-3000:]

"""The vocabulary door (``agent_runtime/vocabulary/__init__.py``): what its consumers get through it.

Every fork feature, upstream line and RPC method reaches the shared words and plumbing only by the door's
names; these pin the end effect a consumer relies on.
"""

from __future__ import annotations

import subprocess
import sys
from enum import StrEnum
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_a_byte_faithful_git_read_keeps_a_blobs_crlf(tmp_path):
    """MUTATION (seen red): ``run_git`` decoding ``text=False`` output as text -> the blob comes back as str."""

    from agent_runtime.vocabulary import run_git

    run_git(["init", "-q"], repo=tmp_path)
    (tmp_path / "f.txt").write_bytes(b"one\r\ntwo\r\n")
    blob = run_git(["hash-object", "-w", "f.txt"], repo=tmp_path).stdout.strip()

    shown = run_git(["cat-file", "-p", blob], repo=tmp_path, text=False)

    assert shown.returncode == 0 and shown.stdout == b"one\r\ntwo\r\n"


def test_a_str_enum_serializes_to_its_wire_value():
    """MUTATION (seen red): drop ``_enum_to_jsonable``'s registration -> the record carries the enum member."""

    from agent_runtime.vocabulary import to_jsonable

    class Phase(StrEnum):
        RUNNING = "running"

    out = to_jsonable({"phase": Phase.RUNNING, "steps": (Phase.RUNNING,)})

    assert out == {"phase": "running", "steps": ["running"]}
    assert type(out["phase"]) is str


def test_the_store_door_serves_the_event_log_without_importing_it_at_load():
    """MUTATION (seen red): import ``agent_runtime.store.events`` eagerly in the store door -> the first assert
    reddens (the door would close the vocabulary/store import cycle the lazy table exists to keep open)."""

    probe = (
        "import sys\n"
        "import agent_runtime.store as store\n"
        "for name in ('events', 'event_summary', 'cached_event_log'):\n"
        "    assert f'agent_runtime.store.{name}' not in sys.modules, f'{name} loaded at door import'\n"
        "assert store.EventLog.__module__ == 'agent_runtime.store.events'\n"
        "assert store.CachedEventLog.__module__ == 'agent_runtime.store.cached_event_log'\n"
        "assert store.operator_event_summary.__module__ == 'agent_runtime.store.event_summary'\n"
    )
    done = subprocess.run([sys.executable, "-c", probe], cwd=REPO_ROOT, capture_output=True, text=True,
                          timeout=120)

    assert done.returncode == 0, done.stderr

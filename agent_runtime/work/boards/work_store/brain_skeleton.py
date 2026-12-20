"""The local brain on disk: its two-note skeleton, the per-machine commit identity, the first commit and the machine-local binding."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from agent_runtime.workspaces import REASON_MACHINE_UNIDENTIFIED, SlotRefused, install_id
from agent_runtime.work.boards.work_store.board import DEFAULT_BRAIN_QUEUE_DIR, binding_path
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = [
    "BRAIN_FOLDER",
    "IDENTITY_PAIRS",
    "QUEUE_DIR",
    "QUEUE_NOTE",
    "QUEUE_TEMPLATE",
    "TODO_TEMPLATE",
    "skeleton",
    "this_machine",
]

BRAIN_FOLDER = "Work_Brain"
QUEUE_DIR = DEFAULT_BRAIN_QUEUE_DIR
QUEUE_NOTE = "work-queue.md"

TODO_TEMPLATE = """---
type: moc
tags: [moc, work]
---

# TODO

The master pointer list; it holds no rows. This workspace's tasks are the rows of
[[work-queue]] (`20 — Active Initiatives/work-queue.md`).

```dataview
TABLE program, status FROM "Work_Brain/20 — Active Initiatives" WHERE type = "queue"
```
"""

QUEUE_TEMPLATE = """---
type: queue
program: work
status: open
tags: [queue, program/work]
---

# Work queue

Row grammar (Harness_Brain ADR 0011, the launcher's ADR 0025): `- **`<ID>` — <title>** · … · <status>`,
one line, a unique ID, EXACTLY ONE of `READY <date>` / `BLOCKED <date>: <reason> — …` /
`DEFERRED <date>: …` / `NEEDS PLAN <date>: …` / `LIVE CHECK <date>: …` / `DECISION <date>: <question>`;
a claim is `**TAKEN <date> <who>**`.
"""


def IDENTITY_PAIRS(machine: str) -> tuple[str, str]:
    """Hermes's own commit identity on this machine, as ``git -c`` pairs (never written to a config)."""

    return ("user.name=Eternia Harness", f"user.email=harness+{machine}@eternia.local")


def skeleton(root: Path) -> list[Path]:
    """Write the two notes under ``root`` (an existing note is left as it is); the paths, TODO first."""

    notes = list(zip(_skeleton_notes(root), (TODO_TEMPLATE, QUEUE_TEMPLATE), strict=True))
    for path, text in notes:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(text, encoding="utf-8", newline="\n")
    return [path for path, _ in notes]


def _skeleton_notes(root: Path) -> list[Path]:
    return [root / BRAIN_FOLDER / "TODO.md", root / QUEUE_DIR / QUEUE_NOTE]


def _brain_git(args: list[str], *, root: Path, machine: str, reason: Reason) -> str:
    from agent_runtime.vocabulary import run_git

    done = run_git(args, repo=root, config=IDENTITY_PAIRS(machine), timeout=60)
    if done.returncode != 0:
        raise WorkRefused(reason, f"git {args[0]}: {str(done.stderr or '').strip()[-200:]}")
    return str(done.stdout or "")


def _commit_skeleton(root: Path, workspace_id: str, machine: str) -> None:
    """``init`` (once) → ``add -A`` → ``commit`` when anything is staged; no remote, ever."""

    if not (root / ".git").exists():
        _brain_git(["init", "-q", "-b", "main"], root=root, machine=machine, reason=Reason.COMMIT_FAILED)
    _brain_git(["add", "-A"], root=root, machine=machine, reason=Reason.COMMIT_FAILED)
    if _brain_git(["status", "--porcelain"], root=root, machine=machine, reason=Reason.COMMIT_FAILED).strip():
        _brain_git(["commit", "-q", "-m", f"work: default brain for {workspace_id}"], root=root, machine=machine,
             reason=Reason.COMMIT_FAILED)


def this_machine() -> str:
    """This namespace's install id (the commit identity and branch prefix — per namespace, so two namespaces
    on one PC never cut one branch name of a shared clone; RT-MACHINE-ID), refused ``machine_identity_unavailable`` as a Work refusal;
    the one owner of that wrapper (the batch dispatcher, the serve scheduler and ``work.store.writer_for``
    read it). Whether git is shipped is the lanes caller's check."""

    try:
        return install_id()
    except SlotRefused as exc:
        raise WorkRefused(Reason.MACHINE_UNIDENTIFIED, exc.detail or REASON_MACHINE_UNIDENTIFIED) from exc


def _write_binding(workspace_id: str, record: dict[str, Any]) -> None:
    path = binding_path(workspace_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)
    from agent_runtime.store import announce_store_change
    from agent_runtime.work.boards.work_store.models import DEFAULT_BRAIN_BOUND

    announce_store_change(DEFAULT_BRAIN_BOUND)

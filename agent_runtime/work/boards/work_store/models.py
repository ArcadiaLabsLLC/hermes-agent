"""Work's value types, at the bottom layer, that the lower layers share (RT-BATCH-LAYER-TYPES)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

__layer__ = "models"
__all__ = ["BRAIN_PATH_WRITES", "DEFAULT_BRAIN_BOUND", "LOCAL_BRAIN_CREATED", "OPERATOR", "PERSONA_PREFIX", "Brief",
           "GateReceipt", "Verdict", "fingerprint"]

#: A persona's claim mark: ``persona:<instance_id>``.
PERSONA_PREFIX = "persona:"
#: The ``who`` the operator's console overrides a claim with (§8: release / re-status another's row).
OPERATOR = "operator"

#: Writes below the brain-path list that change it and append no store event of their own: each is announced
#: (``store.announce_store_change``) and ``brain_paths``' listener hears it, so a lower module never calls up
#: into the list's writer.
LOCAL_BRAIN_CREATED = "work.local_brain_created"
DEFAULT_BRAIN_BOUND = "work.default_brain_binding"
BRAIN_PATH_WRITES = frozenset({LOCAL_BRAIN_CREATED, DEFAULT_BRAIN_BOUND})


def fingerprint(value):
    """The one review stamp Work compares: a SHA-256 of ``value`` as canonical JSON."""

    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class Verdict(StrEnum):
    DONE = "done"
    BLOCKED = "blocked"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass(frozen=True)
class Brief:
    title: str
    objective: str
    inputs: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    acceptance: str = ""
    #: The test commands the brief names; with ``goal_mode=UNTIL_DONE`` each becomes a goal gate.
    tests: tuple[str, ...] = ()


@dataclass(frozen=True)
class GateReceipt:
    """One code-run landing gate in one slot's landing worktree (row RT-BATCH-GATE-RECEIPT, owner 2026-10-18).

    ``sha`` is the worktree HEAD the gate ran on, read before it started; ``approve`` pushes only a HEAD
    some green receipt names. ``exit_code`` 0 is green; anything else (a test red, a missing command,
    a timeout, a dirty tree) is red.
    """

    slot: str
    command: str
    exit_code: int
    summary: str
    sha: str
    seconds: float = 0.0

    @property
    def green(self) -> bool:
        return self.exit_code == 0

    def wire(self) -> dict[str, Any]:
        return {"slot": self.slot, "command": self.command, "exit_code": self.exit_code, "summary": self.summary,
                "sha": self.sha, "seconds": round(self.seconds, 1)}

    @classmethod
    def from_wire(cls, raw: Mapping[str, Any]) -> GateReceipt:
        return cls(str(raw.get("slot") or ""), str(raw.get("command") or ""), int(raw.get("exit_code", -1)),
                   str(raw.get("summary") or ""), str(raw.get("sha") or ""), float(raw.get("seconds") or 0.0))

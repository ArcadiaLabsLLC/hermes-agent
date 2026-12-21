"""The words the skill review modules share, below all three: the profile homes of the namespace (each profile's
home, one named profile's, the ones a reader may see), the staged-write refusals, and the writes a ``skill_manage``
call makes.

``review_gate`` stages, ``review_pending`` is the owner's door onto staged writes and ``review_changes`` records and
lists every change; each reads these, so the three import one way (gate and pending over changes, all over this).
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import ERR_NOT_FOUND, Refusal

__layer__ = "models"
__all__ = [
    "DEFAULT_PROFILE",
    "SkillPendingError",
    "SkillPendingRefusal",
    "profile_homes",
    "review_homes",
    "write_targets",
]

#: The default home's profile name, as ``hermes_cli.profiles`` spells it.
DEFAULT_PROFILE = "default"
_PROFILE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class SkillPendingRefusal(StrEnum):
    ADMIN_REQUIRED = "profile_admin_required"
    UNKNOWN_PROFILE = "unknown_profile"
    INVALID_ID = "invalid_id"
    NOT_FOUND = "not_found"
    APPLY_FAILED = "apply_failed"


class SkillPendingError(Refusal, ValueError):
    wire_codes = {"unknown_profile": ERR_NOT_FOUND}

    def __init__(self, code: SkillPendingRefusal, detail: str = "") -> None:
        super().__init__(code.value)
        self.code = code
        self.detail = detail


def _profile_homes() -> list[tuple[str, Path]]:
    """``(profile, home)`` for the default home and every ``profiles/<name>`` directory, by name."""

    from hermes_constants import get_default_hermes_root

    homes: list[tuple[str, Path]] = []
    default = get_default_hermes_root()
    if default.is_dir():
        homes.append((DEFAULT_PROFILE, default))
    root = default / "profiles"
    if root.is_dir():
        homes.extend((child.name, child) for child in sorted(root.iterdir())
                     if child.is_dir() and _PROFILE_RE.match(child.name))
    return homes


def profile_homes(profile: Any = None) -> list[tuple[str, Path]]:
    """``[(profile, home)]`` for the one named profile, or every profile of the namespace when none is named."""
    return [_home_of(profile)] if profile else _profile_homes()


def _home_of(profile: Any) -> tuple[str, Path]:
    name = str(profile or "").strip()
    for candidate, home in _profile_homes():
        if candidate == name:
            return candidate, home
    raise SkillPendingError(SkillPendingRefusal.UNKNOWN_PROFILE, "no such profile in this namespace")


def review_homes(profile, reader):
    """An empty selection and an inaccessible profile have the same scoped answer."""
    if reader.unbounded:
        return profile_homes(profile)
    return [(name, home) for name, home in _profile_homes() if not profile or name == profile]


def write_targets(args: dict[str, Any]) -> list[tuple[str, str]]:
    """``(action, name)`` of every write a ``skill_manage`` call makes (a batch's operations, or the flat call)."""
    operations = args.get("operations")
    if isinstance(operations, list):
        return [(str(op.get("action") or ""), str(op.get("name") or args.get("name") or ""))
                for op in operations if isinstance(op, dict)]
    return [(str(args.get("action") or ""), str(args.get("name") or ""))]

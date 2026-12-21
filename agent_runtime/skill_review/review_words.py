"""The words the skill-mode door shares: the namespace's profile homes, the mode refusals and the writes a
``skill_manage`` call makes.
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import ERR_NOT_FOUND, Refusal

__layer__ = "models"
__all__ = ["DEFAULT_PROFILE", "SkillModeError", "SkillModeRefusal", "write_targets"]

#: The default home's profile name, as ``hermes_cli.profiles`` spells it.
DEFAULT_PROFILE = "default"
_PROFILE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class SkillModeRefusal(StrEnum):
    ADMIN_REQUIRED = "profile_admin_required"
    UNKNOWN_PROFILE = "unknown_profile"
    UNKNOWN_SKILL = "unknown_skill"
    INVALID_MODE = "invalid_mode"


class SkillModeError(Refusal, ValueError):
    wire_codes = {"unknown_profile": ERR_NOT_FOUND, "unknown_skill": ERR_NOT_FOUND}

    def __init__(self, code: SkillModeRefusal, detail: str = "") -> None:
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


def _home_of(profile: Any) -> tuple[str, Path]:
    name = str(profile or "").strip()
    for candidate, home in _profile_homes():
        if candidate == name:
            return candidate, home
    raise SkillModeError(SkillModeRefusal.UNKNOWN_PROFILE, "no such profile in this namespace")


def write_targets(args: dict[str, Any]) -> list[tuple[str, str]]:
    """``(action, name)`` of every write a ``skill_manage`` call makes (a batch's operations, or the flat call)."""
    operations = args.get("operations")
    if isinstance(operations, list):
        return [(str(op.get("action") or ""), str(op.get("name") or args.get("name") or ""))
                for op in operations if isinstance(op, dict)]
    return [(str(args.get("action") or ""), str(args.get("name") or ""))]

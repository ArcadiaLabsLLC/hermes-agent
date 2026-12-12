"""Where one of an agent's skills lives: ``local/<skill>`` (this machine's shared skills folder) or
``realm/<realm>/<skill>`` (that realm's synced folder on this machine).

Owner ruling 2026-12-11, row ``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``: a persona's, an
agent's and a workspace's skill list holds pointers, not copies, so two skills with one name never collide
and a skill reaches an agent only through an explicit pointer. :class:`SkillPointer` is the value,
``str(pointer)`` prints it and :func:`parse_skill_pointer` reads it back, the one format both ways. A bare
skill name is not a pointer: it is refused, never guessed (no legacy reader).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__layer__ = "models"

#: The source word of a pointer into this machine's shared skills folder.
LOCAL = "local"
#: The prefix word of a pointer into a realm's synced folder.
REALM = "realm"

#: One skill slug or realm id: no path separator, no whitespace or control character, no leading dot.
_TOKEN = re.compile(r"[^./\\\s\x00-\x1f\x7f][^/\\\s\x00-\x1f\x7f]{0,239}")


class SkillPointerError(ValueError):
    """Text that is not a skill pointer."""


@dataclass(frozen=True, slots=True)
class SkillPointer:
    """One skill and where it lives: ``realm_id`` is None for this machine's shared folder."""

    skill: str
    realm_id: str | None = None

    def __post_init__(self) -> None:
        if not _TOKEN.fullmatch(self.skill or ""):
            raise SkillPointerError(f"not a skill name: {self.skill!r}")
        if self.realm_id is not None and not _TOKEN.fullmatch(self.realm_id):
            raise SkillPointerError(f"not a realm id: {self.realm_id!r}")

    @property
    def source(self) -> str:
        """The wire's source field: ``local``, or the realm's id."""
        return self.realm_id if self.realm_id is not None else LOCAL

    def __str__(self) -> str:
        return f"{LOCAL}/{self.skill}" if self.realm_id is None else f"{REALM}/{self.realm_id}/{self.skill}"


def parse_skill_pointer(text: str) -> SkillPointer:
    """Read ``local/<skill>`` or ``realm/<realm>/<skill>``; anything else is a :class:`SkillPointerError`."""
    parts = str(text or "").strip().split("/")
    if len(parts) == 2 and parts[0] == LOCAL:
        return SkillPointer(parts[1])
    if len(parts) == 3 and parts[0] == REALM:
        return SkillPointer(parts[2], parts[1])
    raise SkillPointerError(f"not a skill pointer (local/<skill> or realm/<realm>/<skill>): {text!r}")


def skill_pointer_row(pointer: SkillPointer) -> dict[str, str]:
    """A pointer on the wire: the pointer text, the skill and its source as their own fields, so a client
    never parses the pointer."""
    return {"pointer": str(pointer), "skill": pointer.skill, "source": pointer.source}


__all__ = ["LOCAL", "REALM", "SkillPointer", "SkillPointerError", "parse_skill_pointer", "skill_pointer_row"]

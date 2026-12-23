"""The skills installed on this runtime, read on their own: a lean list and one skill's row.

Separate because it is the one read of the installed catalog that needs no agent: the
list Eternia's skill picker offers (RT-PKG-ETERNIA-LISTS-THE-INSTALLED-SKILLS-WITH-ONE-CALL),
which it used to reach by reading one agent's prompt context off the agent list and
resolving that context's ``available_skills_ref``. Both reads go through
:func:`~.skills_context.available_skills_context`, the function an agent's prompt context
builds its ``available_skills`` with, so a lean row's fields and a skill's row are that
context's values for the skill (its accessible-set fields aside: no agent is asked).

Lean, like the other list calls (owner 2026-12-03, "All as recommended"): the skill's
name and a short summary; the rest is the per-skill read. Install-wide and not ordered
by recency, so there is no scope and no recent-5 cut: a picker offers every installed
skill, up to the catalog's own cap.
"""

from __future__ import annotations

from typing import Any

from .skills_context import available_skills_context
from .skills_resolver import _SkillObservabilityResolver

__layer__ = "stores"
__all__ = ["INSTALLED_SKILL_LIST_FIELDS", "read_installed_skill", "read_installed_skill_list"]

#: A lean installed-skill row: the id, a one-line reminder of what it is, whether an agent can load it, and
#: where it lives (``source``: ``local`` with its ``pointer`` for the shared folder, else the root kind).
INSTALLED_SKILL_LIST_FIELDS = ("name", "category", "description", "source_kind", "loadable", "source", "pointer",
                               "duplicates")


def _installed_rows() -> list[dict[str, Any]]:
    # A resolver, as an agent's context build passes one: one shared-catalog walk, and no hash of an
    # unassigned profile-local package (the agent's context leaves those unhashed too).
    return available_skills_context(skill_resolver=_SkillObservabilityResolver())


def read_installed_skill_list() -> list[dict[str, Any]]:
    """Every installed skill as a lean row, by name (the catalog's order and cap)."""

    # MUTATION: return the full rows here and test_an_installed_skill_row_is_lean reddens.
    return [{key: row.get(key) for key in INSTALLED_SKILL_LIST_FIELDS} for row in _installed_rows()]


def read_installed_skill(name: str) -> dict[str, Any] | None:
    """One installed skill's catalog row, or ``None`` when no installed skill has that name."""

    for row in _installed_rows():
        if row.get("name") == name:
            return row
    return None

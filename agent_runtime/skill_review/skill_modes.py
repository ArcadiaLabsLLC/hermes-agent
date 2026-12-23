"""Each skill's edit mode: ``auto`` (an agent turn or the background review may change it) or ``manual`` (only the
person edits it; an agent's ``skill_manage`` write to it is refused).

The mode is the ``edit`` key of the skill's ``SKILL.md`` frontmatter, so a shared skill carries one setting and realm
sync carries it with the skill. A skill with no key reads ``manual`` unless upstream's usage record marks it
agent-created (``tools.skill_usage.is_curator_managed``: ``created_by: agent``), which reads ``auto``; that record goes
by name on this computer, so a shared workspace's skill is ``auto`` only by its key. A name an agent points at is the
skill it reads, for its mode and for the write. The eternia-harness
plugin's ``pre_tool_call`` hook asks :func:`agent_skill_write_refusal`; ``runtime.skills.mode.set`` writes the key.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.skill_review.review_words import SkillModeError, SkillModeRefusal, _home_of, write_targets
from agent_runtime.vocabulary import SkillPointer

__layer__ = "lanes"
__all__ = ["AUTO", "MANUAL", "agent_skill_write_refusal", "set_skill_mode", "skill_mode"]

AUTO, MANUAL = "auto", "manual"
_KEY = "edit"
_KEY_LINE = re.compile(rf"^{_KEY}:.*$", re.MULTILINE)


def _skill_package(name: Any) -> Path | None:
    from agent_runtime.upstream_doors import skill_manage_target

    if not isinstance(name, str) or not name.strip():
        return None
    try:
        return skill_manage_target(name.strip(), _pointed)
    except Exception:  # an unresolvable name is no existing skill; skill_manage reports it
        return None


def _pointed(name: str) -> tuple[Path | None] | None:
    from agent_runtime.skills import pointed_package

    found = pointed_package(name)
    return None if found is None else (found.package,)


def skill_mode(package: Path, *, shared: bool = False) -> str:
    """The mode of the skill at ``package``: its ``edit`` key, else ``auto`` only when it is agent-created here."""
    from agent_runtime.skills import cached_skill_frontmatter
    from tools.skill_usage import is_curator_managed

    mode = cached_skill_frontmatter(package / "SKILL.md").get(_KEY)
    if mode in (AUTO, MANUAL):
        return mode
    # MUTATION: ask the record for a shared skill too and one named like the agent's own is written with nobody's yes.
    return AUTO if not shared and is_curator_managed(package.name) else MANUAL


def agent_skill_write_refusal(tool_name: Any, args: Any) -> dict[str, Any] | None:
    """A ``pre_tool_call`` block for a ``skill_manage`` write to a manual skill, else None (a create is never refused)."""
    if tool_name in ("write_file", "patch") and isinstance(args, dict):
        from agent_runtime.namespace_admin import namespace_config_guard

        return _mark_or_refuse(namespace_config_guard.write_paths(tool_name, args))
    if tool_name != "skill_manage" or not isinstance(args, dict):
        return None
    from agent_runtime.skills import pointed_package
    from approval import write_approval
    from tools.skill_provenance import is_background_review

    manual, written = set(), []
    for action, name in write_targets(args):
        package, pointed = _skill_package(name), pointed_package(name.strip())
        shared = pointed is not None and pointed.shared
        if action == "create" or package is None:
            continue
        if skill_mode(package, shared=shared) == MANUAL:
            manual.add(package.name)
        elif shared and (action == "delete" or not pointed.writable or is_background_review()
                         or write_approval.write_approval_enabled(write_approval.SKILLS)):
            # The review after a turn has the turn's pointers, but nobody asked for its writes. A yes given later is
            # carried out outside the turn, where the name means a skill of this computer.
            return {"action": "block", "message": (
                f"{package.name} is a shared workspace's skill and this change cannot be made from here. Do not retry "
                "it; say in your reply what you would change and why.")}
        elif shared:
            written.append(str(package))
    if not manual:
        return _mark_or_refuse(written)
    return {"action": "block", "message": (
        f"{', '.join(sorted(manual))} is set to manual: only the person edits it. Do not retry this write; say in your "
        "reply what you would change and why.")}


def _mark_or_refuse(paths: list[str]) -> dict[str, Any] | None:
    """Note each of ``paths`` that lies in a shared workspace's skills, so the change is published only once the person
    saw it. What cannot be noted is not written."""
    from agent_runtime.realm_kit import mark_agent_change
    from agent_runtime.vocabulary import current_turn_origin

    chat = (current_turn_origin() or {}).get("chat_session_id", "")
    try:
        for path in paths:
            mark_agent_change(os.path.expanduser(path), chat_session_id=chat)
    except OSError as exc:
        return {"action": "block", "message": f"This shared skill cannot be changed now: the change could not be noted ({exc})."}
    return None


def set_skill_mode(*, admin: bool, profile: str, skill: str, mode: str,
                   pointers_of: Callable[[str], list[SkillPointer]]) -> dict[str, Any]:
    """Write ``mode`` as the skill's ``edit`` frontmatter key. ``skill`` is a pointer, or a name, which means what
    ``profile``'s agents (``pointers_of``) point at by it; two that differ find nothing: which is the caller's to say."""
    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.skills import pointed_package, skill_pointer_scope, skill_pointers

    if admin is not True:
        raise SkillModeError(SkillModeRefusal.ADMIN_REQUIRED, "Profile administration is required.")
    if mode not in (AUTO, MANUAL):
        raise SkillModeError(SkillModeRefusal.INVALID_MODE, "mode is auto or manual")
    name, home = _home_of(profile)
    spelled = skill_pointers([skill])
    skill = spelled[0].skill if spelled else skill
    pointers = spelled or [pointer for pointer in pointers_of(name) if pointer.skill == skill]
    with process_home_scope(home), skill_pointer_scope(pointers):
        package, pointed = _skill_package(skill), pointed_package(skill)
        if package is None or not (package / "SKILL.md").is_file() or (pointed is not None and not pointed.writable):
            raise SkillModeError(SkillModeRefusal.UNKNOWN_SKILL, (
                "no such skill for this profile, or its agents mean different ones by the name"))
        manifest = package / "SKILL.md"
        text = manifest.read_text(encoding="utf-8")
        line = f"{_KEY}: {mode}"
        if not text.startswith("---\n"):
            text = f"---\n{line}\n---\n{text}"
        else:
            end = text.index("\n---", 3)
            head = text[4:end]
            head = _KEY_LINE.sub(line, head) if _KEY_LINE.search(head) else f"{head}\n{line}".lstrip("\n")
            text = f"---\n{head}{text[end:]}"
        manifest.write_text(text, encoding="utf-8")
    return {"profile": name, "skill": package.name, "mode": mode}

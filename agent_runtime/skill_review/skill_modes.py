"""Each skill's edit mode: ``auto`` (an agent turn or the background review may change it) or ``manual`` (only the
person edits it; an agent's ``skill_manage`` write to it is refused).

The mode is the ``edit`` key of the skill's ``SKILL.md`` frontmatter, so a shared skill carries one setting and realm
sync carries it with the skill. A skill with no key reads ``manual`` unless upstream's usage record marks it
agent-created (``tools.skill_usage.is_curator_managed``: ``created_by: agent``), which reads ``auto``. The eternia-harness
plugin's ``pre_tool_call`` hook asks :func:`agent_skill_write_refusal`; ``runtime.skills.mode.set`` writes the key.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agent_runtime.skill_review.review_words import SkillModeError, SkillModeRefusal, _home_of, write_targets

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
        return skill_manage_target(name.strip())
    except Exception:  # an unresolvable name is no existing skill; skill_manage reports it
        return None


def skill_mode(package: Path) -> str:
    """The mode of the skill at ``package``: its ``edit`` key, else ``auto`` only when it is agent-created."""
    from agent_runtime.skills import cached_skill_frontmatter
    from tools.skill_usage import is_curator_managed

    mode = cached_skill_frontmatter(package / "SKILL.md").get(_KEY)
    if mode in (AUTO, MANUAL):
        return mode
    return AUTO if is_curator_managed(package.name) else MANUAL


def agent_skill_write_refusal(tool_name: Any, args: Any) -> dict[str, Any] | None:
    """A ``pre_tool_call`` block for a ``skill_manage`` write to a manual skill, else None (a create is never refused)."""
    if tool_name != "skill_manage" or not isinstance(args, dict):
        return None
    manual = sorted({package.name for action, name in write_targets(args) if action != "create"
                     for package in [_skill_package(name)] if package is not None and skill_mode(package) == MANUAL})
    if not manual:
        return None
    return {"action": "block", "message": (
        f"{', '.join(manual)} is set to manual: only the person edits it. Do not retry this write; say in your "
        "reply what you would change and why.")}


def set_skill_mode(*, admin: bool, profile: str, skill: str, mode: str) -> dict[str, Any]:
    """Write ``mode`` as the skill's ``edit`` frontmatter key, resolving the skill as ``profile``'s turns do."""
    from agent_runtime.install_roots import process_home_scope

    if admin is not True:
        raise SkillModeError(SkillModeRefusal.ADMIN_REQUIRED, "Profile administration is required.")
    if mode not in (AUTO, MANUAL):
        raise SkillModeError(SkillModeRefusal.INVALID_MODE, "mode is auto or manual")
    name, home = _home_of(profile)
    with process_home_scope(home):
        package = _skill_package(skill)
        if package is None or not (package / "SKILL.md").is_file():
            raise SkillModeError(SkillModeRefusal.UNKNOWN_SKILL, "no such skill for this profile")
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

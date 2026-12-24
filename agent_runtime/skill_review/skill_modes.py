"""Each skill's edit mode: ``auto`` (an agent turn or the background review may change it) or ``manual`` (only the
person edits it; an agent's ``skill_manage``, ``write_file`` or ``patch`` write to it is refused; a command run in the
terminal is not looked at).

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
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from agent_runtime.skill_review.review_words import SkillModeError, SkillModeRefusal, _home_of, write_targets
from agent_runtime.vocabulary import SkillPointer

__layer__ = "lanes"
__all__ = ["AUTO", "MANUAL", "agent_skill_write_refusal", "note_agent_skill_write", "on_post_tool_call", "set_skill_mode", "skill_mode"]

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


def _skill_folders() -> tuple[list[Path], list[Path]]:
    """The folders whose packages are skills: those this agent reads, and the other profiles' own."""
    from agent_runtime.install_roots import get_shared_skills_dir
    from agent_runtime.namespace_admin import namespace_roots
    from agent_runtime.skills import skill_search_roots

    others = [folder for root in namespace_roots() for folder in (root / "skills", *root.glob("profiles/*/skills"))]
    return [*skill_search_roots(), get_shared_skills_dir()], others


def _manual_skills_of(paths: list[str], task_id: str) -> set[str]:
    """The manual skills that hold a file of ``paths``, as the file tools resolve them: as spelled and through links."""
    from agent_runtime.realm_kit import skill_place
    from agent_runtime.upstream_doors import file_tool_path_for_task

    manual: set[str] = set()
    folders: tuple[list[Path], list[Path]] | None = None
    for path in paths:
        try:
            host = file_tool_path_for_task(path.strip(), task_id or "default")
        except (OSError, ValueError):
            host = Path(os.path.abspath(os.path.expanduser(path.strip())))
        if not isinstance(host, Path):  # a container or remote task writes another filesystem
            continue
        for spelled in dict.fromkeys((Path(os.path.abspath(os.path.expanduser(path.strip()))), host, host.resolve())):
            for package in spelled.parents:
                if not (package / "SKILL.md").is_file():
                    continue
                folders = folders or _skill_folders()
                own, others = folders
                shared = skill_place(package) is not None
                read = _lies_in(package, own)
                # MUTATION: leave out ``others`` and an agent changes another profile's manual skill.
                if (shared or read or _lies_in(package, others)) and (
                        skill_mode(package, shared=shared or not read) == MANUAL):
                    manual.add(package.name)
    return manual


def _lies_in(package: Path, folders: list[Path]) -> bool:
    return any(folder.exists() and any(parent.exists() and parent.samefile(folder) for parent in package.parents)
               for folder in folders)


def _manual_refusal(manual: set[str]) -> dict[str, Any]:
    return {"action": "block", "message": (
        f"{', '.join(sorted(manual))} is set to manual: only the person edits it. Do not retry this write; say in your "
        "reply what you would change and why.")}


def agent_skill_write_refusal(tool_name: Any, args: Any, task_id: str = "") -> dict[str, Any] | None:
    """A ``pre_tool_call`` block for an agent's write to a manual skill, else None (a create is never refused)."""
    if tool_name in ("write_file", "patch"):
        written = _written_paths(tool_name, args)
        manual = _manual_skills_of(written, task_id)
        return _manual_refusal(manual) if manual else _mark_or_refuse(written)
    if tool_name != "skill_manage" or not isinstance(args, dict):
        return None
    from agent_runtime.skills import pointed_package
    from approval import write_approval
    from tools.skill_provenance import is_background_review

    manual: set[str] = set()
    written: list[str] = []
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
    return _manual_refusal(manual)


def _mark_or_refuse(paths: list[str]) -> dict[str, Any] | None:
    """Note each of ``paths`` that lies in a shared workspace's skills, so the question before it is published can say
    which agent it was."""
    from agent_runtime.realm_kit import mark_agent_change
    from agent_runtime.vocabulary import current_turn_origin

    chat = (current_turn_origin() or {}).get("chat_session_id", "")
    try:
        for path in paths:
            mark_agent_change(os.path.expanduser(path), chat_session_id=chat)
    except OSError as exc:
        return {"action": "block", "message": f"This shared skill cannot be changed now: the change could not be noted ({exc})."}
    return None


def _written_paths(tool_name: Any, args: Any) -> list[str]:
    """What a ``write_file``, ``patch`` or ``skill_manage`` call writes: files, or the packages the agent means."""
    if not isinstance(args, dict):
        return []
    if tool_name in ("write_file", "patch"):
        from agent_runtime.namespace_admin import namespace_config_guard

        return namespace_config_guard.write_paths(tool_name, args)
    if tool_name != "skill_manage":
        return []
    return [str(package) for _action, name in write_targets(args) if (package := _skill_package(name)) is not None]


def on_post_tool_call(tool_name: Any = None, args: Any = None, **context: Any) -> None:
    """``post_tool_call``: what the call wrote to a shared skill is noted, and its time joins the turn's timings."""
    from agent_runtime.skill_review import review_prompts

    note_agent_skill_write(tool_name, args)
    review_prompts.on_post_tool_call(tool_name, args, **context)


def note_agent_skill_write(tool_name: Any, args: Any) -> None:
    """A shared workspace's skill holds what this agent wrote, until somebody changes it again."""
    from agent_runtime.realm_git import skill_folder_content
    from agent_runtime.realm_kit import note_agent_wrote, skill_place

    for written in _written_paths(tool_name, args):
        path = Path(os.path.expanduser(written))
        package = next((folder for folder in (path, *path.parents) if (folder / "SKILL.md").is_file()), None)
        if package is not None and (place := skill_place(package)) is not None:
            note_agent_wrote(path, place[1], skill_folder_content(package))


@contextmanager
def _the_persons_line(package: Path) -> Iterator[None]:
    """The person changes one line of a shared workspace's skill in here (``realm_kit.note_person_adjusted``)."""
    from agent_runtime.realm_git import skill_folder_content, sync_git
    from agent_runtime.realm_kit import RealmSyncError, note_person_adjusted, skill_place

    if (place := skill_place(package)) is None:
        yield
        return
    package = package.resolve()
    repo = next(folder for folder in package.parents if (folder / ".git").exists())
    try:
        unchanged = not sync_git(repo).changed([package.relative_to(repo).as_posix()], untracked_all=True)
    except RealmSyncError:  # git does not say, so nothing says it is the person's
        unchanged = False
    before = skill_folder_content(package)
    yield
    note_person_adjusted(*place, before, skill_folder_content(package), unchanged=unchanged)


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
        with _the_persons_line(package):
            manifest.write_text(text, encoding="utf-8")
    return {"profile": name, "skill": package.name, "mode": mode}

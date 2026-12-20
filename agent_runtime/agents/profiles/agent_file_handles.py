"""Which files an agent wrote this engine names to a device driving it: diffs and context files.

Row ``RT-FU-A-DEVICE-DRIVING-THIS-ENGINE-OPENS-THE-DIFFS-AND-CONTEXT-FILES-ITS-AGENT-WROTE``
(Eternia ``MC-PHONE-FILES-FILES-AN-AGENT-WROTE-OPEN-THROUGH-ITS-ENGINE``). A chat's trace names a
patch call's diff by its absolute path (``patch_diff_artifacts``), and its prompt-context frame
names the context files the turn loaded by absolute path (``prompt_observability.context_files``).
A device driving this engine from elsewhere holds those paths and cannot open them. This module
ENUMERATES the two kinds, ``media_handles.scope.build_media_scope`` mints a content handle for each,
and ``runtime.media.get`` serves bytes by handle only — the media lane's shape, one handle table.

What is enumerated, and nothing else:

* **diffs** — the live ``patch_diffs_dir()`` files named the way
  ``patch_diff_artifacts`` names them (``<stamp>_<hash>.diff``). That directory is written by one
  writer, the trace boundary, and every file in it is a diff some trace row names; an archived
  diff is no longer at the path its trace row holds, so it is not offered. Each is already capped
  at 256 KiB when written.
* **context files** — the paths the newest prompt-context frames list as loaded, whose FILE NAME
  is in :data:`SERVED_CONTEXT_FILE_NAMES` (SOUL, the instruction file, the skills snapshot). The
  name is read off the path, never off the row's own label, so a row cannot relabel a file into
  scope. ``config.yaml`` gets no handle at all (it is not in that set): it can hold
  inline secrets, and it is never served, whole or redacted (owner 2026-11-22); its safe fields
  reach a device as the agent detail's ``settings`` block (``agent_settings_summary``). The memory files (``MEMORY.md``, ``USER.md``) are not offered either: the
  row names SOUL, instruction files and the skills snapshot only.

The caller never sends a path: what it names is a handle, looked up in this derived set.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Callable, Sequence

from agent_runtime.chat_turn import live_patch_diffs

__layer__ = "stores"

__all__ = [
    "AGENT_FILE_KIND_CONTEXT_FILE",
    "AGENT_FILE_KIND_DIFF",
    "AgentFile",
    "REASON_CONTEXT_FILE_IS_SYMLINK",
    "REASON_CONTEXT_FILE_NOT_WRITABLE",
    "REASON_CONTEXT_FILE_TEXT_INVALID",
    "REASON_CONTEXT_FILE_WRITE_FAILED",
    "SERVED_CONTEXT_FILE_NAMES",
    "WRITABLE_CONTEXT_FILE_NAMES",
    "agent_written_files",
    "context_file_writable",
]

AGENT_FILE_KIND_DIFF = "diff"
AGENT_FILE_KIND_CONTEXT_FILE = "context_file"

#: The context files a driving device may open (by file name), each with the media type served.
#: ``config.yaml`` is deliberately absent: it is never served (owner 2026-11-22).
SERVED_CONTEXT_FILE_NAMES: dict[str, str] = {
    "SOUL.md": "text/markdown",
    "AGENTS.md": "text/markdown",
    ".skills_prompt_snapshot.json": "application/json",
}

#: The served context files a PERSON may save back from another device, by file name — ONE owner of
#: that set (RT-FU-A-CONTEXT-FILE-OPENED-FROM-ANOTHER-DEVICE-IS-SAVED-BACK-THROUGH-THIS-ENGINE-BY-HANDLE,
#: review w1122d.2): SOUL.md and AGENTS.md, as the owner RULED 2026-11-22. Narrower than the served
#: map: ``.skills_prompt_snapshot.json`` is a generated file no person edits, and ``config.yaml`` is
#: never served at all.
WRITABLE_CONTEXT_FILE_NAMES: tuple[str, ...] = ("SOUL.md", "AGENTS.md")


def context_file_writable(kind: str, reference: str) -> bool:
    """May a person save this served row back from another device? ONE owner of the answer.

    A local ``context_file`` row whose FILE NAME (read off the path, never a label) is in
    :data:`WRITABLE_CONTEXT_FILE_NAMES`. Read by ``runtime.media.context_file.write``'s refusal and by
    ``runtime.media.index``'s per-row ``writable`` (row
    RT-FU-THE-FILE-LIST-SAYS-WHICH-CONTEXT-FILES-THE-CALLER-CAN-SAVE-BACK), so the list never offers
    a save the write refuses. Caller authority is checked separately for each resource.
    """

    # MUTATION: drop the file-name leg and test_serve_rpc_media's console index marks the skills
    # snapshot writable, and test_serve_rpc_context_file_write's skills-snapshot test saves it.
    return kind == AGENT_FILE_KIND_CONTEXT_FILE and Path(reference).name in WRITABLE_CONTEXT_FILE_NAMES


#: The handle names a served file outside :data:`WRITABLE_CONTEXT_FILE_NAMES` (a diff, a picture,
#: the skills snapshot).
REASON_CONTEXT_FILE_NOT_WRITABLE = "context_file_not_writable"
#: The served path is a symlink; a save would land on whatever it points at, so it is refused.
REASON_CONTEXT_FILE_IS_SYMLINK = "context_file_symlink"
#: The new text was not a string.
REASON_CONTEXT_FILE_TEXT_INVALID = "text_invalid"
#: The atomic write itself failed (permissions, a full disk); the file is unchanged.
REASON_CONTEXT_FILE_WRITE_FAILED = "context_file_write_failed"

DIFF_MEDIA_TYPE = "text/x-diff"


@dataclass(frozen=True, slots=True)
class AgentFile:
    kind: str
    reference: str
    media_type: str
    writable: bool = False


def _context_file(frame: dict, row: dict, reader, project_roots) -> AgentFile | None:
    """Chat provenance authorizes the evidence. A project file also requires live root access."""
    reference = row.get("path")
    if row.get("included") is not True or not isinstance(reference, str):
        return None
    path = Path(reference)
    media_type = SERVED_CONTEXT_FILE_NAMES.get(path.name)
    if not media_type or not path.is_absolute():
        return None
    try:
        if not path.is_file() or path.resolve(strict=True) != path or path.is_symlink():
            return None
    except (OSError, ValueError, RuntimeError):
        return None
    writable = reader.unbounded
    if not reader.unbounded and (path.name == "AGENTS.md" or row.get("kind") == "workspace_context"):
        instance = frame.get("persona_instance_id")
        if not isinstance(instance, str) or not any(
            path.is_relative_to(root) for root in project_roots(instance, False)
        ):
            return None
        writable = any(path.is_relative_to(root) for root in project_roots(instance, True))
    elif not reader.unbounded:
        from agent_runtime.agents.profiles.profile_context import profile_home_for_token

        profile = frame.get("profile")
        home = profile_home_for_token(profile) if isinstance(profile, str) else None
        if home is None or path.parent != home:
            return None
    # A chat can show its loaded profile context. Only profile administration can change it.
    return AgentFile(AGENT_FILE_KIND_CONTEXT_FILE, reference, media_type,
                     writable and context_file_writable(AGENT_FILE_KIND_CONTEXT_FILE, reference))


def agent_written_files(*, limit: int, reader, project_roots: Callable[..., tuple[str, ...]],
                        context_frames: Sequence[Any] = ()) -> list[AgentFile]:
    """Enumerate admitted references, never deduplicating on their bytes. ``project_roots`` is an agent's project
    roots as its tree serves them (``agent_tree.context_project_roots``, ``(instance, reader, *, write)``), handed in
    by the caller."""

    # One membership check per instance and action in this enumeration only.
    @cache
    def roots(instance: str, write: bool):
        return project_roots(instance, reader, write=write)

    files: list[AgentFile] = []
    for path, session in live_patch_diffs():
        if reader.admits(session):
            files.append(AgentFile(AGENT_FILE_KIND_DIFF, str(path), DIFF_MEDIA_TYPE))
            if len(files) >= limit:
                return files
    seen: set[str] = set()
    for frame in context_frames:
        if not isinstance(frame, dict) or not reader.admits(frame.get("session_id")):
            continue
        rows = frame.get("context_files")
        for row in rows if isinstance(rows, list) else ():
            item = _context_file(frame, row, reader, roots) if isinstance(row, dict) else None
            if item is None or item.reference in seen:
                continue
            seen.add(item.reference)
            files.append(item)
            if len(files) >= limit:
                return files
    return files

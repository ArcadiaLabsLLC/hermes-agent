"""Saving a person's edit to a context file back through the handle a device read it at."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from .grammar import MAX_FETCH_BYTES, REASON_ARTIFACT_TOO_LARGE, REASON_UNKNOWN_HANDLE, handle_for_bytes
from .scope import build_media_scope

__layer__ = "stores"

__all__ = ["ContextFileRefusal", "ContextFileSaved", "save_context_file"]


@dataclass(frozen=True, slots=True)
class ContextFileSaved:
    """The saved file's new handle (the device's next save is not stale), the one it replaced, its size."""

    handle: str
    previous_handle: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class ContextFileRefusal:
    """Why nothing was written: the reason a client branches on, a sentence, and any detail."""

    reason: str
    message: str
    detail: dict[str, Any] | None = None


def save_context_file(
    handle: str, text: str, *, context_frames: Sequence[Any]
) -> ContextFileSaved | ContextFileRefusal:
    """Write ``text`` as the whole of the SOUL.md or AGENTS.md this engine serves at ``handle``.

    **The stale check is the resolve.** A handle is the digest of the bytes the device read, and a
    FRESH ``build_media_scope(agent_files=True)`` no longer resolves it once the file changed, so a
    stale copy is refused ``unknown_handle``. (A write landing between this resolve and the rename
    is not caught; edge case, documented.)

    **What is written.** Only a ``context_file`` row whose name ``agent_file_handles`` calls
    writable: the skills snapshot, a diff and a picture are refused, and ``config.yaml`` never has a
    handle. The path is the one the fresh scope resolved, never one from the wire; a symlink is
    refused; the write is upstream's ``utils.atomic_write_text`` with ``preserve_mode``, as its own
    SOUL editor writes.
    """

    from agent_runtime.agents import agent_file_handles

    size = len(text.encode("utf-8", "surrogatepass"))
    if size > MAX_FETCH_BYTES:
        return ContextFileRefusal(REASON_ARTIFACT_TOO_LARGE, "the text is over the cap",
                                  {"cap_bytes": MAX_FETCH_BYTES, "size_bytes": size})
    # MUTATION: resolve against a scope built once and cached, and the stale-handle test saves.
    artifact = build_media_scope(agent_files=True, context_frames=context_frames).artifacts.get(handle.strip())
    if artifact is None:
        return ContextFileRefusal(REASON_UNKNOWN_HANDLE,
                                  "no file this engine serves is at that handle (it changed since it was read)")
    # The one predicate the index's ``writable`` reads too.
    # MUTATION: drop this check and the skills-snapshot test saves the snapshot.
    if not agent_file_handles.context_file_writable(artifact.kind, artifact.reference):
        return ContextFileRefusal(agent_file_handles.REASON_CONTEXT_FILE_NOT_WRITABLE,
                                  "only SOUL.md and AGENTS.md are saved from another device")
    # MUTATION: drop the symlink check and the symlink test writes through the link.
    if Path(artifact.reference).is_symlink() or artifact.path.is_symlink():
        return ContextFileRefusal(agent_file_handles.REASON_CONTEXT_FILE_IS_SYMLINK, "the context file is a symlink")

    from utils import atomic_write_text

    try:
        atomic_write_text(artifact.path, text, preserve_mode=True)
        # Read back, not re-hashed from ``text``: a text-mode write may translate newlines.
        saved = artifact.path.read_bytes()
    except (OSError, ValueError) as exc:
        return ContextFileRefusal(agent_file_handles.REASON_CONTEXT_FILE_WRITE_FAILED,
                                  f"the save failed ({type(exc).__name__})")
    return ContextFileSaved(handle_for_bytes(saved), artifact.handle, len(saved))

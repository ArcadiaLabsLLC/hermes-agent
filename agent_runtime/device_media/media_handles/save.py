"""Saving a person's edit to a context file back through the handle a device read it at."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from agent_runtime.chat_media import (
    MAX_FETCH_BYTES,
    REASON_ARTIFACT_TOO_LARGE,
    REASON_UNKNOWN_HANDLE,
    handle_for_bytes,
)
from .scope import _fold_agent_files

__layer__ = "stores"

__all__ = ["ContextFileRefusal", "ContextFileSaved", "save_context_file"]


@dataclass(frozen=True, slots=True)
class ContextFileSaved:
    """The saved file's new handle (the device's next save is not stale), the one it replaced, its size."""

    handle: str
    previous_handle: str
    size_bytes: int
    identity: dict | None = None


@dataclass(frozen=True, slots=True)
class ContextFileRefusal:
    """Why nothing was written: the reason a client branches on, a sentence, and any detail."""

    reason: str
    message: str
    detail: dict[str, Any] | None = None


def save_context_file(handle: str, text: str, *, resource_id: Any, reader,
                      context_frames: Callable[[], Sequence[Any]], authorize: Callable, params: dict,
                      authority=None) -> ContextFileSaved | ContextFileRefusal:
    """Resolve under the resource lock. A digest is a revision, never a write address."""
    from agent_runtime.agent_views import agent_file_handles as files
    from agent_runtime.store import agent_record_write_lock
    from utils import atomic_write_bytes
    from .scope import MAX_SCOPE_ARTIFACTS

    unknown = ContextFileRefusal(REASON_UNKNOWN_HANDLE, "The resource or revision is unavailable.")
    if not isinstance(resource_id, str) or len(resource_id) != 64 or not all(
        ch in "0123456789abcdef" for ch in resource_id
    ):
        return unknown
    try:
        body = text.encode("utf-8")
    except UnicodeError:
        return ContextFileRefusal(files.REASON_CONTEXT_FILE_TEXT_INVALID, "Invalid text.")
    if len(body) > MAX_FETCH_BYTES:
        return ContextFileRefusal(REASON_ARTIFACT_TOO_LARGE, "The text exceeds the cap.",
                                  {"cap_bytes": MAX_FETCH_BYTES, "size_bytes": len(body)})
    # Bound the lock-file namespace even for invented ids. Equal resources
    # always serialize, while unrelated files can normally proceed in parallel.
    with agent_record_write_lock("context_files", resource_id[:2]):
        resources, _ = _fold_agent_files(MAX_SCOPE_ARTIFACTS, context_frames(), reader)
        artifact = resources.get(resource_id)
        if artifact is None or not artifact.fetchable:
            return unknown
        replay = artifact.handle != handle.strip()
        if replay and ("review" not in params or artifact.handle != handle_for_bytes(body)):
            return unknown
        if not artifact.writable:
            return ContextFileRefusal(files.REASON_CONTEXT_FILE_NOT_WRITABLE, "This file is read only.")
        path = Path(artifact.reference)
        try:
            if path.is_symlink() or path.resolve(strict=True) != artifact.path:
                return ContextFileRefusal(files.REASON_CONTEXT_FILE_IS_SYMLINK, "The context file is a symlink.")
            with path.open("rb") as stream:
                current = stream.read(MAX_FETCH_BYTES + 1)
            if len(current) > MAX_FETCH_BYTES or handle_for_bytes(current) != artifact.handle:
                return unknown
            # Keep the real-path and revision proof live until the admitted write.
            identity = authorize(artifact.path, {**params, "handle": handle, "resource_id": resource_id, "text": text},
                                 authority=authority, replay=replay, commit=lambda: atomic_write_bytes(path, body))
        except (OSError, ValueError, RuntimeError) as exc:
            return ContextFileRefusal(files.REASON_CONTEXT_FILE_WRITE_FAILED, f"The save failed ({type(exc).__name__}).")
    return ContextFileSaved(handle_for_bytes(body), handle.strip(), len(body), identity)

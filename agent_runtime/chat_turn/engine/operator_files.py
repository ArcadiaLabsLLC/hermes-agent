"""A person's stored files: the store root's ``operator_files/<sha256>.<ext>``, each with a ``<sha256>.name.json`` sidecar
carrying the name it is shown under. The chats from before the session owner name them by ``FILE:<path>`` lines.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from agent_runtime.chats import ConversationRefusal
from agent_runtime.chat_media import FILE_DECLARATION_PREFIX, OPERATOR_FILE_EXTENSIONS, OPERATOR_FILES_DIRNAME
from agent_runtime.chats import (
    MAX_FILE_COUNT,
)

__layer__ = "lanes"

#: The dirname, the line prefix and the extension table are owned by ``media_handles`` (the
#: stores layer that admits a ``FILE:`` line into ``runtime.media.get``'s derived scope).
FILES_DIRNAME = OPERATOR_FILES_DIRNAME
FILE_LINE_PREFIX = FILE_DECLARATION_PREFIX
#: The name sidecar beside each stored file. NOT ``<sha256>.json``: a stored ``application/json``
#: file IS ``<sha256>.json``, and the two would be one path.
SIDECAR_SUFFIX = ".name.json"
#: media type -> stored extension. ``text/*`` is the family row: every admitted text subtype
#: without its own row stores as ``.txt`` — a ``.bin`` would be refused by ``read_file``'s
#: binary-extension check, and every admitted type has a row, so no ``.bin`` exists.
STORED_EXTENSIONS: dict[str, str] = OPERATOR_FILE_EXTENSIONS
_REF_RE = re.compile(r"^sha256:([0-9a-f]{64})(\.[a-z]+)$")
REASON_FILE_OVERSIZE = ConversationRefusal.FILE_OVERSIZE.value
REASON_FILE_INVALID = ConversationRefusal.FILE_INVALID.value


class OperatorFilesInvalid(ValueError):
    """A refusable file part. ``reason`` is one of the native lane's three file refusals."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


@dataclass(frozen=True)
class ResolvedFile:
    path: Path
    name: str
    media_type: str
    size_bytes: int


def files_dir(store_root: Path | None = None) -> Path:
    if store_root is None:
        from agent_runtime.install_roots import roots

        store_root = roots.store_root()
    return Path(store_root) / FILES_DIRNAME


def resolve_refs(refs: Iterable[str] | None, *, store_root: Path | None = None) -> list[ResolvedFile]:
    """``--file`` references -> stored files. A malformed or dangling reference is ``file_invalid``."""
    resolved: list[ResolvedFile] = []
    for ref in refs or ():
        match = _REF_RE.match(str(ref or ""))
        if match is None or match.group(2) not in STORED_EXTENSIONS.values():
            raise OperatorFilesInvalid(REASON_FILE_INVALID, f"file reference {str(ref)[:80]!r} is malformed")
        directory = files_dir(store_root)
        path = directory / f"{match.group(1)}{match.group(2)}"
        sidecar = _read_sidecar(directory / f"{match.group(1)}{SIDECAR_SUFFIX}")
        if not path.is_file() or sidecar is None:
            raise OperatorFilesInvalid(REASON_FILE_INVALID, f"file {match.group(1)[:12]} is not stored on this install")
        resolved.append(ResolvedFile(path=path, **sidecar))
    if len(resolved) > MAX_FILE_COUNT:
        raise OperatorFilesInvalid(REASON_FILE_OVERSIZE, f"at most {MAX_FILE_COUNT} files per send")
    return resolved


def _read_sidecar(path: Path) -> dict | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(raw, dict) and isinstance(raw.get("name"), str) and isinstance(raw.get("media_type"), str)
            and type(raw.get("size_bytes")) is int):
        return None
    return {"name": raw["name"], "media_type": raw["media_type"], "size_bytes": raw["size_bytes"]}


def file_lines(resolved: Iterable[ResolvedFile]) -> str:
    """One ``FILE:<path>`` line per staged file."""
    return "\n".join(f"{FILE_LINE_PREFIX}{item.path}" for item in resolved)


"""Which lines of a message body declare a file: ``MEDIA:`` images and the operator's ``FILE:`` uploads."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import path_here, roots

from .grammar import (
    ABSOLUTE_PATH_RE,
    FILE_DECLARATION_PREFIX,
    IMAGE_EXTENSIONS,
    MEDIA_DECLARATION_PREFIX,
    OPERATOR_FILE_TYPES,
    OPERATOR_FILES_DIRNAME,
    extension,
)

__layer__ = "stores"

__all__ = ["DECLARATION_ADMITS", "media_declarations", "parse_media_declaration"]


def parse_media_declaration(line: str) -> str | None:
    """The payload of one ``MEDIA:`` DECLARATION line, or ``None``.

    Mirrors the launcher's ``parseDeclaredMediaLine`` rather than re-deciding the
    grammar, because a producer and a consumer that disagree about what a
    declaration is are a picture that renders on one machine and not the other:
    the whole line must be the declaration, a whole-line backtick wrap
    un-declares it, and trailing sentence punctuation is tolerated.

    Then two things the launcher does not have to check and this must. The path
    must be ABSOLUTE (see :data:`ABSOLUTE_PATH_RE`) and its extension must be in
    :data:`IMAGE_EXTENSIONS`. Those two together are what keeps the prose out —
    the runtime's own prompt and half the skill docs contain the literal string
    ``MEDIA:<absolute path>``, and it is neither absolute nor an image, so it
    never becomes a handle.
    """

    stripped = line.strip()
    if stripped.startswith("`") and stripped.endswith("`") and len(stripped) > 1:
        stripped = stripped[1:-1].strip()
    prefix = next((p for p in DECLARATION_ADMITS if stripped.startswith(p)), None)
    if prefix is None:
        return None
    payload = stripped[len(prefix) :].strip()
    payload = payload.strip("`").strip()
    payload = payload.rstrip(".,;").strip()
    if payload.startswith(("'", '"')) and payload.endswith(("'", '"')) and len(payload) > 1:
        payload = payload[1:-1].strip()
    if not payload or not ABSOLUTE_PATH_RE.match(payload):
        return None
    return payload if DECLARATION_ADMITS[prefix](payload) else None


def _is_operator_file(payload: str) -> bool:
    """A ``FILE:`` payload: directly in this install's operator-file store, with a stored extension."""

    if extension(payload) not in OPERATOR_FILE_TYPES:
        return False
    try:
        store = roots.store_root() / OPERATOR_FILES_DIRNAME
    except Exception:  # an unresolvable root admits nothing
        return False
    return os.path.normcase(os.path.abspath(Path(path_here(payload)).parent)) == os.path.normcase(os.path.abspath(store))


#: line prefix -> the rule that admits its payload. One table, two rows.
DECLARATION_ADMITS = {
    MEDIA_DECLARATION_PREFIX: lambda payload: extension(payload) in IMAGE_EXTENSIONS,
    FILE_DECLARATION_PREFIX: _is_operator_file,
}


def media_declarations(text: Any) -> list[str]:
    """Every declared image path in one message body, in order, deduplicated."""

    if not isinstance(text, str) or not any(prefix in text for prefix in DECLARATION_ADMITS):
        return []
    seen: list[str] = []
    for line in text.splitlines():
        payload = parse_media_declaration(line)
        if payload is not None and payload not in seen:
            seen.append(payload)
    return seen

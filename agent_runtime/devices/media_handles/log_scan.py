"""The declarations in one chat live-log mirror file, read from its tail."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from agent_runtime.chat_media import DECLARATION_ADMITS, media_declarations

__layer__ = "stores"

__all__ = ["declarations_in_log"]


def declarations_in_log(log: Path, *, tail_bytes: int) -> Iterable[str]:
    """Declared image paths in one mirror file, reading at most its tail.

    A partial first line after a tail seek is DROPPED rather than repaired: the
    mirror is NDJSON, so a truncated line is not decodable, and a decoder that
    guessed would be inventing a message nobody wrote.
    """

    try:
        with log.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            if size > tail_bytes:
                handle.seek(size - tail_bytes)
                handle.readline()
            else:
                handle.seek(0)
            raw = handle.read()
    except OSError:
        return []

    found: list[str] = []
    for line in raw.split(b"\n"):
        if not any(prefix.encode("utf-8") in line for prefix in DECLARATION_ADMITS):
            continue
        try:
            row = json.loads(line.decode("utf-8", errors="replace"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not isinstance(row, dict):
            continue
        found.extend(media_declarations(row.get("text")))
    return found

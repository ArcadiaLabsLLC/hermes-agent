"""``--request-json``'s value: a path to a JSON file or an inline JSON document, read into one object."""

from __future__ import annotations

import json
from pathlib import Path

__layer__ = "policy"
__all__ = ["load_request_json"]


def load_request_json(raw: str) -> dict:
    """Resolve a ``--request-json`` value to a parsed object.

    Accepts either a path to a JSON file or an inline JSON document. Inline JSON (or a malformed file) that
    fails to parse raises ``json.JSONDecodeError``, which the CLI maps to ``invalid_payload`` (exit 2), never
    the file-not-found ``internal_error`` a bare ``Path(...).read_text()`` produced.
    """
    candidate = (raw or "").strip()
    if candidate[:1] not in {"{", "["}:
        try:
            path = Path(candidate)
            if path.is_file():
                candidate = path.read_text(encoding="utf-8-sig")
        except OSError:
            pass  # not a usable path: parse the literal as JSON
    return json.loads(candidate)

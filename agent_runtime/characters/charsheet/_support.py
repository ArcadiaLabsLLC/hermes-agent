"""The charsheet package's one owner of the time stamp, the atomic JSON writer, the slug
helpers, and its one reach into the install roots for the shared character library.

Sub-100 by statement (ruling 3): it exists to retire duplicate helper copies and
a hidden module-level import, not to hold a flow.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone, UTC
from pathlib import Path

from utils.files import atomic_write_bytes

__layer__ = "models"


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    """Lowercase, hyphenate and strip *name* into one filesystem path segment."""
    slug = _SLUG_RE.sub("-", (name or "").strip().lower()).strip("-")
    return slug or "character"


def safe_segment(value: str) -> str:
    """One bare path segment — a slug/id can never escape its parent directory."""
    return Path(str(value).strip()).name


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def write_json_atomic(path: Path, payload: dict | list) -> None:
    """:func:`utils.files.atomic_write_bytes` of the sorted, indented JSON, mode 0600."""
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    atomic_write_bytes(path, text.encode("utf-8"), mode=0o600)


def shared_characters_dir() -> Path:
    """``agent_runtime.install_roots.profile_home.get_shared_characters_dir``, imported at CALL time.

    The package's ONE reach into the install roots. Ruling Q9's packaging boundary (a plain wheel
    without ``agent_runtime``) is gone: the package lives in ``agent_runtime`` and ships in the one wheel.
    """
    from agent_runtime.install_roots import get_shared_characters_dir

    return get_shared_characters_dir()

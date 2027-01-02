"""A chat's scene: what is around the agent now, as text. It has a part for each writer, and nobody writes another's.

Each part is a fact of its own on the chat (``chat_facts``), under ``scene:<who wrote it>``, so each has its own revision.

* :func:`chat_scene` — the parts a turn and a read go by.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_runtime.chat_settings.chat_facts import stored_config
from agent_runtime.upstream_doors import session_record_row

__layer__ = "stores"
__all__ = ["chat_scene"]

_KEY = "scene:"


def _parts(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    parts = []
    for key, stored in config.items():
        if not key.startswith(_KEY):
            continue
        text, revision = (stored.get("text"), stored.get("revision")) if isinstance(stored, dict) else (None, None)
        if not (text is None or isinstance(text, str)) or type(revision) is not int or revision < 1:
            raise ValueError("stored scene is malformed")
        parts.append({"by": key[len(_KEY):], "text": text, "revision": revision})
    return sorted(parts, key=lambda part: (part["by"] != "you", part["by"]))


def chat_scene(session_db: Any, root_session_id: str) -> list[dict[str, Any]]:
    """``[{"by", "text", "revision"}]`` of chat root *root_session_id*, yours first and then by name; ``[]`` when nobody
    ever wrote one. A cleared part stays with ``text`` ``None``: its writer needs the revision. Raises ``ValueError`` on
    an unreadable record."""

    row = session_record_row(session_db, root_session_id)
    return [] if row is None else _parts(stored_config(row.get("model_config")))

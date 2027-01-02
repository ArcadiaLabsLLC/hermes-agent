"""A chat's scene: what is around the agent now, as text. It has a part for each writer, and nobody writes another's.

Each part is a fact of its own on the chat (``chat_facts``), under ``scene:<who wrote it>``, so each has its own revision.
``by`` is a writer's stable id, never a name to show: ``you`` is the person, any other says its kind first
(``world:mission-control``), so two writers that are called the same never meet in one part. ``narrator:`` is kept for
Hermes itself. Every caller of the account may say any other id: it keeps writers apart and proves nothing.

* :func:`chat_scene` — the parts a turn and a read go by.
* :func:`set_chat_scene` — the one writer.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from agent_runtime.chat_settings.chat_facts import ChatFact, ChatFactRefused, fact_in, set_chat_fact, stored_config
from agent_runtime.upstream_doors import session_record_row
from agent_runtime.vocabulary import ERR_INVALID_PARAMS

__layer__ = "stores"
__all__ = ["chat_scene", "set_chat_scene"]

_KEY, _YOU, _HERMES_OWN = "scene:", "you", "narrator:"
#: The longest scene, all parts together, in characters of the stripped texts: each one sent stays in the chat.
_MAX_CHARS = 2000
#: How many beside you have a part with text, and how many ever had one: a part is never deleted, as its revision must
#: not repeat.
_MAX_OTHERS, _MAX_EVER, _ID_MAX_CHARS = 16, 64, 60
_ID = re.compile(r"[a-z0-9][a-z0-9-]*:[a-z0-9][a-z0-9-]*")


class SceneRefused(ChatFactRefused):
    """A refused text or writer; a refused save is ``chat_facts``' own."""

    wire_codes = {reason: ERR_INVALID_PARAMS for reason in (
        "invalid_params", "scene_empty", "scene_too_long", "scene_writer_refused", "scene_writers_full")}


def _text(stored: Mapping[str, Any]) -> dict[str, Any]:
    text = stored.get("text")
    if text is not None and not isinstance(text, str):
        raise ValueError("stored scene is malformed")
    return {"text": text}


def _part(by: str) -> ChatFact:
    return ChatFact(_KEY + by, "scene", "scene_changed", _text, refused_as="scene")


def _parts(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    writers = sorted((key[len(_KEY):] for key in config if key.startswith(_KEY)), key=lambda by: (by != _YOU, by))
    return [{"by": by, **part} for by in writers if (part := fact_in(_part(by), config)) is not None]


def chat_scene(session_db: Any, root_session_id: str, *,
               record: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """``[{"by", "text", "revision"}]`` of chat root *root_session_id*, yours first and then by id; ``[]`` when nobody
    ever wrote one. A cleared part stays with ``text`` ``None``: its writer needs the revision. Raises ``ValueError`` on
    an unreadable record. ``record``: the root's row where it is in hand (``ChatRecord.root``); nothing is opened then."""

    row = session_record_row(session_db, root_session_id) if record is None else record
    return [] if row is None else _parts(stored_config(row.get("model_config")))


def _checked_text(text: Any) -> str | None:
    if text is None:
        return None
    if not isinstance(text, str) or any(0xD800 <= ord(char) <= 0xDFFF for char in text):
        raise SceneRefused("invalid_params", "text is a string of Unicode scalars, or null to clear.", field="text")
    if not (cleaned := text.strip()):
        raise SceneRefused("scene_empty", "Describe the scene, or send null to clear it.")
    return cleaned


def _checked_writer(by: Any) -> str:
    # MUTATION: skip it and test_a_writer_keeps_to_its_own_part takes a shown name and writes as a narrator.
    if by != _YOU and (not isinstance(by, str) or len(by) > _ID_MAX_CHARS or not _ID.fullmatch(by)):
        raise SceneRefused("scene_writer_refused", f'by is "{_YOU}", or a writer\'s kind and id such as '
                           f'"world:mission-control": small letters, digits and -, at most {_ID_MAX_CHARS} characters.',
                           max_chars=_ID_MAX_CHARS)
    if by.startswith(_HERMES_OWN):
        raise SceneRefused("scene_writer_refused", "A narrator's part is written by Hermes alone.")
    return by


def set_chat_scene(*, session_id: str, by: Any, text: Any, expected_revision: int,
                   client_scope: str | None) -> dict[str, Any]:
    """Set (or, with ``text`` ``None``, clear) the part *by* wrote of chat root *session_id*'s scene when that part's
    revision is still *expected_revision* (``0``: it has none yet). Answers ``{"ok", "session_id", "scene"}``, the scene
    as saved. Raises ``scene_empty``, ``scene_too_long``, ``scene_writer_refused``, ``scene_writers_full`` and what
    ``chat_facts.set_chat_fact`` does (``scene_revision_conflict`` with that part's ``revision``)."""

    by, text, scene = _checked_writer(by), _checked_text(text), []

    def allows(config: Mapping[str, Any]) -> None:
        try:
            scene[:] = _parts(config)
        except ValueError as exc:
            raise ChatFactRefused("scene_unreadable", "This chat's scene is unreadable.") from exc
        others = [part["text"] for part in scene if part["by"] != _YOU]
        if len(others) > _MAX_EVER or sum(said is not None for said in others) > _MAX_OTHERS:
            raise SceneRefused("scene_writers_full", f"At most {_MAX_OTHERS} others can write in one chat's scene beside you.",
                               max_writers=_MAX_OTHERS)
        if text is not None and sum(len(part["text"] or "") for part in scene) > _MAX_CHARS:
            raise SceneRefused("scene_too_long", f"A scene is at most {_MAX_CHARS} characters, all its parts together.",
                               max_chars=_MAX_CHARS)

    set_chat_fact(_part(by), {"text": text}, session_id=session_id, expected_revision=expected_revision,
                  client_scope=client_scope, allows=allows)
    return {"ok": True, "session_id": session_id, "scene": scene}

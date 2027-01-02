"""What a chat begins with: whether it is a story, the agent's opening words and the lore files it starts from.

Said once, before anybody has written in the chat (``runtime.persona.chat.begin``), and never changed after. The facts
are kept on the chat root's ``model_config``: ``begins`` holds the opening and the lore, ``story`` is a fact of its own
because every chat that goes on from this one keeps it (``chats``' ``KEPT_BY_CONTINUATIONS``).

NO READER USES THEM SO FAR: this call keeps the facts and answers them. A story still remembers, and is found, as any
other chat, no opening is put in the chat and no lore is read.
"""

from __future__ import annotations

import json
from typing import Any

from agent_runtime.chat_settings.chat_facts import ChatFactRefused, WritableChat, chat_to_write, stored_config
from agent_runtime.upstream_doors import session_db_execute_write
from agent_runtime.vocabulary import ERR_INVALID_PARAMS

__layer__ = "stores"
__all__ = ["begin_chat", "is_story"]

_BEGINS, _STORY = "begins", "story"
#: They sit on the chat's row, which lists read whole: the longest opening in characters, the most lore files and the
#: longest id of one.
_OPENING_MAX_CHARS, _LORE_MAX, _LORE_ID_MAX_CHARS = 16_000, 32, 200

#: The ``display_kind`` of a user row that upstream itself wrote: a prompt nobody sees (an agent's opening, a wake, a
#: summary), a report (a note, an ended command, a helper's result, a plugin's card), a changed model or personality, and
#: the restart of a turn that was cut off, whose message has a row of its own. Any other kind is a person's words, one
#: nobody here knows included: words sent into a running turn (``steer``), a message the provider refused
#: (``content_refused``).
_A_MACHINES_KINDS = ("hidden", "internal_notification", "process_complete", "async_delegation_complete", "plugin_card",
                     "model_switch", "personality_switch", "auto_continue")

#: Whether a person wrote in chat :id, or sent it a message that waits or runs. Rows an undo took back count too.
#: ``:chat``: a chat begun with /new takes its messages under the id of the first one. Of a message that waits, a client
#: can only say ``hidden``; the other two marks are upstream's own for what no person sent.
_SOMEBODY_WROTE = f"""SELECT 1 FROM messages WHERE session_id=:id AND role='user'
    AND COALESCE(display_kind,'') NOT IN ({",".join(f"'{kind}'" for kind in _A_MACHINES_KINDS)})
  UNION ALL SELECT 1 FROM session_admissions WHERE target_session_id IN (:id,:chat)
    AND status IN ('queued','started','unknown')
    AND COALESCE(json_extract(payload_json,'$.display_v1.kind'),'')<>'hidden'
    AND json_extract(payload_json,'$.local_automation_v1') IS NULL
    AND json_extract(payload_json,'$.native_text_v1.automation') IS NULL
  LIMIT 1"""


#: How a chat names the one it goes on from.
_ORIGINS = ("_compressed_from", "_branched_from", "_reset_from", "_delegate_from")
#: A run beside a chat, by its id: it names no chat it came from.
_BESIDE = ("bg_", "btw_", "preview_")


def is_story(session_db: Any, session_id: str) -> bool:
    """Whether the chat *session_id*, its root or any part of it, is a story, said of itself or by the chat it goes on
    from (a branch, a helper's, ``/new``, a compressed part). Ask the store that holds it: one *session_db* does not
    hold has not begun, so it is none. Raises ``ValueError`` when that cannot be told: its record does not read, the
    chat it goes on from is gone or does not read, or it runs beside a chat (``/bg``) and names none. The caller then
    treats it as a story."""

    from agent_runtime.chats import UNSTAMPED, chat_in

    if (chat := chat_in(session_db, session_id)) is None:
        return False
    found = False
    for row in (chat.root, chat.row):
        config = stored_config(row.get("model_config"))
        story = config.get(_STORY)
        if story is not None and not isinstance(story, bool):
            raise ValueError("whether this chat is a story does not read")
        # MUTATION: leave it out and test_a_chat_that_cannot_say_it_is_a_story_is_never_answered_no reddens.
        if row.get(UNSTAMPED) and not story and (row.get("parent_session_id") or any(map(config.get, _ORIGINS))
                                                 or str(row["id"]).startswith(_BESIDE)):
            raise ValueError("the chat this one goes on from does not say whether it is a story")
        found = found or bool(story)
    return found


class ChatBeginningRefused(ChatFactRefused):
    wire_codes = {"invalid_params": ERR_INVALID_PARAMS}


def _text(value: Any, field: str, most: int) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text or len(text) > most or any(0xD800 <= ord(char) <= 0xDFFF for char in text):
        raise ChatBeginningRefused("invalid_params", f"{field} is text of 1 to {most} characters.", field=field,
                                   max_chars=most)
    return text


def _asked(story: Any, opening: Any, lore: Any) -> dict[str, Any]:
    if story is not None and not isinstance(story, bool):
        raise ChatBeginningRefused("invalid_params", "story is true or false.", field="story")
    if lore is not None and (not isinstance(lore, list) or len(lore) > _LORE_MAX):
        raise ChatBeginningRefused("invalid_params", f"lore is a list of at most {_LORE_MAX} file ids.", field="lore",
                                   max_items=_LORE_MAX)
    return {"story": bool(story), "opening": None if opening is None else _text(opening, "opening", _OPENING_MAX_CHARS),
            "lore": [_text(item, "lore", _LORE_ID_MAX_CHARS) for item in lore or ()]}


def begin_chat(*, session_id: str, story: Any, opening: Any, lore: Any, client_scope: str | None) -> dict[str, Any]:
    """Keep what chat root *session_id* begins with; one left out is none. Answers ``{"ok", "session_id", "begins":
    {"story", "opening", "lore"}}``, the same facts again the same, also once the chat is under way. Raises
    :class:`ChatFactRefused`: ``chat_has_begun`` for other facts, for a chat a person wrote in and for one that goes on
    from a story and is said to be none; ``invalid_params``, and what ``chat_facts.chat_to_write`` raises."""

    asked = _asked(story, opening, lore)
    with chat_to_write(session_id, client_scope, called="beginning", unreadable="chat_begins_unreadable") as chat:
        _keep(chat, asked)
    return {"ok": True, "session_id": session_id, "begins": asked}


def _keep(chat: WritableChat, asked: dict[str, Any]) -> None:
    continues_a_story = bool(chat.config.get(_STORY))  # as read, with what it keeps of the chat it goes on from

    def write(conn: Any) -> None:
        """Look and save in one transaction: a message that arrives meanwhile is before both or after both."""

        row = conn.execute("SELECT model_config, chat_id FROM sessions WHERE id=?", (chat.session_id,)).fetchone()
        if row is None:
            raise ChatFactRefused("not_found", "This chat is no longer saved.")
        config = stored_config(row["model_config"])
        if (begun := config.get(_BEGINS)) is not None:
            # MUTATION: answer whatever was asked and the other facts of test_chat_begin are taken for said.
            if {"story": bool(config.get(_STORY)), **begun} != asked:
                raise ChatFactRefused("chat_has_begun", "This chat has begun with something else.")
            return
        # MUTATION: skip either half and test_chat_begin's written chat, or its chat after a story, takes the facts.
        if (continues_a_story and not asked["story"]) or conn.execute(
                _SOMEBODY_WROTE, {"id": chat.session_id, "chat": row["chat_id"]}).fetchone():
            raise ChatFactRefused("chat_has_begun", "This chat has already begun.")
        config[_BEGINS] = {"opening": asked["opening"], "lore": asked["lore"]}
        if asked["story"]:
            config[_STORY] = True
        conn.execute("UPDATE sessions SET model_config=? WHERE id=?", (json.dumps(config), chat.session_id))

    session_db_execute_write(chat.db, write)

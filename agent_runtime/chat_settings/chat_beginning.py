"""What a chat begins with: whether it is a story, the agent's opening words and the lore files it starts from.

Said once, before anybody has written in the chat (``runtime.persona.chat.begin``), and never changed after. The facts
are kept on the chat root's ``model_config``: ``begins`` holds the opening and the lore, ``story`` is a fact of its own
because every chat that goes on from this one keeps it (``chats``' ``KEPT_BY_CONTINUATIONS``).

The opening is the agent's first message in the chat: a plain one, with no platform id and no tool call, told from one
``hermes send`` left there by the opening kept in ``begins``. A chat that holds nothing else is in no list
(:data:`ONLY_AN_OPENING`) until something more is said there.

A story is read by every turn in it (``turn_run.persona_runtime``: no saved notes), by every search and list of an agent
(``chat_history.agent_recall``: it reads itself alone, and no other chat finds it) and by what would carry it out (a
request to another agent, a shared workspace, ``turn_run.story_turn``). It never is its agent's own chat
(``chat_binding.bind_chat``). NO READER SO FAR uses the lore.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import time
import uuid
from typing import Any

from agent_runtime.chat_settings.chat_facts import ChatFactRefused, WritableChat, chat_to_write, stored_config
from agent_runtime.upstream_doors import session_db_execute_write
from agent_runtime.vocabulary import ERR_INVALID_PARAMS
from session_rules.turns import STEER_MARKER_OPEN

__layer__ = "stores"
__all__ = ["MACHINES_KINDS", "ONLY_AN_OPENING", "begin_chat", "in_a_story", "sends_saved_notes"]

_BEGINS, _STORY = "begins", "story"
#: They sit on the chat's row, which lists read whole: the longest opening in characters, the most lore files and the
#: longest id of one.
_OPENING_MAX_CHARS, _LORE_MAX, _LORE_ID_MAX_CHARS = 16_000, 32, 200

#: The ``display_kind`` of a user row that upstream itself wrote: a prompt nobody sees (an agent's opening, a wake, a
#: summary), a report (a note, an ended command, a helper's result, a plugin's card), a changed model or personality, and
#: the restart of a turn that was cut off, whose message has a row of its own. Any other kind is a person's words, one
#: nobody here knows included: words sent into a running turn (``steer``), a message the provider refused
#: (``content_refused``).
MACHINES_KINDS = ("hidden", "internal_notification", "process_complete", "async_delegation_complete", "plugin_card",
                  "model_switch", "personality_switch", "auto_continue")

_STEER = STEER_MARKER_OPEN.replace("'", "''")
#: A ``messages`` row somebody said. A turn whose notices are muted stores every row ``hidden``, a person's words sent
#: into it too: those keep the mark they were sent with.
_SAID = (f"(COALESCE(display_kind,'') NOT IN ({','.join(repr(kind) for kind in MACHINES_KINDS)}) "
         f"OR (role='user' AND display_kind='hidden' AND substr(content,1,{len(STEER_MARKER_OPEN)})='{_STEER}'))")

#: Whether a person wrote in chat :id, or sent it a message that waits or runs. Rows an undo took back count too.
#: ``:chat``: a chat begun with /new takes its messages under the id of the first one. Of a message that waits, a client
#: can only say ``hidden``; the other two marks are upstream's own for what no person sent.
_SOMEBODY_WROTE = f"""SELECT 1 FROM messages WHERE session_id=:id AND role='user'
    AND {_SAID}
  UNION ALL SELECT 1 FROM session_admissions WHERE target_session_id IN (:id,:chat)
    AND status IN ('queued','started','unknown')
    AND COALESCE(json_extract(payload_json,'$.display_v1.kind'),'')<>'hidden'
    AND json_extract(payload_json,'$.local_automation_v1') IS NULL
    AND json_extract(payload_json,'$.native_text_v1.automation') IS NULL
  LIMIT 1"""


#: What a list asks of a chat's row, ``s``: whether an opening is all that was said in it and no message waits. Anything
#: else said there, a message from ``hermes send`` too, is a second one.
ONLY_AN_OPENING = f"""(json_type(s.model_config,'$.begins.opening') IS 'text'
  AND (SELECT COUNT(*) FROM (SELECT 1 FROM messages WHERE session_id=s.id AND role IN ('user','assistant')
       AND {_SAID} LIMIT 2))<2
  AND NOT EXISTS (SELECT 1 FROM session_admissions WHERE target_session_id IN (s.id,s.chat_id)
       AND status IN ('queued','started','unknown')))"""


def in_a_story(session_id: str | None, *, likely_home: Any = None) -> bool:
    """``chats.is_story`` for a caller that holds no store, whichever store has the chat. One that cannot be told is a
    story here."""

    from agent_runtime.chats import ChatNotFound, open_chat

    if not session_id:
        return False
    try:
        with open_chat(session_id, likely_home=likely_home) as (chat, _):
            return chat.story
    except ChatNotFound as missing:
        return missing.reason != "session_not_found"
    except ValueError:
        # MUTATION: answer False and test_a_story_that_does_not_read_is_treated_as_one reddens.
        return True


def sends_saved_notes(persona: Any, *, story: bool) -> bool:
    """Whether a turn of *persona* is sent its saved notes: asked by the turn, and by the chat's context for what it
    shows."""

    return bool(getattr(persona, "include_profile_memory", False)) and not story


class ChatBeginningRefused(ChatFactRefused):
    wire_codes = {"invalid_params": ERR_INVALID_PARAMS}


def _text(value: Any, field: str, most: int) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text or len(text) > most or any(char == "\0" or 0xD800 <= ord(char) <= 0xDFFF for char in text):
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


#: ``(agent, account, chat)`` -> the agent's newest chat of that account that is no story, but for that chat.
NewestChat = Callable[[str, "str | None", str], "str | None"]


def begin_chat(*, session_id: str, story: Any, opening: Any, lore: Any, client_scope: str | None,
               newest: NewestChat) -> dict[str, Any]:
    """Keep what chat root *session_id* begins with; one left out is none. *newest* (``chat_history.newest_chat``, a feature
    above this one) finds where its agent goes on when this one becomes a story. Answers ``{"ok", "session_id", "begins":
    {"story", "opening", "lore"}}``, the same facts again the same, also once the chat is under way. Raises
    :class:`ChatFactRefused`: ``chat_has_begun`` for other facts, for a chat a person wrote in and for one that goes on
    from a story and is said to be none; ``invalid_params``, and what ``chat_facts.chat_to_write`` raises."""

    asked = _asked(story, opening, lore)
    with chat_to_write(session_id, client_scope, called="beginning", unreadable="chat_begins_unreadable") as chat:
        _keep(chat, asked, _leave_its_agent(chat, newest) if asked["story"] else lambda: None)
    return {"ok": True, "session_id": session_id, "begins": asked}


def _say_first(conn: Any, session_id: str, opening: str) -> None:
    """Put the opening in the chat as the agent's message, in the one write that keeps the facts: both are there or
    neither. Upstream appends in a write of its own; its schema completes a row any writer adds (its place among the
    shown ones, the search index)."""

    # MUTATION: leave it to a write of its own and test_an_opening_is_said_once_or_not_at_all keeps the facts alone.
    conn.execute("INSERT INTO messages (session_id,role,content,timestamp,message_uid) VALUES (?,'assistant',?,?,?)",
                 (session_id, opening, time.time(), uuid.uuid4().hex))
    conn.execute("UPDATE sessions SET message_count=message_count+1 WHERE id=?", (session_id,))


def _leave_its_agent(chat: WritableChat, newest: NewestChat) -> Callable[[], None]:
    """What makes a chat that is about to be a story its agent's own no more: the agent goes back to its newest ordinary chat,
    or to none when it has no other. Schedules, other agents and Work go on in that one."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import bind_chat

    store = PersonaInstanceStore()
    try:
        agent = store.get(chat.instance_id)
    except FileNotFoundError:  # a removed agent's
        return lambda: None
    if agent.default_chat_session_id != chat.session_id:
        return lambda: None
    ordinary = newest(chat.instance_id, chat.owner, chat.session_id)

    def leave() -> None:
        now = agent
        if ordinary:
            now = bind_chat(store, persona_id=agent.persona_id, persona_instance_id=agent.id, session_id=ordinary)
        # MUTATION: leave it out and test_a_story_never_is_its_agents_own_chat's next start goes on in it.
        store.clear_chat_session_binding(now, session_id=chat.session_id, reason="chat_is_a_story")

    return leave


def _keep(chat: WritableChat, asked: dict[str, Any], leave: Callable[[], None]) -> None:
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
        if asked["opening"]:
            _say_first(conn, chat.session_id, asked["opening"])
        # Before the facts stand: a stop in between leaves an ordinary chat its agent has left, never a story that is its own.
        # MUTATION: do it after the write and test_a_stop_while_a_story_begins_leaves_no_agent_in_it reddens.
        leave()

    session_db_execute_write(chat.db, write)

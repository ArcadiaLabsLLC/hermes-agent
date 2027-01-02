"""How much a chat's agent may do, as one choice: read for its owner, set whole, lifted for one reply.

A level is a pair of what two stores keep: the chat's permission mode (``chat_tools.ChatToolPermissionStore``) and its
approval policy (``chat_settings.SessionControlStore``). ``talk`` has its memory tools at most and ``look`` reads and
changes nothing, both whatever the approvals say; ``every``, ``unsure`` and ``never`` have all tools and ask before each
flagged step, when Hermes is unsure, or not at all. A pair that is none of them reads ``custom``, which nobody sets.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.agent_readiness import persona_profile_context
from agent_runtime.chat_history import OperatorConversationRefused, inspection_identity, operator_session_read
from agent_runtime.chat_settings import SessionControlStore, resolved_session_controls
from agent_runtime.chat_tools import (
    ChatToolPermissionStore, PermissionsUnreadable, approval_policy_mode, chat_default_mode)
from agent_runtime.chat_verbs.operator_session_controls import require_idle
from agent_runtime.chat_verbs.operator_session_inspection import inspection_persona
from agent_runtime.chats import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.install_roots import resolve_persona_profile, roots
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.vocabulary import (
    LEVEL_APPROVALS, LEVEL_LOOK, LEVEL_MODES, LEVEL_TALK, PERMISSION_MODE_PROFILE_DEFAULT,
    PERMISSION_MODE_UNBOUNDED, level_name)

__layer__ = "lanes"
__all__ = ["chat_level_facts", "persona_and_binding", "set_chat_level"]

#: The levels that leave the chat's approvals as they are.
_NARROW = (LEVEL_TALK, LEVEL_LOOK)

def persona_and_binding(instance: Any) -> tuple[Any, Any]:
    persona = inspection_persona(instance, load_agent_runtime_config())
    binding = resolve_persona_profile(persona)
    if binding.readiness != "ready":
        raise OperatorConversationRefused("profile_unavailable")
    return persona, binding


def chat_level_facts(params: dict) -> dict:
    """The chat's level, its agent's default, and which levels this install lets a person set."""
    with operator_session_read(params) as (instance, session):
        persona, binding = persona_and_binding(instance)
        with persona_profile_context(binding, runtime_root=roots.store_root()):
            approval = resolved_session_controls(params["session_id"], provider=None, model=None)["approval"]
            unchosen, _source = chat_default_mode(params["session_id"])
            default = level_name(unchosen, approval_policy_mode())
        record = ChatToolPermissionStore().standing(persona_id=persona.id, session_id=params["session_id"])
        chosen = record is not None and record.mode != PERMISSION_MODE_PROFILE_DEFAULT
        managed = approval["source"] == "managed"
        # An approval policy the install does not offer here, or one a bypass overrules, is no level to pick.
        offered = {option["id"] for option in approval["options"]} if approval["writable"] else {approval["mode"]}
        lifted = ChatToolPermissionStore().get(persona_id=persona.id, session_id=params["session_id"])
        return {
            **inspection_identity(params, session.owner),
            "level": level_name(record.mode if chosen else unchosen, approval["mode"]),
            "default_level": default,
            "is_default": not chosen and approval["source"] != "conversation",
            "writable": not managed,
            "locked_by": "managed" if managed else None,
            "levels": [] if managed else [level for level, asks in LEVEL_APPROVALS.items() if asks is None or asks in offered],
            "lifted_replies": (lifted.turns_remaining or 0) if lifted is not None
            and lifted.mode == PERMISSION_MODE_UNBOUNDED else 0,
        }


def set_chat_level(params: dict, *, in_a_discussion: Callable[[str], bool]) -> dict:
    """``level`` sets the chat's level, None back to its agent's default; ``allow_next_reply`` lets the next reply change
    things and leaves the level. Answers the level as it then is. A chat that is replying takes ``look`` and the one reply,
    each for the next message, and no other level until it is done: a reply keeps the tools it began with.
    ``in_a_discussion``: whether a chat is a discussion member's, which no message a person writes reaches as theirs:
    nothing there would use the one reply, so it is refused."""
    lift, level = params.get("allow_next_reply", False), params.get("level")
    if type(lift) is not bool or lift == ("level" in params) or not (level is None or level in LEVEL_APPROVALS):
        raise OperatorConversationRefused("invalid_level")
    # MUTATION: leave ``change`` out and a member who may only pull sets the level of an agent of the realm.
    with operator_session_read(params, change=True):
        pass
    facts = chat_level_facts(params)
    if not facts["writable"]:
        raise OperatorConversationRefused("setting_managed")
    if lift and in_a_discussion(params["session_id"]):
        raise OperatorConversationRefused("discussion_has_no_next_reply")
    if level is not None and level not in facts["levels"]:
        raise OperatorConversationRefused("setting_unavailable")
    with operator_session_read(params) as (instance, _session):
        persona, _binding = persona_and_binding(instance)
    try:
        _choose({"persona_id": persona.id, "session_id": params["session_id"]}, level, lift)
    except PermissionsUnreadable as exc:
        raise OperatorConversationRefused("permissions_unreadable") from exc
    return chat_level_facts(params)


def _choose(chat: dict, level: str | None, lift: bool) -> None:
    if lift:
        ChatToolPermissionStore().set(**chat, mode=PERMISSION_MODE_UNBOUNDED, reason="the next reply", turns_remaining=1)
    elif level == LEVEL_LOOK:
        _save_level(chat, level)
    else:
        try:  # a running turn asks by the chat's approvals as they were when it began
            with persona_chat_root_lease(chat["session_id"], observer_kind="session_settings"):
                require_idle(chat["session_id"])
                _save_level(chat, level)
        except PersonaChatBusyError as exc:
            raise OperatorConversationRefused("conversation_busy") from exc


def _save_level(chat: dict, level: str | None) -> None:
    """The approvals first: until the mode stands beside them the chat is on its old level, or, between two levels that
    have all tools, on the new one. The mode's write tells every screen of the chat."""
    # MUTATION: save an unknown one as full access and test_a_level_is_refused_while_the_file_is_damaged_or_the_level_unknown reddens.
    if level not in LEVEL_MODES:
        raise OperatorConversationRefused("invalid_level")
    controls, session_id = SessionControlStore(), chat["session_id"]
    before = controls.read(session_id).get("approval_mode")
    if level not in _NARROW:
        controls.update(session_id, "approval_mode", LEVEL_APPROVALS.get(level))
    try:
        ChatToolPermissionStore().set(**chat, mode=LEVEL_MODES[level], reason="the chat's level")
    except BaseException:
        # MUTATION: drop this and test_a_level_is_saved_whole_or_not_at_all's chat asks less than its level says.
        if level not in _NARROW:
            controls.update(session_id, "approval_mode", before)
        raise

"""The chat permission that counts turns ("for the next reply"), spent around one turn of any engine."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import Any

from agent_runtime.chat_tools.chat_lane_bundle import chat_lane_bundle
from agent_runtime.chat_tools.tool_blocks import AllToolsBut
from agent_runtime.chat_tools.tool_names import reading_tools, tool_names_for_toolsets
from agent_runtime.chat_tools.tool_permissions import ChatToolPermissionStore
from agent_runtime.tool_guards import TurnGrant, hold_turn_grant
from agent_runtime.vocabulary import (
    HarnessLockUnavailable, PERMISSION_MODE_PROFILE_DEFAULT, PERMISSION_MODE_READ_ONLY, permission_mode_is_restriction)

__layer__ = "stores"
__all__ = ["turn_permission_scope"]

logger = logging.getLogger(__name__)


@contextmanager
def turn_permission_scope(persona: Any, session_id: str, *, by_a_person: bool) -> Iterator[None]:
    """One turn of the chat, a permission counted in turns settled. A turn no person sent spends none: a wider right is
    not its to use, a narrower one holds it all the same. A person's turn spends one however it ends: a wider right
    before its model is asked, so an owner that dies has spent it, and a narrower one after, so one that dies has not."""

    store, chat = ChatToolPermissionStore(), (persona.id, session_id)
    standing = store.standing(persona_id=persona.id, session_id=session_id)
    record = store.get(persona_id=persona.id, session_id=session_id)
    if record is None or record.turns_remaining is None or record.mode == PERMISSION_MODE_PROFILE_DEFAULT:
        yield
        return
    if permission_mode_is_restriction(record.mode):
        try:
            with hold_turn_grant(TurnGrant(*chat, record)):
                yield
        finally:
            # One the person chose while this turn ran is for the next.
            if by_a_person and store.get(persona_id=persona.id, session_id=session_id) == record:
                with suppress(OSError, HarnessLockUnavailable):  # it stays narrow
                    store.consume_turn(persona_id=persona.id, session_id=session_id)
        return
    # MUTATION: let any turn on and test_a_turn_no_person_sent_neither_uses_nor_spends_the_grant's schedule has it.
    with hold_turn_grant(_spent(store, persona, record, standing) if by_a_person else TurnGrant(*chat, standing)):
        yield


def _spent(store: ChatToolPermissionStore, persona: Any, record: Any, standing: Any) -> TurnGrant:
    """The wider right for one turn, counted down, with what the chat has without it; none when it cannot be."""

    chat = (persona.id, record.session_id)
    with hold_turn_grant(TurnGrant(*chat, standing)):
        after = chat_lane_bundle(persona, session_id=record.session_id)
    wide = chat_lane_bundle(persona, session_id=record.session_id)
    kept = set(tool_names_for_toolsets(list(after.enabled_toolsets), blocked_tool_names=list(after.blocked_tool_names)))
    every = tool_names_for_toolsets(list(wide.enabled_toolsets), blocked_tool_names=[])
    try:
        # MUTATION: drop this line and test_a_grant_for_one_reply_is_gone_after_it keeps it for ever.
        store.consume_turn(persona_id=persona.id, session_id=record.session_id)
    except (OSError, HarnessLockUnavailable):
        logger.warning("the turn's permission could not be spent, so it is not used", exc_info=True)
        return TurnGrant(*chat, standing)
    block = frozenset({*after.blocked_tool_names, *every} - kept)
    if after.permission_mode == PERMISSION_MODE_READ_ONLY:  # as its own turns are held: a tool made later too
        # MUTATION: leave the names and test_a_helper_loses_the_wider_right_when_its_turn_ends uses the later tool.
        block = AllToolsBut(reading_tools() - block)
    return TurnGrant(*chat, record, after.permission_mode, block)

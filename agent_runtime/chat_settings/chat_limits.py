"""What a branch of a chat is held to: the chat's level and how it asks, which are kept by chat id beside the chats."""

from __future__ import annotations

from collections.abc import Iterable

from agent_runtime.chat_settings.session_control_store import SessionControlStore
from agent_runtime.chat_tools import ChatToolPermissionStore
from agent_runtime.vocabulary import PERMISSION_MODE_READ_ONLY

__layer__ = "stores"
__all__ = ["take_limits_along"]


def take_limits_along(persona_id: str, branch: str, *, origins: Iterable[str]) -> None:
    """Hold ``branch`` as the nearest of ``origins`` that has a level, and ask in it as the nearest that says how. What a
    person already chose for the branch stays. Where an origin's approvals do not read the branch is Look only; where the
    file of permissions does not, every chat is, and this raises (``PermissionsUnreadable``)."""

    levels, controls = ChatToolPermissionStore(), SessionControlStore()
    # MUTATION: leave it out and test_a_branch_of_upstreams_is_limited_once's own choice is written over.
    if levels.chosen(persona_id=persona_id, session_id=branch):
        return
    # The approvals first: a level is what says the branch was settled.
    for origin in (origins := tuple(origins)):
        try:
            asks = controls.read(origin).get("approval_mode")
        except (OSError, ValueError):
            levels.set(persona_id=persona_id, session_id=branch, mode=PERMISSION_MODE_READ_ONLY,
                       reason="how the chat it was branched from asks does not read")
            return
        if asks is not None:
            # MUTATION: leave it out and a branch of a chat that asks each time asks as its agent does.
            if "approval_mode_picks" not in controls.read(branch):
                controls.update(branch, "approval_mode", asks)
            break
    for origin in origins:
        # MUTATION: leave it out and a branch of a chat on Look only has every tool.
        if levels.copy(persona_id=persona_id, session_id=origin, to=branch):
            return

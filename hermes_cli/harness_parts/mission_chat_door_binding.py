"""Binds the turn's context-resolver composer (prompt-observability's ``chat_turn_resolvers``, above chat-turn)
onto the chat-turn door, so the turn asks the door for its resolvers instead of importing the harness; composed per
turn. ``start_time_setup.install_harness_globals`` binds it: a plugin load, a ``hermes harness`` entry and every
serve's boot.
"""

from __future__ import annotations

from agent_runtime.turn_context import bind_turn_resolvers

__layer__ = "lanes"
__all__ = ["bind_mission_chat_door", "wire_scope_listeners"]


def bind_mission_chat_door() -> None:
    from agent_runtime.prompt_observability import chat_turn_resolvers

    bind_turn_resolvers(chat_turn_resolvers)


def wire_scope_listeners() -> None:
    """The listeners that live in a serve scope (``vocabulary.serve_scope``), registered into the scope bound now:
    the brain-path list's store listener, so a workspace write in this serve or harness verb rewrites the list
    Eternia reads, and the shared chats' listener, so unsharing a workspace's chats drops its shared store. With
    no scope bound (a plugin load outside any serve or verb) nothing is kept. Idempotent per scope."""

    from agent_runtime.shared_chats import register_chats_unshared_listener
    from agent_runtime.work import register_brain_paths_listener
    from agent_runtime.workspaces import BRAIN_PATH_INPUTS, CHATS_UNSHARED

    register_brain_paths_listener(BRAIN_PATH_INPUTS)
    register_chats_unshared_listener(CHATS_UNSHARED)

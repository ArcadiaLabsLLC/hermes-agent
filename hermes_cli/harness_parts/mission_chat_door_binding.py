"""Binds the CLI's handlers that the runtime's mission-chat door runs (ruling Q10).

``agent_runtime.chat_turn.engine.mission_chat_door`` holds the slots; this is the CLI side filling
them with what stays in the CLI: open-chat, ``persona chat delete`` and ``persona instance create``.
The turn itself and its target resolver live in the chat-turn feature, and the door runs them
without a binding.

It also binds the turn's context-resolver composer (``chat_turn_resolvers``, above chat-turn), so the
turn asks the door for its resolvers instead of importing the harness; composed per turn, as before.

Called from the plugin's ``register`` (and so from every ``hermes harness`` entry's
``run_start_time_setup``) and from ``ServeSession._boot_and_serve``.
"""

from __future__ import annotations

from agent_runtime.chat_turn import (
    CHAT_DELETE_VERB,
    INSTANCE_CREATE_VERB,
    bind_chat_verb,
    bind_open_chat,
    bind_turn_resolvers,
)

__layer__ = "lanes"
__all__ = ["bind_mission_chat_door"]


def _open_chat_via_cli(args) -> int:
    from hermes_cli.harness_parts.persona import chat_open

    return chat_open._cmd_persona_instance_open_chat(args)


def _chat_delete_via_cli(args) -> int:
    from hermes_cli.harness_parts.persona import chat_delete

    return chat_delete._cmd_persona_chat_delete(args)


def _instance_create_via_cli(args) -> int:
    from hermes_cli.harness_parts.persona import lifecycle_commands

    return lifecycle_commands._cmd_persona_instance_create(args)


def bind_mission_chat_door() -> None:
    from hermes_cli.harness_parts.chat_turn_resolvers import chat_turn_resolvers

    bind_turn_resolvers(chat_turn_resolvers)
    bind_open_chat(_open_chat_via_cli)
    bind_chat_verb(CHAT_DELETE_VERB, _chat_delete_via_cli)
    bind_chat_verb(INSTANCE_CREATE_VERB, _instance_create_via_cli)

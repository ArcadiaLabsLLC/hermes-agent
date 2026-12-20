"""Binds the CLI's handlers that the runtime's mission-chat door runs (ruling Q10).

``agent_runtime.chat_turn.engine.mission_chat_slots`` holds the slots; this is the CLI side filling
them with what stays in the CLI: ``persona instance create``. The turn itself and its target resolver
live in the chat-turn feature, and opening and deleting a chat in the chats feature; the door and its
callers run them without a binding.

It also binds the turn's context-resolver composer (prompt-observability's ``chat_turn_resolvers``, above
chat-turn), so the
turn asks the door for its resolvers instead of importing the harness; composed per turn, as before.

Called from the plugin's ``register`` (and so from every ``hermes harness`` entry's
``run_start_time_setup``) and from ``ServeSession._boot_and_serve``.
"""

from __future__ import annotations

from agent_runtime.chat_turn import INSTANCE_CREATE_VERB, bind_chat_verb, bind_turn_resolvers

__layer__ = "lanes"
__all__ = ["bind_mission_chat_door"]


def _instance_create_via_cli(args) -> int:
    from hermes_cli.harness_parts.persona import lifecycle_commands

    return lifecycle_commands._cmd_persona_instance_create(args)


def bind_mission_chat_door() -> None:
    from agent_runtime.prompt_observability import chat_turn_resolvers

    bind_turn_resolvers(chat_turn_resolvers)
    bind_chat_verb(INSTANCE_CREATE_VERB, _instance_create_via_cli)

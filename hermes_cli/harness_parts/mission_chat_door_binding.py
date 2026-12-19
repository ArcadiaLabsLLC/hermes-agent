"""Binds the runtime's mission-chat door to the CLI turn handler (ruling Q10).

``agent_runtime.chat_turn.engine.mission_chat_door`` is the slot; this is the CLI side filling
it. The bound callable looks the handler up at CALL time, so a stub on
``chat_turn_message._cmd_mission_chat_message`` still reaches every caller of
the door, as it reached the direct calls the door replaced.

It also binds the turn's context-resolver composer (``chat_turn_resolvers``, above chat-turn), so the
turn asks the door for its resolvers instead of importing the harness; composed per turn, as before.

Called from the plugin's ``register`` (and so from every ``hermes harness`` entry's
``run_start_time_setup``) and from ``ServeSession._boot_and_serve``.
"""

from __future__ import annotations

from agent_runtime.chat_turn import (
    CHAT_DELETE_VERB,
    INSTANCE_CREATE_VERB,
    TURN_TARGET_VERB,
    bind_chat_verb,
    bind_mission_chat_turn,
    bind_open_chat,
    bind_turn_resolvers,
)

__layer__ = "lanes"
__all__ = ["bind_mission_chat_door"]


def _head_scope():
    """The runtime head's home, bound for a caller inside the sender's profile.

    Inline relays (and a send's admission) arrive inside the sender's profile. Admission belongs to
    the runtime head; the chosen persona binds its own profile for execution. Do not invent an
    override for an already-head caller: without an explicit head authority, transcript durability
    must refuse an unbound override.
    """
    from contextlib import nullcontext

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.install_roots import get_hermes_head_home
    from hermes_constants import get_hermes_home

    head = get_hermes_head_home()
    return nullcontext() if head == get_hermes_home() else process_home_scope(head)


def _mission_chat_turn_via_cli(args) -> int:
    from hermes_cli.harness_parts.persona import chat_turn_message

    with _head_scope():
        return chat_turn_message._cmd_mission_chat_message(args)


def _turn_target_via_cli(args) -> int:
    """The turn's own target resolver, asked before a send is accepted (``chat_turn_target``)."""
    from hermes_cli.harness_parts.persona import chat_turn_target

    with _head_scope():
        return chat_turn_target._cmd_mission_chat_target(args)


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

    bind_mission_chat_turn(_mission_chat_turn_via_cli)
    bind_turn_resolvers(chat_turn_resolvers)
    bind_open_chat(_open_chat_via_cli)
    bind_chat_verb(CHAT_DELETE_VERB, _chat_delete_via_cli)
    bind_chat_verb(INSTANCE_CREATE_VERB, _instance_create_via_cli)
    bind_chat_verb(TURN_TARGET_VERB, _turn_target_via_cli)

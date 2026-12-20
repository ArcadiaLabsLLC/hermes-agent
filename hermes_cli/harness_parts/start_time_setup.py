"""What a harness process sets up before it does anything: the persona profile seed and four process globals.

Two calls, two owners (``RT-FU-CLOSING-A-SESSION-DOES-NOT-COLD-LOAD-PLUGINS``):

* :func:`run_start_time_setup` is the process ENTRY's one call: ``hermes_cli.harness_parts.entry._harness_entry`` runs it
  before a ``hermes harness`` verb's handler. It installs the process globals and runs the start-time
  seed ONCE per process for one set of stores (:func:`_stores_key`). No retired-format migration runs
  (``RT-FU-HERMES-STARTS-WITHOUT-REWRITING-SETTINGS-AND-STORES-FROM-RETIRED-FORMATS``).
* :func:`install_harness_globals` is what the plugin's ``register(ctx)`` installs on every load: the
  mission-chat door, ``harness_core``, process presence, the peer dialler, the guard's filesystem-read names, the
  brain-path list's workspace listener and the chat core's hooks into the features above it
  (:func:`wire_chat_core_hooks`). Each is idempotent and is what any process that resolves the plugin's tools
  or writes a workspace needs. A plugin load runs NO
  migration: discovery happens at unpredictable points (the first chat close of a conversation process ran
  them inside ``_close_session_by_id``), and the serve, a harness verb, owns the stores' start-time rewrites.

The ``harness`` command line is built from ``plugin.yaml``'s ``setup:`` row with no plugin load, so ``--help``
or a mistyped verb runs none of it. None of it is registered on a plugin context, so unloading the plugin
undoes none of it. Pinned by ``tests/hermes_cli/test_harness_start_time_setup.py``.
"""

from __future__ import annotations

import importlib
import logging
import os
import threading
from collections.abc import Callable
from typing import Any

__layer__ = "wiring"
__all__ = ["install_harness_globals", "run_start_time_setup", "wire_chat_core_hooks"]


def seed_persona_profile_defaults() -> None:
    """Owner ruling 2026-10-03: hermes fills the approved seed keys into every persona's
    bound profile ``config.yaml`` — absent keys only (``agent_runtime.agents.create.persona_seed_defaults``)."""
    try:
        from agent_runtime.agents import seed_all_persona_profiles

        seed_all_persona_profiles()
    except Exception:  # a failed seed must not take the process start down
        logging.getLogger(__name__).warning("persona seed defaults failed", exc_info=True)


def _worker_config_frozen() -> bool:
    """A worker bound to an explicit config snapshot (upstream ``agent.safe_worker_policy``)
    reads no profile ``config.yaml``, so its start runs no seed."""
    try:
        from agent.safe_worker_policy import worker_config_snapshot
    except ImportError:  # a tree without upstream's worker policy has no frozen workers
        return False
    return worker_config_snapshot() is not None


_MIGRATED: set[tuple] = set()
_MIGRATED_LOCK = threading.Lock()


def _stores_key(config_frozen: bool) -> tuple | None:
    """What the start-time setup reads and rewrites, as this process resolves it NOW: the profile home, the
    head home, the pinned store root, and whether this worker reads a frozen config. None when a home cannot
    be resolved — the setup then runs unguarded."""
    try:
        from agent_runtime.agents import RUNTIME_ROOT_ENV
        from agent_runtime.install_roots import get_hermes_head_home
        from hermes_constants import get_hermes_home

        return (str(get_hermes_home()), str(get_hermes_head_home()), os.environ.get(RUNTIME_ROOT_ENV, ""),
                config_frozen)
    except Exception:
        return None


def _seed_once_per_stores() -> None:
    """The once-per-stores start-time work: today only the persona profile seed. No migration of a retired
    format runs here (owner 2026-12-05, "Yes, delete them"): an old row or key just stops working."""
    config_frozen = _worker_config_frozen()
    key = _stores_key(config_frozen)
    with _MIGRATED_LOCK:  # held across the run: a second caller waits for the first one's work
        if key is not None and key in _MIGRATED:
            return
        if not config_frozen:  # the seed reads and rewrites profile config.yaml files
            seed_persona_profile_defaults()
        if key is not None:
            _MIGRATED.add(key)


def install_harness_globals() -> None:
    """The process globals the plugin's tools read, installed on every plugin load (each is idempotent)."""
    from hermes_cli.harness_parts.mission_chat_door_binding import bind_mission_chat_door

    bind_mission_chat_door()  # ruling Q10: the runtime's door onto the CLI turn handler
    from agent_runtime.chat_tools import ensure_harness_core

    ensure_harness_core()  # the persona lane's composite, through upstream's create_custom_toolset
    from agent_runtime.running_work import install_process_presence

    install_process_presence()  # RT-EMIT-RUNNING-WORK-CHAT: process spawn/exit -> running_work events
    from agent_runtime.peer_calls import dial_peer
    from agent_runtime.vocabulary import install_peer_dialler
    from agent_runtime.devices import roster_moved

    install_peer_dialler(dial_peer)  # every peer call (chat, dispatch, cancel, media, announce) dials through it
    from agent_runtime.agents import add_listing_listener

    add_listing_listener(roster_moved)  # an agent created, renamed, re-placed or retired tells the paired installs
    from agent_runtime.mcp import add_registry_spelled_filesystem_reads

    add_registry_spelled_filesystem_reads()  # the no-progress guard reads mcp__filesystem__* names
    from agent_runtime.work import register_brain_paths_listener
    from agent_runtime.workspaces import BRAIN_PATH_INPUTS

    register_brain_paths_listener(BRAIN_PATH_INPUTS)  # a workspace write in this process rewrites the brain-path list Eternia reads
    wire_chat_core_hooks()


def _late(door: str, name: str) -> Callable[..., Any]:
    """A caller of ``door.name`` that reads the door on each call: no feature module is imported at a plugin load
    (a phone bundle without the module fails only where the old call-time import failed), and a test's patch of
    the name on its own module is what is called."""

    def call(*args: Any, **kwargs: Any) -> Any:
        return getattr(importlib.import_module(door), name)(*args, **kwargs)

    call.__qualname__ = call.__name__ = f"{door}.{name}"
    return call


def _persona_instances() -> list[Any]:
    from agent_runtime.agents import PersonaInstanceStore

    return PersonaInstanceStore().list_all()


#: Made once, so a repeated install subscribes nothing twice (each listener list keeps a listener once).
_APPROVAL_RAISED = _late("agent_runtime.running_work", "approval_raised")
_SEND_ACCEPTED = _late("agent_runtime.chats", "promote_on_send")
_TURN_ENDED = _late("agent_runtime.chats", "export_after_turn")


def wire_chat_core_hooks() -> None:
    """The chat core's hooks into the features above it, each the upper side subscribing at the process start
    (the chat core's cut lane, row ``RT-PKG-THE-CHAT-CORE-IMPORTS-NO-FEATURE-ABOVE-IT``): a raised approval reaches
    running work's section; a chat's head is read off the agents' instance store; Stop and the execution status
    ask a Work run about its passes; a gateway-claimed completion is delivered through dispatch's forge; the turn
    pipeline reads the delivery drain's liveness; an accepted send takes Home's ready chat; a turn's end exports a
    shared chat. Idempotent."""

    from agent_runtime.chat_turn import (
        add_send_accepted_listener, add_turn_ended_listener, bind_delivery_drain, bind_gateway_delivery,
        bind_run_passes,
    )
    from agent_runtime.chats import add_approval_raised_listener, bind_chat_head_instances

    add_approval_raised_listener(_APPROVAL_RAISED)
    bind_chat_head_instances(_persona_instances, _late("agent_runtime.agents", "chat_session_owner_instance_id"))
    bind_run_passes(stop=_late("agent_runtime.work", "stop_from_conversation"),
                    stopping=_late("agent_runtime.work", "stopping_pass"))
    bind_gateway_delivery(owner_of=_late("agent_runtime.running_work", "sender_persona"),
                          forge=_late("agent_runtime.running_work", "forge_delivery_turn"))
    bind_delivery_drain(_late("agent_runtime.running_work", "delivery_drain_is_live"))
    add_send_accepted_listener(_SEND_ACCEPTED)
    add_turn_ended_listener(_TURN_ENDED)


def run_start_time_setup() -> None:
    """A process entry's start: the process globals, then the start-time migrations (once per process
    and set of stores)."""
    install_harness_globals()
    _seed_once_per_stores()

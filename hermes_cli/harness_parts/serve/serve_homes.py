"""The homes a serve captures at boot, the chat registry it opens, and the machine declarations it makes.

:func:`capture_serve_homes` runs right after the ``booting`` frame and before anything that could
install a context-local home override; :func:`publish_root_anchor` and :func:`install_skills` run
after it and before the stdio swap.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

__layer__ = "lanes"

__all__ = ["ServeHomes", "capture_serve_homes", "install_skills", "publish_root_anchor"]


@dataclass(frozen=True)
class ServeHomes:
    """``request``: the runtime home every argv request runs under. ``head``: the head home this
    serve's requests take when nothing names one (``None`` when a head authority exists).
    ``suggestion``: the home the console suggestions read."""

    request: Path
    head: Path | None
    suggestion: Path


def _open_chat_registry() -> None:
    from agent_runtime.chats import initialize_persona_chat_runtime_registry
    from agent_runtime.store import load_root_runtime_config

    config = load_root_runtime_config().persona_chat
    initialize_persona_chat_runtime_registry(
        enabled=config.hot_sessions_enabled,
        max_entries=config.max_hot_sessions,
        ttl_seconds=config.idle_ttl_seconds,
    )
    if config.hot_sessions_enabled:
        # The chat-actor prewarm worker, handed the turn's resolvers from above chat-turn.
        from agent_runtime.chat_turn import start_chat_actor_prewarm
        from hermes_cli.harness_parts.chat_turn_resolvers import chat_turn_resolvers

        start_chat_actor_prewarm(chat_turn_resolvers())


def capture_serve_homes(mark: Callable[[str], None]) -> ServeHomes:
    """Capture this serve's homes HERE and nowhere later, open the chat registry and publish the head.

    The request home is read once, before any persona scope can exist in the process: a persona
    prewarm binds its profile with the ``os.environ`` mirror on, and a home read later inherits that
    flip (measured 2026-08-27: a base-authored draft read under ``profiles/launcher-qa``). It is the
    runtime home (``get_hermes_home``), not the head: under ``HERMES_HEAD_HOME`` they differ on purpose.

    The explicit chat head home is published into the shared store root (the ONE writer of that
    pointer, 2026-07-27 read-lane gap). A serve nothing names a head for takes its own home as the
    head of its requests, context-locally; nothing is declared machine-wide.
    """

    from hermes_constants import get_hermes_home

    request_home = get_hermes_home()
    _open_chat_registry()
    mark("chat_registry_ms")
    from agent_runtime.chats import publish_chat_head_home, resolve_process_chat_scope

    publish_chat_head_home()
    head_home = None if resolve_process_chat_scope().authoritative else request_home
    if head_home is not None:
        logging.getLogger(__name__).info("serve_head_fallback head_home=%s reason=no_head_authority", head_home)
    mark("head_publish_ms")
    from agent_runtime.install_roots import get_hermes_head_home

    return ServeHomes(request=request_home, head=head_home,
                      suggestion=get_hermes_head_home() if head_home is None else head_home)


def publish_root_anchor(root_anchor: Callable[[], Any] | None, emit: Callable[[dict[str, Any]], None]) -> None:
    """Publish the machine root anchor and emit its typed outcome as a ``root_anchor`` frame.

    ``agent_runtime.store_root`` goes into the platform default home's config, so a later ambient
    process finds this serve's runtime root (the 2026-08-12 ambient chat-history incident); the same
    call declares ``agent_runtime.head_home`` when this serve was started with an explicit head.
    Injected and off unless the real entry point turns it on, so a loop unit test never writes the
    machine-global config. Accounted either way: a silent skip is the false all-clear it retires.
    """

    if root_anchor is None:
        return
    try:
        frame = {"event": "root_anchor", **root_anchor().payload()}
    except Exception as exc:  # must never take the boot down
        frame = {"event": "root_anchor", "outcome": "unwritable", "detail": type(exc).__name__}
    emit(frame)


def install_skills(skill_install: Callable[[], str] | None) -> None:
    """Re-join the installed canonical skill packages to this repo's copies, loud and never fatal.

    After ``booting`` (nothing goes in front of that frame, 2026-07-26 kill-loop incident), after the
    root anchor (the install destination derives from the home it declares), and before the stdio
    swap, so the summary goes to the inherited stderr and can never reach the NDJSON stdout. A runtime
    that refuses to boot because a package would not copy is worse than one that says so.
    """

    if skill_install is None:
        return
    try:
        print(skill_install(), file=sys.stderr, flush=True)
    except Exception as exc:
        print(
            f"harness serve: skill install FAILED — {type(exc).__name__}: {exc}"
            " (booting anyway; the installed packages may be stale)",
            file=sys.stderr,
            flush=True,
        )

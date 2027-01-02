"""The boot sweeps a serve runs before ``ready``, in order, each fail-open and timed.

Serve boot is the moment a launcher restart replaces a dead runtime, and the first hydrate is only
asked for after ``ready``: so whatever a dead process left frozen (a lost dispatch, an owed re-key) is settled
here, before the socket accepts and before the read model is first built, and no client of this serve sees the
old state.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from agent_runtime.serve_process.boot_steps import best_effort, start_or_warn

__layer__ = "lanes"

__all__ = ["run_boot_sweeps"]


def _place_shipped_agents() -> list[str]:
    """The shipped agents, for a namespace that holds no agent at all: an account's folder made after the install had
    none (RT-FU-AN-ACCOUNT-FOLDER-MADE-AFTER-THE-INSTALL-HAS-THE-BUILT-IN-AGENTS). One that holds any is ``init``'s to
    complete. Nothing records that an agent was deleted, and nothing has to: a shipped one cannot be
    (``agent_delete_plan``), and taking it off a workspace leaves its record."""

    from agent_runtime.agents import ensure_persisted_personas, seed_all_persona_profiles
    from agent_runtime.agent_lifecycle import seed_fresh_install_persona
    from agent_runtime.runtime_config import load_agent_runtime_config

    cfg = load_agent_runtime_config()
    # MUTATION: drop the test and test_a_folder_that_holds_an_agent_is_left_as_it_is reddens.
    if ensure_persisted_personas(cfg):
        return []
    placed = seed_fresh_install_persona(cfg)
    seed_all_persona_profiles(placed)  # the process-start sweep ran before they were there
    return sorted(persona.id for persona in placed)


def _default_scope_created() -> bool:
    """The Default realm and workspace for the namespace served (RT-SERVE-BOOT-DEFAULT-SCOPE), and its shipped agents:
    ``harness init`` runs once against the base root, so a namespace created later had none."""

    from agent_runtime.workspaces import ensure_default_scope

    agents = start_or_warn(_place_shipped_agents, "the shipped agents were not placed; the next start tries again")
    scope = ensure_default_scope(agent_ids=agents, boot=True)
    return bool(scope.created_realm or scope.created_workspace)


def _note_short_names() -> None:
    from agent_runtime.chat_turn import note_short_names

    note_short_names()


def _finish_cut_retires() -> None:
    from agent_runtime.agents import PersonaInstanceStore, finish_cut_retires

    finish_cut_retires(PersonaInstanceStore())


def _run_owed_rekeys() -> None:
    """A realm whose server the member left owes a re-key (RT-REKEY-RUNS-WHEN-IDLE-AND-AT-START):
    nothing runs yet, so it runs now. Fail-open: the idle tick tries again."""

    from agent_runtime.realm_rekey import RekeyTrigger, run_owed_rekeys

    try:
        run_owed_rekeys(RekeyTrigger.SERVE_START)
    except Exception as exc:
        logging.getLogger(__name__).warning("realm_rekey.serve_start_failed: %s: %s", type(exc).__name__, exc)


def run_boot_sweeps(mark: Callable[[str], None]) -> dict[str, Any]:
    """Run every boot sweep in order; returns the ready-frame keys the sweeps earned (only the ones
    that did something, in frame order)."""

    # MUTATION: drop it and test_no_later_chat_joins_a_shared_folder's old chats lose the folder they share.
    start_or_warn(_note_short_names, "when the chats' short folder names began was not written; the next start tries again")
    scope_created = best_effort(_default_scope_created, fallback=False)
    mark("default_scope_ms")
    start_or_warn(_finish_cut_retires, "an agent's removal that was cut short was not finished; the next start tries again")
    mark("cut_retires_ms")
    # This serve answers the re-key's ``serve`` fact for every trigger it runs from here on.
    # Unguarded on purpose: a bundle's import walk skips a guarded import, and the phone must ship
    # the registry it asks.
    from agent_runtime.install_roots import roots
    from agent_runtime.realm_rekey import set_serve_liveness
    from agent_runtime.serve import another_serve_is_live

    set_serve_liveness(lambda: another_serve_is_live(roots.store_root()))
    _run_owed_rekeys()
    mark("realm_rekey_ms")
    earned: dict[str, Any] = {}
    if scope_created:
        earned["default_scope_created"] = True
    return earned

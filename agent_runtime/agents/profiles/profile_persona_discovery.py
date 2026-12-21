"""Idempotent, local-only promotion of named Hermes profiles to Personas.

Discovery never starts an agent, changes the selected Hermes executable, or
changes a previously authored Persona. A profile with any existing owner is
already represented; an unrelated row occupying the deterministic id is a
conflict, not permission to overwrite it.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import AgentPersona, register_process_state
from agent_runtime.agents.identity.personas import AutonomyLevel
from agent_runtime.vocabulary import PROFILE_ROLE_SENTINEL

__layer__ = "stores"

if TYPE_CHECKING:
    from agent_runtime.runtime_config import AgentRuntimeConfig
    from agent_runtime.agents.identity.agent_store import AgentStore

__all__ = ["DISCOVERY_WINDOW_SECONDS", "admit_new_profile_personas", "reconcile_profile_personas"]

_LOG = logging.getLogger(__name__)
_DISCOVERY_LOCK = threading.Lock()

#: How long one admission pass stands for its store root. A new profile appears on the
#: first admitting read after the window lapses (a frame build, ``runtime.persona.list``).
DISCOVERY_WINDOW_SECONDS = 15.0


class _AdmissionWindow:
    """When admission last succeeded, and for which store root. A failed pass does not
    advance it, so the next admitting read retries."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.root: str | None = None
        self.at = 0.0

    def open_for(self, root: str, at: float) -> bool:
        return root != self.root or at - self.at >= DISCOVERY_WINDOW_SECONDS

    def close(self, root: str, at: float) -> None:
        self.root, self.at = root, at


_admission_window = _AdmissionWindow()
register_process_state(__name__, _admission_window.reset, holds=("_admission_window",))


def admit_new_profile_personas() -> None:
    """Admit new local profiles (:func:`reconcile_profile_personas`) at most once per store
    root per :data:`DISCOVERY_WINDOW_SECONDS`.

    The explicit write step a caller runs before it reads the roster: the snapshot build (before
    its persisted-core fingerprint, so a newly admitted persona invalidates that cache in the same
    request) and the ``runtime.persona.list`` method. Never raises: a failed scan is logged, does
    not advance the window, and the read that follows serves the roster as it stands.
    """
    root = str(roots.store_root())
    with _admission_window.lock:
        at = time.monotonic()
        if not _admission_window.open_for(root, at):
            return
        try:
            reconcile_profile_personas()
        except Exception:
            _LOG.exception("Named Hermes profile auto-discovery failed")
            return
        _admission_window.close(root, at)


def reconcile_profile_personas(
    cfg: AgentRuntimeConfig | None = None,
    *,
    store: AgentStore | None = None,
) -> list[AgentPersona]:
    """Create one proposal-only Persona for each *unowned* named profile.

    Existing config-defined and stored bindings win, including multiple owners.
    Failed discovery is never interpreted as an empty authoritative roster.
    This is an explicit write operation, not part of the config/store merge.
    """
    from agent_runtime.install_roots import available_profile_template_summaries
    from hermes_cli.profiles import list_profile_names
    from hermes_constants import named_profile_has_servable_identity
    from agent_runtime.runtime_config import load_agent_runtime_config, persona_records_from_config
    from agent_runtime.agents.identity.persona_lifecycle import independent_profile_persona_id
    from agent_runtime.agents.identity.agent_store import AgentStore
    from agent_runtime.agents.catalog import SHIPPED_AGENTS

    with _DISCOVERY_LOCK:
        store = store or AgentStore()
        # Template summaries alone include tombstoned/marker-less ghost dirs;
        # only the CLI's live identity roster may authorize a persisted row.
        live_names = set(list_profile_names()) - {"default"}
        profiles = [
            profile for profile in available_profile_template_summaries()
            if profile.name in live_names
            and named_profile_has_servable_identity(profile.path)
        ]
        if not profiles:
            return []
        cfg = cfg or load_agent_runtime_config()
        stored = {persona.id: persona for persona in store.list_all()}
        catalog = {persona.id: persona for persona in persona_records_from_config(cfg)}
        roster = {**catalog, **stored}
        owned = {
            str(persona.hermes_profile).strip()
            for persona in roster.values()
            if persona.hermes_profile
        }
        # A shipped agent owns its profile before ``init`` places it (owner 2026-12-22).
        owned.update(agent.definition["hermes_profile"] for agent in SHIPPED_AGENTS)
        created: list[AgentPersona] = []
        for profile in profiles:
            name = str(profile.name).strip()
            if not name or name in owned or independent_profile_persona_id(name):
                continue
            persona_id = f"profile_{name}"
            if persona_id in roster:
                _LOG.warning(
                    "Profile %s cannot be auto-promoted: Persona id %s is occupied",
                    name, persona_id,
                )
                continue
            display = " ".join(
                word[:1].upper() + word[1:]
                for word in name.replace("-", "_").split("_") if word
            ) or name
            persona = AgentPersona(
                id=persona_id,
                display_name=display,
                role=PROFILE_ROLE_SENTINEL,
                autonomy=AutonomyLevel.PROPOSE_ONLY.value,
                hermes_profile=name,
                include_profile_memory=True,
                readiness={"auto_discovered_profile": True},
            )
            store.save(persona)
            created.append(persona)
            roster[persona_id] = persona
            owned.add(name)
        return created

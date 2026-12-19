"""Agents that ship with Eternia: read from the build, referenced by each install.

Module map:

- ``catalog``: the agents Eternia ships (Base Agent, Neko Mission Lead): their definitions, SOUL files and versions,
  read from the build.
- ``resolve``: how a record that references a shipped agent loads, saves with the build's version, shows in the
  directory and feeds a turn its SOUL.
- ``realm``: how a realm carries a shipped agent: publishes only a reference, and a pull never writes a definition
  over a shipped id.
- ``sort_existing``: sorts the records an older install holds under a shipped id, once, by explicit run: adopt,
  copy aside then reference, or place.
- ``fold_discovered``: folds the unedited persona profile discovery made over a shipped agent's profile into the
  shipped agent, re-pointing its instances.

Callers: ``agents.identity.agent_store.AgentStore`` (load / save), ``mission_chat_prompts`` (SOUL),
``instance_catalog`` and ``persona_assignments.summary`` (directory fields),
``fresh_install_seed`` and ``hermes harness init`` (references on a fresh root,
update sync).
"""

from __future__ import annotations

from agent_runtime.agents.create.bundled_agents.catalog import ORIGIN_ETERNIA, SHIPPED_AGENTS, ShippedAgent, shipped_agent
from agent_runtime.agents.create.bundled_agents.resolve import directory_fields, is_locally_changed, prepare_save, reference_record, resolve_record, shipped_reference, shipped_soul_for_turn, sync_shipped_agents

__layer__ = "stores"

__all__ = [
    "ORIGIN_ETERNIA",
    "SHIPPED_AGENTS",
    "ShippedAgent",
    "directory_fields",
    "is_locally_changed",
    "prepare_save",
    "reference_record",
    "resolve_record",
    "shipped_agent",
    "shipped_reference",
    "shipped_soul_for_turn",
    "sync_shipped_agents",
]

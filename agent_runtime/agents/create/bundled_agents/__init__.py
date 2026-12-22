"""Agents that ship with Eternia: read from the build, referenced by each install.

The agents Eternia ships are read from ``agent_runtime.agents.catalog``.

Module map:

- ``resolve``: how a record that references a shipped agent loads, saves with the build's version, shows in the
  directory and feeds a turn its SOUL.
- ``realm``: how a realm carries a shipped agent: publishes only a reference, and a pull never writes a definition
  over a shipped id.
- ``sort_existing``: stages a shipped agent's profile and places its reference, for a fresh install and for a realm
  pull that meets a seat of one this install never held.

Callers: ``agents.identity.agent_store.AgentStore`` (load / save), ``mission_chat_prompts`` (SOUL),
``instance_catalog`` and ``persona_assignments.summary`` (directory fields),
``fresh_install_seed`` and ``hermes harness init`` (references on a fresh root,
update sync).
"""

from __future__ import annotations

from agent_runtime.agents.create.bundled_agents.resolve import directory_fields, is_locally_changed, prepare_save, reference_record, resolve_record, shipped_reference, shipped_soul_for_turn, sync_shipped_agents

__layer__ = "stores"

__all__ = [
    "directory_fields",
    "is_locally_changed",
    "prepare_save",
    "reference_record",
    "resolve_record",
    "shipped_reference",
    "shipped_soul_for_turn",
    "sync_shipped_agents",
]

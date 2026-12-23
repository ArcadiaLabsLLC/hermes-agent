"""The agent record's one writer; how the records read is ``agent_records.py``'s."""

from __future__ import annotations

import json
import logging

from agent_runtime.agents.character_choice import (
    CharacterAssignmentChange,
    CharacterAssignmentReplication,
    preserve_character_assignment,
)
from agent_runtime.agents.identity.agent_records import read_agent, read_agents
from agent_runtime.agents.identity.shipped_update import prepare_save
from agent_runtime.agents.shipped_records import _current, resolve_record, shipped_reference
from agent_runtime.agents.locations import agent_path
from agent_runtime.store import (
    EventLog,
    _write_model,
    agent_record_write_lock,
    emit_store_event,
)
from agent_runtime.runtime_config import persona_records_from_config
from agent_runtime.vocabulary import AgentPersona, from_jsonable, read_json, to_jsonable

__layer__ = "stores"

logger = logging.getLogger(__name__)


def _ready_a_new_agent_copy(persona: AgentPersona) -> None:
    """Making an agent copy is opening it (``readiness_demand.mark_readied``): its list row is walked from now on.

    Asked of ``persona`` as :meth:`AgentStore.get` reads it back (the same serde round trip, in memory)."""

    from agent_runtime.agents.identity.persona_lifecycle import is_agent_copy, is_runtime_persona
    from agent_runtime.agents.readiness_demand import mark_readied

    persona = resolve_record(from_jsonable(AgentPersona, json.loads(json.dumps(to_jsonable(persona), sort_keys=True))))
    if is_agent_copy(persona) and is_runtime_persona(persona):
        mark_readied(persona.id)


class AgentStore:
    def __init__(self, event_log: EventLog | None = None):
        self.event_log = event_log or EventLog()

    def save(self, persona: AgentPersona, *, character_change: CharacterAssignmentChange | CharacterAssignmentReplication | None = None) -> AgentPersona:
        path = agent_path(persona.id)
        with agent_record_write_lock("persona", persona.id):
            try:
                stored = read_json(path)
            except FileNotFoundError:
                stored = {}
            from agent_runtime.agents.identity.edit_preimage import check_preimage
            check_preimage("persona", persona.id, stored)
            if isinstance(character_change, CharacterAssignmentChange) and stored:
                persona = resolve_record(from_jsonable(AgentPersona, stored))
            configured = None
            if not stored:
                # Not stored, so the roster's merge would answer with the config's own record: read
                # that record, not the roster (which reads this store).
                configured = next((p for p in persona_records_from_config() if p.id == persona.id), None)
            # Only a persona config DECLARES stays config-defined. One neither stored nor
            # declared is written as a record: a lone ``character_assignment`` key under its
            # id would be a setting for an agent nobody holds, which lists nothing
            # (RT-AN-AGENT-SETTING-IN-CONFIG-FOR-NO-AGENT-LISTS-A-PHANTOM-AGENT).
            # MUTATION: drop ``and configured is not None`` and
            # test_atomic_revision_and_idempotent_ack (test_agent_appearance_portrait.py) reddens.
            config_only = character_change is not None and not stored and configured is not None
            assignment_source = stored
            if configured is not None:
                assignment_source = {"character_assignment": configured.character_assignment}
                if config_only:
                    persona = configured
            preserve_character_assignment(persona, assignment_source, character_change)
            persona = prepare_save(persona, stored.get("bundled_version"))
            if config_only:
                # Keep a config-defined persona config-defined. Materializing
                # a whole AgentPersona here would freeze its other defaults.
                from hermes_constants import get_config_path
                from utils import atomic_roundtrip_yaml_update
                atomic_roundtrip_yaml_update(get_config_path(), f"agent_runtime.personas.{persona.id}.character_assignment", persona.character_assignment)
            first_record = not stored and not config_only
            if not config_only:
                _write_model(path, persona)
        if first_record:
            _ready_a_new_agent_copy(persona)
        emit_store_event(
            self.event_log,
            "persona.updated",
            {"persona_id": persona.id, "display_name": persona.display_name},
            domain="store",
        )
        return persona

    def get(self, persona_id: str) -> AgentPersona:
        return read_agent(persona_id)

    def list_all(self) -> list[AgentPersona]:
        return read_agents()


def sync_shipped_agents() -> list[str]:
    """Persist the update's reset on every reference written under an older build."""

    store = AgentStore()
    synced: list[str] = []
    for persona in store.list_all():
        shipped = shipped_reference(persona)
        if shipped is None or _current(persona, shipped):
            continue
        store.save(persona)
        synced.append(persona.id)
    if synced:
        logger.info("shipped agents updated to this build: %s", ", ".join(synced))
    return synced

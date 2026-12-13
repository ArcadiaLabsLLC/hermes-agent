"""The agent record's reader and its one writer, moved from the store so the store keeps only the file floor."""

from __future__ import annotations

import json

from agent_runtime.agents.characters.character_assignment import (
    CharacterAssignmentChange,
    CharacterAssignmentReplication,
    preserve_character_assignment,
)
from agent_runtime.agents.create.bundled_agents.resolve import prepare_save, resolve_record
from agent_runtime.agents.locations import agents_dir, agent_path
from agent_runtime.store import EventLog, _list_models, _read_model, _write_model, agent_record_write_lock
from agent_runtime.vocabulary import AgentPersona, from_jsonable, read_json, to_jsonable

__layer__ = "stores"


def _read_back(persona: AgentPersona) -> AgentPersona:
    """``persona`` as :meth:`AgentStore.get` will read it after the write — without the disk."""

    return resolve_record(from_jsonable(AgentPersona, json.loads(json.dumps(to_jsonable(persona), sort_keys=True))))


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
            if isinstance(character_change, CharacterAssignmentChange) and stored:
                persona = resolve_record(from_jsonable(AgentPersona, stored))
            configured = None
            if not stored:
                from agent_runtime.agents.identity.roster import ensure_persisted_personas
                configured = next((p for p in ensure_persisted_personas() if p.id == persona.id), None)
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
            from agent_runtime.agents.identity.persona_patch import prepare_persona_updated

            # The event rides beside its ``persona`` patch (row
            # RT-FU-ADDING-AN-AGENT-SENDS-EVERY-OPEN-ETERNIA-A-FULL-REFRESH): a first
            # record is projected as the core would read it back; anything else
            # pairs with a refresh. Projected BEFORE the write (row
            # RT-FU-ADDING-AN-AGENT-CAN-STILL-SEND-A-FULL-REFRESH-FROM-A-SCOPE-RECONCILE):
            # the readiness walk takes seconds cold, and a record that waits that
            # long for its event is an event-less ``scope`` move to the stream
            # watchdog. The read-back is the same serde round trip, in memory.
            # MUTATION: pass ``created=None`` here and
            # test_an_agent_create_ships_its_new_persona_as_a_patch reddens.
            update = prepare_persona_updated(
                persona_id=persona.id,
                display_name=persona.display_name,
                created=_read_back(persona) if not stored and not config_only else None,
            )
            if not config_only:
                _write_model(path, persona)
        # Only appends: the record and its two events land back to back.
        # MUTATION: move the ``prepare_persona_updated`` call below ``_write_model``
        # and test_an_agent_create_projects_its_row_before_its_record_lands reddens.
        update.append(self.event_log)
        return persona

    # A record that references a shipped agent loads with the build's definition
    # (``bundled_agents.resolve``): the one read every roster consumer goes through.
    def get(self, persona_id: str) -> AgentPersona:
        return resolve_record(_read_model(AgentPersona, agent_path(persona_id)))

    def list_all(self) -> list[AgentPersona]:
        return [resolve_record(persona) for persona in _list_models(AgentPersona, agents_dir())]

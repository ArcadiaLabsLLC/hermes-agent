"""The agent record's reader and its one writer, moved from the store so the store keeps only the file floor."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from agent_runtime.agents.character_choice import (
    CharacterAssignmentChange,
    CharacterAssignmentReplication,
    preserve_character_assignment,
)
from agent_runtime.agents.create.bundled_agents.update import prepare_save
from agent_runtime.agents.shipped_records import resolve_record
from agent_runtime.agents.locations import agents_dir, agent_path
from agent_runtime.store import (
    EventLog,
    _list_models,
    _read_model,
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

    # A record that references a shipped agent loads with the build's definition
    # (``shipped_records``): the one read every roster consumer goes through.
    def get(self, persona_id: str) -> AgentPersona:
        return resolve_record(_read_model(AgentPersona, agent_path(persona_id)))

    def list_all(self) -> list[AgentPersona]:
        return [resolve_record(persona) for persona in _list_models(AgentPersona, agents_dir())]


def profile_personas(home: Path) -> list[AgentPersona]:
    """The agent records whose own profile is the one at ``home``."""

    from agent_runtime.install_roots import resolve_persona_profile
    from hermes_cli.profiles import get_profile_dir

    here, profiles = home.resolve(), get_profile_dir("named").parent
    return [persona for persona in AgentStore().list_all()
            if persona.hermes_profile and _may_lie_at(here, profiles, persona.hermes_profile)
            and (own := resolve_persona_profile(persona).profile_home) and own.resolve() == here]


def _may_lie_at(here: Path, profiles: Path, profile: str) -> bool:
    """False for a profile whose folder plainly is another than ``here``: named otherwise, and no link. A chat's owner
    asks this of every agent some twenty times a message; the full look at a folder is some ninety questions to the disk."""

    from hermes_cli.profiles import normalize_profile_name

    name = normalize_profile_name(profile)
    own = profiles / name
    return (name == "default" or os.path.normcase(name) == os.path.normcase(here.name)
            # MUTATION: leave the links out and test_an_agent_whose_profile_is_a_link_to_anothers_shares_it reddens.
            or own.is_symlink() or own.is_junction())


def agent_profile_config(home: Path | str, live: dict) -> dict:
    """``live``, the current config of the profile at ``home``, as a chat on the session authority resolves from it: an
    agent's profile takes the model and the provider entries it does not name from its install's, whoever started the
    owner. A profile no agent record names, or whose records do not read, stays as it is."""

    from agent_runtime.runtime_config import filled_from_the_install
    from hermes_constants import get_default_hermes_root

    install = Path(get_default_hermes_root(home=home))
    try:
        # MUTATION: drop the owner check and test_a_plain_profile_takes_nothing_from_the_install reddens.
        if install.resolve() == Path(home).resolve() or not profile_personas(Path(home)):
            return live
    except Exception:
        logger.warning("agent records unreadable: the profile at %s runs on its own config", home, exc_info=True)
        return live
    return filled_from_the_install(install, live)

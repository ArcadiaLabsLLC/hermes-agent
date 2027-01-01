"""``PersonaInstanceStore`` — the persona-instance roster writer (one JSON row per
instance under ``persona_instances_dir()``).

It keeps the record verbs: read a row (``get``), scan the roster (``scan_all`` / ``list_all``), write
a row (``update`` / ``patch_fields`` / ``write``, the one locked writer), announce a change
(``event``), set a character and ask whether a turn of
an instance is in flight (``turn_in_flight``). Every lane verb (chat binding, steering, repair,
profile writes, retire) is a function in its own module taking this writer as its first argument;
inside this package the lanes call one another's functions.

A lane verb keeps a one-line method here only where another part calls it on the writer and moving
that caller to the function would widen a gated import edge (``tests/fixtures/import_layers_grandfathered.json``):
``retire`` (the ``create|identity`` inner cycle), ``toggle_steering_owner``
(``board|agents``), and the chat-binding, replica, profile-write and retired-row verbs the chats,
chat-turn, realms and discussions features call (their ``…|agents`` sideways cycles).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.agents.locations import persona_instances_dir, persona_instance_path
from agent_runtime.agents.character_choice import CharacterAssignmentChange, CharacterAssignmentReplication, preserve_character_assignment
from agent_runtime.store import EventLog, agent_record_write_lock, emit_store_event
from agent_runtime.vocabulary import Event, PersonaInstance, read_once
from agent_runtime.agents.identity.persona_instance_changes import instance_listing_changed
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.agents.identity.persona_assignments import chat_binding, profile_writes, retire as retire_lane, retired_ids, steering
from agent_runtime.agents.identity.persona_assignments.in_turn import agent_in_turn, agents_in_turn
from agent_runtime.agents.identity.persona_assignments.scan import PersonaInstanceScan, decode_stored_instance, read_instance_row
from agent_runtime.vocabulary import to_jsonable

__layer__ = "stores"

__all__ = [
    "PersonaInstanceStore",
]


# S70 removed ``PersonaAssignmentSpec`` with the assignment MINT side (the rest
# of the store went at RT-FULL-PERSONAASSIGNMENTSTORE, 2026-10-25). The spec's one production consumer was
# ``create_or_resume``, whose one caller was the retired free-floating queue
# verb chain.


#: The stored fields an agent list row shows its identity and place by: a write that moves one (or a
#: new row) is a listing change (row RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME).
#: The model lane and the skill overrides move what an agent's prompt details show, so they take the same
#: listing notice (row RT-FU-AN-AGENTS-MODEL-SKILLS-OR-A-CHATS-PERMISSION-CHANGE-TELLS-THE-LISTS), and so does its
#: current chat, which the row names; never ``updated_at`` alone.
_LISTING_FIELDS = ("persona_id", "display_name", "workspace_id", "default_chat_session_id",
                   "provider", "model", "api_mode", "reasoning_effort", "skill_overrides")


def _listing_fields(row: dict) -> tuple:
    return tuple(row.get(name) for name in _LISTING_FIELDS)


#: The clocked lanes of a row: each lane's fields and the clock that orders its writes. A whole-row
#: writer holds a row for a while (a chat turn loads it at admission and writes it back at settle,
#: minutes later; live 2026-10-01, ``personainst_dev_agent_8b319ebf``: a mid-turn ``set-model`` was
#: silently reverted by the settle), so a lane is taken from the stored row whenever the copy's clock
#: is missing or older. The model lane is ``update_profile``'s; the slot lane (build plan §3.3) is the
#: slots setter's. Both travel with their clock (realm ``PERSONA_INSTANCE_ALLOWED_KEYS``).
_CLOCKED_LANES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("model", ("provider", "model", "api_mode", "reasoning_effort"), "model_override_issued_at"),
    ("slots", ("assigned_slots", "primary_slot", "recall_shared_workspaces", "slot_context_files",
               "slot_context_custom"), "slots_issued_at"),
)


def keep_newer_lanes(copy: PersonaInstance, stored: dict) -> None:
    """THE stale-copy rule: run by ``write`` under the record lock on the row it just read, for
    every write. A lane whose stored clock is set and newer than the copy's (or the copy has none)
    keeps the stored lane's fields and clock; an equal clock writes the copy's. One WARNING names
    the lanes kept. An empty or undecodable stored row is no baseline."""

    from agent_runtime.agents.identity.persona_assignments.profile import _as_utc

    if not stored:
        return
    try:
        held = decode_stored_instance(stored)
    except Exception:  # undecodable: no baseline to defend
        return
    kept = []
    for lane, fields, clock in _CLOCKED_LANES:
        stored_clock, copy_clock = getattr(held, clock), getattr(copy, clock)
        stale = stored_clock is not None and (copy_clock is None or _as_utc(copy_clock) < _as_utc(stored_clock))
        if not stale:
            continue
        moved = [name for name in (*fields, clock) if getattr(copy, name) != getattr(held, name)]
        for name in (*fields, clock):
            setattr(copy, name, getattr(held, name))
        if moved:
            kept.append(f"{lane}({','.join(moved)}; stored {clock}={stored_clock} copy={copy_clock})")
    if kept:
        logging.getLogger(__name__).warning(
            "persona_instance_stale_lane_kept instance=%s lanes=%s — a write held a copy older than "
            "the stored lane; the stored lane was kept", copy.id, " ".join(kept),
        )


class PersonaInstanceStore:
    def __init__(self, event_log: EventLog | None = None, *, before_insert=None):
        self.event_log = event_log or EventLog()
        self.before_insert = before_insert

    # S-DUP4 removed ``create_free_floating``; the mode ``free_floating`` is retired as legacy
    # (w1219ba-hmpersona): nothing reads it, and a stored row still carrying it reads as not holding a
    # chat (``agent_runtime.vocabulary.holds_chat``).

    # RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT removed ``ensure_for_persona`` /
    # ``ensure_for_personas``: they minted a hidden copy ``personainst_<persona>`` of every agent on
    # discovery, prewarm, every snapshot build, status, the peer roster, every send and the CLI, so a
    # read wrote the rows it read (a named ``never_converged`` trigger of the snapshot cache). An
    # agent's template is its persona; every live agent is a placed instance (manual
    # ``docs/agent-runtime-harness/01-system-architecture.md`` § The entity chain). Readers list the store; a profile
    # rebind
    # cascades through ``agent_edits.persona_profile_binding``; a persona's name was synced only onto the hidden
    # copy, never onto a placement, so nothing replaces that half.

    def get(self, persona_instance_id: str) -> PersonaInstance:
        path = persona_instance_path(persona_instance_id)
        raw = json.loads(path.read_text(encoding="utf-8"))
        return decode_stored_instance(raw)

    def update(self, instance: PersonaInstance) -> PersonaInstance:
        """Write a whole row back. A clocked lane the copy holds older than the
        stored row is kept from the stored row (``keep_newer_lanes``, inside ``write``)."""

        instance.updated_at = now()
        self.write(instance)
        return self.get(instance.id)

    def patch_fields(self, persona_instance_id: str, **fields: Any) -> PersonaInstance:
        """Re-read the row and write ONLY ``fields`` onto it.

        The door for a caller that owns a few fields of a row it loaded long
        ago (the chat turn's ``skill_manifest_hash`` and its return-to-idle):
        everything else is taken from the row as it is NOW, so a concurrent
        rename, skills edit or model pick is never reverted by a turn that
        merely finished.
        """

        instance = self.get(persona_instance_id)
        for name, value in fields.items():
            if not hasattr(instance, name):
                raise AttributeError(f"PersonaInstance has no field {name!r}")
            setattr(instance, name, value)
        return self.update(instance)

    # S56 removed ``update_from_worker`` and ``_goal_id_for_worker`` with the
    # worker session store. They were the only way a persona instance could ever
    # be stamped ``mode="task_bound"`` from a worker row, and the only writer of
    # ``PersonaInstance.active_worker_session_id`` (a field that went with them).

    def scan_all(self) -> PersonaInstanceScan:
        """Every instance this root HAS, plus how many rows did not decode.

        THE chokepoint. ``list_all`` is the thin list view over it, so the many
        callers that only want rows keep their signature while the ones that
        must not describe a short answer as complete — the steering repair, the
        backlink release, the session-uniqueness guard — can ask the fuller
        question. Forking those readers is the failure this shape forbids.
        """

        directory = persona_instances_dir()
        read = read_once(("agent instances", directory), lambda: self._scan(directory))
        return PersonaInstanceScan(list(read.instances), read.unreadable)

    @staticmethod
    def _scan(directory: Path) -> PersonaInstanceScan:
        # glob suppresses directory I/O failures. Only a genuinely absent directory is empty.
        try:
            entries = sorted(directory.iterdir())
        except FileNotFoundError:
            return PersonaInstanceScan([], 0)
        instances: list[PersonaInstance] = []
        unreadable = 0
        for path in entries:
            if path.suffix.lower() != ".json":
                continue
            try:
                instances.append(read_instance_row(path))
            except Exception:
                unreadable += 1
                continue
        return PersonaInstanceScan(sorted(instances, key=lambda item: item.id), unreadable)

    def list_all(self) -> list[PersonaInstance]:
        return self.scan_all().instances

    @staticmethod
    def turn_in_flight(instance: PersonaInstance, *, but_in: str | None = None, offered: bool = False) -> bool:
        """Whether a chat turn of this agent is in flight, in a chat other than ``but_in``: the guard every retire,
        delete, park, repair and move asks. ``offered``: a list's offer of one, never the deed itself."""
        return agent_in_turn(instance, but_in=but_in, offered=offered)

    #: The agents a list or a working light shows with a turn in flight, among those it is given.
    agents_in_turn = staticmethod(agents_in_turn)

    def write(self, instance: PersonaInstance, *, character_change: CharacterAssignmentChange | CharacterAssignmentReplication | None = None, repair_unreadable: bool = False, chat_default=None) -> PersonaInstance:
        path = persona_instance_path(instance.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with agent_record_write_lock("instance", instance.id):
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                stored = {}
            except json.JSONDecodeError:
                # Only the existing, once-per-row repair door may replace
                # corrupt JSON. Ordinary saves must not erase unknown data.
                if not repair_unreadable:
                    raise
                stored = {}
            from agent_runtime.agents.identity.edit_preimage import check_preimage
            check_preimage("instance", instance.id, stored)
            if isinstance(character_change, CharacterAssignmentChange):
                # A character-only edit never writes a stale chat/profile row.
                instance = decode_stored_instance(stored)
            elif isinstance(character_change, CharacterAssignmentReplication) and stored:
                fresh = decode_stored_instance(stored)
                for name in character_change.travel_fields - {"id", "persona_id", "steered_by"}:
                    setattr(fresh, name, getattr(instance, name))
                fresh.updated_at = instance.updated_at
                instance = fresh
            elif not stored and character_change is None and instance.character_assignment is None:
                # New identities can inherit a migrated persona immediately.
                # Existing rows with legacy placement choices stay untouched.
                persona = next((p for p in ensure_persisted_personas() if p.id == instance.persona_id), None)
                if persona is not None and persona.character_assignment is not None:
                    instance.character_assignment = CharacterAssignmentChange(
                        0, "inherit", None, "initial-persona-inheritance",
                    ).apply(None)
            keep_newer_lanes(instance, stored)
            preserve_character_assignment(instance, stored, character_change)
            if self.before_insert is not None:
                if stored or path.exists():
                    raise ValueError("Instance already exists.")
                self.before_insert(instance)
            written = to_jsonable(instance)
            # Local-only fingerprints live beside the default. Carry them from
            # disk under the record lock, never from stale callers or replication.
            resets = stored.get("chat_model_resets", {})
            if chat_default is not None:
                reviewed, reset = chat_default
                if not stored or decode_stored_instance(stored) != reviewed:
                    raise ValueError("Agent binding changed during selection")
                if reset is not None:
                    session, choice = reset
                    resets[session] = choice
            if resets:
                written["chat_model_resets"] = resets
            atomic_json_write(path, written, indent=2, sort_keys=True)
        if not stored or _listing_fields(stored) != _listing_fields(written):
            # MUTATION: drop this and test_an_agent_added_renamed_placed_or_retired_pushes_one_agents_notice reddens.
            self.listing_changed(instance.id, stored.get("workspace_id"), written.get("workspace_id"))
        return instance

    def listing_changed(self, persona_instance_id: str, *workspace_ids: str | None, change: str | None = None) -> None:
        """An agent's list row was created, renamed, re-placed or archived: one event names the agent and the
        workspaces whose lists it left or joined, so an open Eternia hears it from any process
        (``serve/socket/list_changes.py`` follows the log), then this process's listeners are told. *change* names a removal (``retire_archive.RETIRED``)."""

        workspaces = list(dict.fromkeys(item for item in workspace_ids if item))
        emit_store_event(self.event_log, "persona_instance.listing_changed",
                         {"persona_instance_id": persona_instance_id, "workspace_ids": workspaces,
                          **({"change": change} if change else {})}, domain="store")
        instance_listing_changed(persona_instance_id, workspaces)

    def set_character_assignment(self, instance_id: str, change: CharacterAssignmentChange) -> PersonaInstance:
        instance = self.get(instance_id)
        return self.write(instance, character_change=change)

    def event(self, event_type: str, instance: PersonaInstance, payload: dict[str, Any]) -> None:
        self.event_log.append(Event(ts=now(), type=event_type, task_id=None, run_id=None, persona_id=instance.persona_id, payload={**payload, "persona_instance_id": instance.id}))

    # ── verbs other parts call on the writer. Each body is its lane module's function; a method stays
    # here only where moving its callers to the function would widen a gated import edge (the module
    # docstring names them). Inside this package the lanes call one another's functions.

    def assert_bindable(self, **request) -> str:
        return chat_binding.assert_bindable(self, **request)

    def clear_chat_session_binding(self, instance: PersonaInstance, **request) -> dict[str, Any] | None:
        return chat_binding.clear_chat_session_binding(self, instance, **request)

    def retired_instance_archive_path(self, persona_instance_id: str | None, *, persona_id: str | None = None):
        return retired_ids.retired_instance_archive_path(self, persona_instance_id, persona_id=persona_id)

    def retired_instance_row(self, persona_instance_id: str | None) -> PersonaInstance | None:
        return retired_ids.retired_instance_row(self, persona_instance_id)

    #: The agent whose old hidden copy an id names, and the agent whose chat an id holds, gone ones too.
    hidden_copy_agent = staticmethod(retired_ids.hidden_copy_agent)
    holder_agent = retired_ids.holder_agent

    def update_profile(self, persona_instance_id: str, **fields) -> PersonaInstance:
        return profile_writes.update_profile(self, persona_instance_id, **fields)

    def save_chat_default(self, reviewed, selection, *, reset):
        return profile_writes.save_chat_default(self, reviewed, selection, reset=reset)

    @staticmethod
    def chat_model_reset(instance_id, session, choice) -> bool:
        return profile_writes.chat_model_reset_matches(instance_id, session, choice)

    def retire(self, persona_instance_id: str, *, reason: str = "placement removed",
               requested_by: str | None = None, correlation_id: str | None = None) -> dict[str, Any]:
        """``retire.retire`` on this writer (kept as a method: see the module docstring)."""
        return retire_lane.retire(self, persona_instance_id, reason=reason, requested_by=requested_by,
                                  correlation_id=correlation_id)

    def toggle_steering_owner(self, child: str, owner: str, *, present: bool, departed: bool = False) -> dict[str, Any]:
        """``steering.toggle_steering_owner`` on this writer (kept as a method: see the module docstring)."""
        return steering.toggle_steering_owner(self, child, owner, present=present, departed=departed)

"""``PersonaInstanceStore`` — the persona-instance roster writer (one JSON row per
instance under ``persona_instances_dir()``).

It keeps the record verbs: read a row (``get``), scan the roster (``scan_all`` / ``list_all``), write
a row (``update`` / ``patch_fields`` / ``write``, the one locked writer), announce a change
(``event``), set a character, mint a placed instance (``add_instance``) and ask whether a live run
holds an instance (``has_live_run``). Every lane verb (chat binding, steering, replicate, repair,
profile writes, retire) is a function in its own module taking this writer as its first argument;
inside this package the lanes call one another's functions.

A lane verb keeps a one-line method here only where another part calls it on the writer and moving
that caller to the function would widen a gated import edge (``tests/fixtures/import_layers_grandfathered.json``):
``retire`` and ``add_instance`` (the ``create|identity`` inner cycle), ``toggle_steering_owner``
(``board|agents``), and the chat-binding, replica, profile-write and retired-row verbs the chats,
chat-turn, realms and discussions features call (their ``…|agents`` sideways cycles).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.agents.locations import persona_instances_dir, persona_instance_path
from agent_runtime.agents.characters.character_assignment import CharacterAssignmentChange, CharacterAssignmentReplication, preserve_character_assignment
from agent_runtime.store import agent_record_write_lock
from agent_runtime.agents.agent_create_phases import timed_create_subphase
from agent_runtime.vocabulary import PersonaInstancesUnreadable
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event, PersonaInstance
from agent_runtime.agents.identity.persona_instance_changes import instance_listing_changed, instance_may_have_changed
from agent_runtime.agents.identity.persona_assignments import chat_binding, profile_writes, replicate, retire as retire_lane, retired_ids, steering
from agent_runtime.agents.identity.persona_assignments.chat_binding import _durable_chat_root
from agent_runtime.agents.identity.persona_assignments.identity import _normalize_instance_source_persona, canonical_persona_instance_id, persona_chat_session_id_for, persona_instance_id_for_placement
from agent_runtime.agents.identity.persona_assignments.scan import PersonaInstanceScan, decode_stored_instance, read_instance_row
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token, safe_optional_token, to_jsonable

__layer__ = "stores"

__all__ = [
    "PersonaInstanceStore",
]


# S70 removed ``PersonaAssignmentSpec`` with the assignment MINT side (the rest
# of the store went at RT-FULL-PERSONAASSIGNMENTSTORE, 2026-10-25). The spec's one production consumer was
# ``create_or_resume``, whose one caller was the retired free-floating queue
# verb chain.


#: What decides whether an agent is working (``summary._persona_instance_is_active_lane``): a write
#: that moves one of these may move the agent's working state.
_WORKING_FIELDS = ("state", "current_task_id", "goal_id", "current_assignment_id", "active_run_id")


def _working_fields(row: dict) -> tuple:
    return tuple(row.get(name) if name == "state" else bool(row.get(name)) for name in _WORKING_FIELDS)


#: The stored fields an agent list row shows its identity and place by: a write that moves one (or a
#: new row) is a listing change (row RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME).
#: The model lane and the skill overrides move what an agent's prompt details show, so they take the same
#: listing notice (row RT-FU-AN-AGENTS-MODEL-SKILLS-OR-A-CHATS-PERMISSION-CHANGE-TELLS-THE-LISTS); never
#: ``updated_at`` alone.
_LISTING_FIELDS = ("persona_id", "display_name", "workspace_id",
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
    def __init__(self, event_log: EventLog | None = None, *, preparation_epoch=None, before_insert=None):
        self.event_log = event_log or EventLog()
        self.preparation_epoch = preparation_epoch
        self.before_insert = before_insert

    # S-DUP4 removed ``create_free_floating``; the mode ``free_floating`` is retired as legacy
    # (w1219ba-hmpersona): nothing reads it, and a stored row still carrying it reads as not holding a
    # chat (``agent_runtime.vocabulary.holds_chat``).

    # RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT removed ``ensure_for_persona`` /
    # ``ensure_for_personas``: they minted a hidden copy ``personainst_<persona>`` of every agent on
    # discovery, prewarm, every snapshot build, status, the peer roster, every send and the CLI, so a
    # read wrote the rows it read (a named ``never_converged`` trigger of the snapshot cache). An
    # agent's template is its persona; every live agent is a placed instance (plan
    # ``agent-template-vs-canonical-instance-2026-11-21``). Readers list the store; a profile rebind
    # cascades through ``persona_profile_binding``; a persona's name was synced only onto the hidden
    # copy, never onto a placement, so nothing replaces that half.

    def get(self, persona_instance_id: str) -> PersonaInstance:
        path = persona_instance_path(persona_instance_id)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            # The literal file wins (canonical ids are read verbatim — zero
            # behaviour change). Only when it is missing do we resolve the same
            # id-scheme drift the identity module already defines, so a caller
            # that hands us a legacy/actor-token id (the Launcher graph save, a
            # replayed spec, a CLI verb) reaches the real row instead of a hard
            # "not found". Re-raise the original error for a genuinely absent id.
            resolved = self._resolve_stored_instance_id(persona_instance_id)
            if resolved is None:
                raise
            raw = json.loads(persona_instance_path(resolved).read_text(encoding="utf-8"))
        return decode_stored_instance(raw)

    def _resolve_stored_instance_id(self, raw_id: str) -> str | None:
        """Resolve a caller-supplied id to the id of the row actually on disk.

        Tolerates exactly the drift :mod:`persona_instance_identity` already
        knows how to collapse: structural actor-token drift
        (``persona_personainst_x`` -> ``personainst_x`` /
        ``persona:<persona>`` -> canonical channel, via
        :func:`canonical_persona_instance_id`) and the durable
        legacy->canonical alias registry (the operator-hash schemes the store
        reconciler records). Returns a stored id whose file exists, or ``None``
        so the caller raises on a genuinely missing row. Read-only: it never
        mints or rewrites a row — the reconciler remains the durable cleanup.
        The asked id may also be an agent's canonical id whose record is
        stored under an alias (``identity_lookup.instance_for_id``).
        """
        candidates: list[str] = []

        def _add(candidate: str | None) -> None:
            if candidate and candidate != raw_id and candidate not in candidates:
                candidates.append(candidate)

        structural = canonical_persona_instance_id(raw_id)
        _add(structural)
        try:
            from agent_runtime.agents.identity.persona_instance_identity import load_persona_instance_aliases

            aliases = load_persona_instance_aliases()
        except Exception:
            aliases = {}
        _add(aliases.get(raw_id))
        if structural:
            _add(aliases.get(structural))
        for candidate in candidates:
            if persona_instance_path(candidate).exists():
                return candidate
        # The other way round: an agent's canonical id -- the id every lean call names it by -- reaches
        # its record still stored under an alias (RT-FU-EVERY-AGENT-CALL-NAMES-AN-AGENT-BY-THE-SAME-ID).
        # MUTATION: return ``None`` here and test_a_verb_given_a_rekeyed_agents_canonical_id_reaches_its_record
        # reddens.
        from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id

        found = instance_for_id(raw_id, self.list_all())
        return None if found is None else found[1].id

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

    def add_instance(
        self,
        *,
        persona_id: str,
        placement_id: str,
        display_name: str | None = None,
        session_id: str | None = None,
        workspace_id: str | None = None,
        realm_id: str | None = None,
        client_scope: str | None = None,
        correlation_id: str | None = None,
    ) -> PersonaInstance:
        # ``correlation_id``: the placing gesture's token, handed to
        # ``open_chat`` (correlation-id plan P2) — the argv
        # ``persona instance open-chat --add-instance`` door's half of the join.
        normalized_persona = _normalize_instance_source_persona(persona_id)
        normalized_placement = safe_assignment_token(placement_id)
        if not normalized_placement:
            raise ValueError("placement_id is required for an additional persona instance")
        # ONE id shape and one rule (owner ruling 2026-10-15,
        # RT-AGENT-CREATE-REFUSES-UNMARKED): every placement door already asked
        # this, but the store took any token, and that is how the unmarked
        # ``personainst_chara_a2_7b31d0e4`` ghost was minted. The doors keep
        # their typed refusals; this is the floor none of them can skip.
        from agent_runtime.vocabulary import (
            PLACEMENT_ID_NOT_DISCRIMINABLE_REASON,
            looks_like_deliberate_placement,
            placement_id_not_discriminable_message,
        )

        if not looks_like_deliberate_placement(normalized_placement):
            raise ValueError(
                f"{PLACEMENT_ID_NOT_DISCRIMINABLE_REASON}: "
                + placement_id_not_discriminable_message(normalized_placement)
            )
        instance_id = persona_instance_id_for_placement(normalized_placement)
        try:
            existing = self.get(instance_id)
        except Exception:
            existing = None
        if existing is not None and existing.persona_id != normalized_persona:
            raise ValueError(f"placement already belongs to {existing.persona_id}: {normalized_placement}")
        normalized_session = safe_assignment_text(session_id, limit=200) if session_id is not None else None
        if normalized_session and self._session_owned_by_other_instance(normalized_session, instance_id):
            normalized_session = None
        # The asked name titles the chat; with none asked, an existing seat's own name does.
        bound_display_name = safe_assignment_text(display_name, limit=120) or (
            safe_assignment_text(getattr(existing, "display_name", None), limit=120) if existing is not None else ""
        )
        root = normalized_session or persona_chat_session_id_for(instance_id)
        # See ``create_operator_chat``: every refusal this bind can raise is
        # decidable without writing, so it is decided before the root is made
        # durable rather than after.
        with timed_create_subphase("bindable_ms"):
            self.assert_bindable(
                persona_id=normalized_persona,
                session_id=root,
                persona_instance_id=instance_id,
            )
        # ``display_name`` names the seat only when this bind makes it (``open_chat``).
        return self.open_chat(
            persona_id=normalized_persona,
            persona_instance_id=instance_id,
            session_id=_durable_chat_root(
                root,
                persona_id=normalized_persona,
                display_name=bound_display_name,
                client_scope=client_scope,
            ),
            display_name=display_name,
            workspace_id=workspace_id,
            realm_id=realm_id,
            correlation_id=correlation_id,
        )

    def _session_owned_by_other_instance(self, session_id: str, instance_id: str) -> bool:
        """Is this chat session already the default of a DIFFERENT instance?

        A uniqueness guard, so it answers by searching, so its negative is worth
        exactly what its enumeration is worth: an instance row that will not
        decode is an owner this loop cannot see, the guard answers ``False``, and
        a second binding lands on a session that already had one — the class-key
        fence's blind spot, one subsystem over. Refuses rather than answering
        ``False`` it cannot support.
        """
        scan = self.scan_all()
        if scan.unreadable:
            raise PersonaInstancesUnreadable(
                f"cannot establish sole ownership of chat session {session_id}: "
                f"{scan.unreadable} persona instance row(s) will not decode; "
                "repair or remove them before binding"
            )
        for instance in scan.instances:
            if instance.id != instance_id and instance.default_chat_session_id == session_id:
                return True
        return False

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

    def has_live_run(self, instance: PersonaInstance) -> bool:
        """Whether a run this instance names is still active: the guard every retire, delete and repair asks."""
        # S56 removed the worker arm: the store it read is gone and no instance
        # can carry ``active_worker_session_id`` any more. The run arm is the
        # whole check.
        run_id = safe_optional_token(instance.active_run_id)
        if run_id:
            try:
                from agent_runtime.store import ACTIVE_RUN_STATES, RunStore

                run = RunStore().get(run_id)
                if run.state in ACTIVE_RUN_STATES:
                    return True
            except Exception:
                pass
        return False

    def write(self, instance: PersonaInstance, *, character_change: CharacterAssignmentChange | CharacterAssignmentReplication | None = None, repair_unreadable: bool = False, chat_default=None) -> PersonaInstance:
        if self.preparation_epoch is not None:
            self.preparation_epoch.invalidate()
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
            from agent_runtime.agents.identity.edits.receipts import check_preimage
            check_preimage("instance", instance.id, stored)
            if isinstance(character_change, CharacterAssignmentChange):
                # A character-only edit never writes a stale chat/profile row.
                instance = decode_stored_instance(stored)
            elif isinstance(character_change, CharacterAssignmentReplication) and stored:
                from agent_runtime.realms import PERSONA_INSTANCE_TRAVEL_FIELDS
                fresh = decode_stored_instance(stored)
                for name in PERSONA_INSTANCE_TRAVEL_FIELDS - {"id", "persona_id", "steered_by"}:
                    setattr(fresh, name, getattr(instance, name))
                fresh.updated_at = instance.updated_at
                instance = fresh
            elif not stored and character_change is None and instance.character_assignment is None:
                # New identities can inherit a migrated persona immediately.
                # Existing rows with legacy placement choices stay untouched.
                from agent_runtime.agents.identity.roster import ensure_persisted_personas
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
        if _working_fields(stored) != _working_fields(written):
            # MUTATION: drop this and test_a_state_write_pushes_the_agents_change reddens.
            instance_may_have_changed(instance.id)
        if not stored or _listing_fields(stored) != _listing_fields(written):
            # MUTATION: drop this and test_an_agent_added_renamed_placed_or_retired_pushes_one_agents_notice reddens.
            instance_listing_changed(instance.id, (stored.get("workspace_id"), written.get("workspace_id")))
        return instance

    def set_character_assignment(self, instance_id: str, change: CharacterAssignmentChange) -> PersonaInstance:
        instance = self.get(instance_id)
        return self.write(instance, character_change=change)

    def event(self, event_type: str, instance: PersonaInstance, payload: dict[str, Any]) -> None:
        self.event_log.append(Event(ts=now(), type=event_type, task_id=instance.current_task_id, run_id=instance.active_run_id, persona_id=instance.persona_id, payload={**payload, "persona_instance_id": instance.id}))

    # ── verbs other parts call on the writer. Each body is its lane module's function; a method stays
    # here only where moving its callers to the function would widen a gated import edge (the module
    # docstring names them). Inside this package the lanes call one another's functions.

    def open_chat(self, **request) -> PersonaInstance:
        return chat_binding.open_chat(self, **request)

    def assert_bindable(self, **request) -> str:
        return chat_binding.assert_bindable(self, **request)

    def clear_chat_session_binding(self, instance: PersonaInstance, **request) -> dict[str, Any] | None:
        return chat_binding.clear_chat_session_binding(self, instance, **request)

    def rollback_chat_root_bind(self, **request) -> bool:
        return chat_binding.rollback_chat_root_bind(self, **request)

    def retired_instance_archive_path(self, persona_instance_id: str | None, *, persona_id: str | None = None):
        return retired_ids.retired_instance_archive_path(self, persona_instance_id, persona_id=persona_id)

    def retired_instance_row(self, persona_instance_id: str | None) -> PersonaInstance | None:
        return retired_ids.retired_instance_row(self, persona_instance_id)

    def update_profile(self, persona_instance_id: str, **fields) -> PersonaInstance:
        return profile_writes.update_profile(self, persona_instance_id, **fields)

    def save_chat_default(self, reviewed, selection, *, reset):
        return profile_writes.save_chat_default(self, reviewed, selection, reset=reset)

    @staticmethod
    def chat_model_reset(instance_id, session, choice) -> bool:
        return profile_writes.chat_model_reset_matches(instance_id, session, choice)

    def replicate_instance(self, body: dict[str, Any], **request) -> PersonaInstance:
        return replicate.replicate_instance(self, body, **request)

    def retire_replica(self, persona_instance_id: str, **request) -> dict[str, Any]:
        return replicate.retire_replica(self, persona_instance_id, **request)

    def park_replica(self, persona_instance_id: str, parked_dir) -> PersonaInstance:
        return replicate.park_replica(self, persona_instance_id, parked_dir)

    def unpark_replica(self, parked_path) -> PersonaInstance:
        return replicate.unpark_replica(self, parked_path)

    def apply_replicated_steering(self, persona_instance_id: str, parents, **request):
        return replicate.apply_replicated_steering(self, persona_instance_id, parents, **request)

    def retire(self, persona_instance_id: str, *, reason: str = "placement removed",
               requested_by: str | None = None, correlation_id: str | None = None) -> dict[str, Any]:
        """``retire.retire`` on this writer (kept as a method: see the module docstring)."""
        return retire_lane.retire(self, persona_instance_id, reason=reason, requested_by=requested_by,
                                  correlation_id=correlation_id)

    def toggle_steering_owner(self, child: str, owner: str, *, present: bool, departed: bool = False) -> dict[str, Any]:
        """``steering.toggle_steering_owner`` on this writer (kept as a method: see the module docstring)."""
        return steering.toggle_steering_owner(self, child, owner, present=present, departed=departed)

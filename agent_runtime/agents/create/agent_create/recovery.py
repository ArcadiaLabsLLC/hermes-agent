"""One scoped intent and one owner for a placement across process death.

Lock order: key, placement, then the ordinary mint / office writers. An
intent names the artifacts before mint. Only the store's create-only callback,
under its own write lock, can journal their exact precommit images. The
randomly allocated chat id distinguishes even two otherwise identical seats.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import nullcontext
from dataclasses import replace
from typing import Any

from utils import atomic_json_write
from agent_runtime.agents.create.agent_create.outcome import (
    ERR_CONFLICT, ERR_HANDLER_FAILED, PHASE_INSTANCE, PHASE_PLACEMENT, refused,
)
from agent_runtime.agents.create.agent_create_reservations import (
    AgentCreateReservationError, STATE_DONE, STATE_INSTANCE_MINTED, STATE_PLACED,
    STATE_RESERVED, STATE_ROLLED_BACK,
)
from agent_runtime.agents.identity.persona_assignments.identity import persona_chat_session_id_for
from agent_runtime.agents.identity.persona_assignments.independent import planned_identity
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.locations import identity_data_path, persona_instance_path
from agent_runtime.store import agent_create_lock, agent_record_write_lock, office_lock
from agent_runtime.vocabulary import NotFound, STDIO_OWNER, to_jsonable

__layer__ = "stores"


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _intent(attempt, method: str, caller) -> str:
    request = attempt.request
    principal = caller if caller is not None else STDIO_OWNER
    return _hash([
        method, attempt.requested_by, request.install_id, request.client_scope,
        [getattr(principal, name, None) for name in (
            "kind", "device_id", "peer_install_id", "computer_id", "machine_id", "namespace",
        )],
        request.persona_id, request.source_instance_id, request.display_name,
        request.workspace_id, request.realm_id, request.placement_id, request.position, request.folder,
    ])


def placement_lock(request):
    if not request.seated:
        return nullcontext()
    return agent_create_lock("placement-" + _hash(request.persona_instance_id.casefold()))


def _claim_path(instance_id: str):
    return identity_data_path("placements", _hash(instance_id.casefold()))


def _claim(record) -> dict:
    return {"key": record.key_digest, "intent": record.intent, "session_id": record.artifacts["session_id"]}


def _conflict(reason: str, *, clean: bool = True):
    return refused(ERR_CONFLICT, reason, {"reason": reason, "phase": PHASE_INSTANCE, "rolled_back": clean})


def _persona_profile(persona_id) -> str | None:
    """The reserved persona's profile, or ``None`` when it is not on the roster (or unreadable)."""

    from agent_runtime.agents.identity.roster import persona_profiles

    try:
        return persona_profiles().get(str(persona_id)) if persona_id else None
    except Exception:  # an interrupted create still answers its refusal
        return None


def uncertain(record, phase: str = PHASE_INSTANCE):
    artifacts = record.artifacts
    return refused(ERR_HANDLER_FAILED, "Creation interrupted. Retry the same key.", {
        "reason": "reservation_corrupt", "phase": phase, "rolled_back": False,
        "persona_id": artifacts.get("persona_id"), "profile_id": _persona_profile(artifacts.get("persona_id")),
        "persona_instance_id": record.persona_instance_id, "placement_id": record.placement_id,
        "default_chat_session_id": artifacts.get("session_id"), "actor_key": artifacts.get("actor_key"),
    })


def _free_seat(attempt):
    request = attempt.request
    instance_id = request.persona_instance_id
    if PersonaInstanceStore().retired_instance_archive_path(instance_id) is not None:
        return _conflict("instance_retired")
    exact = attempt.exact()
    try:
        if exact.canonical(instance_id) != instance_id:
            return _conflict("placement_conflict")
    except ValueError:
        return _conflict("instances_unreadable")
    if instance_id in exact.records or persona_instance_path(instance_id).exists():
        return _conflict("placement_conflict")
    with office_lock(request.workspace_id):
        if not _actor_absent(attempt.store, request.workspace_id, instance_id):
            return _conflict("placement_conflict")
    return None


def _actor_absent(office, workspace_id: str, instance_id: str) -> bool:
    scan = office.scan_actors(workspace_id, include_archived=True)
    if scan.unreadable or any(instance_id in (a.actor_key, a.persona_instance_id) for a in scan.actors):
        return False
    try:
        return instance_id not in office.get_surface(workspace_id).archived_actor_keys
    except NotFound:
        return True


def admit(attempt, *, method: str, caller, independent: bool):
    reservation, request = attempt.reservation, attempt.request
    record = reservation.record
    intent = _intent(attempt, method, caller)
    skills = None if request.skills is None else list(request.skills)
    # An independent create's planned profile shares its persona id's digest, so the persona id alone binds it.
    persona_id = planned_identity(request.placement_id, request.idempotency_key)[0] if independent else request.persona_id
    if not record.is_new:
        if not record.intent:
            return uncertain(record)
        if record.intent != intent or (record.state != STATE_PLACED and skills != record.skills):
            raise AgentCreateReservationError("idempotency_conflict", "Retry intent differs from the reserved operation.")
        if (record.artifacts.get("persona_id") != persona_id or
                record.placement_id != (request.placement_id or None) or
                record.persona_instance_id != (request.persona_instance_id if request.seated else None)):
            return uncertain(record)
        if record.state in {STATE_DONE, STATE_PLACED} and record.result.get("persona_id") != persona_id:
            return uncertain(record)
    if request.seated and (record.is_new or (record.state == STATE_RESERVED and not record.artifacts.get("instance_hash"))):
        refusal = _free_seat(attempt)
        if refusal:
            return refusal
        if record.is_new and _claim_path(request.persona_instance_id).exists():
            return _conflict("placement_conflict")
    if record.is_new:
        reservation.mark_intent(intent, request, artifacts={
            "independent": independent, "persona_id": persona_id,
            "original_skills": skills,
            "session_id": persona_chat_session_id_for(request.persona_instance_id) if request.seated else None,
        })
        record = reservation.record
    attempt.request = replace(request, session_id=record.artifacts["session_id"],
                              reservation_owner=_hash([record.key_digest, intent]))
    if not request.seated:
        return None
    path = _claim_path(record.persona_instance_id)
    if not path.exists() and record.state == STATE_RESERVED and not record.artifacts.get("instance_hash"):
        atomic_json_write(path, _claim(record))
    if not path.exists() or json.loads(path.read_text(encoding="utf-8")) != _claim(record):
        return uncertain(record)
    verify = _RECOVERY_CHECKS.get(record.state)
    return verify(attempt, record) if verify else None


def _recover_pending_insert(attempt, record):
    # Death between the row's atomic replace and mark_instance_minted.
    if not record.artifacts.get("instance_hash"):
        return None
    if not persona_instance_path(record.persona_instance_id).exists():
        return _free_seat(attempt)
    require_owned(record, PersonaInstanceStore().get(record.persona_instance_id))
    attempt.reservation.mark_instance_minted(
        persona_instance_id=record.persona_instance_id, placement_id=record.placement_id,
    )
    return None


def _verify_seated_result(attempt, record):
    if (not record.artifacts.get("actor_hash") or
            record.result.get("persona_instance_id") != record.persona_instance_id or
            record.result.get("actor_key") != record.persona_instance_id or
            record.result.get("workspace_id") != record.workspace_id or
            record.result.get("default_chat_session_id") != record.artifacts["session_id"]):
        return uncertain(record)
    return None


def _verify_skills_target(attempt, record):
    refusal = _verify_seated_result(attempt, record)
    if refusal:
        return refusal
    require_owned(record, PersonaInstanceStore().get(record.persona_instance_id), unchanged=False)
    # The actor may move or be archived between placement and correction.
    # Skills still target only the verified instance. Never seat it again.
    with office_lock(record.workspace_id):
        if attempt.store.actor_exists(record.workspace_id, record.persona_instance_id):
            actor = attempt.store.get_actor(record.workspace_id, record.persona_instance_id)
            if (actor.persona_instance_id != record.persona_instance_id or
                    actor.persona_id != record.artifacts["persona_id"] or actor.workspace_id != record.workspace_id):
                return uncertain(record, PHASE_PLACEMENT)
    return None


_RECOVERY_CHECKS = {
    STATE_RESERVED: _recover_pending_insert,
    STATE_DONE: _verify_seated_result,
    STATE_PLACED: _verify_skills_target,
}


def terminal(record) -> bool:
    return record.state in {STATE_DONE, STATE_ROLLED_BACK}


def inserted(attempt) -> bool:
    record = attempt.reservation.record
    if record.state not in {STATE_INSTANCE_MINTED, STATE_PLACED} or not record.artifacts.get("actor_hash"):
        return False
    return record.state == STATE_PLACED or observed_actor(attempt) is not None


def discard_unminted(attempt) -> None:
    record = attempt.reservation.record
    if record.state == STATE_RESERVED and "instance_hash" not in record.artifacts:
        if record.persona_instance_id:
            _claim_path(record.persona_instance_id).unlink(missing_ok=True)
        attempt.reservation.discard_unminted()


def _binding(record, instance) -> bool:
    return (record.persona_instance_id == instance.id and record.workspace_id == instance.workspace_id
            and record.artifacts["persona_id"] == instance.persona_id
            and record.artifacts["session_id"] == instance.default_chat_session_id)


def journal_instance(attempt, instance):
    record = attempt.reservation.record
    if not _binding(record, instance) or instance.realm_id != attempt.request.realm_id:
        raise ValueError("Mint returned a different instance.")
    from agent_runtime.agents.create.agent_create_phases import timed_create_subphase

    with timed_create_subphase("spawned_by_write_ms"):
        instance.record_creator(attempt.requested_by)
        attempt.reservation.journal(instance_hash=_hash(to_jsonable(instance)))


def require_owned(record, instance, *, unchanged=True):
    if not _binding(record, instance) or not record.artifacts.get("instance_hash"):
        raise ValueError("Unverified instance owner.")
    if unchanged:
        raw = json.loads(persona_instance_path(instance.id).read_text(encoding="utf-8"))
        if _hash(raw) != record.artifacts["instance_hash"]:
            raise ValueError("The reserved instance changed.")


def journal_actor(attempt, actor):
    record = attempt.reservation.record
    if (actor.actor_key != record.persona_instance_id or actor.persona_instance_id != actor.actor_key or
            actor.persona_id != record.artifacts["persona_id"] or actor.workspace_id != record.workspace_id):
        raise ValueError("The office resolved a different actor.")
    attempt.reservation.journal(actor_key=actor.actor_key, actor_hash=_hash(to_jsonable(actor)))


def observed_actor(attempt):
    record = attempt.reservation.record
    if not record.artifacts.get("actor_hash"):
        return None
    with office_lock(record.workspace_id):
        if not attempt.store.actor_exists(record.workspace_id, record.persona_instance_id):
            return None
        actor = attempt.store.get_actor(record.workspace_id, record.persona_instance_id)
        if _hash(to_jsonable(actor)) != record.artifacts["actor_hash"]:
            raise ValueError("The actor changed before placement was acknowledged.")
        return actor


def retire_owned(reservation, instance_id: str, placement_id: str):
    from agent_runtime.office import OfficeStore
    from agent_runtime.agents.identity.persona_assignments.independent import archive_failed_placement_identity

    record = reservation.record
    store = PersonaInstanceStore()
    with office_lock(record.workspace_id), agent_record_write_lock("instance", instance_id):
        if (record.state != STATE_INSTANCE_MINTED or record.placement_id != placement_id or
                json.loads(_claim_path(instance_id).read_text(encoding="utf-8")) != _claim(record) or
                not _actor_absent(OfficeStore(), record.workspace_id, instance_id)):
            raise ValueError("Cannot prove the placement absent and the mint owned.")
        instance = store.get(instance_id)
        # MUTATION: drop this check and test_compensation_never_retires_a_replaced_instance fails.
        require_owned(record, instance)
        store.retire(instance_id, reason="runtime.agent.create placement failed", requested_by="runtime.agent.create")
    if record.artifacts["independent"]:
        archive_failed_placement_identity(store, instance, placement_id,
                                          reservation_owner=_hash([record.key_digest, record.intent]))

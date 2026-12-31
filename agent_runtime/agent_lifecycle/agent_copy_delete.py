"""Delete an agent copy you made, in one step: it leaves every agent list.

Row ``RT-AN-INDEPENDENT-COPY-CANNOT-BE-DELETED`` (seen 2026-11-20 by w1118a-phoneN):
``persona instance retire`` archived a copy's instance and kept its chats, but the
copy's definition (``agents/<id>.json``) and its profile home stayed, and no door
removed either, so every reader of the roster still listed the copy. Review
w1118a.47 D5 ruled one door:

* it deletes a COPY — an independent agent (a persona minted for its own
  ``agent-<digest>`` profile, ``persona_lifecycle.is_independent_agent_persona``)
  or a duplicate (``based_on``) — stored in this install and declared by no config;
* it refuses a shipped agent (``shipped_agent``), any other persona
  (``not_a_copy``), an agent a realm holds (``held_by_realm``: a realm's agent
  selection lists it, or a shared realm's workspace roster or desk has it — unselect
  or remove it there first), and an agent with a live run (``instance_active``);
* every instance of the copy is retired as ``retire`` retires one — the row and its
  desks archived, its chats kept — its own channel included (the persona it is the
  channel of is going);
* its definition is moved to ``agents_archive/<ts>_delete/`` and its profile is
  moved to ``profiles/.retired-independent-agents/`` only when that profile is the
  copy's OWN: made for it (the independent create's owner marker, or a duplicate's)
  and bound by no other persona. A profile another agent uses
  stays, and the answer says why (``profile_kept``).

What may be deleted and why not is ``agent_actions.agent_delete_plan``'s, which an agent's offered
actions ask too; this module carries the plan out.

Nothing is erased: every move is archive-never-delete, as retire and the failed
create's ``_archive_unbound_identity`` are. A retry after a lost answer re-reads the
receipt and answers ``already_deleted: true``.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any

from hermes_cli.profiles import get_profile_dir
from hermes_constants import TOMBSTONE_DELETED, profile_tombstone_path
from hermes_time import now
from utils import atomic_json_write

from agent_runtime.install_roots import roots
from agent_runtime.agents import AgentStore, agent_path, PersonaInstanceStore, request_actor, shipped_reference
from agent_runtime.agent_lifecycle.agent_duplicate import AGENT_NAME_LOCK
from agent_runtime.agent_actions import _delete_plan, _realm_hold, AgentDeleteRefused, DeletePlan
from agent_runtime.store import agent_create_lock, agent_record_write_lock

__layer__ = "stores"

__all__ = ["delete_agent_copy", "put_away_agents_of_deleted_profiles"]

logger = logging.getLogger(__name__)

_RECEIPT = "delete-receipt.json"
_PROFILE_ARCHIVE = ".retired-independent-agents"
#: Why no profile was archived when the person had deleted it already, its chats with it.
_PROFILE_DELETED = "profile_deleted"


def _archive_root() -> Path:
    return roots.store_root() / "agents_archive"


def _receipt_for(persona_id: str) -> dict[str, Any] | None:
    """The receipt of an earlier delete of ``persona_id``, newest first."""

    token = roots.safe_path_token(persona_id)
    for receipt in sorted(_archive_root().glob(f"*_delete/{token}/{_RECEIPT}"), reverse=True):
        try:
            return json.loads(receipt.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


def _retire_all(plan: DeletePlan, correlation_id: str | None, actor: str) -> list[dict[str, Any]]:
    store = PersonaInstanceStore()
    retired = []
    for instance in plan.instances:
        # WHO deleted it, not the verb's name (RT-RETIRED-AGENT-RECORD-SAYS-WHO-REMOVED-IT).
        # MUTATION: pass requested_by="runtime.agent.delete" again and test_a_delete_records_who_deleted_it reddens.
        result = store.retire(instance.id, reason="agent deleted", requested_by=actor, correlation_id=correlation_id)
        retired.append({key: result.get(key) for key in
                        ("persona_instance_id", "archive_path", "archived_actor_keys", "office_archive_failures")})
    return retired


def delete_agent_copy(
    persona_id: str, *, correlation_id: str | None = None, requested_by: str | None = None,
) -> dict[str, Any]:
    """Delete the copy ``persona_id``; the answer names everything it moved and what it kept.

    ``requested_by`` is who asked (``agent_runtime.agents.identity.request_actor``; ``unknown`` when nobody is named), on
    every retired instance's record and the delete's own receipt."""

    actor = request_actor(requested_by)
    with agent_create_lock(AGENT_NAME_LOCK):
        try:
            plan = _delete_plan(persona_id)
        except AgentDeleteRefused as exc:
            receipt = _receipt_for(persona_id) if exc.reason == "persona_not_found" else None
            if receipt is not None:
                return {**receipt, "already_deleted": True}
            raise
        return _carry_out(plan, correlation_id, actor)


def put_away_agents_of_deleted_profiles() -> list[str]:
    """Take each agent whose Hermes profile a person deleted out of every list, with its copies in the workspaces;
    the ids put away. Asked before the agents are listed, so no list names one (owner 2026-12-31).

    Archived as :func:`delete_agent_copy` archives; the chats went with the profile. A shipped agent stays, one a
    realm holds stays until it is taken out there, and one still answering goes at the next look. Never raises: the
    list it runs before is served either way.
    """

    try:
        if not any(_profile_was_deleted(persona) for persona in AgentStore().list_all()):
            return []
        with agent_create_lock(AGENT_NAME_LOCK):
            return [persona.id for persona in AgentStore().list_all()
                    if _profile_was_deleted(persona) and _put_away(persona)]
    except Exception:
        logger.exception("the agents of a deleted profile could not be put away")
        return []


def _profile_was_deleted(persona: Any) -> bool:
    """Its profile's delete finished. A rename leaves its old name's record unfinished, so it never counts."""

    if not persona.hermes_profile or persona.hermes_profile == "default" or shipped_reference(persona) is not None:
        return False
    home = Path(get_profile_dir(persona.hermes_profile))
    try:
        # MUTATION: ask only that the record exists and test_a_renamed_profile_keeps_its_agent reddens.
        return not home.exists() and profile_tombstone_path(home).read_bytes().strip() == TOMBSTONE_DELETED.strip()
    except FileNotFoundError:
        return False


def _put_away(persona: Any) -> bool:
    store = PersonaInstanceStore()
    scan = store.scan_all()
    mine = [instance for instance in scan.instances if instance.persona_id == persona.id]
    if scan.unreadable or _realm_hold(persona, mine) or any(store.turn_in_flight(instance) for instance in mine):
        return False
    _carry_out(DeletePlan(persona, mine, _PROFILE_DELETED), None, "hermes profile delete")
    return True


def _carry_out(plan: DeletePlan, correlation_id: str | None, actor: str) -> dict[str, Any]:
    """Archive what *plan* names and write the receipt; the caller holds the name lock."""

    persona = plan.persona
    persona_id = persona.id
    retired = _retire_all(plan, correlation_id, actor)
    batch = _archive_root() / f"{now().strftime('%Y%m%dT%H%M%SZ')}_delete" / roots.safe_path_token(persona_id)
    batch.mkdir(parents=True, exist_ok=True)
    definition = batch / "persona.json"
    with agent_record_write_lock("persona", persona_id):
        from agent_runtime.agents import guidance_path
        os.replace(agent_path(persona_id), definition)
        guidance = guidance_path(persona_id)
        if guidance.exists():
            os.replace(guidance, batch / "instructions.json")
    profile_archive = None
    if plan.profile_kept is None:
        home = Path(get_profile_dir(persona.hermes_profile))
        target = home.parent / _PROFILE_ARCHIVE / uuid.uuid4().hex
        target.mkdir(parents=True)
        # MUTATION: skip this move and test_a_delete_removes_the_copy_from_every_list reddens.
        os.replace(home, target / "profile")
        profile_archive = str(target / "profile")
    receipt = {
        "persona_id": persona_id,
        "agent_name": persona.display_name,
        "profile": persona.hermes_profile,
        "retired_instances": retired,
        "definition_archive": str(definition),
        "profile_archive": profile_archive,
        "profile_kept": plan.profile_kept,
        "profile_used_by": plan.others,
        "chats_kept": plan.profile_kept != _PROFILE_DELETED,
        "requested_by": actor,
        "already_deleted": False,
    }
    if correlation_id:
        receipt["correlation_id"] = correlation_id
    atomic_json_write(batch / _RECEIPT, receipt)
    from agent_runtime.store import EventLog, emit_store_event

    # The persona authority moved: the same cue ``AgentStore.save`` gives.
    emit_store_event(
        EventLog(), "persona.updated", {"persona_id": persona_id, "display_name": persona.display_name}, domain="store"
    )
    return receipt

"""Persona ⇄ Hermes-profile binding: the one door that moves it.

A persona's ``hermes_profile`` decides which Hermes profile home backs it: the system
prompt, soul overlay, profile memory, skills, credentials and MCP servers the agent
runs with. :func:`rebind_persona_profile` is the only mutator of that binding (the
``agent set-profile`` verb), and it retires three defects a hand-driven
``AgentStore.save`` left behind (live incident, 2026-07-25):

1. **Silent config/store divergence**: the store record wins wholesale, so editing
   ``config.yaml`` alone is inert; ``profile_binding_index`` states the rule and
   shows the disagreement.
2. **``persona_instance.profile_id`` drift**: the instance rows are a PROJECTION of
   the persona's binding and placement rows have no self-heal, so the rebind cascades
   every row in the same operation.
3. **No accounting**: the rebind emits one typed :data:`REBIND_EVENT_TYPE`.

The operation is a short pipeline: plan (every typed refusal, before ANY write) →
report (the planned envelope) → apply (persona authority, then each instance
projection) → emit → finish. Rules:

* ``AgentStore.save`` stays the ONE persona write path, so ``persona.updated`` still fires.
* A busy instance BLOCKS the whole operation: rebinding under a live run would swap the
  prompt and credentials out from under an in-flight turn.
* ``dry_run`` validates everything, writes nothing and emits nothing (a verb that does not
  read its auto-registered ``--dry-run`` silently mutates on a preview; shipped twice).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from hermes_time import now

from agent_runtime.store import EventLog
from agent_runtime.vocabulary import AgentPersona, AgentRuntimeError, Event, optional_text

from agent_runtime.agents.profiles.instance_busy import instance_rows_for_persona
from agent_runtime.agents.profiles.profile_rebind_report import (
    binding_files,
    measured_artifact_delta,
    one_line_text,
    persona_realm_artifacts,
    projected_artifact_delta,
)

__layer__ = "lanes"

#: Typed operation event. MUST stay registered in
#: ``decision_contract_registry._EVENT_CONTRACTS`` — ``EventLog.append`` raises
#: ``unknown event type`` for anything else, so an unregistered emit fails every
#: rebind.
#:
#: Deliberately the ONLY event the cascade emits (no per-instance
#: ``persona_instance.profile_updated``): that type is in
#: ``patch_coverage.COVERED_DOMAIN_EVENT_TYPES``, so a batch carrying it without
#: a paired ``state.patched`` would ship as a patch frame that folds nothing.
#: ``persona.profile_rebound`` is uncovered, so the batch honestly degrades to a
#: full-core rebuild, and this one event names every row the operation moved.
REBIND_EVENT_TYPE = "persona.profile_rebound"

#: Terminal status of an apply. ``partially_applied`` = the persona authority
#: moved but at least one instance projection could not be written; those rows
#: are STRANDED (placement rows have no self-heal), so the operation must never
#: report a clean success.
STATUS_APPLIED = "applied"
STATUS_PARTIALLY_APPLIED = "partially_applied"

#: Event payloads are capped at 4KB (``EVENT_PAYLOAD_LIMIT_BYTES``). Bound the
#: per-instance detail lists and account the overflow rather than blowing the
#: cap. The failure list gets a smaller cap because each entry also carries a
#: reason string.
_EVENT_INSTANCE_CAP = 24
_EVENT_FAILED_CAP = 8

_DRY_RUN_NOTE = (
    "derived by re-pathing the realm's CURRENT persona artifacts onto the new profile; "
    "re-run without --dry-run for the measured delta"
)
_APPLIED_NEXT = (
    "refresh the Harness snapshot; this agent's next chat turn and mission run resolve the new profile's "
    "prompt, soul overlay, memory, skills and credentials"
)
_PARTIAL_NEXT = (
    "these rows are STRANDED on the old profile and placement rows have no self-heal; "
    "re-run the same command to retry only the rows that are still drifted"
)


class PersonaProfileRebindError(AgentRuntimeError):
    """Typed refusal from :func:`rebind_persona_profile`.

    ``code`` is the machine-readable reason that rides the CLI error envelope
    verbatim; ``details`` carries operator-safe identity/context only (persona
    ids, profile names, instance ids) — never file content or credentials.
    """

    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = dict(details or {})


@dataclass(frozen=True, slots=True)
class _RebindPlan:
    """Everything the validated rebind will do, read before any write."""

    persona_id: str
    persona: AgentPersona
    probe: AgentPersona
    target_profile: str
    from_profile: str | None
    old_home: Any
    new_home: Any
    instance_rows: list[dict[str, Any]]
    moving: list[dict[str, Any]]
    before_artifacts: list[dict[str, Any]]

    @property
    def persona_changes(self) -> bool:
        return self.from_profile != self.target_profile


@dataclass(frozen=True, slots=True)
class _RebindOutcome:
    """What the apply ACTUALLY did: rows moved, rows stranded, the measured delta."""

    moved: list[dict[str, Any]]
    failed: list[dict[str, Any]]
    artifact_delta: list[dict[str, Any]]


def rebind_persona_profile(
    persona_id: str,
    *,
    profile: str,
    dry_run: bool = False,
    actor: str = "operator",
    event_log: EventLog | None = None,
) -> dict[str, Any]:
    """Move a persona's ``hermes_profile`` and every instance projection with it.

    Refusals, typed and in this order, all before ANY write:

    1. ``persona_not_persisted`` — only store-persisted personas can be rebound; a
       catalog-only persona has no row to move, and writing one would mint exactly
       the config/store divergence this module surfaces.
    2. ``invalid_value`` / ``profile_missing`` — the target profile must be named and
       exist on disk (``profile_exists``).
    3. ``profile_not_ready`` — ``resolve_persona_profile`` must report ``ready`` for the
       persona under the NEW binding.
    4. ``instances_busy`` — any in-flight instance blocks the WHOLE operation and is
       named in the error; a half-rebound persona is the drift this verb retires.

    ``dry_run=True`` runs every check, computes the full consequence report, and
    returns with ``dry_run: True`` having written nothing and emitted nothing.
    """

    from agent_runtime.agents.identity.agent_store import AgentStore

    log = event_log or EventLog()
    store = AgentStore(event_log=log)
    plan = _plan_rebind(store, str(persona_id or "").strip(), profile, log)
    envelope = _planned_envelope(plan, actor)
    if dry_run:
        return _dry_run_envelope(envelope, plan)
    outcome = _apply_rebind(plan, store, log)
    if _rebind_mutated(plan, outcome):
        _emit_rebind_event(
            log,
            persona_id=plan.persona_id,
            from_profile=plan.from_profile,
            to_profile=plan.target_profile,
            actor=actor,
            moved=outcome.moved,
            failed=outcome.failed,
        )
    return _applied_envelope(envelope, plan, outcome)


# --------------------------------------------------------------------------- #
# Plan: detect and decide, refusing before any write
# --------------------------------------------------------------------------- #
def _plan_rebind(store: Any, persona_id: str, profile: str, log: EventLog) -> _RebindPlan:
    from agent_runtime.agents.profiles.profile_context import resolve_persona_profile

    persona = _persisted_persona(store, persona_id)
    target_profile = _existing_profile(persona_id, profile)
    probe = replace(persona, hermes_profile=target_profile)
    target_binding = _ready_binding(persona_id, target_profile, probe)
    instance_rows = instance_rows_for_persona(persona_id, event_log=log)
    _refuse_busy_instances(persona_id, target_profile, instance_rows)
    old_binding = resolve_persona_profile(persona)
    return _RebindPlan(
        persona_id=persona_id,
        persona=persona,
        probe=probe,
        target_profile=target_profile,
        from_profile=optional_text(persona.hermes_profile),
        old_home=old_binding.profile_home,
        new_home=target_binding.profile_home,
        instance_rows=instance_rows,
        moving=[row for row in instance_rows if optional_text(row["profile_id"]) != target_profile],
        before_artifacts=persona_realm_artifacts(persona_id),
    )


def _persisted_persona(store: Any, persona_id: str) -> AgentPersona:
    if not persona_id:
        raise PersonaProfileRebindError("persona_not_persisted", "persona_id is required")
    try:
        return store.get(persona_id)
    except Exception as exc:  # surface as a typed refusal
        raise PersonaProfileRebindError(
            "persona_not_persisted",
            f"agent bindings can only be moved on store-persisted agents; {persona_id} is not in the agent store",
            details={"persona_id": persona_id, "reason": one_line_text(exc)},
        ) from exc


def _existing_profile(persona_id: str, profile: str) -> str:
    from hermes_cli.profiles import normalize_profile_name, profile_exists

    raw_profile = str(profile or "").strip()
    if not raw_profile:
        raise PersonaProfileRebindError("invalid_value", "--profile is required", details={"persona_id": persona_id})
    target_profile = normalize_profile_name(raw_profile)
    if not profile_exists(target_profile):
        raise PersonaProfileRebindError(
            "profile_missing",
            f"Hermes profile '{target_profile}' does not exist",
            details={"persona_id": persona_id, "profile": target_profile, "known_profiles": _known_profiles()},
        )
    return target_profile


def _ready_binding(persona_id: str, target_profile: str, probe: AgentPersona) -> Any:
    from agent_runtime.agents.profiles.profile_context import resolve_persona_profile

    binding = resolve_persona_profile(probe)
    if binding.readiness != "ready":
        raise PersonaProfileRebindError(
            "profile_not_ready",
            f"Hermes profile '{target_profile}' is not ready: {binding.summary}",
            details={
                "persona_id": persona_id,
                "profile": target_profile,
                "readiness": binding.readiness,
                "summary": binding.summary,
            },
        )
    return binding


def _refuse_busy_instances(persona_id: str, target_profile: str, instance_rows: list[dict[str, Any]]) -> None:
    busy = [row for row in instance_rows if row["busy_reason"]]
    if not busy:
        return
    raise PersonaProfileRebindError(
        "instances_busy",
        "cannot rebind while agent instances are in flight: "
        + ", ".join(f"{row['persona_instance_id']} ({row['busy_reason']})" for row in busy),
        details={
            "persona_id": persona_id,
            "profile": target_profile,
            "busy_instances": [
                {"persona_instance_id": row["persona_instance_id"], "reason": row["busy_reason"], "state": row["state"]}
                for row in busy
            ],
        },
    )


# --------------------------------------------------------------------------- #
# Report: the envelope the plan promises, then the dry-run or applied ending
# --------------------------------------------------------------------------- #
def _planned_envelope(plan: _RebindPlan, actor: str) -> dict[str, Any]:
    moving_ids = {row["persona_instance_id"] for row in plan.moving}
    return {
        "ok": True,
        "persona_id": plan.persona_id,
        "display_name": plan.persona.display_name,
        "from_profile": plan.from_profile,
        "to_profile": plan.target_profile,
        "actor": one_line_text(actor, limit=80),
        "persona_changed": plan.persona_changes,
        "instances_total": len(plan.instance_rows),
        "instances_moved": [
            {
                "persona_instance_id": row["persona_instance_id"],
                "from_profile": optional_text(row["profile_id"]),
                "to_profile": plan.target_profile,
                "mode": row["mode"],
            }
            for row in plan.moving
        ],
        "instances_already_bound": [
            row["persona_instance_id"] for row in plan.instance_rows if row["persona_instance_id"] not in moving_ids
        ],
        # Always present so a consumer never has to distinguish "no failures"
        # from "this envelope shape does not report failures".
        "instances_failed": [],
        "binding_files": binding_files(plan.probe),
        "previous_binding_files": binding_files(plan.persona),
    }


def _dry_run_envelope(envelope: dict[str, Any], plan: _RebindPlan) -> dict[str, Any]:
    envelope["dry_run"] = True
    envelope["changed"] = bool(plan.persona_changes or plan.moving)
    envelope["realm_artifact_delta"] = {
        "measured": False,
        "projection_note": _DRY_RUN_NOTE,
        "realms": projected_artifact_delta(
            plan.before_artifacts,
            old_home=plan.old_home,
            new_home=plan.new_home,
            old_profile=plan.from_profile,
            new_profile=plan.target_profile,
        ),
    }
    envelope["next_expected"] = "no store write and no event were emitted; re-run without --dry-run to apply"
    return envelope


def _applied_envelope(envelope: dict[str, Any], plan: _RebindPlan, outcome: _RebindOutcome) -> dict[str, Any]:
    mode_by_id = {row["persona_instance_id"]: row["mode"] for row in plan.instance_rows}
    envelope["dry_run"] = False
    envelope["changed"] = bool(plan.persona_changes or outcome.moved)
    # On apply, `instances_moved` reports what ACTUALLY moved, not the plan the
    # envelope was seeded with — a stranded row must never appear as moved.
    envelope["instances_moved"] = [{**row, "mode": mode_by_id.get(row["persona_instance_id"])} for row in outcome.moved]
    envelope["instances_failed"] = outcome.failed
    envelope["realm_artifact_delta"] = {"measured": True, "realms": outcome.artifact_delta}
    if outcome.failed:
        return _partial_envelope(envelope, outcome.failed)
    envelope["status"] = STATUS_APPLIED
    envelope["next_expected"] = _APPLIED_NEXT
    return envelope


def _partial_envelope(envelope: dict[str, Any], failed: list[dict[str, Any]]) -> dict[str, Any]:
    envelope["ok"] = False
    envelope["status"] = STATUS_PARTIALLY_APPLIED
    envelope["error_code"] = "cascade_partial_failure"
    envelope["error"] = (
        "the persona binding moved but "
        f"{len(failed)} instance projection(s) did not: "
        + ", ".join(f"{item['persona_instance_id']} ({item['reason']})" for item in failed)
    )
    envelope["next_expected"] = _PARTIAL_NEXT
    return envelope


# --------------------------------------------------------------------------- #
# Apply: persona authority first, then every drifted projection
# --------------------------------------------------------------------------- #
def _apply_rebind(plan: _RebindPlan, store: Any, log: EventLog) -> _RebindOutcome:
    """Authority first, projections second, then the measured delta.

    No later pass re-heals a projection row (the hidden copy's ``ensure_for_persona``
    self-heal left with the mint, RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT;
    placement rows never had one), so each row's cascade is the only repair it gets: a
    failed row is recorded and reported, never swallowed and never allowed to abort the rest.
    """

    if plan.persona_changes:
        plan.persona.hermes_profile = plan.target_profile
        store.save(plan.persona)
    moved, failed = _cascade_instance_profiles(plan.target_profile, plan.moving, event_log=log)
    after = persona_realm_artifacts(plan.persona_id)
    return _RebindOutcome(moved=moved, failed=failed, artifact_delta=measured_artifact_delta(plan.before_artifacts, after))


def _cascade_instance_profiles(
    target_profile: str,
    moving: list[dict[str, Any]],
    *,
    event_log: EventLog,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Re-point every drifted instance projection; ``(moved, failed)``.

    Per-row isolation: aborting mid-loop would leave the persona authority already
    moved with an arbitrary suffix of rows stranded, no event and no envelope. A failed
    row carries its typed reason; the caller degrades the operation to a partial success.
    """

    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore

    store = PersonaInstanceStore(event_log=event_log)
    moved: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for row in moving:
        instance_id = str(row["persona_instance_id"])
        before = optional_text(row.get("profile_id"))
        try:
            instance = store.get(instance_id)
            before = optional_text(instance.profile_id)
            store.set_backing_profile(instance.id, target_profile)
        except Exception as exc:  # one bad row must not strand the others
            failed.append({"persona_instance_id": instance_id, "from_profile": before, "reason": one_line_text(exc, limit=200)})
            continue
        moved.append({"persona_instance_id": instance.id, "from_profile": before, "to_profile": target_profile})
    return moved, failed


# --------------------------------------------------------------------------- #
# Emit: the single evidence record
# --------------------------------------------------------------------------- #
def _rebind_mutated(plan: _RebindPlan, outcome: _RebindOutcome) -> bool:
    """Only a real mutation emits: a no-op rebind wrote nothing, and an event would force
    every gated consumer into a full-core rebuild for nothing. A PARTIAL run always emits:
    the event is the evidence channel, and losing it on the run that stranded rows is the
    worst case."""

    return bool(plan.persona_changes or outcome.moved or outcome.failed)


def _emit_rebind_event(
    event_log: EventLog,
    *,
    persona_id: str,
    from_profile: str | None,
    to_profile: str,
    actor: str,
    moved: list[dict[str, Any]],
    failed: list[dict[str, Any]] | None = None,
) -> None:
    """The single evidence record for one rebind operation.

    Names what ACTUALLY moved and, on a partial run, the rows that did not. Both lists
    are bounded by the 4KB payload cap with the overflow accounted, never dropped.
    """

    detail = [
        {"persona_instance_id": row["persona_instance_id"], "from_profile": row["from_profile"]}
        for row in moved[:_EVENT_INSTANCE_CAP]
    ]
    payload: dict[str, Any] = {
        "persona_id": persona_id,
        "from_profile": from_profile,
        "to_profile": to_profile,
        "actor": one_line_text(actor, limit=80),
        "instance_count": len(moved),
        "instances": detail,
    }
    if len(moved) > len(detail):
        payload["instances_truncated"] = len(moved) - len(detail)
    payload.update(_stranded_payload(list(failed or [])))
    event_log.append(Event(now(), REBIND_EVENT_TYPE, None, None, persona_id, payload))


def _stranded_payload(stranded: list[dict[str, Any]]) -> dict[str, Any]:
    if not stranded:
        return {}
    failed_detail = [
        {"persona_instance_id": row["persona_instance_id"], "reason": one_line_text(row.get("reason"), limit=120)}
        for row in stranded[:_EVENT_FAILED_CAP]
    ]
    payload: dict[str, Any] = {
        "status": STATUS_PARTIALLY_APPLIED,
        "failed_count": len(stranded),
        "failed": failed_detail,
    }
    if len(stranded) > len(failed_detail):
        payload["failed_truncated"] = len(stranded) - len(failed_detail)
    return payload


def _known_profiles() -> list[str]:
    try:
        from hermes_cli.profiles import list_profiles

        return sorted(str(profile.name) for profile in list_profiles())
    except Exception:
        return []


__all__ = [
    "REBIND_EVENT_TYPE",
    "STATUS_APPLIED",
    "STATUS_PARTIALLY_APPLIED",
    "PersonaProfileRebindError",
    "rebind_persona_profile",
]

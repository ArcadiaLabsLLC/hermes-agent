"""Persona ⇄ Hermes-profile binding: the one door that moves it.

A persona's ``hermes_profile`` decides which Hermes profile home backs it: the system
prompt, soul overlay, profile memory, skills, credentials and MCP servers the agent
runs with. :func:`rebind_persona_profile` is the only mutator of that binding (the
``agent set-profile`` verb), and it retires two defects a hand-driven
``AgentStore.save`` left behind (live incident, 2026-07-25):

1. **Silent config/store divergence**: the store record wins wholesale, so editing
   ``config.yaml`` alone is inert; ``profile_binding_index`` states the rule and
   shows the disagreement.
2. **No accounting**: the rebind emits one typed :data:`REBIND_EVENT_TYPE`.

An instance holds no profile of its own: every placement reads its persona's
``hermes_profile``, so the one persona write moves them all at once.

The operation is a short pipeline: plan (every typed refusal, before ANY write) →
report (the planned envelope) → apply (the persona authority) → emit → finish. Rules:

* ``AgentStore.save`` stays the ONE persona write path, so ``persona.updated`` still fires.
* A busy instance BLOCKS the whole operation: rebinding under a live run would swap the
  prompt and credentials out from under an in-flight turn.
* ``dry_run`` validates everything, writes nothing and emits nothing (a verb that does not
  read its auto-registered ``--dry-run`` silently mutates on a preview; shipped twice).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from collections.abc import Callable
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
REBIND_EVENT_TYPE = "persona.profile_rebound"

#: Terminal status of an apply.
STATUS_APPLIED = "applied"

_DRY_RUN_NOTE = (
    "derived by re-pathing the realm's CURRENT persona artifacts onto the new profile; "
    "re-run without --dry-run for the measured delta"
)
_APPLIED_NEXT = (
    "refresh the Harness snapshot; this agent's next chat turn and mission run resolve the new profile's "
    "prompt, soul overlay, memory, skills and credentials"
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
    before_artifacts: list[dict[str, Any]]

    @property
    def persona_changes(self) -> bool:
        return self.from_profile != self.target_profile


def rebind_persona_profile(
    persona_id: str,
    *,
    profile: str,
    realm_artifacts: Callable[[str], Any],
    dry_run: bool = False,
    actor: str = "operator",
    event_log: EventLog | None = None,
) -> dict[str, Any]:
    """Move a persona's ``hermes_profile``; every placement of it follows at once.

    ``realm_artifacts`` is realm sync's ``resolve_realm_sync_artifacts``, handed in by the
    caller: the before and after reads of what each realm publishes for the persona.

    Refusals, typed and in this order, all before ANY write:

    1. ``persona_not_persisted`` — only store-persisted personas can be rebound; a
       catalog-only persona has no row to move, and writing one would mint exactly
       the config/store divergence this module surfaces.
    2. ``invalid_value`` / ``profile_missing`` — the target profile must be named and
       exist on disk (``profile_exists``).
    3. ``profile_not_ready`` — ``resolve_persona_profile`` must report ``ready`` for the
       persona under the NEW binding.
    4. ``instances_busy`` — any in-flight instance blocks the WHOLE operation and is
       named in the error: rebinding under a live run would swap the prompt and
       credentials out from under an in-flight turn.

    ``dry_run=True`` runs every check, computes the full consequence report, and
    returns with ``dry_run: True`` having written nothing and emitted nothing.
    """

    from agent_runtime.agents.identity.agent_store import AgentStore

    log = event_log or EventLog()
    store = AgentStore(event_log=log)
    plan = _plan_rebind(store, str(persona_id or "").strip(), profile, log, realm_artifacts)
    envelope = _planned_envelope(plan, actor)
    if dry_run:
        return _dry_run_envelope(envelope, plan)
    artifact_delta = _apply_rebind(plan, store, realm_artifacts)
    # Only a real mutation emits: a no-op rebind wrote nothing, and an event would force
    # every gated consumer into a full-core rebuild for nothing.
    if plan.persona_changes:
        _emit_rebind_event(
            log,
            persona_id=plan.persona_id,
            from_profile=plan.from_profile,
            to_profile=plan.target_profile,
            actor=actor,
        )
    return _applied_envelope(envelope, plan, artifact_delta)


# --------------------------------------------------------------------------- #
# Plan: detect and decide, refusing before any write
# --------------------------------------------------------------------------- #
def _plan_rebind(
    store: Any, persona_id: str, profile: str, log: EventLog, realm_artifacts: Callable[[str], Any],
) -> _RebindPlan:
    from agent_runtime.install_roots import resolve_persona_profile

    persona = _persisted_persona(store, persona_id)
    target_profile = _existing_profile(persona_id, profile)
    probe = replace(persona, hermes_profile=target_profile)
    target_binding = _ready_binding(persona_id, target_profile, probe)
    _refuse_busy_instances(persona_id, target_profile, instance_rows_for_persona(persona_id, event_log=log))
    old_binding = resolve_persona_profile(persona)
    return _RebindPlan(
        persona_id=persona_id,
        persona=persona,
        probe=probe,
        target_profile=target_profile,
        from_profile=optional_text(persona.hermes_profile),
        old_home=old_binding.profile_home,
        new_home=target_binding.profile_home,
        before_artifacts=persona_realm_artifacts(persona_id, realm_artifacts),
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
    from agent_runtime.install_roots import resolve_persona_profile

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
    return {
        "ok": True,
        "persona_id": plan.persona_id,
        "display_name": plan.persona.display_name,
        "from_profile": plan.from_profile,
        "to_profile": plan.target_profile,
        "actor": one_line_text(actor, limit=80),
        "persona_changed": plan.persona_changes,
        "binding_files": binding_files(plan.probe),
        "previous_binding_files": binding_files(plan.persona),
    }


def _dry_run_envelope(envelope: dict[str, Any], plan: _RebindPlan) -> dict[str, Any]:
    envelope["dry_run"] = True
    envelope["changed"] = plan.persona_changes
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


def _applied_envelope(envelope: dict[str, Any], plan: _RebindPlan, artifact_delta: list[dict[str, Any]]) -> dict[str, Any]:
    envelope["dry_run"] = False
    envelope["changed"] = plan.persona_changes
    envelope["realm_artifact_delta"] = {"measured": True, "realms": artifact_delta}
    envelope["status"] = STATUS_APPLIED
    envelope["next_expected"] = _APPLIED_NEXT
    return envelope


# --------------------------------------------------------------------------- #
# Apply: the persona authority, then the measured delta
# --------------------------------------------------------------------------- #
def _apply_rebind(plan: _RebindPlan, store: Any, realm_artifacts: Callable[[str], Any]) -> list[dict[str, Any]]:
    """Move the persona authority (every placement reads it), then measure the realm delta."""

    if plan.persona_changes:
        plan.persona.hermes_profile = plan.target_profile
        store.save(plan.persona)
    return measured_artifact_delta(plan.before_artifacts, persona_realm_artifacts(plan.persona_id, realm_artifacts))


# --------------------------------------------------------------------------- #
# Emit: the single evidence record
# --------------------------------------------------------------------------- #
def _emit_rebind_event(
    event_log: EventLog,
    *,
    persona_id: str,
    from_profile: str | None,
    to_profile: str,
    actor: str,
) -> None:
    """The single evidence record for one rebind operation."""

    payload: dict[str, Any] = {
        "persona_id": persona_id,
        "from_profile": from_profile,
        "to_profile": to_profile,
        "actor": one_line_text(actor, limit=80),
    }
    event_log.append(Event(now(), REBIND_EVENT_TYPE, None, None, persona_id, payload))


def _known_profiles() -> list[str]:
    try:
        from hermes_cli.profiles import list_profiles

        return sorted(str(profile.name) for profile in list_profiles())
    except Exception:
        return []


__all__ = [
    "REBIND_EVENT_TYPE",
    "STATUS_APPLIED",
    "PersonaProfileRebindError",
    "rebind_persona_profile",
]

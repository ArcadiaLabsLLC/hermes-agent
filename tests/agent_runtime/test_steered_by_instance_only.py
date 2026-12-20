"""Steering fields hold persona-INSTANCE ids only — never a principal.

Regression coverage for the "STEERED BY: operator" defect: the add-instance /
occupied-chat mint seeded ``steered_by=["operator"]`` (and mirrored the operator
principal into ``spawned_by``), which the launcher HUD rendered as a phantom
"steered by operator" relationship. This locks in:

  * the CHOKEPOINT — ``set_parents`` / ``_apply_steer_edges`` reject a
    non-instance-shaped parent loudly with the reason;
  * the HUD — a phantom principal is dropped from the steering block while a
    resolved persona/role ref and an instance-shaped "off level" ref are kept.

Autouse conftest fixtures isolate the runtime root.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.store import AgentRuntimeConfig
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, looks_like_persona_instance_id
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.console import resolve_situational_hud
from agent_runtime.vocabulary import WorkerSessionState
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy
from agent_runtime.agents.identity.persona_assignments.steering import set_parents


def _persona(persona_id: str = "dev") -> AgentPersona:
    return AgentPersona(
        id=persona_id,
        display_name=f"{persona_id} worker",
        role="dev",
        hermes_profile=f"profile-{persona_id}",
    )


def _assignment_config() -> AgentRuntimeConfig:
    # S56: the persona-instance runtime / assignment store are unconditional now;
    # the enterprise_worker_sessions gate block was deleted.
    return AgentRuntimeConfig()


def _event_count() -> int:
    return sum(1 for _ in EventLog().iter_from_offset(0))


def _write_corrupt_row(store: PersonaInstanceStore, instance_id: str, *, steered_by, spawned_by) -> None:
    """Persist a legacy corrupt row directly (the fixed mint can no longer make one)."""
    inst = PersonaInstance(
        id=instance_id,
        persona_id="neko_supervisor",
        role="supervisor",
        display_name="Neko Mission Lead (2)",
        runtime_root="r",
        state=WorkerSessionState.IDLE,
        mode="chat",
        steered_by=list(steered_by),
        spawned_by=spawned_by,
    )
    store.write(inst)  # test fabricates a pre-fix on-disk row


# ── predicate ──────────────────────────────────────────────────────────────


def test_predicate_accepts_instance_ids_rejects_principals():
    assert looks_like_persona_instance_id("personainst_neko_supervisor_agent_2")
    assert not looks_like_persona_instance_id("operator")
    assert not looks_like_persona_instance_id("neko_supervisor")  # bare persona id
    assert not looks_like_persona_instance_id(None)
    assert not looks_like_persona_instance_id("")


# ── writer: mint never seeds a principal into steered_by ─────────────────────


# ── chokepoint: set_parents rejects a non-instance principal ─────────────────


def test_set_parents_rejects_a_non_instance_principal_with_the_reason():
    store = PersonaInstanceStore()
    child = mint_hidden_copy(store=store, persona=_persona("qa"))
    with pytest.raises(ValueError, match="persona-instance id"):
        set_parents(store, child.id, ["operator"])
    # A bare persona id is also not a resolved steer parent.
    with pytest.raises(ValueError, match="non-instance principal"):
        set_parents(store, child.id, ["neko_supervisor"])
    # The store row is untouched by the rejected write.
    assert store.get(child.id).steered_by == []


def test_set_parents_still_accepts_a_real_instance_parent():
    store = PersonaInstanceStore()
    child = mint_hidden_copy(store=store, persona=_persona("qa"))
    parent = mint_hidden_copy(store=store, persona=_persona("dev"))
    result = set_parents(store, child.id, [parent.id])
    assert result.steered_by == [parent.id]


# ── repair verb: dry-run vs real ─────────────────────────────────────────────


# ── HUD: phantom principal dropped, real refs kept ───────────────────────────


def _hud_instance(**overrides):
    base = dict(
        id="personainst_neko",
        persona_id="neko_supervisor",
        role="supervisor",
        display_name="Neko Mission Lead",
        goal_id=None,
        current_task_id=None,
        state="idle",
        mode="configured",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_hud_drops_phantom_operator_from_steering_block():
    child = _hud_instance(
        id="personainst_neko_supervisor_agent_2",
        display_name="Neko (2)",
        steered_by=["operator"],
        spawned_by="operator",
    )
    hud = resolve_situational_hud(child, roster=[child])
    # No fake steerer — the lane reads as standalone.
    assert hud["steering"]["steered_by"] == []


def test_hud_keeps_resolved_persona_ref_and_offlevel_instance_ref():
    lead = _hud_instance(id="personainst_neko", persona_id="neko_supervisor")
    child = _hud_instance(
        id="personainst_dev",
        display_name="Dev",
        # persona-id ref (resolves), instance-shaped departed ref (off level),
        # and a phantom principal (dropped).
        steered_by=["neko_supervisor", "personainst_gone", "operator"],
    )
    hud = resolve_situational_hud(child, roster=[lead, child])
    refs = hud["steering"]["steered_by"]
    assert refs[0]["persona_instance_id"] == "personainst_neko"  # resolved
    assert refs[1] == {"ref": "personainst_gone"}  # off level, kept
    assert len(refs) == 2  # "operator" dropped


# ── CLI verb: argparse wiring + dry-run/real through the handler ─────────────

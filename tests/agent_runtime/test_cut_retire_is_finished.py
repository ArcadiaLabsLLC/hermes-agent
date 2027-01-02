"""An agent's removal that a stopped process left half done is finished by the next start."""

from __future__ import annotations

import pytest

from agent_runtime.agent_lifecycle import perform_agent_place, perform_agent_retire
from agent_runtime.agents import AgentStore, PersonaInstanceStore, persona_instance_path, removal_actor
from agent_runtime.agents.identity.persona_assignments import retire as retire_lane
from agent_runtime.office import OfficeStore
from agent_runtime.serve_process.boot_sweeps import run_boot_sweeps
from agent_runtime.vocabulary import AgentPersona
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.serve_authority import authorized_verb

WORKSPACE = "ws_cut_retire"


def _place(name: str) -> dict:
    outcome = authorized_verb(perform_agent_place, "runtime.agent.place")({
        "persona_id": "qa", "workspace_id": WORKSPACE, "placement_id": name, "idempotency_key": name})
    assert outcome.refusal is None, outcome.refusal
    return outcome.result


def _retire(placed: dict):
    return authorized_verb(perform_agent_retire, "runtime.agent.retire")(
        {"persona_instance_id": placed["persona_instance_id"]})


def _on_the_map() -> set[str]:
    return {actor.actor_key for actor in OfficeStore().scan_actors(WORKSPACE).actors}


def test_a_retire_cut_short_is_finished_at_the_next_start(isolate_agent_runtime_root, monkeypatch):
    AgentStore().save(AgentPersona(id="qa", display_name="QA Agent", role="qa"))
    seed_workspace_record(WORKSPACE)
    OfficeStore().ensure_surface(WORKSPACE, created_by="seed")
    stays, goes = _place("qa_stays_agent_1"), _place("qa_goes_agent_2")

    def stopped(*_args, **_kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as cut, pytest.raises(KeyboardInterrupt):
        cut.setattr(retire_lane, "_archive_office_placements", stopped)
        _retire(goes)
    # What the map showed for good: an agent that is no more.
    assert not persona_instance_path(goes["persona_instance_id"]).exists()
    assert _on_the_map() == {stays["actor_key"], goes["actor_key"]}

    run_boot_sweeps(lambda _step: None)

    assert _on_the_map() == {stays["actor_key"]}
    assert persona_instance_path(stays["persona_instance_id"]).exists()
    store = PersonaInstanceStore()
    assert removal_actor(store, goes["persona_instance_id"]) is None
    # Done once: the next start finds nothing to do.
    assert retire_lane.finish_cut_retires(store) == []

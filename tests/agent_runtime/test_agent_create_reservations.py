"""The durable intent binds the effective skills, including the difference between inheritance and []."""

from __future__ import annotations

import json

import pytest

from agent_runtime.agents import agent_create_reservation_path
from agent_runtime.agents import perform_agent_create
from tests.serve_authority import authorized_verb
perform_agent_create = authorized_verb(perform_agent_create, "runtime.agent.create")
from agent_runtime.agents import STATE_DONE, STATE_PLACED, AgentCreateReservationError, reserve_agent_create
from tests.agent_runtime.office_seed import seed_workspace_record

WORKSPACE = "ws_agent_create_reservations"


@pytest.fixture
def qa_persona():
    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    persona = AgentPersona(
        id="qa",
        display_name="QA Agent",
        role="qa",
    )
    AgentStore().save(persona)
    return persona


@pytest.fixture
def seeded_workspace():
    from agent_runtime.office import OfficeStore

    seed_workspace_record(WORKSPACE)
    OfficeStore().ensure_surface(WORKSPACE, created_by="seed")


def _receipt_path(key: str):
    import hashlib

    return agent_create_reservation_path(
        hashlib.sha256(key.encode("utf-8")).hexdigest()
    )


def _receipt(key: str) -> dict:
    return json.loads(_receipt_path(key).read_text(encoding="utf-8"))


def test_done_receipt_refuses_changed_skills(qa_persona, seeded_workspace, monkeypatch):
    """A done receipt without skills means inherit. A new intent must use a fresh key."""

    from agent_runtime.agents import agent_create

    first = perform_agent_create(
        {
            "persona_id": "qa",
            "workspace_id": WORKSPACE,
            "position": [1.0, 2.0],
            "idempotency_key": "inherit-done",
            "display_name": "Agent inherit-done",
            "placement_id": "qa_inherit_agent_2",
        }
    )
    assert first.refusal is None

    raw = _receipt("inherit-done")
    assert raw["state"] == STATE_DONE
    assert "skills" not in raw

    def _never(*args, **kwargs):
        raise AssertionError(
            "the skills phase was re-entered for a completed receipt"
        )

    # ``finish`` binds the phase by import, so the stub goes where it is LOOKED UP.
    monkeypatch.setattr(agent_create.finish, "run_skills_phase", _never)

    replay = perform_agent_create(
        {
            "persona_id": "qa",
            "workspace_id": WORKSPACE,
            "position": [1.0, 2.0],
            "idempotency_key": "inherit-done",
            "display_name": "Agent inherit-done",
            "placement_id": "qa_inherit_agent_2",
            # Asking for a skill on the replay is the sharpest form of the
            # question: a resume that read the request rather than the receipt's
            # state would install here.
            "skills": ["harness-qa-verdict"],
        }
    )

    assert replay.refusal.data["reason"] == "idempotency_conflict"
    from agent_runtime.agents import PersonaInstanceStore

    assert (
        PersonaInstanceStore().get(first.result["persona_instance_id"]).skill_overrides
        is None
    )

    # POSITIVE CONTROL: the same stub, one variable changed (a FRESH key asking
    # for a skill) — the phase MUST run, so the stub must be the one ``perform``
    # calls. Without it the replay's silence could be a stub that reached nothing.
    with pytest.raises(AssertionError, match="re-entered"):
        perform_agent_create(
            {
                "persona_id": "qa",
                "workspace_id": WORKSPACE,
                "position": [3.0, 4.0],
                "idempotency_key": "control-fresh",
                "display_name": "Agent control-fresh",
                "placement_id": "qa_control_agent_3",
                "skills": ["harness-qa-verdict"],
            }
        )


def test_inherited_skills_are_absent_from_the_effective_request(qa_persona, seeded_workspace):
    outcome = perform_agent_create(
        {
            "persona_id": "qa",
            "workspace_id": WORKSPACE,
            "position": [0.0, 0.0],
            "idempotency_key": "no-skills",
            "display_name": "Agent no-skills",
            "placement_id": "qa_noskills_agent_2",
        }
    )

    assert outcome.refusal is None
    assert "skills" not in _receipt("no-skills")


def test_an_explicitly_empty_request_is_recorded_as_empty_not_absent(
    qa_persona, seeded_workspace
):
    """``[]`` and absence are different values and the receipt keeps them apart.

    ANTI-VACUITY. Read back through the LOADER as well as off the bytes: the
    obvious wrong implementation is ``raw.get("skills") or None`` in ``_read_create_record``,
    which round-trips the file correctly and collapses ``[]`` to ``None`` in
    memory — invisible to a bytes-only probe.
    """

    outcome = perform_agent_create(
        {
            "persona_id": "qa",
            "workspace_id": WORKSPACE,
            "position": [0.0, 0.0],
            "idempotency_key": "empty-skills",
            "display_name": "Agent empty-skills",
            "placement_id": "qa_emptyskills_agent_2",
            "skills": [],
        }
    )

    assert outcome.refusal is None
    assert _receipt("empty-skills")["skills"] == []
    with reserve_agent_create(
        idempotency_key="empty-skills", persona_id="qa", workspace_id=WORKSPACE
    ) as reservation:
        assert reservation.record.skills == []


def test_a_placed_receipt_records_the_requested_list(qa_persona, seeded_workspace):
    """``placed`` carries ``skills`` — the normalised request, on disk.

    Reached the only honest way: through a create whose skills phase REFUSED, so
    the receipt is the one the running code actually leaves behind rather than
    one this test hand-wrote into the state it wanted to assert.
    """

    outcome = perform_agent_create(
        {
            "persona_id": "qa",
            "workspace_id": WORKSPACE,
            "position": [0.0, 0.0],
            "idempotency_key": "placed-receipt",
            "display_name": "Agent placed-receipt",
            "placement_id": "qa_placedreceipt_agent_2",
            "skills": ["no-such-skill-anywhere"],
        }
    )

    assert outcome.refusal is not None
    raw = _receipt("placed-receipt")
    assert raw["state"] == STATE_PLACED
    assert raw["skills"] == ["no-such-skill-anywhere"]
    # The placement ack is recorded too, because a resume must hand back what
    # the FIRST attempt wrote rather than a second read of the store.
    assert raw["result"]["actor_key"]
    assert raw["result"]["persona_instance_id"] == "personainst_qa_placedreceipt_agent_2"


def test_a_receipt_written_on_a_non_utc_host_carries_a_z_suffixed_utc_stamp(
    qa_persona, seeded_workspace
):
    # Kills: restoring now().isoformat().replace("+00:00", "Z") in agent_create_reservations (no
    # astimezone(UTC)): on a New York host the receipt reads "...-05:00", not "...Z".
    import os
    import time

    import hermes_time

    before = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    hermes_time.reset_cache()
    try:
        perform_agent_create(
            {
                "persona_id": "qa",
                "workspace_id": WORKSPACE,
                "position": [0.0, 0.0],
                "idempotency_key": "utc-receipt",
                "display_name": "Agent utc-receipt",
                "placement_id": "qa_utcreceipt_agent_2",
                "skills": ["no-such-skill-anywhere"],
            }
        )
    finally:
        if before is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = before
        time.tzset()
        hermes_time.reset_cache()

    raw = _receipt("utc-receipt")
    assert raw["created_at"].endswith("Z") and raw["updated_at"].endswith("Z")
    assert "+" not in raw["updated_at"] and "-05:00" not in raw["updated_at"]


def test_an_unknown_state_is_still_reservation_corrupt(qa_persona, seeded_workspace):
    """The downgrade direction, stated as a test.

    ``placed`` was ADDED rather than replacing ``done``, so an OLD serve reading
    a NEW receipt fails ``_VALID_STATES`` and refuses loudly instead of
    re-minting a second agent. This drives the same code path with a state
    neither vintage knows, which is the only way to observe that arm from this
    side of the upgrade.
    """

    perform_agent_create(
        {
            "persona_id": "qa",
            "workspace_id": WORKSPACE,
            "position": [0.0, 0.0],
            "idempotency_key": "weird-state",
            "display_name": "Agent weird-state",
            "placement_id": "qa_weird_agent_2",
        }
    )
    raw = _receipt("weird-state")
    raw["state"] = "a_state_from_the_future"
    _receipt_path("weird-state").write_text(
        json.dumps(raw, indent=2, sort_keys=True), encoding="utf-8"
    )

    with pytest.raises(AgentCreateReservationError) as caught:
        with reserve_agent_create(
            idempotency_key="weird-state", persona_id="qa", workspace_id=WORKSPACE
        ):
            pass
    assert caught.value.code == "reservation_corrupt"

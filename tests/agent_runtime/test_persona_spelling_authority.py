"""Canonical persona/instance comparisons preserve delivery ownership guards."""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

import json
from types import SimpleNamespace

import pytest

from agent_runtime.running_work import dispatch_store
from tests.agent_runtime._delivery_queue import Turns, run_deliveries
from agent_runtime.agents import PersonaInstanceStore, personas_equal
from hermes_cli.harness_parts.persona import (
    chat_tickets_commands,
    inspect_commands,
    instance_commands,
    lifecycle_commands,
    model_and_skills_commands,
    chat_commands,
)
from agent_runtime.chats.live_log.chat_verbs import chat_delete
from agent_runtime.chats.sessions import open_chat
from agent_runtime.chats.sessions.open_chat import OpenChatAsk
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_anchor, chat_turn_message, chat_turn_root
from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit import run as commit_run
from hermes_cli.harness_parts import runtime_commands
from hermes_cli.harness_parts import agent_commands
from hermes_cli.harness_parts import init_commands
from hermes_cli.harness_parts import workspace_commands
from tests.chat_turn_request import unserved_turn
from tests.agent_runtime.persona_samples import save_discovered_profile_persona
from agent_runtime.agents.identity.persona_assignments.chat_binding import create_operator_chat


pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


# --------------------------------------------------------------------------- #
# F1 — the comparison authority                                               #
# --------------------------------------------------------------------------- #


def test_personas_equal_truth_table(isolate_agent_runtime_root):
    # One canonical profile ID; unrelated identities never grant access.
    assert personas_equal("profile_alice", "profile_alice") is True
    assert personas_equal("dev", "dev") is True
    # Genuinely different personas stay different in every spelling pairing.
    assert personas_equal("profile_alice", "profile_bob") is False
    assert personas_equal("dev", "qa") is False
    assert personas_equal("profile_alice", "dev") is False
    # Absence is never agreement — a guard reading "" as a match would accept
    # precisely the requests it exists to refuse.
    assert personas_equal("", "profile_alice") is False
    assert personas_equal(None, None) is False


def test_personas_equal_folds_an_instance_id_in_a_persona_slot(
    isolate_agent_runtime_root,
):
    """The launcher's fallback path spells the target ``--persona <personainst_…>``.

    That is the same one persona through its instance ID, and it is the shape
    convicted as the plausible mechanism behind the OPEN 2026-08-22
    new-chat-first-send record.
    """

    instance = create_operator_chat(
        PersonaInstanceStore(),
        persona_id="profile_alice", display_name="Alice"
    )
    assert personas_equal(instance.id, "profile_alice") is True
    assert personas_equal(instance.id, "profile_bob") is False


# --------------------------------------------------------------------------- #
# the mission-chat fence                                                      #
# --------------------------------------------------------------------------- #


def _canonical_db():
    """``_TranscriptDB`` that DECLARES it backs the full session surface.

    ``is_canonical_session_persistence`` is the predicate behind the
    ``unknown_chat_session`` / ``foreign_chat_session`` guards, and it refuses to
    let them run against a store whose silence might only mean "I cannot
    answer". Without the marker every fence in this file is skipped and every
    assertion below passes VACUOUSLY — so the double declares it under its own
    name, which is exactly the seam the predicate exists to offer.
    """

    from tests.agent_runtime.test_persona_assignments import _TranscriptDB

    db = _TranscriptDB()
    db.__hermes_canonical_session_persistence__ = True
    return db


def test_the_double_actually_reaches_the_guards(isolate_agent_runtime_root):
    """Anti-vacuity: if this fails, every fence assertion below proves nothing."""

    from agent_runtime.chats import is_canonical_session_persistence

    assert is_canonical_session_persistence(_canonical_db()) is True


def _chat_lane(monkeypatch, db):
    """The real ``_cmd_mission_chat_message`` on a stub provider + the test DB."""

    from hermes_cli.harness_parts import parser as harness_tree
    from tests.agent_runtime.test_persona_assignments import _assignment_config

    class _ProviderSpy:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, persona, message, **kwargs):
            return SimpleNamespace(
                final_response="delivered reply",
                input_tokens=1,
                output_tokens=2,
                total_tokens=3,
                raw={},
            )

    monkeypatch.setattr(agent_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(init_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(workspace_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(chat_turn_anchor, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(inspect_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(model_and_skills_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(runtime_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(chat_delete, "default_persona_session_db", lambda: db)
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: db)
    monkeypatch.setattr("agent_runtime.chats.live_log.chat_verbs.turn_resolve._default_persona_session_db", lambda: db)
    monkeypatch.setattr(chat_turn_root, "_default_persona_session_db", lambda: db)
    monkeypatch.setattr(commit_run, "GPTPersonaRuntime", _ProviderSpy)
    for profile in ("alice", "bob"):
        save_discovered_profile_persona(profile)
    return harness_tree


def _owned_root(db, *, persona_id="profile_alice", display_name="Alice", persona_instance_id=None):
    """An instance plus the canonical chat root it owns, as the store mints it.

    A profile's own channel keeps its canonical id; an agent persona needs a named
    ``persona_instance_id`` (a bind on its bare id is refused ``agent_not_placed``).
    """

    instance = create_operator_chat(
        PersonaInstanceStore(),
        persona_id=persona_id, persona_instance_id=persona_instance_id, display_name=display_name
    )
    db.sessions.create(
        NewSession(
            session_id=instance.default_chat_session_id,
            source="agent_runtime_persona_chat",
            model_config={"source": "agent_runtime_persona_chat", "persona_instance_id": instance.id},
        )
    )
    return instance


def _envelopes(capsys) -> list[dict]:
    """Every JSON object on stdout (``emit_json`` pretty-prints, so not line-wise)."""

    out = capsys.readouterr().out
    decoder = json.JSONDecoder()
    rows: list[dict] = []
    idx = 0
    while True:
        start = out.find("{", idx)
        if start < 0:
            return rows
        try:
            value, end = decoder.raw_decode(out, start)
        except ValueError:
            idx = start + 1
            continue
        if isinstance(value, dict):
            rows.append(value)
        idx = end


def _send_args(*, persona_id, persona_instance_id, session_id, client_message_id):
    return SimpleNamespace(
        persona_id=persona_id,
        persona_instance_id=persona_instance_id,
        session_id=session_id,
        task_id=None,
        goal_id=None,
        message="here is the answer you asked for",
        surface_prompt="",
        intent_hint="chat",
        requested_by="test",
        client_message_id=client_message_id,
        stream=False,
        max_seconds=5.0,
        json=True,
    )


def test_the_forge_inputs_are_accepted_regression_dispatch_2540634d5cf3(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The live incident's EXACT inputs: colon persona + correct pin + explicit root.

    ``forge_delivery_turn`` passes ``persona_id=chat_session_owner_persona(root)``
    (colon form) with the owner's instance id and the root itself. Before the
    fix this envelope came back ``rejected / foreign_chat_session`` every single
    time, eight times per dispatch.
    """

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)
    assert owner.persona_id == "profile_alice"

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_send_args(
            persona_id="profile_alice",  # colon form, straight off the instance record
            persona_instance_id=owner.id,  # the forge ALWAYS supplies the pin
            session_id=owner.default_chat_session_id,
            client_message_id="cm-2540634d5cf3",
        ))
    )

    payloads = _envelopes(capsys)
    assert payloads, "the handler emitted no envelope at all"
    assert not any(
        row.get("error_kind") == "foreign_chat_session" for row in payloads
    ), f"the delivery forge's own inputs were refused as foreign: {payloads[-1]}"
    assert code == 0


def test_a_plain_persona_id_is_still_accepted(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The sends that DID work must not regress.

    A plain persona id (``dev``) is the case where the two normalizers happened
    to agree — ``normalize_persona_or_template_id`` and ``safe_assignment_token``
    both answer ``"dev"`` — which is the entire reason this defect looked like a
    delivery-lane problem rather than a spelling one: only the ``profile_``
    channel has a character the token fold rewrites.
    """

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(
        db, persona_id="dev", display_name="Dev", persona_instance_id="personainst_dev_agent_1"
    )
    assert owner.persona_id == "dev"

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_send_args(
            persona_id="dev",
            persona_instance_id=owner.id,
            session_id=owner.default_chat_session_id,
            client_message_id="cm-plain-persona",
        ))
    )

    payloads = _envelopes(capsys)
    assert not any(row.get("error_kind") == "foreign_chat_session" for row in payloads)
    assert code == 0


def test_a_genuinely_foreign_persona_without_a_pin_is_still_rejected(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The protection survives the fix: a different persona is still foreign."""

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_send_args(
            persona_id="profile_bob",
            persona_instance_id=None,
            session_id=owner.default_chat_session_id,
            client_message_id="cm-foreign-no-pin",
        ))
    )

    assert code == 2
    payload = _envelopes(capsys)[-1]
    assert payload["ok"] is False
    assert payload["error_kind"] == "foreign_chat_session"


def test_a_matching_pin_does_not_launder_a_different_persona(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The pin proves OWNERSHIP; it does not decide whose brain runs.

    The instruction for this task proposed an unconditional pin short-circuit:
    if the caller's ``persona_instance_id`` equals the chat owner, ownership is
    proven and the persona leg may not veto. It is right about ownership and
    wrong about the consequence, because the persona the fence sees is not a
    label — it is the value that ALREADY selected this turn's persona object,
    model, provider and profile, sixty lines earlier
    (``_resolve_mission_chat_persona_id`` -> ``_persona_by_id``). The fence is
    the last place that reads it.

    So ``--persona profile_bob --persona-instance-id <alice's instance>
    --session-id <alice's root>`` under an unconditional short-circuit would be
    accepted, and would then run BOB's persona — bob's model, bob's profile,
    bob's tools — as a turn inside alice's thread, with ``persona_instance_id``
    reassigned to alice's row for the bookkeeping. That is a worse outcome than
    the refusal, and it is a NEW hole rather than a restored one: the spelling
    bug never made this reachable.

    The pin therefore overrides the persona leg only where the persona leg has
    nothing to say — an owner row whose persona is missing or unreadable, pinned
    directly below. Everything the live incident needed is delivered by
    ``personas_equal`` alone, which is the actual defect.
    """

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_send_args(
            persona_id="profile_bob",  # a genuinely different persona…
            persona_instance_id=owner.id,  # …with a pin that DOES own the root
            session_id=owner.default_chat_session_id,
            client_message_id="cm-pin-launder",
        ))
    )

    assert code == 2
    payload = _envelopes(capsys)[-1]
    assert payload["error_kind"] == "foreign_chat_session"


def test_a_matching_pin_carries_a_root_whose_owner_persona_is_unreadable(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The pin short-circuit's actual scope: the persona leg is SILENT, not wrong.

    An owner row with no readable persona can never satisfy ``personas_equal``
    (absence is not agreement), so without the pin leg a proven-owned root would
    be permanently unreachable — including by the delivery forge, which is
    exactly the population this incident stranded.
    """

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)

    store = PersonaInstanceStore()
    real_get = store.__class__.get

    def _personaless_get(self, instance_id):
        row = real_get(self, instance_id)
        if row.id == owner.id:
            return SimpleNamespace(
                **{**row.__dict__, "persona_id": ""}
            ) if hasattr(row, "__dict__") else row
        return row

    monkeypatch.setattr(PersonaInstanceStore, "get", _personaless_get)

    code = chat_turn_message._cmd_mission_chat_message(
        unserved_turn(_send_args(
            persona_id="profile_alice",
            persona_instance_id=owner.id,
            session_id=owner.default_chat_session_id,
            client_message_id="cm-owner-persona-unreadable",
        ))
    )

    payloads = _envelopes(capsys)
    assert not any(
        row.get("error_kind") == "foreign_chat_session" for row in payloads
    ), f"a proven-owned root with an unreadable owner persona was refused: {payloads[-1]}"
    assert code == 0


# --------------------------------------------------------------------------- #
# F2 — the sibling guards                                                     #
# --------------------------------------------------------------------------- #


def test_open_chat_accepts_the_colon_token_cross(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """``persona instance open-chat``, same two-normalizer shape, same fix."""

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)

    code = chat_commands._cmd_persona_instance_open_chat(
        SimpleNamespace(
            persona_id="profile_alice",  # colon form vs the stored token fold
            persona_instance_id=owner.id,
            session_id=owner.default_chat_session_id,
            add_instance=False,
            json=True,
        )
    )

    payloads = _envelopes(capsys)
    assert not any(
        row.get("error_kind") == "foreign_chat_session" for row in payloads
    ), f"open-chat refused the owner of its own root: {payloads[-1] if payloads else None}"
    assert code == 0


def test_open_chat_still_refuses_a_foreign_root(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)
    _owned_root(db, persona_id="profile_bob", display_name="Bob")

    code = chat_commands._cmd_persona_instance_open_chat(
        SimpleNamespace(
            persona_id="profile_bob",
            persona_instance_id=None,
            session_id=owner.default_chat_session_id,
            add_instance=False,
            json=True,
        )
    )

    assert code == 2
    assert _envelopes(capsys)[-1]["error_kind"] == "foreign_chat_session"


def test_open_new_chat_instance_mismatch_accepts_the_colon_token_cross(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """Fourth site: ``persona_instance_mismatch`` compared the STORED persona raw.

    A spelling difference is not an instance belonging to somebody else, and
    this fence answers the strongest refusal in the family — "that instance is
    not yours" — on the strength of a colon.
    """

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)

    answer = open_chat._open_new_chat(
        OpenChatAsk(persona_id="profile_alice", persona_instance_id=owner.id, new_session=True,
                    idempotency_key="spelling-1"),
        persona_id="profile_alice",  # token form vs the stored colon form
    )

    payloads = [answer.row]
    assert not any(
        row.get("error_kind") == "persona_instance_mismatch" for row in payloads
    ), f"a spelling difference was reported as a foreign instance: {payloads[-1]}"


def test_open_new_chat_still_refuses_a_genuinely_foreign_instance(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    foreign = _owned_root(db, persona_id="profile_bob", display_name="Bob")

    answer = open_chat._open_new_chat(
        OpenChatAsk(persona_id="profile_alice", persona_instance_id=foreign.id, new_session=True,
                    idempotency_key="spelling-2"),
        persona_id="profile_alice",
    )

    assert answer.code == 2
    assert answer.row["error_kind"] == "persona_instance_mismatch"


def test_chat_delete_accepts_the_colon_token_cross(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """``persona chat delete``, third site of the shape."""

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)
    db.messages.append(owner.default_chat_session_id, NewMessage(role="user", content="hello"))

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id=owner.default_chat_session_id,
            persona_id="profile_alice",  # token form vs the stored colon form
            persona_instance_id=owner.id,
            requested_by="test",
            json=True,
        )
    )

    payloads = _envelopes(capsys)
    assert not any(
        row.get("error_kind") == "foreign_chat_session" for row in payloads
    ), f"delete refused the owner of its own root: {payloads[-1] if payloads else None}"
    assert code == 0


def test_chat_delete_still_refuses_a_foreign_instance(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    owner = _owned_root(db)
    foreign = _owned_root(db, persona_id="profile_bob", display_name="Bob")
    db.messages.append(owner.default_chat_session_id, NewMessage(role="user", content="must survive"))

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id=owner.default_chat_session_id,
            persona_id="profile_bob",
            persona_instance_id=foreign.id,
            requested_by="test",
            json=True,
        )
    )

    assert code == 2
    assert _envelopes(capsys)[-1]["error_kind"] == "foreign_chat_session"
    assert session_record_row(db, owner.default_chat_session_id) is not None


# --------------------------------------------------------------------------- #
# F4 — cap hygiene                                                            #
# --------------------------------------------------------------------------- #


def _completed_dispatch(dispatch_id="dispatch-cap-hygiene", root="persona_chat_sender"):
    dispatch_store.record_dispatch(
        dispatch_id=dispatch_id,
        sender_session_id=root,
        sender_persona_id="profile_alice",
        target_persona="profile_bob",
        target_instance_id="personainst_profile_bob",
        title="ask",
        ask="do the thing",
        notify_operator=False,
    )
    dispatch_store.record_completion(
        dispatch_id=dispatch_id, state="completed", reply="the answer"
    )
    return dispatch_id


def _deliver_with(monkeypatch, turn_payload):
    """One pass of the chat send queue whose delivery turn answers *turn_payload* (a refusal)."""

    run_deliveries(
        monkeypatch,
        Turns(answer=(2, dict(turn_payload))),
        sender_persona=lambda _root: ("profile_alice", "personainst_profile_alice"),
    )


def test_a_deterministic_forge_rejection_is_terminal_on_the_first_attempt(
    monkeypatch, isolate_agent_runtime_root
):
    """One attempt, not eight — and the panel reads the VERDICT, not ``attempt_cap``."""

    dispatch_id = _completed_dispatch()

    _deliver_with(monkeypatch, {"ok": False, "error_kind": "foreign_chat_session"})

    row = dispatch_store.get_dispatch(dispatch_id)
    assert row["delivery_state"] == dispatch_store.DELIVERY_DROPPED
    # One attempt was burned by the start, and only one.
    assert row["delivery_attempts"] == 1
    assert row["delivery_error"] == "forge_rejected:foreign_chat_session"
    assert dispatch_store.DROP_REASON_ATTEMPT_CAP not in row["delivery_error"]
    # The reply is still durable — a terminal drop abandons the DELIVERY, never
    # the answer, which is what makes ``redeliver`` meaningful.
    assert row["result"]["reply"] == "the answer"


def test_a_busy_sender_still_refunds_its_attempt(
    monkeypatch, isolate_agent_runtime_root
):
    """Transient kinds keep the cap/refund semantics untouched."""

    dispatch_id = _completed_dispatch(dispatch_id="dispatch-busy-refund")

    _deliver_with(monkeypatch, {"ok": False, "error_kind": "chat_busy"})

    row = dispatch_store.get_dispatch(dispatch_id)
    assert row["delivery_state"] == dispatch_store.DELIVERY_PENDING
    assert row["delivery_attempts"] == 0  # started +1, refunded -1
    assert not row["delivery_error"]


def test_an_unclassified_forge_failure_still_walks_the_cap(
    monkeypatch, isolate_agent_runtime_root
):
    """Only the guard-refusal class is fast-failed; everything else is transient."""

    dispatch_id = _completed_dispatch(dispatch_id="dispatch-unknown-failure")

    _deliver_with(monkeypatch, {"ok": False, "error_kind": "chat_turn_may_have_run"})

    row = dispatch_store.get_dispatch(dispatch_id)
    assert row["delivery_state"] == dispatch_store.DELIVERY_PENDING
    assert row["delivery_attempts"] == 1  # burned, not refunded, not terminal


# --------------------------------------------------------------------------- #
# F3 — the redeliver verb                                                     #
# --------------------------------------------------------------------------- #


def _redeliver(harness_tree, dispatch_id, capsys):
    code = chat_tickets_commands._cmd_mission_chat_dispatch_redeliver(
        SimpleNamespace(dispatch_id=dispatch_id, json=True)
    )
    return code, _envelopes(capsys)[-1]


def test_redeliver_rearms_a_dropped_row(capsys, isolate_agent_runtime_root):
    from hermes_cli.harness_parts import parser as harness_tree

    dispatch_id = _completed_dispatch(dispatch_id="dispatch-rearm-happy")
    dispatch_store.drop_delivery(
        dispatch_id, reason="forge_rejected:foreign_chat_session"
    )

    code, payload = _redeliver(harness_tree, dispatch_id, capsys)

    assert code == 0
    assert payload["ok"] is True
    assert payload["outcome"] == "rearmed"
    assert payload["delivery_state"] == dispatch_store.DELIVERY_PENDING
    assert payload["delivery_attempts"] == 0
    assert payload["delivery_error"] is None
    # …and the row itself agrees, so the next drain pass will actually pick it up.
    row = dispatch_store.get_dispatch(dispatch_id)
    assert row["delivery_state"] == dispatch_store.DELIVERY_PENDING
    assert row["delivery_attempts"] == 0
    assert row["delivery_error"] == ""
    assert dispatch_store.pending_deliveries(limit=10)[0]["dispatch_id"] == dispatch_id
    # A queue repair verb never prints message bodies.
    assert "ask" not in payload and "reply" not in payload and "result" not in payload


def test_redeliver_requeues_a_settled_pending_row(capsys, isolate_agent_runtime_root):
    from hermes_cli.harness_parts import parser as harness_tree

    dispatch_id = _completed_dispatch(dispatch_id="dispatch-rearm-pending")

    code, payload = _redeliver(harness_tree, dispatch_id, capsys)

    assert code == 0
    assert payload["ok"] is True
    assert payload["outcome"] == "requeued"
    assert payload["delivery_state"] == dispatch_store.DELIVERY_PENDING


def test_redeliver_refuses_a_dispatch_that_is_still_running(capsys, isolate_agent_runtime_root):
    from hermes_cli.harness_parts import parser as harness_tree

    dispatch_store.record_dispatch(
        dispatch_id="dispatch-still-running", sender_session_id="persona_chat_sender", target_persona="profile_bob", ask="x"
    )

    code, payload = _redeliver(harness_tree, "dispatch-still-running", capsys)

    assert code == 2
    assert payload["outcome"] == "not_dropped"
    assert payload["error_kind"] == "dispatch_not_dropped"


def test_redeliver_refuses_an_already_delivered_row(capsys, isolate_agent_runtime_root):
    from hermes_cli.harness_parts import parser as harness_tree

    dispatch_id = _completed_dispatch(dispatch_id="dispatch-rearm-delivered")
    assert dispatch_store.mark_delivered(dispatch_id) is True

    code, payload = _redeliver(harness_tree, dispatch_id, capsys)

    assert code == 2
    assert payload["outcome"] == "already_delivered"
    assert payload["error_kind"] == "dispatch_already_delivered"
    # Unchanged: re-arming would deliver a second copy of an answer already read.
    assert (
        dispatch_store.get_dispatch(dispatch_id)["delivery_state"]
        == dispatch_store.DELIVERY_DELIVERED
    )


def test_redeliver_refuses_an_unknown_dispatch(capsys, isolate_agent_runtime_root):
    from hermes_cli.harness_parts import parser as harness_tree

    code, payload = _redeliver(harness_tree, "dispatch-does-not-exist", capsys)

    assert code == 2
    assert payload["outcome"] == "not_found"
    assert payload["error_kind"] == "dispatch_not_found"


def test_redeliver_is_reachable_from_the_cli(isolate_agent_runtime_root):
    import argparse

    from hermes_cli.harness_parts import parser as harness_tree

    parser = argparse.ArgumentParser()
    harness_tree.build_parser(parser.add_subparsers(dest="cmd"))
    args = parser.parse_args(
        ["harness", "mission-chat", "dispatch", "redeliver", "dispatch-2540634d5cf3", "--json"]
    )

    assert args.func is chat_tickets_commands._cmd_mission_chat_dispatch_redeliver
    assert args.dispatch_id == "dispatch-2540634d5cf3"


# --------------------------------------------------------------------------- #
# a retired owner's chat stays deletable                                      #
# --------------------------------------------------------------------------- #


def _retired_root(db, *, persona_id="dev", placement_id="dev_agent_retired_agent_1"):
    """A placement instance with its own chat root, then retired: the root stays."""

    store = PersonaInstanceStore()
    instance = store.add_instance(persona_id=persona_id, placement_id=placement_id)
    db.sessions.create(
        NewSession(
            session_id=instance.default_chat_session_id,
            source="agent_runtime_persona_chat",
            model_config={"source": "agent_runtime_persona_chat", "persona_instance_id": instance.id},
        )
    )
    store.retire(instance.id, reason="placement deleted")
    assert instance.id not in {row.id for row in store.list_all()}
    return instance


def _delete_args(session_id, *, persona_id=None, persona_instance_id=None):
    return SimpleNamespace(
        session_id=session_id,
        persona_id=persona_id,
        persona_instance_id=persona_instance_id,
        requested_by="test",
        json=True,
    )


def test_chat_delete_deletes_a_retired_owners_chat_unpinned(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """2026-10-09 live: "Amelia (2) chat" refused ``foreign_chat_session`` twice.

    The fence read the owner through the LIVE store only; a retired owner's row
    lives in the ``*_retire`` archive, so ``owner_instance`` was ``None``.
    """

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    retired = _retired_root(db)

    code = chat_commands._cmd_persona_chat_delete(_delete_args(retired.default_chat_session_id))

    assert code == 0, _envelopes(capsys)
    assert session_record_row(db, retired.default_chat_session_id) is None


def test_chat_delete_accepts_a_pin_to_the_personas_live_instance_for_a_retired_owner(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    """The launcher projects the orphan under the persona's live instance and pins that."""

    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    live = create_operator_chat(PersonaInstanceStore(), persona_id="dev", persona_instance_id="personainst_dev_agent_1", display_name="Dev")
    retired = _retired_root(db)

    code = chat_commands._cmd_persona_chat_delete(
        _delete_args(retired.default_chat_session_id, persona_id="dev", persona_instance_id=live.id)
    )

    assert code == 0, _envelopes(capsys)
    assert session_record_row(db, retired.default_chat_session_id) is None


def test_chat_delete_refuses_a_retired_owners_chat_to_another_persona(
    monkeypatch, capsys, isolate_agent_runtime_root
):
    db = _canonical_db()
    _chat_lane(monkeypatch, db)
    bob = create_operator_chat(PersonaInstanceStore(), persona_id="profile_bob", display_name="Bob")
    retired = _retired_root(db)

    code = chat_commands._cmd_persona_chat_delete(
        _delete_args(retired.default_chat_session_id, persona_instance_id=bob.id)
    )

    assert code == 2
    assert _envelopes(capsys)[-1]["error_kind"] == "foreign_chat_session"
    assert session_record_row(db, retired.default_chat_session_id) is not None

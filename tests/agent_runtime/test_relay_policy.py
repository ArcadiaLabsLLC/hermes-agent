"""Relay policy — the single authority for agent-relay depth/cycle/budget
(agent_runtime/running_work/dispatch/relay_policy.py). Pure decision-table tests."""

import pytest

from agent_runtime.running_work import relay_policy
from agent_runtime.running_work import (
    DEFAULT_MAX_RELAY_DEPTH,
    MIN_RELAY_BUDGET_SECONDS,
    RelaySender,
    evaluate_relay,
    max_relay_depth,
    normalize_chain,
    parse_deadline_epoch,
    parse_relay_sender_marker,
    remaining_budget_seconds,
)


# ── normalize_chain / parse helpers ─────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, ()),
        ("", ()),
        ("neko_supervisor", ("neko_supervisor",)),
        ("Neko_Supervisor, dev ,", ("neko_supervisor", "dev")),
        (["profile:alice", "NEKO_SUPERVISOR"], ("profile:alice", "neko_supervisor")),
        (("dev",), ("dev",)),
        (42, ()),
    ],
)
def test_normalize_chain_accepts_envelope_shapes(raw, expected):
    assert normalize_chain(raw) == expected


def test_parse_deadline_epoch():
    assert parse_deadline_epoch(None) is None
    assert parse_deadline_epoch("nope") is None
    assert parse_deadline_epoch(0) is None
    assert parse_deadline_epoch(-5) is None
    assert parse_deadline_epoch("1234.5") == 1234.5


def test_remaining_budget_seconds():
    assert remaining_budget_seconds(None) is None
    assert remaining_budget_seconds(1100.0, now=1000.0) == 100.0


# ── max depth resolution ────────────────────────────────────────────


def test_max_depth_default_and_env_override(monkeypatch):
    monkeypatch.delenv("HERMES_AGENT_CHAT_MAX_DEPTH", raising=False)
    assert max_relay_depth() == DEFAULT_MAX_RELAY_DEPTH
    monkeypatch.setenv("HERMES_AGENT_CHAT_MAX_DEPTH", "2")
    assert max_relay_depth() == 2
    monkeypatch.setenv("HERMES_AGENT_CHAT_MAX_DEPTH", "99")
    assert max_relay_depth() == 8  # clamped
    monkeypatch.setenv("HERMES_AGENT_CHAT_MAX_DEPTH", "0")
    assert max_relay_depth() == 1  # clamped
    monkeypatch.setenv("HERMES_AGENT_CHAT_MAX_DEPTH", "garbage")
    assert max_relay_depth() == DEFAULT_MAX_RELAY_DEPTH


# ── depth ───────────────────────────────────────────────────────────


def test_root_turn_with_empty_chain_is_never_depth_refused():
    decision = evaluate_relay(chain=(), target_persona_id="neko_supervisor", max_depth=1)
    assert decision.allowed
    assert decision.chain == ("neko_supervisor",)


def test_hops_below_the_cap_are_allowed():
    # chain includes the current speaker: ("neko",) = zero hops so far.
    decision = evaluate_relay(chain=("neko_supervisor",), target_persona_id="dev", max_depth=3)
    assert decision.allowed
    assert decision.chain == ("neko_supervisor", "dev")


def test_hop_at_the_cap_is_refused_with_typed_error():
    chain = ("profile:alice", "neko_supervisor", "dev", "backend_dev")  # 3 hops done
    decision = evaluate_relay(chain=chain, target_persona_id="qa", max_depth=3)
    assert not decision.allowed
    assert decision.error_kind == "relay_depth_limit"
    assert "profile:alice -> neko_supervisor -> dev -> backend_dev" in decision.reason
    assert decision.chain == chain


# ── cycles ──────────────────────────────────────────────────────────


def test_relay_back_to_a_chain_member_is_a_cycle():
    decision = evaluate_relay(
        chain=("profile:alice", "neko_supervisor"), target_persona_id="profile:alice"
    )
    assert not decision.allowed
    assert decision.error_kind == "relay_cycle"


def test_self_relay_is_a_cycle():
    decision = evaluate_relay(chain=("dev",), target_persona_id="dev")
    assert not decision.allowed
    assert decision.error_kind == "relay_cycle"


def test_cycle_check_is_case_insensitive():
    decision = evaluate_relay(chain=("Neko_Supervisor",), target_persona_id="NEKO_SUPERVISOR")
    assert not decision.allowed
    assert decision.error_kind == "relay_cycle"


# ── shared budget ───────────────────────────────────────────────────


def test_exhausted_deadline_is_refused():
    decision = evaluate_relay(
        chain=("neko_supervisor",),
        target_persona_id="dev",
        deadline_epoch=1000.0 + MIN_RELAY_BUDGET_SECONDS - 1,
        now=1000.0,
    )
    assert not decision.allowed
    assert decision.error_kind == "relay_budget_exhausted"


def test_sufficient_deadline_is_allowed():
    decision = evaluate_relay(
        chain=("neko_supervisor",),
        target_persona_id="dev",
        deadline_epoch=1000.0 + 120.0,
        now=1000.0,
    )
    assert decision.allowed


# ── who relayed a stored message (rows from before the session owner) ─


@pytest.mark.parametrize(("stored", "sender"), [
    ("relay_from:neko_supervisor:personainst_neko", RelaySender("neko_supervisor", "personainst_neko")),
    ("relay_from:dev:", RelaySender("dev", None)),
    ("relay_from::personainst_qa_agent_2", RelaySender(None, "personainst_qa_agent_2")),
    ("relay_from::", RelaySender(None, None)),  # it says that it does not know
])
def test_a_stored_marker_names_its_sender(stored, sender):
    assert parse_relay_sender_marker(stored) == sender


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "stop",
        "pre_trace_ack",
        "length",
        "relay_fromX",  # prefix must match exactly, colon included
        "prefixed relay_from:neko:inst",  # marker must be at the START
        42,
        object(),
    ],
)
def test_non_marker_values_parse_to_none(value):
    assert parse_relay_sender_marker(value) is None


def test_parse_is_defensive_against_extra_colons():
    # A stray third colon in the tail must never raise; the parse takes the first
    # two segments and drops the remainder (the frozen split(":", 2) contract).
    parsed = parse_relay_sender_marker("relay_from:neko:personainst_x:extra")
    assert parsed == RelaySender(persona_id="neko", instance_id="personainst_x")


# ── instance keys (RT-RELAY-CYCLE-SAME-PROFILE-INSTANCES) ───────────


def test_two_instances_of_one_profile_relay_to_each_other():
    # Base -> QA Agent A, both profile_base: the chain holds Base's INSTANCE.
    decision = evaluate_relay(
        chain=("personainst_profile_base",),
        target_persona_id="profile_base",
        target_instance_id="personainst_qa_agent_a",
    )
    assert decision.allowed is True
    assert decision.chain == ("personainst_profile_base", "personainst_qa_agent_a")


def test_the_same_instance_is_still_a_cycle():
    decision = evaluate_relay(
        chain=("personainst_qa_agent_a", "personainst_profile_base"),
        target_persona_id="profile_base",
        target_instance_id="personainst_qa_agent_a",
    )
    assert decision.allowed is False
    assert decision.error_kind == "relay_cycle"


def test_a_bare_persona_entry_stands_for_every_instance_of_it():
    decision = evaluate_relay(
        chain=("profile_base",), target_persona_id="profile_base", target_instance_id="personainst_qa_agent_a"
    )
    assert decision.error_kind == "relay_cycle"


def test_bind_turn_instance_rekeys_the_running_turn_onto_its_instance():
    decision = relay_policy.bind_turn_instance(
        chain_in=("personainst_profile_base",),
        turn_chain=("personainst_profile_base", "profile_base"),
        instance_id="personainst_QA_agent_a",
    )
    assert decision.allowed is True
    assert decision.chain == ("personainst_profile_base", "personainst_qa_agent_a")


def test_a_bare_persona_that_resolves_onto_a_speaking_instance_is_a_cycle():
    decision = relay_policy.bind_turn_instance(
        chain_in=("personainst_profile_base", "personainst_qa_agent_a"),
        turn_chain=("personainst_profile_base", "personainst_qa_agent_a", "profile_base"),
        instance_id="personainst_profile_base",
    )
    assert decision.allowed is False
    assert decision.error_kind == "relay_cycle"
    assert decision.chain == ("personainst_profile_base", "personainst_qa_agent_a")


def test_bind_turn_instance_without_an_instance_keeps_the_chain():
    decision = relay_policy.bind_turn_instance(chain_in=(), turn_chain=("dev",), instance_id=None)
    assert decision.allowed is True and decision.chain == ("dev",)

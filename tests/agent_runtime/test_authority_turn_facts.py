"""What a persona's turn on upstream's session authority leaves for Eternia beside its history rows
(``agent_runtime.chat_turn.record_turn_facts``, written by the policy door): its facts line arrives on the chat's
own stream before ``message.complete``, a reload's ``turn_facts`` RPC reads the same lines back, and the reply's
spoken sentences end on one marked ``final``.

REAL authority turns, as in ``test_authority_turn_policy.py`` (its in-process gateway and loopback model).
"""

from __future__ import annotations

import asyncio
import hashlib
import json

import pytest

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)

_FACTS, _SPOKEN = "plugin.eternia-harness.turn.facts", "plugin.eternia-harness.spoken_sentence"


@pytest.fixture
def served(persona_turns, monkeypatch):  # noqa: F811
    """The fixture's authority as the process's serving gateway (its API listener is stubbed), so a plugin event
    reaches the chat's stream as it does under ``hermes gateway``."""
    import gateway.run_api as run_api

    monkeypatch.setattr(run_api, "_ACTIVE_RUNNER", persona_turns[0].held["runner"])
    return persona_turns


def _reload(authority, session_id, submission_ids=None):
    """``plugin.eternia-harness.turn_facts`` on a fresh connection to the chat, as Eternia's reload sends it."""
    from gateway.session_controls import AuthorityConnection

    from tests.agent_runtime.test_authority_turn_policy import _Transport

    async def call():
        held = authority.held["authority"]
        connection = AuthorityConnection(held, _Transport(), {"user_id": "test", "instance_id": held.instance_id,
                                                              "profile_id": held.profile_id, "native_bootstrap": True},
                                         operator=True)
        params = {"session_id": session_id, **({"submission_ids": submission_ids} if submission_ids else {})}
        reply = await connection.dispatch({"jsonrpc": "2.0", "id": 1, "method": "plugin.eternia-harness.turn_facts",
                                           "params": params})
        assert "error" not in reply, reply
        return reply["result"]["facts"]

    return asyncio.run_coroutine_threadsafe(call(), authority.loop).result(30)


def _types(turn):
    return [event.get("type") for event in turn.events]


def test_each_turns_facts_arrive_before_its_reply_and_a_reload_reads_the_same_lines(served):
    from agent_runtime.install_roots import roots

    authority, model, _persona = served
    records = roots.store_root() / "run_records"
    records.mkdir(parents=True)
    (records / (hashlib.sha256(b"work:row:1").hexdigest() + ".json")).write_text(
        json.dumps({"submission_id": "work:row:1", "max_wall_seconds": 600}), encoding="utf-8")

    first = authority.turn("hello", submission_id="mine-1")
    second = authority.turn("go on", submission_id="work:row:1", session_id=first.session_id)

    live = []
    for turn in (first, second):
        kinds = _types(turn)
        assert _FACTS in kinds and kinds.index(_FACTS) < kinds.index("message.complete"), kinds
        live += [event["payload"] for event in turn.events if event.get("type") == _FACTS]
    assert [line["submission_id"] for line in live] == ["mine-1", "work:row:1"]
    assert live[0]["origin"]["kind"] == "user" and live[0]["run_budget"] is None
    assert (live[1]["origin"]["kind"], live[1]["origin"]["ref"]) == ("work", "row:1")
    assert live[1]["run_budget"]["budgets"][0]["limit"] == 600  # the lent wall the run ran under
    assert _reload(authority, first.session_id) == live
    assert _reload(authority, first.session_id, ["work:row:1"]) == live[1:]


def test_the_spoken_sentences_end_on_one_final_before_the_reply(served):
    authority, model, _persona = served
    model.script = [{"text": "First thought. Second thought! A third one?"}]

    turn = authority.turn("speak")

    kinds = _types(turn)
    spoken = [event["payload"] for event in turn.events if event.get("type") == _SPOKEN]
    assert " ".join(s["text"] for s in spoken if s["text"]) == "First thought. Second thought! A third one?"
    assert [s["index"] for s in spoken] == list(range(len(spoken)))
    assert [s["final"] for s in spoken] == [False] * (len(spoken) - 1) + [True]
    assert max(i for i, kind in enumerate(kinds) if kind == _SPOKEN) < kinds.index("message.complete")

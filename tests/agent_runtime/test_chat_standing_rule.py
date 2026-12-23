"""A chat's standing rule: set and cleared by ``runtime.persona.chat.rule.set``, read on
``runtime.operator.conversation.controls``, kept by a move and a rewind, dropped by a branch, sent to the model with every turn and heard only by the chat's owner.

Row RT-PKG-EVERY-TURN-USES-THE-CHATS-CURRENT-STANDING-RULE. Killing mutations (each seen red) are named on the lines
they guard in ``chat_settings/standing_rule.py`` and ``chats/history/operator_history.py``.
"""

from __future__ import annotations

import json
import os
from contextlib import closing

import pytest

from agent_runtime.upstream_doors import session_record_row, transcript_rows
from agent_runtime.serve import release_all
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.chat_binding import default_persona_session_db
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_operator_session_inspection import inspect
from tests.agent_runtime.test_operator_session_controls import chat  # noqa: F401
from tests.agent_runtime.placed_agent import placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.agent_runtime.test_instance_history import OTHER, OWNER, create
from tests.agent_runtime.placed_agent import chat_head  # noqa: F401  (fixtures)
from tests.agent_runtime.test_chat_list_moves_push import _Watcher
from tests.agent_runtime.persona_instance_mint import mint_instance
from tests.agent_runtime.test_authority_turn_account import _made
from tests.agent_runtime.test_authority_turn_requester import _owner
from tests.agent_runtime.chat_seed import call as history_call
from tests.agent_runtime.chat_seed import fixture as attachment_fixture


def _set(session_id, text, expected, **extra):
    params = {"session_id": session_id, "text": text, "expected_revision": expected, **extra}
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "rule", "method": "runtime.persona.chat.rule.set",
                                     "params": params})


def _reason(reply):
    return reply["error"]["data"]["reason"]


def test_set_conflict_limits_owner_and_clear_through_the_method_and_the_controls_read(chat):  # noqa: F811
    root = chat["session_id"]
    initial = inspect("controls", chat)
    assert "result" in initial, initial
    assert initial["result"]["standing_rule"] is None
    first = _set(root, "  Answer in French.  ", 0, client_scope=OWNER)["result"]
    assert first == {"ok": True, "session_id": root, "standing_rule": {"text": "Answer in French.", "revision": 1}}
    stale = _set(root, "Late writer", 0, client_scope=OWNER)
    assert _reason(stale) == "standing_rule_revision_conflict" and stale["error"]["data"]["revision"] == 1
    for text, extra, reason in [
        ("x" * 4001, {}, "standing_rule_too_long"),
        ("   ", {}, "standing_rule_empty"),
        ("Mine now", {"client_scope": OTHER}, "conversation_owner_changed"),
        ("Mine now", {"persona_id": "qa"}, "invalid_params"),
        ("Mine now", {"client_scope": "not-a-scope"}, "invalid_client_scope"),
    ]:
        assert _reason(_set(root, text, 1, **({"client_scope": OWNER} | extra))) == reason, (text, extra)
    assert _reason(_set(root, "Mine", True)) == "invalid_params"
    assert inspect("controls", chat)["result"]["standing_rule"] == {"text": "Answer in French.", "revision": 1}
    padded = _set(root, "\n" + "y" * 4000 + "  ", 1, client_scope=OWNER)["result"]["standing_rule"]
    assert padded == {"text": "y" * 4000, "revision": 2}
    cleared = _set(root, None, 2, client_scope=OWNER)["result"]["standing_rule"]
    assert cleared == {"text": None, "revision": 3}
    assert inspect("controls", chat)["result"]["standing_rule"] == {"text": None, "revision": 3}
    assert _reason(_set(root, "Again", 2)) == "standing_rule_revision_conflict"


def _rule_of(db, session_id):
    return json.loads(session_record_row(db, session_id)["model_config"] or "{}").get("standing_rule")


@pytest.mark.parametrize("action", ["branch", "rewind"])
def test_a_branch_starts_without_the_rule_and_a_rewind_keeps_it(tmp_path, monkeypatch, action):
    target = attachment_fixture(tmp_path / "home", monkeypatch, "Amelia")
    rule = {"text": "Cite sources.", "revision": 4}
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.sessions.patch_model_config(target["session_id"], {"standing_rule": rule})
        row_id = transcript_rows(db, target["session_id"])[10]["id"]
    plan = history_call("history.preview", {**target, "action": action, "row_id": row_id})["result"]
    applied = history_call("history.apply", {**target, "action": action, "row_id": plan["row_id"],
                                             "preview_token": plan["preview_token"], "operation_id": "standing-rule-operation"})
    assert "result" in applied, applied
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert _rule_of(db, target["session_id"]) == rule
        if action == "branch":
            assert _rule_of(db, applied["result"]["result_session_id"]) is None
        else:
            assert len(transcript_rows(db, target["session_id"])) == 10


@pytest.mark.timeout(180)  # a real gateway start and a turn per rule
def test_every_turns_request_carries_the_current_rule_and_a_clear_leaves_nothing(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    """What the model is sent, on the first turn and on each later one of the same agent. MUTATION: drop
    ``bind_standing_rule`` in ``bind_turn_rules`` → no rule is sent; keep the last value when the rule is ``None`` →
    the cleared one still is."""
    authority, model, persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])
    authority.identity = _owner()
    chat, rules = authority.run(_made(authority, mint_instance(persona).id, OWNER)), ("RULE-ONE", "RULE-TWO", None)
    for revision, rule in enumerate(rules):
        assert "result" in (reply := _set(chat, rule, revision, client_scope=OWNER)), reply
        assert authority.turn("hello", session_id=chat).outcome == "completed"
        sent = json.dumps(model.requests[-1]["messages"])
        assert [each for each in rules if each and each in sent] == ([rule] if rule else [])
    assert len(model.requests) == 3


def test_a_rule_change_is_heard_only_by_the_chats_owner(placed_agent):  # noqa: F811
    root = create(placed_agent, "heard")
    owner, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    try:
        assert "result" in _set(root, "Be kind.", 0, client_scope=OWNER)
        assert "result" in _set(root, None, 1, client_scope=OWNER)
        heard = owner.wait_for(2)
        heard_by_stranger = stranger.moves()
    finally:
        release_all("w")
        release_all("s")
    assert heard == [(root, "standing_rule_changed"), (root, "standing_rule_changed")]
    assert heard_by_stranger == []


def test_a_model_select_racing_a_rule_set_keeps_both(placed_agent, monkeypatch):  # noqa: F811
    """A model select reads the root's config, then a rule set lands before its write: with the root's config
    lock the set waits for the select, so the select's write never drops the rule. Killing mutation: drop the
    lock in ``persona_chat_session.persist_chat_model_override`` and the rule is lost (seen red)."""
    import threading

    from agent_runtime.chat_settings import persona_chat_session

    root = create(placed_agent, "race")
    read_done, rule_done = threading.Event(), threading.Event()
    real_read = persona_chat_session.chat_session_model_config

    def slow_read(db, session_id):
        config = real_read(db, session_id)
        if threading.current_thread().name == "select":
            read_done.set()
            rule_done.wait(timeout=2)  # the set lands here unless the lock holds it back
        return config

    monkeypatch.setattr(persona_chat_session, "chat_session_model_config", slow_read)

    def select():
        with closing(default_persona_session_db()) as db:
            persona_chat_session.persist_chat_model_override(
                session_db=db, session_id=root, override={"provider": "openai", "model": "gpt-6.1-sol"})

    selector = threading.Thread(target=select, name="select")
    selector.start()
    assert read_done.wait(timeout=10)
    reply = _set(root, "Keep it short.", 0, client_scope=OWNER)
    rule_done.set()
    selector.join(timeout=30)
    assert "result" in reply, reply
    with closing(default_persona_session_db()) as db:
        config = json.loads(session_record_row(db, root)["model_config"] or "{}")
    assert config["standing_rule"] == {"text": "Keep it short.", "revision": 1}
    assert config["mission_control_chat_model_override"]["model"] == "gpt-6.1-sol"

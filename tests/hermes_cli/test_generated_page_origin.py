"""The same page placement address through real execution, replay and cold reads."""
import agent_runtime.rpc_methods  # noqa: F401  (the serve process registers every RPC family at start-up)
from contextlib import closing
import json
from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import mission_chat_turn_record, operator_origin, transition_mission_chat_turn
from agent_runtime.chats import persona_chat_session_messages
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.serve import serve_rpc
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message, chat_turn_root
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_operator_conversation_attachment import call, fixture
from tests.hermes_cli.test_mission_chat_budget_payload import (
    _SESSION_ID, _TranscriptDB, _seed, isolate_agent_runtime_root,
)
from tests.hermes_cli.test_mission_chat_turn_phases import _args
from tests.chat_turn_request import unserved_turn

__all__ = ["isolate_agent_runtime_root"]
ACCOUNT = "a" * 64


def _expected(installation, root, key):
    return {"channel": "operator", "session_id": root, "turn_id": "k_0",
            "install_id": installation, "client_scope": ACCOUNT, "turn_request_id": key}


@pytest.mark.parametrize("key", [" k:0", "k:0 ", "k  0", "k\t0", "k\x000"])
def test_request_key_cannot_change_on_the_way_to_the_journal(key):
    from agent_runtime.chat_turn import ChatTurnInvalid, lower_chat_message
    from agent_runtime.rpc_methods.chat_send_params import read_chat_message

    with pytest.raises(ChatTurnInvalid, match="turn_request_id"):
        lower_chat_message(read_chat_message({"persona_id": "dev", "message": "same", "turn_request_id": key}))


@pytest.mark.parametrize("stream, ambiguous", [(True, False), (False, False), (True, True)])
def test_exact_live_output_and_replay(monkeypatch, capsys, isolate_agent_runtime_root, stream, ambiguous):
    db = _TranscriptDB()
    db.sessions.create(NewSession(session_id=_SESSION_ID, source="agent_runtime_persona_chat",
                                  model_config={"client_scope": ACCOUNT}))
    installation = ensure_install_identity(roots.store_root()).install_id
    invocations = []

    class Provider:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, *args, **kwargs):
            kwargs["agent_ready_callback"](SimpleNamespace(id="fake-agent"))
            key = kwargs["client_message_id"]
            invocations.append(kwargs["operator_origin"])
            db.messages.append(_SESSION_ID, NewMessage(platform_message_id=key, role="user", content="same"))
            for suffix in (":assistant:1", ":assistant:2" if ambiguous else ":other:assistant:2"):
                db.messages.append(_SESSION_ID, NewMessage(
                    platform_message_id=key + suffix, role="assistant", content="same"))
            return SimpleNamespace(final_response="same", input_tokens=1, output_tokens=2,
                                   total_tokens=3, latency_ms=4, profile_timing={}, raw={})

    _seed(monkeypatch, Provider)
    monkeypatch.setattr(chat_turn_root, "_default_persona_session_db", lambda: db)
    for key in ("k:0", "k_0"):
        expected = _expected(installation, _SESSION_ID, key)
        for replay in (False, True):
            args = _args(key, stream=stream)
            args.client_scope = ACCOUNT
            assert chat_turn_message._cmd_mission_chat_message(unserved_turn(args)) == 0
            wire = capsys.readouterr().out
            frames = ([json.loads(line) for line in wire.splitlines() if line.startswith("{")]
                      if stream else [json.loads(wire)])
            final = frames[-1]
            if ambiguous:
                assert "origin" not in final
                assert all("origin" not in f for f in frames if f.get("type") == "turn.end")
                assert "native_assistant_message_id" not in mission_chat_turn_record(
                    session_id=_SESSION_ID, client_message_id=key)
                continue
            assert final.get("origin") == expected, final
            assert bool(final.get("idempotent_replay")) is replay
            if stream and not replay:
                start, end = (next(f for f in frames if f.get("type") == kind) for kind in ("turn.start", "turn.end"))
                assert start["origin"] == end["origin"] == expected
                assert start["frame_seq"] < end["frame_seq"]
                assert end["reply_row_id"] == final["reply_row_id"]
            journal = mission_chat_turn_record(session_id=_SESSION_ID, client_message_id=key)
            assert "origin" not in journal and "execution_account" not in journal
            assert journal["native_assistant_message_id"] == final["reply_row_id"]
            page = persona_chat_session_messages(session_id=_SESSION_ID, session_db=db, client_scope=ACCOUNT)
            [row] = [r for r in page["messages"] if r.get("origin") == expected]
            assert row["id"] == final["reply_row_id"] and row["client_message_id"] == key + ":assistant:1"
    assert invocations == [_expected(installation, _SESSION_ID, key) for key in ("k:0", "k_0")]
    assert all("origin" not in r for r in persona_chat_session_messages(
        session_id=_SESSION_ID, session_db=db)["messages"])
    db.close()


def test_ambiguous_native_reply_is_never_chosen_by_order():
    from agent_runtime.chat_turn.engine.turn_pipeline.chat_history_writes import stored_turn_row_ids

    rows = [{"role": "assistant", "platform_message_id": f"k:0:assistant:{n}", "message_uid": str(n)}
            for n in (1, 2)]
    assert "reply_row_id" not in stored_turn_row_ids(rows, "k:0")
    assert "reply_row_id" not in stored_turn_row_ids(rows[:1], "k")
    assert stored_turn_row_ids(rows[:1], "k:0") == {"reply_row_id": "1"}
    assert operator_origin("install", None, "chat", "k_0", "k:0") is None
    assert operator_origin("install", ACCOUNT, "chat", "other", "k:0") is None


def test_scoped_status_and_attachment_after_lost_ack(tmp_path, monkeypatch):
    home = tmp_path / "home"
    target = fixture(home, monkeypatch, "Page")
    root = target["session_id"]
    key = "k:0"
    expected = _expected(target["install_id"], root, key)
    params = {**target, "turn_request_id": key, "client_scope": ACCOUNT, "message": "same"}
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.sessions.patch_model_config(root, {"client_scope": ACCOUNT})
    jobs = []
    assert call("message", params, spawn=lambda *args: jobs.append(args))["result"]["accepted"]
    # The accepted turn's native rows land after its accept receipt (a message recorded with no
    # receipt is refused ``chat_turn_receipt_missing``, ``message_admission.require_new_message``);
    # the ack is lost, and the resend replays the receipt instead of starting a second turn.
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.messages.append(root, NewMessage(role="user", content="same", platform_message_id=key))
        db.messages.append(root, NewMessage(role="assistant", content="same", platform_message_id=key + ":assistant:1"))
        [reply] = [r for r in persona_chat_session_messages(session_id=root, session_db=db,
                   client_scope=ACCOUNT)["messages"] if r.get("client_message_id") == key + ":assistant:1"]
    assert call("message", params, spawn=lambda *args: jobs.append(args))["result"]["accepted"]
    assert len(jobs) == 1
    for state in ("pending", "executing", "native_committed", "projected"):
        metadata = {"root_chat_session_id": root}
        if state == "native_committed":
            metadata.update(native_committed=True, native_assistant_message_id=reply["id"], stored_reply="same")
        result = transition_mission_chat_turn(session_id=root, client_message_id=key, turn_id="k_0",
            origin=expected if state == "pending" else None, state=state, metadata=metadata)
        assert result.value == "persisted", (state, result)
    attached = call("read", params)["result"]
    status = call("status", params)["result"]
    assert status["origin"] == attached["requested_execution"]["origin"] == expected
    assert status["receipt_state"] == "accepted" and status["journal_state"] == "projected"
    assert status["reply_row_id"] == reply["id"] and status["read_revision"] > attached["read_revision"]
    miss = call("status", {**params, "turn_request_id": "k_0"})["result"]
    assert miss["outcome"] == "unsettled"
    assert miss["receipt_state"] == "not_recorded" and miss["journal_state"] is None and "origin" not in miss
    # No in-process history, emitter, identity or receipt cache survives this read.
    import subprocess
    import sys

    child = subprocess.run([sys.executable, "-c",
        "import json,sys; from tests.agent_runtime.test_operator_conversation_attachment import call; "
        "print(json.dumps(call('read', json.load(sys.stdin))['result']))"],
        input=json.dumps(params), text=True, capture_output=True, timeout=15, check=True)
    cold = json.loads(child.stdout.splitlines()[-1])
    assert cold["requested_execution"]["origin"] == expected
    history = serve_rpc.handle_request(dict(jsonrpc="2.0", id="history", method="runtime.persona.chat.history",
        params={"session_id": root, "client_scope": ACCOUNT}), serve_rpc.RpcContext())
    for page in (attached, history["result"], cold):
        assert [r["id"] for r in page["messages"] if r.get("origin") == expected] == [reply["id"]]
    for operation in ("read", "status"):
        assert "error" in call(operation, {**params, "client_scope": "b" * 64})
        assert "error" in call(operation, {**params, "install_id": "different"})
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.sessions.patch_model_config(root, {"client_scope": "b" * 64})
    assert "error" in call("status", params)
    assert "error" in call("read", params)
    rebound = call("read", {**params, "client_scope": "b" * 64})["result"]
    assert not any("origin" in row for row in rebound["messages"])
    assert "origin" not in call("status", {**params, "client_scope": "b" * 64})["result"]
    with monkeypatch.context() as other:
        second = fixture(tmp_path / "second", other, "Page")
        assert second["session_id"] == root and second["install_id"] != target["install_id"]
        with closing(open_test_store(db_path=tmp_path / "second" / "state.db")) as db:
            db.sessions.patch_model_config(root, {"client_scope": ACCOUNT})
        other_status = call("status", {**params, **second})["result"]
        assert other_status["receipt_state"] == "not_recorded" and "origin" not in other_status

def test_cold_join_uses_root_and_native_identity_not_order_or_words(tmp_path, monkeypatch):
    from agent_runtime.chats.console.operator_channels.history_messages import _conversation_history_message

    home = tmp_path / "cold"
    target = fixture(home, monkeypatch, "Page")
    install, root = target["install_id"], target["session_id"]
    branch = root + "_branch"
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.sessions.patch_model_config(root, {"client_scope": ACCOUNT})
        db.sessions.create(NewSession(session_id=branch, source="mission_chat",
            model_config={"client_scope": ACCOUNT, "history_source_session": root}))
        for session in (root, branch):
            for key in ("k:0", "k_0"):
                db.messages.append(session, NewMessage(role="user", content="same", platform_message_id=key))
                for index in (1, 2):
                    db.messages.append(session, NewMessage(role="assistant", content=f"equal {index}",
                                       platform_message_id=f"{key}:assistant:{index}"))
        page = persona_chat_session_messages(session_id=root, session_db=db, client_scope=ACCOUNT)
        ids = {r["client_message_id"]: r["id"] for r in page["messages"] if r.get("client_message_id")}
    keys = ("k:0", "k_0")
    for key in keys:
        assert transition_mission_chat_turn(session_id=root, client_message_id=key, turn_id="k_0",
            origin=_expected(install, root, key), state="pending",
            metadata={"root_chat_session_id": root, **({"retry_of": keys[0]} if key == keys[1] else {})}
        ).value == "persisted"
    for key in keys:
        stale = {**_expected(install, root, key), "client_scope": "b" * 64}
        result = transition_mission_chat_turn(session_id=root, client_message_id=key, turn_id="k_0",
                                              state="pending", origin=stale)
        assert result.value != "persisted"
    for key in reversed(keys):
        for state in ("executing", "native_committed", "projected"):
            metadata = {}
            if state == "native_committed":
                metadata = {"native_committed": True, "native_assistant_message_id": ids[f"{key}:assistant:1"]}
            assert transition_mission_chat_turn(session_id=root, client_message_id=key, turn_id="k_0",
                state=state, metadata=metadata).value == "persisted"
    with closing(open_test_store(db_path=home / "state.db")) as db:
        def page(session, **options):
            return persona_chat_session_messages(session_id=session, session_db=db, client_scope=ACCOUNT, **options)

        current = page(root, limit=2)
        replies = []
        for _ in range(4):
            replies.extend(r for r in current["messages"] if r.get("origin"))
            current = page(root, limit=2, before=current["next_before"])
        assert {r["id"]: r["origin"] for r in replies} == {
            ids[f"{key}:assistant:1"]: _expected(install, root, key) for key in keys}
        for row in replies:
            shaped = _conversation_history_message(row, channel_id="operator", index=1, persona_id="builder",
                                                   persona_instance_id=target["persona_instance_id"])
            assert shaped["origin"] == row["origin"]
        inherited = page(branch)["messages"]
        assert any(r.get("client_message_id") == "k:0:assistant:1" for r in inherited)
        assert not any("origin" in row for row in inherited)
        monkeypatch.setattr("agent_runtime.agents.install_id", lambda: "other-install")
        assert not any("origin" in row for row in page(root)["messages"])


def test_runtime_invocation_is_complete_and_expires_with_the_turn(isolate_agent_runtime_root):
    from agent_runtime.agents import GPTPersonaRuntime
    from agent_runtime.chat_turn import AgentRunResult
    from agent_runtime.chat_tools import current_invocation
    from tests.agent_runtime.persona_samples import sample_personas

    invocations = []

    class Runner:
        def run(self, request):
            invocations.append(current_invocation())
            return AgentRunResult(final_response="ok", session_id=_SESSION_ID, provider="openai-codex",
                                  model="gpt-5.5", base_url=None, messages=[])

    runtime = GPTPersonaRuntime(default_provider="openai-codex", default_model="gpt-5.5", agent_runner=Runner())
    persona = next(p for p in sample_personas() if p.id == "neko_supervisor")
    for key in ("k:0", "k_0"):
        expected = _expected("installation", _SESSION_ID, key)
        runtime.mission_chat_reply(persona, "same", permission_session_id=_SESSION_ID, turn_id="k_0",
                                   client_message_id=key, turn_account=(ACCOUNT,), operator_origin=expected)
        assert {k: invocations[-1][k] for k in expected} == expected
        assert current_invocation() is None

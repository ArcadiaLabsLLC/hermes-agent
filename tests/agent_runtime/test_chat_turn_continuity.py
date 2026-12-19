"""A lost answer may replay or refuse, never start another worker (doc 05)."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import shutil
import threading

import pytest

from agent_runtime.chat_turn import (
    CHAT_MESSAGE_METHOD, chat_turn_reservation_path, chat_turn_reservations_dir,
    mission_chat_turn_record, persist_mission_chat_turn, settle_chat_turn, turn_request_digest,
)
from agent_runtime.install_roots import paths
from agent_runtime.serve import serve_rpc
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_operator_conversation_attachment import fixture


@pytest.fixture
def chat(tmp_path, monkeypatch):
    target = fixture(tmp_path / "home", monkeypatch, "Operator")
    workers = []

    def send(key="lost", **params):
        return serve_rpc.handle_request(
            dict(jsonrpc="2.0", id="send", method=CHAT_MESSAGE_METHOD,
                 params={**target, "message": "Once", "turn_request_id": key, **params}),
            serve_rpc.RpcContext(spawn_chat_turn=lambda *args: workers.append(args)),
        )

    return target["session_id"], send, workers


def _accepted(send, key="lost"):
    reply = send(key)
    assert reply["result"]["idempotent_replay"] is False, reply
    assert settle_chat_turn(turn_request_id=key, exit_code=0)
    return reply["result"]["request_id"]


def _refused(reply, reason):
    assert reply["error"]["code"] == serve_rpc.ERR_CONFLICT, reply
    assert reply["error"]["data"]["reason"] == reason, reply


def _record(root, key):
    persist_mission_chat_turn(session_id=root, client_message_id=key, turn_id=key,
                              state="projected", elements=[])


def test_trim_replays_then_native_history_alone_prevents_redispatch(chat, tmp_path):
    root, send, workers = chat
    original = _accepted(send)
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.messages.append(root, NewMessage(role="user", content="Once", platform_message_id="lost"))
    _record(root, "lost")
    assert mission_chat_turn_record(session_id=root, client_message_id="lost")
    for i in range(100):
        _record(root, f"later-{i}")
    assert mission_chat_turn_record(session_id=root, client_message_id="lost") is None
    replay = send()["result"]
    assert replay["idempotent_replay"] and replay["settled"] and replay["request_id"] == original
    chat_turn_reservation_path(turn_request_digest("lost")).unlink()
    _refused(send(), "chat_turn_receipt_missing")
    assert len(workers) == 1


def test_history_on_a_compressed_child_blocks_reuse_after_folder_loss(chat, tmp_path):
    root, send, workers = chat
    _accepted(send)
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        db.sessions.end(root, "compression")
        db.sessions.create(NewSession(session_id="tip", source="mission_chat", parent_session_id=root))
        db.messages.append("tip", NewMessage(role="user", content="Once", platform_message_id="lost"))
    shutil.rmtree(chat_turn_reservations_dir())
    _refused(send(), "chat_turn_receipt_missing")
    assert len(workers) == 1


def test_journal_alone_blocks_a_lost_receipt(chat):
    root, send, workers = chat
    _accepted(send)
    _record(root, "lost")
    chat_turn_reservation_path(turn_request_digest("lost")).unlink()
    _refused(send(), "chat_turn_receipt_missing")
    assert len(workers) == 1


@pytest.mark.parametrize("loss", ["single", "folder", "empty-backup", "older-backup", "torn"])
def test_restore_never_resets_acceptance(chat, tmp_path, loss):
    _, send, workers = chat
    store = paths.store_root()
    if loss == "older-backup":
        _accepted(send, "prior")
    backup = tmp_path / "before"
    shutil.copytree(store, backup)
    _accepted(send)
    if loss == "single":
        chat_turn_reservation_path(turn_request_digest("lost")).unlink()
    elif loss == "folder":
        shutil.rmtree(chat_turn_reservations_dir())
    elif loss == "torn":
        (chat_turn_reservations_dir() / ".epoch").write_text("bad", encoding="utf-8")
    else:
        shutil.rmtree(store)
        shutil.copytree(backup, store)
    if loss == "torn":
        assert send()["result"]["idempotent_replay"]
    else:
        _refused(send(), "chat_turn_continuity_lost")
    _refused(send("another"), "chat_turn_continuity_lost")
    assert [job[2] for job in workers].count("lost") == 1


def test_deleted_chat_is_never_created_by_resend(chat, tmp_path):
    root, send, workers = chat
    _accepted(send)
    chat_turn_reservation_path(turn_request_digest("lost")).unlink()
    with closing(open_test_store(db_path=tmp_path / "home" / "state.db")) as db:
        assert root in db.sessions.delete(root, media_root=str(tmp_path / "home"))
    _refused(send(), "chat_turn_history_unavailable")
    assert len(workers) == 1


@pytest.mark.parametrize("stop_after", ["prepare", "receipt", "marker", "commit"])
def test_a_torn_accept_does_not_strand_other_sends(chat, monkeypatch, stop_after):
    from agent_runtime.chat_turn.engine import chat_turn_reservations as receipts

    class Crash(BaseException):
        pass

    _, send, workers = chat
    _accepted(send, "previous")
    write = receipts.atomic_json_write
    steps = iter(("prepare", "receipt", "marker", "commit"))

    def interrupt(*args, **kwargs):
        write(*args, **kwargs)
        if next(steps) == stop_after:
            raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(receipts, "atomic_json_write", interrupt)
        with pytest.raises(Crash):
            send()
    assert send("previous")["result"]["idempotent_replay"]
    _accepted(send, "following")
    assert [job[2] for job in workers] == ["previous", "following"]


def test_competing_resends_share_one_accept(chat):
    _, send, workers = chat
    start = threading.Barrier(4)

    def present(_):
        start.wait(timeout=10)
        return send()["result"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(present, range(4)))
    assert sum(a["idempotent_replay"] for a in answers) == 3
    assert len(workers) == 1 and {a["request_id"] for a in answers} == {workers[0][0]}


def test_a_turn_that_may_have_run_refuses_its_id_typed_through_repair_and_dismiss(chat):
    """RPC revision 22: the never-re-run rule lives in this admission seam, so the RPC lane says what argv says."""
    from agent_runtime.chat_turn import mark_stale_inflight_turns_interrupted, resolve_mission_chat_turn
    from agent_runtime.chat_turn import transition_mission_chat_turn

    root, send, workers = chat
    _accepted(send)
    for state in ("pending", "executing"):
        transition_mission_chat_turn(session_id=root, client_message_id="lost", turn_id="lost", state=state,
                                     metadata={"provider_submitted": True} if state == "executing" else None,
                                     elements=[{"kind": "tool", "id": "t1", "turn_id": "lost", "seq": 1, "name": "terminal", "status": "running"}])
    assert send()["result"]["idempotent_replay"] is True
    chat_turn_reservation_path(turn_request_digest("lost")).unlink()
    for repair in (lambda: None,
                   lambda: mark_stale_inflight_turns_interrupted(session_id=root, active_client_message_id=None),
                   lambda: resolve_mission_chat_turn(session_id=root, client_message_id="lost", turn_id="lost")):
        repair()
        reply = send()
        _refused(reply, "chat_turn_may_have_run")
        assert (reply["error"]["data"]["provider_submitted"], reply["error"]["data"]["last_tool"]["name"]) == (
            True, "terminal")
    assert len(workers) == 1

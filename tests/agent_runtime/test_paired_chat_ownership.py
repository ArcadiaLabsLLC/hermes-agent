"""Two authenticated installs, a real native store, and a new request context on every call."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import partial
from types import SimpleNamespace
import base64
import hashlib
import json
import threading
import subprocess
import sys

import pytest

from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_turn import read_chat_turn_receipt
from agent_runtime.chats import chat_live_log, default_persona_session_db, require_peer_chat
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_PEER, RpcCaller
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message
from hermes_cli.harness_parts.serve.lanes import ArgvLanes
from tests.agent_runtime.test_instance_conversation_owner import chat_head  # noqa: F401 (autouse fixture)
from tests.agent_runtime.test_serve_rpc_open_chat import placed_agent, qa_persona  # noqa: F401 (fixtures)
from tests.chat_turn_request import unserved_turn

A, B = "install-a", "install-b"


def rpc(peer, method, params, spawn=None):
    caller = RpcCaller(kind=CALLER_PEER, peer_install_id=peer, transport="gateway")
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method=method, params=params),
                                    RpcContext(caller=caller, spawn_chat_turn=spawn))


class Worker:
    """Run the serve's handoff and actual persona command up to the model queue."""
    def __init__(self):
        self.inflight_lock = threading.Lock()
        self.inflight, self.inflight_futures, self.roots = {}, {}, []
        self.drain_state = None
        self.frames = []
        self.pool = self
        self._owner_of = lambda connection: "peer"

    def submit_turn(self, run, request):
        self.work = (run, request)

    def finish(self):
        run, request = self.work
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(run, request).result(timeout=10)
        finally:
            request.accepted.release()

    def _run(self, request):
        argv = request.argv

        def field(key):
            return argv[argv.index(key) + 1] if key in argv else None

        args = SimpleNamespace(persona=field("--persona"), persona_id=field("--persona"),
                               persona_instance_id=field("--persona-instance-id"), message=field("--message"),
                               json=True, requested_by=field("--requested-by"), new_session="--new-session" in argv,
                               session_id=field("--session-id"), client_message_id=field("--client-message-id"))
        return chat_turn_message._cmd_mission_chat_message(unserved_turn(args))

    def execute(self, peer, key, **extra):
        spawn = partial(ArgvLanes._spawn_chat_turn, self, SimpleNamespace(emit=self.frames.append),
                        SimpleNamespace(transport="gateway"))
        return rpc(peer, "peer.agent_chat.execute",
                   dict(turn_request_id=key, target=self.target, message="hello", **extra), spawn)


@pytest.fixture
def lane(placed_agent, monkeypatch):  # noqa: F811
    worker = Worker()
    worker.target = placed_agent["persona_instance_id"]

    def before_provider(args, *, session_id, **kwargs):
        worker.roots.append(session_id)
        return 0

    monkeypatch.setattr(chat_turn_message, "_mission_chat_queue_gate", before_provider)
    return worker


def start_chat(lane):
    answer = lane.execute(A, "first", new_session=True)
    assert "result" in answer, answer
    assert lane.finish() == 0
    root, = lane.roots
    with closing(default_persona_session_db()) as db:
        db.messages.append(root, NewMessage(role="user", content="private message"))
    return root


@pytest.fixture
def owned(lane):
    return start_chat(lane)


def test_creator_survives_worker_handoff_and_reopen(lane):
    owned = start_chat(lane)
    from tests.agent_runtime.test_instance_history import read_history

    require_peer_chat(owned, A)
    catalog = read_history(all_accounts=True)["result"]["conversations"]
    assert all(row["session_id"] != owned for row in catalog)
    assert read_chat_turn_receipt("first").peer_root == owned
    assert "result" in lane.execute(A, "again", session_id=owned)
    assert lane.finish() == 0
    assert lane.roots == [owned, owned]


def test_only_creator_can_resume_before_admission(lane, owned):
    for key, extra in (("foreign", {}), ("spoof", {"peer_install_id": A, "requested_by": "peer:" + A})):
        answer = lane.execute(B, key, session_id=owned, **extra)
        assert "error" in answer, answer
        assert read_chat_turn_receipt(key) is None
    assert len(lane.inflight) == 1


@pytest.mark.parametrize("config", [{}, {"client_scope": "a" * 64}, {"peer_install_id": A, "client_scope": "a" * 64}])
def test_no_adoption(lane, config):
    root = "persona_chat_" + lane.target + "_90123456789a"
    with closing(default_persona_session_db()) as db:
        db.sessions.create(NewSession(session_id=root, source="mission_chat", model_config=config))
    answer = lane.execute(A, "adopt", session_id=root, new_session=True)
    assert "error" in answer, answer
    assert not lane.inflight and read_chat_turn_receipt("adopt") is None


def test_implicit_uses_only_the_peers_root(lane, owned):
    from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, _call

    selected = _call(dict(persona_id=PERSONA, persona_instance_id=lane.target, new_session=True,
                          idempotency_key="ordinary"))["result"]["session_id"]
    assert PersonaInstanceStore().get(lane.target).default_chat_session_id == selected
    assert selected != owned
    assert "result" in lane.execute(B, "first-b")
    assert lane.finish() == 0
    other = lane.roots[-1]
    assert other not in (owned, selected)
    require_peer_chat(other, B)
    assert "result" in lane.execute(A, "implicit-a")
    assert lane.finish() == 0
    assert lane.roots[-1] == owned
    assert PersonaInstanceStore().get(lane.target).default_chat_session_id == selected


def test_replay_rechecks_the_original_root(lane, owned):
    assert lane.execute(A, "first", new_session=True)["result"]["idempotent_replay"]
    with closing(default_persona_session_db()) as db:
        session_store(db).sessions.patch_model_config(owned, {"peer_install_id": B})
    assert "error" in lane.execute(A, "first", new_session=True)
    assert len(lane.inflight) == 1


def test_thread_is_private_to_its_creator(lane, owned):
    params = dict(target=lane.target, session_id=owned)
    got = rpc(A, "peer.thread.read", params)
    assert "private message" in str(got.get("result")), got
    denied = rpc(B, "peer.thread.read", params)
    assert "error" in denied and "private message" not in str(denied)


def test_media_is_private_to_its_creator(tmp_path, owned, lane):
    chat_live_log.reset_chat_live_log_state()
    chat_live_log.capture_chat_live_log_root(head_home=tmp_path)
    try:
        logs = tmp_path / chat_live_log.CHAT_LIVE_LOG_DIRNAME
        logs.mkdir(parents=True, exist_ok=True)
        picture = tmp_path / "photo.png"
        data = b"\x89PNG\r\n\x1a\n" + b"private" * 30
        picture.write_bytes(data)
        (logs / (owned + ".jsonl")).write_text(json.dumps(
            dict(kind="message", role="agent", text=f"photo\n\nMEDIA:{picture}")) + "\n")
        params = {"handle": "sha256:" + hashlib.sha256(data).hexdigest()}
        got = rpc(A, "peer.media.get", params)
        assert "result" in got, got
        assert base64.b64decode(got["result"]["data"]) == data
        assert "error" in rpc(B, "peer.media.get", params)
        # A new interpreter has only the persisted DB, receipts and log. It inherits
        # the hermetic home and agent-runtime pins from the test fixtures.
        subprocess.run([sys.executable, "-c",
                        "from tests.agent_runtime.test_paired_chat_ownership import after_restart; "
                        "import sys; after_restart(*sys.argv[1:])",
                        str(tmp_path), lane.target, owned, params["handle"]], check=True, timeout=60)
    finally:
        chat_live_log.reset_chat_live_log_state()


def test_delivery_rechecks_the_owner_after_work(lane, owned):
    request, = lane.inflight.values()
    request.sink.emit({"event": "line", "line": "allowed"})
    with closing(default_persona_session_db()) as db:
        session_store(db).sessions.patch_model_config(owned, {"peer_install_id": B})
    request.sink.emit({"event": "line", "line": "private"})
    assert lane.frames == [{"event": "line", "line": "allowed"}]


def after_restart(home, target, root, handle):
    from pathlib import Path

    chat_live_log.capture_chat_live_log_root(head_home=Path(home))
    thread = dict(target=target, session_id=root)
    spawned = []
    for peer in (B, A):
        key = "restart-" + peer
        reply = rpc(peer, "peer.agent_chat.execute", dict(thread, turn_request_id=key, message="resume"),
                    lambda *args: spawned.append(args))
        read = rpc(peer, "peer.thread.read", thread)
        media = rpc(peer, "peer.media.get", {"handle": handle})
        if peer == B:
            assert all("error" in answer for answer in (reply, read, media))
            assert not spawned and read_chat_turn_receipt(key) is None
        else:
            assert "result" in reply and len(spawned) == 1, reply
            assert read_chat_turn_receipt(key).peer_root == root
            assert "private message" in str(read["result"])
            assert hashlib.sha256(base64.b64decode(media["result"]["data"])).hexdigest() == handle[7:]


def test_compression_preserves_peer_ownership(tmp_path, monkeypatch):
    from agent_runtime.chats import ConversationOwnerError, require_peer_owner
    from tests.agent_runtime.test_chat_owner_reach import _chat, _compress
    from tests._downstream.state_db_scope import open_test_store

    root = _chat(tmp_path, monkeypatch, None)["session_id"]
    home = tmp_path / "home"
    with closing(open_test_store(db_path=home / "state.db")) as db:
        session_store(db).sessions.patch_model_config(root, {"peer_install_id": A})
        child = _compress(home, root)
        row = db.sessions.get(child).as_session_row()
        require_peer_owner(row, A)
        with pytest.raises(ConversationOwnerError):
            require_peer_owner(row, B)

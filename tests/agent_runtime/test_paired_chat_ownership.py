"""A chat a paired computer made here is that computer's alone: read, continued and shown to nobody else, and no other
chat becomes its own. ``test_paired_requests_on_the_session_owner`` runs the turns."""

import base64
import hashlib
from contextlib import closing

import pytest

from agent_runtime.agent_requests import from_peer
from agent_runtime.chats import ConversationOwnerError, require_peer_owner
from agent_runtime.serve_methods import RpcContext, is_deferred, serve_rpc
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_PEER, RpcCaller
from tests.agent_runtime.chat_seed import chat_store, stored_chat
from tests.agent_runtime.placed_agent import chat_head, placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.waiting import wait_until

pytestmark = pytest.mark.usefixtures("paired_installs")

A, B, SCOPE = "install-a", "install-b", "a" * 64


def rpc(peer, method, **params):
    caller = RpcCaller(kind=CALLER_PEER, peer_install_id=peer, transport="gateway")
    frames = []
    answer = serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method=method, params=params),
                                      RpcContext(caller=caller, emit=frames.append))
    return next(frame for frame in frames if "result" in frame) if is_deferred(answer) else answer


@pytest.fixture
def target(placed_agent):  # noqa: F811
    return placed_agent["persona_instance_id"]


@pytest.fixture
def chat(target):
    """``chat(messages, **owner)``: a stored chat with the agent, as its row says who made it."""
    def stored(*messages, end="aaaaaaaaaaaa", **owner):
        with closing(chat_store()) as db:
            return stored_chat(db, f"persona_chat_{target}_{end}", "qa", messages=messages, **owner)
    return stored


def test_a_paired_computers_chat_is_not_among_the_persons(chat):
    from tests.agent_runtime.test_instance_history import read_history

    theirs, mine = chat(("user", "hello"), peer_install_id=A), chat(("user", "hello"), end="bbbbbbbbbbbb")
    listed = [row["session_id"] for row in read_history(all_accounts=True)["result"]["conversations"]]
    assert mine in listed and theirs not in listed


@pytest.mark.parametrize("owner", [{}, {"client_scope": SCOPE}, {"peer_install_id": A, "client_scope": SCOPE},
                                   {"peer_install_id": A, "lens_monitor_id": "lens-1"}, {"peer_install_id": B}])
def test_a_chat_it_did_not_make_is_never_taken_over(chat, target, owner, monkeypatch):
    """MUTATION: drop the ``client_scope`` half of ``require_peer_owner`` and an account's chat goes on for A, red."""
    root = chat(("user", "private message"), **owner)
    ran = []
    monkeypatch.setattr(from_peer, "_run_and_reply", lambda *asked: ran.append(asked[2]))
    for more in ({}, {"new_session": True}, {"requested_by": f"peer:{A}"}):
        refused = rpc(A, "peer.agent_chat.execute", turn_request_id="adopt", target=target, message="hello",
                      session_id=root, **more)
        assert refused["error"]["data"]["reason"] == "foreign_session"
    denied = rpc(A, "peer.thread.read", target=target, session_id=root)
    assert "error" in denied and "private message" not in str(denied)
    own = chat(peer_install_id=A, end="bbbbbbbbbbbb")
    assert rpc(A, "peer.agent_chat.execute", turn_request_id="adopt", target=target, message="hello",
               session_id=own)["result"]["accepted"]
    wait_until(lambda: ran)
    assert ran == [own]


def test_a_thread_is_read_by_its_creator_only(chat, target):
    root = chat(("user", "private message\nMEDIA:/gone/a.png"), peer_install_id=A)
    got, denied = (rpc(peer, "peer.thread.read", target=target, session_id=root) for peer in (A, B))
    # MUTATION: leave ``text`` out of ``outward_answer`` and the other computer reads the path.
    assert "private message\\n[Attached: a.png]" in str(got.get("result")), got
    assert "error" in denied and "private message" not in str(denied)


def test_a_picture_is_fetched_by_its_chats_creator_only(chat, tmp_path):
    data = b"\x89PNG\r\n\x1a\n" + b"private" * 30
    (picture := tmp_path / "photo.png").write_bytes(data)
    chat(("user", "a photo"), ("assistant", f"photo\n\nMEDIA:{picture}"), peer_install_id=A)
    handle = "sha256:" + hashlib.sha256(data).hexdigest()
    assert "error" in rpc(B, "peer.media.get", handle=handle)
    got = rpc(A, "peer.media.get", handle=handle)
    assert base64.b64decode(got["result"]["data"]) == data
    assert "error" in rpc(B, "peer.media.get", handle=handle)  # and not once its creator had it


def test_compression_preserves_peer_ownership(tmp_path, monkeypatch):
    from tests._downstream.state_db_scope import open_test_store
    from tests.agent_runtime.test_chat_owner_reach import _chat, _compress

    root = _chat(tmp_path, monkeypatch, None)["session_id"]
    home = tmp_path / "home"
    with closing(open_test_store(db_path=home / "state.db")) as db:
        session_store(db).sessions.patch_model_config(root, {"peer_install_id": A})
        child = _compress(home, root)
        row = db.sessions.get(child).as_session_row()
        require_peer_owner(row, A)
        with pytest.raises(ConversationOwnerError):
            require_peer_owner(row, B)

"""What a paired computer may reach here while chats run on the session owner (``agent_requests.from_peer``): the real verbs,
called as two proven installs, and real turns on a real owner. ``test_agent_messages_between_two_computers`` runs the same
between two serves."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing

import pytest

from agent_runtime.agent_requests import from_peer
from agent_runtime.serve_methods import RpcContext, is_deferred, serve_rpc
from agent_runtime.vocabulary import CALLER_PEER, RpcCaller
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script
from tests.agent_runtime.test_discussion_runtime import wait_until
from tests.agent_runtime.test_unattended_approvals_on_the_owner import _three, owner_client  # noqa: F401  (fixture)

pytestmark = [pytest.mark.timeout(90), pytest.mark.usefixtures("paired_installs")]
A, B, TARGET = "install-a", "install-b", "personainst_neko_1"


class _Installs:
    def __init__(self, run):
        self.frames, self._run = [], run

    def key(self, key):
        """A request's id is its own on the whole owner, which the file's tests share."""
        return f"{self._run}-{key}"

    def call(self, peer, method, **params):
        answer = serve_rpc.handle_request(
            {"jsonrpc": "2.0", "id": f"{method}{len(self.frames)}", "method": f"peer.agent_chat.{method}", "params": params},
            RpcContext(caller=RpcCaller(kind=CALLER_PEER, peer_install_id=peer, transport="gateway"),
                       emit=self.frames.append))
        return next(frame for frame in reversed(self.frames) if "result" in frame) if is_deferred(answer) else answer

    def ask(self, peer, key, message="hello", target=TARGET, **more):
        return self.call(peer, "execute", turn_request_id=f"agent-dispatch-{self.key(key)}", target=target, message=message, **more)

    def refused(self, *asked, **more):
        error = self.ask(*asked, **more)["error"]
        return error["data"]["reason"], error["message"]

    def reply(self, ack):
        def mine():
            return [frame for frame in self.frames if frame.get("id") == ack["result"]["request_id"]]

        wait_until(lambda: any(frame["event"] == "exit" for frame in mine()), timeout=60)
        return json.loads("\n".join(frame["line"] for frame in mine() if frame["event"] == "line"))


@pytest.fixture
def paired(owner_client, monkeypatch):  # noqa: F811
    authority, model = owner_client
    chats = _three(authority, monkeypatch)
    return _Installs(authority.home.name), _Script(model), chats, authority


def test_a_paired_computers_request_runs_once_and_only_that_computer_stops_it(paired):
    installs, script, _chats, _authority = paired
    script.on("hello", text="hello yourself")
    first = installs.ask(A, "1")
    assert first["result"]["idempotent_replay"] is False and installs.reply(first)["reply"] == "hello yourself"
    again = installs.ask(A, "1")["result"]
    assert again["idempotent_replay"] and again["settled"] and again["answer"]["reply"] == "hello yourself"
    assert len(script.heard("hello")) == 1
    assert installs.call(A, "cancel", dispatch_id=installs.key("1"))["result"]["outcome"] == "already_finished"

    script.on("take long", sleep=30, text="too late")
    slow = installs.ask(A, "2", "take long")
    wait_until(lambda: script.heard("take long"), timeout=60)
    assert installs.ask(A, "2", "take long")["result"]["answer"] is None
    stop = {peer: installs.call(peer, "cancel", dispatch_id=installs.key("2"))["result"]["outcome"] for peer in (B, A)}
    assert stop == {B: "not_running", A: "stopping"}
    began = time.monotonic()
    assert installs.reply(slow)["state"] == "cancelled" and time.monotonic() - began < 20
    assert len(script.heard("take long")) == 1


def test_a_paired_computer_reaches_only_its_own(paired):
    installs, script, chats, authority = paired
    script.on("hello", text="hello yourself")
    mine = installs.reply(installs.ask(A, "1", new_session=True))["session_id"]
    for peer, chat in ((B, mine), (A, chats[TARGET])):  # another install's, and this computer's person's
        assert installs.refused(peer, "x", session_id=chat, peer_install_id=A)[0] == "foreign_session"
    other = installs.reply(installs.ask(B, "1", "hello from b"))["session_id"]  # the same id is B's own request
    assert other not in (mine, chats[TARGET])

    script.on("light a lamp", tool="clarify", args={"questions": [{"question": "Which lamp?"}]})
    asked = installs.reply(installs.ask(A, "2", "light a lamp"))
    token = asked["clarify_request"]["clarify_token"]
    assert asked["session_id"] == mine  # its newest chat with that agent
    foreign, unknown = (installs.refused(B, "3", clarify_token=one) for one in (token, "dispatch:install-a:nothing"))
    assert foreign == unknown and foreign[0] == "clarify_token_foreign"
    assert installs.refused(A, "3", clarify_token=token, session_id=other)[0] == "foreign_session"
    assert installs.reply(installs.ask(A, "3", "the red one", clarify_token=token))["session_id"] == mine

    for target in ("neko", "personainst_nobody"):  # three agents by that name, and none
        assert not installs.reply(installs.ask(A, target, target=target, new_session=True))["ok"]
    script.on("one more", sleep=3, text="not for you now")
    late = installs.ask(A, "4", "one more")["result"]["request_id"]
    wait_until(lambda: script.heard("one more"), timeout=60)
    with closing(sqlite3.connect(authority.home / "state.db")) as db, db:  # the chat changed hands
        db.execute("update sessions set model_config=json_set(model_config,'$.peer_install_id',?) where id=?", (B, mine))
    assert installs.refused(A, "1", new_session=True)[0] == "foreign_session"
    assert len(script.heard("hello")) == 2
    wait_until(lambda: not from_peer._RUNNING, timeout=60)
    assert not [frame for frame in installs.frames if frame.get("id") == late]

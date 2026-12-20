"""D1.07 S2 -- the sender's leg: a Stop on a cross-install request asks the install running it.

The far install is a fake connection, as in ``test_remote_dispatch_leg``: what is under test is the leg --
one dial, the peer's typed answer passed through. A request to a paired install is open (``far_request``)
exactly as long as its one peer call; a cancel then asks that install ONCE (``request_remote_cancel``), and
the request's reply is still what the far turn's own frames report, so a turn stopped with partial output keeps
it (owner ruling D1.07 b). The owner side is ``test_peer_agent_chat_cancel``.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from agent_runtime.running_work.dispatch.agent_chat_dispatch import local, remote
from agent_runtime.vocabulary import install_peer_dialler
from tests._downstream.load_wait import wait_for

DISPATCH_ID = "dispatch-remote1"
SENDER_ROOT = "persona_chat_personainst_neko_aaaaaaaaaaaa"


class _FakeConnection:
    def __init__(self, frames):
        self._frames = list(frames)
        self.sent: list[dict] = []
        self.closed = False

    def send(self, message):
        self.sent.append(message)

    def read_frame(self):
        return self._frames.pop(0) if self._frames else None

    def set_timeout(self, seconds):
        pass

    def close(self):
        self.closed = True


@pytest.fixture
def far_request(tmp_path, monkeypatch):
    """A request whose one peer call to ``install-b`` is open (its dial held), and the dials the install sees
    after it: ``dials`` lists install ids in order, ``cancel_connections`` is what answers each later dial."""

    home = tmp_path / "bg-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    held, executing = threading.Event(), threading.Event()
    dials: list[str] = []
    answers: list[_FakeConnection] = []

    def dial(root, install_id, *, timeout_seconds, **_):
        dials.append(install_id)
        if len(dials) == 1:  # the request's own call: held until the test is done with it
            executing.set()
            held.wait(10)
            raise ConnectionError("the held call ends")
        if not answers:
            raise ConnectionError("no endpoint answered")
        return answers.pop(0), {"event": "hello_ok"}

    install_peer_dialler(dial)
    spec = {"client_message_id": f"agent-dispatch-{DISPATCH_ID}", "remote_install_id": "install-b",
            "remote_display_name": "workstation", "remote_target": "dev", "message": "go", "max_seconds": 60.0}
    replied: list[dict] = []
    remote.start_far_request(DISPATCH_ID, spec, {"dispatch_id": DISPATCH_ID, "sender_root": SENDER_ROOT},
                             lambda request, result: replied.append(result))
    assert executing.wait(10)
    try:
        yield SimpleNamespace(dials=dials, answers=answers, end_the_call=held.set)
    finally:
        held.set()
        wait_for(lambda: remote.far_request(DISPATCH_ID) is None, 10, what="the held far call to end")


def _answer(outcome):
    return {"jsonrpc": "2.0", "id": f"peer-cancel-{DISPATCH_ID}", "result": {"outcome": outcome, "dispatch_id": DISPATCH_ID}}


def test_a_cancel_of_a_far_request_dials_once_and_returns_the_peers_answer(far_request):
    """Killing mutation: ``local.request_cancel`` checks the queue before ``far_request`` -> the request is not
    in the queue, so it answers ``already_finished``, nothing is dialled, and the turn on B runs on."""

    connection = _FakeConnection([_answer("stopping")])
    far_request.answers.append(connection)

    answer = local.request_cancel(DISPATCH_ID, reason="operator_stop")

    assert answer["outcome"] == "stopping"
    assert far_request.dials == ["install-b", "install-b"]  # the request's own call, then the one cancel
    assert connection.sent == [{
        "jsonrpc": "2.0", "id": f"peer-cancel-{DISPATCH_ID}", "method": "peer.agent_chat.cancel",
        "params": {"dispatch_id": DISPATCH_ID, "reason": "operator_stop"},
    }]
    assert connection.closed


def test_an_unreachable_peer_is_peer_unreachable_after_one_dial(far_request):
    answer = local.request_cancel(DISPATCH_ID, reason="operator_stop")

    assert answer["outcome"] == remote.REMOTE_UNREACHABLE_REASON
    assert far_request.dials == ["install-b", "install-b"]
    assert remote.far_request(DISPATCH_ID) is not None, "an unanswered cancel must not forget the request"


def test_an_install_without_the_verb_is_a_typed_refusal(far_request):
    far_request.answers.append(_FakeConnection([{
        "jsonrpc": "2.0", "id": f"peer-cancel-{DISPATCH_ID}",
        "error": {"code": -32601, "message": "method not found", "data": {"reason": "method_not_found"}},
    }]))

    answer = local.request_cancel(DISPATCH_ID)

    assert (answer["outcome"], answer["detail"]) == ("peer_refused", "method_not_found")


def test_a_request_whose_call_has_ended_is_already_finished_and_nothing_is_dialled(far_request):
    """The call's end is the request's end: its reply is (or was) sent as usual, so a late cancel asks nobody."""

    far_request.end_the_call()
    wait_for(lambda: remote.far_request(DISPATCH_ID) is None, 10, what="the far call to end")

    answer = local.request_cancel(DISPATCH_ID)

    assert answer == {"dispatch_id": DISPATCH_ID, "outcome": "already_finished"}
    assert far_request.dials == ["install-b"]


def test_another_senders_cancel_of_a_far_request_is_refused_and_dials_nothing(far_request):
    """SECURITY: ``agent_chat_dispatches(cancel=...)`` stops the CALLER's requests only. A far request is the
    sender's by the root it was sent from; another agent that learned its id is refused, and nobody is asked."""

    import json

    from tools.agent_chat_tool import agent_chat_dispatches

    # MUTATION: drop the sender_root comparison for far requests in ``detached._cancel_own_dispatch`` and this
    # reddens (the other agent's cancel dials the install).
    other = "persona_chat_personainst_other_bbbbbbbbbbbb"
    refused = json.loads(agent_chat_dispatches(cancel=DISPATCH_ID, requested_by_session=other))

    assert (refused["ok"], refused["error_kind"]) == (False, "dispatch_not_yours")
    assert far_request.dials == ["install-b"], "another agent's cancel reached the far install"
    # Positive control: the request's own sender is not refused.
    connection = _FakeConnection([_answer("stopping")])
    far_request.answers.append(connection)
    stopped = json.loads(agent_chat_dispatches(cancel=DISPATCH_ID, requested_by_session=SENDER_ROOT))
    assert (stopped["ok"], stopped["outcome"]) == (True, "stopping")

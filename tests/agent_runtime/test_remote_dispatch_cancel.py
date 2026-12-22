"""D1.07 S2 -- the sender's leg: a Stop on a cross-install request asks the install running it.

The far install is a fake connection, as in ``test_remote_dispatch_leg``: a cancel is noted on the request, and the
serve's next pass asks that install once. The request's reply is still what the far turn's own frames report, so a turn
stopped with partial output keeps it (owner ruling D1.07 b). The owner side is ``test_peer_agent_chat_cancel``.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.running_work.dispatch.agent_chat_dispatch import local, remote
from agent_runtime.vocabulary import install_peer_dialler
from tests.agent_runtime.asking_agent import asker, recorded_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_remote_dispatch_leg import _FakeConnection, _address, _pair, runtime_root  # noqa: F401
from tools.registry import registry


@pytest.fixture
def far(runtime_root, asker):  # noqa: F811
    """``(the request's id, the connections made)``: a request to a paired install, not sent yet. That install takes it
    and says nothing more; asked to stop it, it answers ``stopping``."""
    _pair(runtime_root, install_id="install-b", name="workstation")
    dialled = []

    class Far(_FakeConnection):
        def send(self, message):
            super().send(message)
            result = {"accepted": True, "request_id": "far-1", "settled": False, "answer": None}
            self._frames = [{"jsonrpc": "2.0", "id": message["id"], "result": result
                             if message["method"].endswith("execute") else {"outcome": "stopping"}}]

    def dial(root, install_id, *, timeout_seconds, **_):
        assert install_id == "install-b"
        dialled.append(Far([]))
        return dialled[-1], {"event": "hello_ok"}

    install_peer_dialler(dial)
    return asker.send(_address())["dispatch_id"], dialled


def _asked(dialled):
    return [message for connection in dialled for message in connection.sent]


def test_a_cancel_of_a_running_far_request_asks_its_install_once(far, asker):  # noqa: F811
    """MUTATION: ask nobody in ``on_owner._settle_far`` when a stop is noted -> the turn there runs on, red."""
    dispatch_id, dialled = far
    asker.hear()
    assert local.request_cancel(dispatch_id, reason="operator_stop")["outcome"] == "stopping"
    asker.hear()
    asker.hear()

    execute, cancel = _asked(dialled)
    assert execute["method"] == "peer.agent_chat.execute"
    assert cancel == {
        "jsonrpc": "2.0", "id": f"peer-cancel-{dispatch_id}", "method": "peer.agent_chat.cancel",
        "params": {"dispatch_id": dispatch_id, "reason": "operator_stop"},
    }
    assert dialled[-1].closed and asker.notes()  # its answer is still owed: the turn's own


def test_a_request_cancelled_before_it_was_sent_is_never_sent(far, asker):  # noqa: F811
    dispatch_id, dialled = far
    local.request_cancel(dispatch_id, reason="operator_stop")
    [told] = asker.hear()

    assert "Status: cancelled" in told["text"] and dialled == [] and asker.notes() == []
    assert local.request_cancel(dispatch_id) == {"dispatch_id": dispatch_id, "outcome": "already_finished"}


def test_another_senders_cancel_of_a_far_request_is_refused_and_asks_nobody(far, asker):  # noqa: F811
    """SECURITY: ``agent_chat_dispatches(cancel=...)`` stops the CALLER's requests only; another agent that learned the
    id is refused, and that install is not asked."""

    dispatch_id, dialled = far
    asker.hear()

    def cancel(root):
        return json.loads(registry.dispatch("agent_chat_dispatches", {"cancel": dispatch_id}, session_id=root))

    # MUTATION: drop the sender_root comparison in ``detached._cancel_own_dispatch`` and this reddens.
    refused = cancel("persona_chat_personainst_other_bbbbbbbbbbbb")
    asker.hear()
    assert (refused["ok"], refused["error_kind"]) == (False, "dispatch_not_yours")
    assert len(_asked(dialled)) == 1, "another agent's cancel reached the far install"
    assert cancel(asker.root)["outcome"] == "stopping"  # positive control: its own sender is not refused


def test_an_install_that_cannot_be_reached_or_does_not_know_the_verb_is_said(runtime_root):  # noqa: F811
    far = {"dispatch_id": "dispatch-1", "remote_install_id": "install-b"}

    def away(*_a, **_k):
        raise ConnectionError("no endpoint answered")

    install_peer_dialler(away)
    assert remote.request_remote_cancel(far, reason="x")["outcome"] == remote.REMOTE_UNREACHABLE_REASON
    install_peer_dialler(lambda *_a, **_k: (_FakeConnection([{
        "jsonrpc": "2.0", "id": "peer-cancel-dispatch-1",
        "error": {"code": -32601, "message": "method not found", "data": {"reason": "method_not_found"}},
    }]), {"event": "hello_ok"}))
    answer = remote.request_remote_cancel(far, reason="x")
    assert (answer["outcome"], answer["detail"]) == ("peer_refused", "method_not_found")

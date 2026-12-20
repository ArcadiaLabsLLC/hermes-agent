"""Send a request the way a sending turn does and read its reply the way the sender's chat gets it.

A request is a queued send on the target's chat root; the serve's own ``on_settle`` queues ONE reply on the
sender's root. :func:`a_lane_that_takes_the_answer_back` runs the queued request in the call, so a test reads what
the target's turn was given as soon as the send returns; :func:`delivered` takes the replies off the sender's root.
"""

from __future__ import annotations

from agent_runtime.chat_turn.engine import chat_root_send_queue as send_queue
from agent_runtime.running_work.dispatch.agent_chat_dispatch import local
from agent_runtime.running_work.dispatch.relay_policy import parse_delivery_requested_by
from tests.agent_runtime.dispatch_turn_stub import (
    replies_on,
    request_policy,
    run_queue,
    the_sender_is,
)


def a_lane_that_takes_the_answer_back(monkeypatch, sender_root: str, sender: tuple[str, str]):
    """A send's admission holds for one test (*sender_root* is owned by *sender*), and its queued request runs to
    its end in the call; the sender's reply stays queued on its root. A generator: ``yield from`` it in a fixture."""

    the_sender_is(monkeypatch, sender_root, sender)
    queue_request = local.queue_request

    def queued_and_run(**kwargs):
        entry = queue_request(**kwargs)
        run_queue(request_policy(idle=lambda root: root != sender_root))
        return entry

    monkeypatch.setattr(local, "queue_request", queued_and_run)
    yield


def delivered(sender_root: str) -> list[dict]:
    """The replies queued on *sender_root*, taken off it: ``{dispatch_id, root_session_id, message, state, target_session_id}``."""

    taken = []
    for entry in replies_on(sender_root):
        origin = parse_delivery_requested_by(entry.args.get("requested_by"))
        taken.append({"dispatch_id": origin.dispatch_id, "root_session_id": entry.root_session_id,
                      "message": entry.args["message"], "state": origin.state,
                      "target_session_id": origin.target_session_id})
        send_queue.remove(entry.root_session_id, entry.client_message_id)
    return taken

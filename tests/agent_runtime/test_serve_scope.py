"""One serve's scope (``agent_runtime.vocabulary.serve_scope``), read the way a feature reads it: inside a serve.

Row ``RT-END-ONE-SERVE-SCOPE-IS-BUILT-AT-START-AND-BOUND-TO-EVERY-REQUEST`` (owner 2026-12-20, option B). Two
serves in one process each hand their requests and their threads their own scope; inside one serve every
request and thread reads the same owner, made once; a stopped serve closes its owners; outside a serve there is
no owner at all.
"""

from __future__ import annotations

import io
import json
import threading

from agent_runtime.serve_process import serve_loop
from agent_runtime.vocabulary import current_serve_scope, owner_of

SHUTDOWN = json.dumps({"op": "shutdown"}) + "\n"


class _Owner:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _request(rid: str, argv: list[str]) -> str:
    return json.dumps({"id": rid, "argv": argv}) + "\n"


def _serve_and_read() -> tuple[list[tuple], object]:
    """One serve: two argv requests on its pool and its boot-started thread each read the scope and the owner."""

    requests: list[tuple] = []
    on_thread: list = []
    reconciled = threading.Event()

    def dispatch(argv):
        requests.append((current_serve_scope(), owner_of(_Owner)))
        return 0

    def reconcile():
        on_thread.append(current_serve_scope())
        reconciled.set()

    frames = [_request("r1", ["harness", "scope-one"]), _request("r2", ["harness", "scope-two"]), SHUTDOWN]
    assert serve_loop(iter(frames), io.StringIO(), dispatch=dispatch, default_model_reconcile=reconcile) == 0
    assert reconciled.wait(10)
    return requests, on_thread[0]


def test_two_serves_in_one_process_each_keep_their_own_scope():
    """Mutations: ``ServeSession.run`` unbound (the thread reads none), ``start_serve_thread`` not binding, the
    pool's jobs unbound (the requests read none), ``ServeScope.owner`` making a fresh owner per read, one scope
    shared by every serve."""

    (first, first_thread), (second, second_thread) = _serve_and_read(), _serve_and_read()
    (scope_a, owner_a), (scope_a_again, owner_a_again) = first
    (scope_b, owner_b), _ = second

    assert scope_a is not None and scope_a is scope_a_again is first_thread
    assert owner_a is owner_a_again
    assert scope_b is not None and scope_b is second_thread
    assert scope_b is not scope_a and owner_b is not owner_a
    assert scope_a.closed and owner_a.closed and owner_b.closed
    assert owner_of(_Owner) is None  # outside a serve: no owner


def _serve_hearing(write_type: str) -> list[str]:
    """One serve: its first request adds a listener to its store bus, its second announces a store change."""

    from agent_runtime.store import add_store_event_listener, announce_store_change

    heard: list[str] = []
    added = threading.Event()

    def dispatch(argv):
        if argv[-1] == "listen":
            assert add_store_event_listener(lambda event_type, _payload: heard.append(event_type))
            added.set()
        else:
            assert added.wait(10)
            announce_store_change(write_type)
        return 0

    frames = [_request("r1", ["harness", "listen"]), _request("r2", ["harness", "write"]), SHUTDOWN]
    assert serve_loop(iter(frames), io.StringIO(), dispatch=dispatch) == 0
    return heard


def test_two_serves_in_one_process_each_hear_only_their_own_store_writes():
    """KILLING MUTATION (seen red 2026-12-20, w1220ze-hmservescope): ``store.owner.store_owner`` answering one
    owner for the whole process -> the first serve's listener also hears the second serve's write."""

    from agent_runtime.store import add_store_event_listener, announce_store_change

    first = _serve_hearing("workspace.first")
    second = _serve_hearing("workspace.second")
    assert first == ["workspace.first"]  # the second serve's write never reached the first serve's listener
    assert second == ["workspace.second"]
    assert add_store_event_listener(lambda *_: None) is False  # outside a serve nothing is kept
    announce_store_change("workspace.nobody")  # and nothing hears it

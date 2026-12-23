"""Drain and work admission must have one ordering on every native lane."""
from concurrent.futures import Future
import threading
from types import SimpleNamespace

import pytest

from agent_runtime.serve_methods import handle_request, RpcContext
from agent_runtime.vocabulary import STDIO_OWNER
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_client import WORK, _answered, _wait, start_owner  # noqa: F401 (the fixture)
from tests.agent_runtime.test_serve_idle_drain import _replying, _restart, owner, request, rig  # noqa: F401 (fixtures)
from tests.agent_runtime.test_discussion_runtime import engine
from tests.agent_runtime.test_native_discussion_room import spec


@pytest.mark.parametrize("drain", [True, False])
def test_a_request_cannot_cross_an_accepted_drain(rig, monkeypatch, drain):  # noqa: F811
    """MUTATION: drop the ``drain_state`` check in ``_submit_request`` -> the request runs, red."""
    session, frames = rig
    ready, release = threading.Event(), threading.Event()
    submitted = []
    session.inflight_futures = {}
    session.pool = SimpleNamespace(submit=lambda *args, **_label: submitted.append(args) or Future())

    def owner_of(_connection):
        ready.set()
        assert release.wait(5)
        return "stdio"

    monkeypatch.setattr(session, "_owner_of", owner_of)
    worker = threading.Thread(target=session._dispatch_argv_request, args=(
        {"id": "work", "argv": ["harness", "status"]}, SimpleNamespace(emit=frames.append), None))
    worker.start()
    try:
        assert ready.wait(5)
        if drain:
            assert request(rig)["event"] == "draining"
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert len(submitted) == len(session.inflight) == (0 if drain else 1)
    assert any(frame.get("event") == "exit" and frame.get("draining") for frame in frames) is drain


@pytest.mark.timeout(180)
def test_a_restart_and_an_update_wait_for_a_running_reply_and_none_starts_after(rig, start_owner, persona_turns, monkeypatch):  # noqa: F811
    """A real owner in a process of its own. MUTATIONS: ``read_owner_hold`` answering an idle hold -> both drains go
    through under the reply, red; ``stop_session_owner`` skipping its ``busy`` check -> it is not ``replying``, red;
    ``_op_stop_session_owner`` letting go of ``no_new_owner`` once answered -> the next message is taken, red."""
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.serve.lifecycle import owner_change
    from gateway.owner_identity import host_owner_subject
    from hermes_cli.gateway_client import GatewayUnavailableError
    from tests._downstream.load_wait import wait_for
    from tests.agent_runtime.persona_instance_mint import mint_instance

    session, frames = rig
    held, model, persona = persona_turns
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    process = owner_change._process  # the test's owner is started by hand; Eternia's own say they end by themselves
    monkeypatch.setattr(owner_change, "_process", lambda pid: ([*process(pid)[0], "--idle-exit"], *process(pid)[1:]))
    client, home = AuthorityClient(), held.home
    start_owner()
    chat = _answered(lambda: client.create_chat(home, mint_instance(persona).id, title="Neko", request_id="c"))

    def submit(name):
        return client.submit(home, chat, name, subject=host_owner_subject(), submission_id=name, turn_author=WORK)

    def stop():
        frames.clear()
        session._handle_message({"op": "stop_session_owner", "id": "s"}, SimpleNamespace(emit=frames.append))
        return wait_for(lambda: frames and frames[-1], 60)["state"]

    release = threading.Event()
    model.script = [{"held": release, "text": "the whole reply"}]
    running = _answered(lambda: submit("one"))
    wait_for(lambda: model.requests, 30)
    assert request(rig)["held_by"] == _restart(rig)["held_by"] == "chat_turn"
    assert stop() == "replying" and session.drain_state is None
    release.set()
    assert _wait(client, home, chat, running["admission_id"], "terminal")["outcome"] == "completed"

    session.drain_finished = threading.Event()
    assert wait_for(lambda: stop() == "gone", 60)
    with pytest.raises(GatewayUnavailableError):
        submit("two")
    assert request(rig)["event"] == "draining" and len(model.requests) == 1
    session.drain_finished.set()


@pytest.mark.parametrize("busy", [False, True])
def test_discussion_rpc_cannot_start_after_idle_drain_and_failed_claim_leaves_it_open(
    rig, engine, owner, busy,  # noqa: F811
):
    session, _ = rig
    service, context = engine
    session.discussion_owner = service
    if busy:  # a running reply refuses the claim before the discussion fence closes anything
        owner.work = _replying()
    assert request(rig)["event"] == ("drain_deferred" if busy else "draining")
    assert service.accepting is busy
    result = handle_request({"jsonrpc": "2.0", "id": 1,
        "method": "runtime.discussion.run.start_room", "params": {
            "workspace_id": "ws", "spec": spec().to_dict(),
            "idempotency_key": "new-room", "topic": "Review",
            # A room is its owner account's record; the operator naming no account starts none (caeb8e9d94).
            "client_scope": "a" * 64,
        }}, RpcContext(caller=STDIO_OWNER, discussions=lambda: session.discussion_owner))
    if busy:
        assert result["result"]["run"]["phase"] == "initializing"
    else:
        assert result["error"]["data"]["reason"] == "runtime_stopping"
        assert not service.runs.owned() and not context.calls

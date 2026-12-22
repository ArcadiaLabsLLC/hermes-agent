"""Automatic restart is admitted by the same owners that admit work."""
import io
import threading
from types import SimpleNamespace

import pytest

from agent_runtime.serve_process.handle_message import MessageHandling
from agent_runtime.serve_process.manifest import ops_manifest
from agent_runtime.serve_process.session import ServeSession
from tests.agent_runtime.test_discussion_runtime import engine, begin, command, settled, wait_until

__all__ = ["engine"]  # Export the imported pytest fixture for this module's tests.


@pytest.fixture
def rig(tmp_path):
    frames = []
    session = ServeSession(io.StringIO(), io.StringIO())
    session.inflight_lock, session.inflight = threading.RLock(), {}
    session.drain_state = None
    session.discussion_owner = None
    session.frames = SimpleNamespace(emit=frames.append)
    session.liveness_stop = threading.Event()
    session.socket_lock = session.socket_server = session.gateway_listener = None
    session.boot_id = "boot"
    session._broadcast_lanes = lambda frame: None
    session._drain_monitor = lambda state: None
    yield session, frames


def request(rig, *, connection=None):
    session, frames = rig
    MessageHandling._handle_message(
        session, {"op": "drain_if_idle", "id": "maintenance", "force": True},
        SimpleNamespace(emit=frames.append), connection=connection,
    )
    return frames[-1]


def _argv(*, chat=False, long_run=False):
    return SimpleNamespace(is_chat_turn=chat, is_long_run=long_run)


@pytest.mark.parametrize(("item", "held_by"), [
    (_argv(chat=True), "chat_turn"),
    (_argv(long_run=True), "long_run"),
])
def test_a_running_turn_or_long_run_refuses_with_its_typed_hold(rig, item, held_by):
    session, _ = rig
    session.inflight["turn"] = item
    session.inflight["read"] = _argv()
    refusal = request(rig)
    assert (refusal["reason"], refusal["held_by"]) == ("busy", held_by)
    assert session.drain_state is None


def test_startup_requests_never_defer_the_drain(rig):
    # The request that triggered the launcher's attach, a read, a prewarm: all
    # finish inside the drain, so none of them may refuse it (2026-10-08).
    # MUTATION: count any request that is not a chat turn or long run as busy and this reddens.
    session, _ = rig
    session.inflight["status"] = _argv()
    session.inflight["console"] = _argv()
    reply = request(rig)
    assert reply["event"] == "draining" and reply["request_ids"] == ["console", "status"]
    assert session.drain_state is not None


def test_open_discussion_blocks_maintenance_between_rounds(rig, engine):
    session, _ = rig
    session.discussion_owner = engine[0]
    begin(engine[0])
    assert (request(rig)["reason"], request(rig)["held_by"]) == ("busy", "discussion")
    assert session.drain_state is None
    assert session._busy_frame()["work"] == 1


def test_paused_native_discussion_allows_update_only_after_every_owner_settles(rig, engine, monkeypatch):
    session, _ = rig
    service = engine[0]
    session.discussion_owner = service
    run = begin(service)
    wait_until(lambda: settled(service, run))
    command(service, run, "stop")
    wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "paused")
    assert service.pending_count() == 0
    # Each hold must work alone, including during crash recovery of a paused room.
    with monkeypatch.context() as m:
        m.setattr(service.runs, "pending", lambda *_: [{"command_key": "queued"}])
        assert request(rig)["held_by"] == "discussion"
    with monkeypatch.context() as m:
        m.setattr(service.state, "unresolved", lambda *_: True)
        assert request(rig)["held_by"] == "discussion"
    assert request(rig)["event"] == "draining"
    assert not service.accepting and session.drain_state is not None


def test_unreadable_owner_is_not_idle(rig):
    session, _ = rig
    def unreadable():
        raise OSError("unavailable")
    session.discussion_owner = SimpleNamespace(idle_drain=unreadable, pending_count=unreadable)
    refusal = request(rig)
    assert (refusal["reason"], refusal["held_by"]) == ("unavailable", "unreadable")
    assert session.drain_state is None
    assert session._busy_frame()["work"] == 1


def test_gateway_never_advertises_or_accepts_local_maintenance(rig):
    assert "drain_if_idle" in ops_manifest(transport="socket")["ops"]
    assert "drain_if_idle" not in ops_manifest(transport="gateway")["ops"]
    assert request(rig, connection=SimpleNamespace(transport="gateway"))["error"] == "op_not_available_on_gateway"
    assert rig[0].drain_state is None


def test_a_cron_job_running_in_this_process_holds_the_idle_drain(rig, tmp_path, monkeypatch):
    # RL-20 x cron (audit D4): a manual `cronjob_manage run` finishes on the
    # scheduler's pool after its turn ends; a pull then must not kill it.
    # MUTATION: drop the `_cron_job_hold` call and the first request drains.
    from cron import scheduler

    session, _ = rig
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    marker = object()
    assert scheduler.try_register_running_job("brief", owner=marker)
    try:
        refusal = request(rig)
        assert (refusal["reason"], refusal["held_by"]) == ("busy", "cron_job")
        assert session.drain_state is None
    finally:
        scheduler.release_running_job("brief", owner=marker)
    assert request(rig)["event"] == "draining"


def test_unreadable_cron_registry_is_not_idle(rig, monkeypatch):
    from cron import scheduler

    session, _ = rig
    def unreadable():
        raise RuntimeError("registry")
    monkeypatch.setattr(scheduler, "get_running_job_ids", unreadable)
    assert request(rig)["held_by"] == "unreadable"
    assert session.drain_state is None


def test_a_scheduled_turn_on_the_send_queue_holds_the_idle_drain(rig):
    # RT-SCHEDULE-TURN-RUNNING-WORK: a scheduler fire runs on the queued-send runner, outside every
    # turn table, so only its send-queue entry says it exists.
    # MUTATION: drop `_queued_turn_hold()` from `claim_idle_drain` and the first request drains.
    from agent_runtime.chat_turn import chat_root_send_queue as send_queue

    session, _ = rig
    origin = {send_queue.SCHEDULE_ORIGIN_KEY: "standup", "owner": None}
    send_queue.enqueue("root-sched", "schedule-standup", {send_queue.ORIGIN_ARG: origin, "message": "go"})
    refusal = request(rig)
    assert (refusal["reason"], refusal["held_by"]) == ("busy", "scheduled_turn")
    assert session.drain_state is None
    send_queue.remove("root-sched", "schedule-standup")
    assert request(rig)["event"] == "draining"


def test_a_messaging_turn_on_the_send_queue_holds_the_idle_drain(rig):
    # p10-messaging: a platform message is a queued send on the bound instance's root, run by the
    # queued-send runner outside every turn table; a stale-code restart must not drain under it.
    # MUTATION: drop the MESSAGING_ORIGIN_KEY row from `_QUEUED_TURN_HOLDS` and the first request drains.
    from agent_runtime.chat_turn import chat_root_send_queue as send_queue

    session, _ = rig
    origin = {"kind": "messaging", send_queue.MESSAGING_ORIGIN_KEY: {"platform": "telegram", "chat_id": "-1001"}}
    send_queue.enqueue("root-tg", "msg-telegram-1000", {send_queue.ORIGIN_ARG: origin, "message": "hi"})
    refusal = request(rig)
    assert (refusal["reason"], refusal["held_by"]) == ("busy", "messaging_turn")
    assert session.drain_state is None
    send_queue.remove("root-tg", "msg-telegram-1000")
    assert request(rig)["event"] == "draining"


@pytest.fixture
def owner(monkeypatch):
    """The session owner as the serve reads it: set ``owner.work`` to what it answers."""
    from agent_runtime import store
    from agent_runtime.store.session_owner import OwnerWork

    said = SimpleNamespace(work=OwnerWork())
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr(store, "owner_work", lambda root=None: said.work)
    return said


def _replying():
    from pathlib import Path

    from agent_runtime.store.session_owner import OwnerChat, OwnerWork

    return OwnerWork((OwnerChat("neko", Path("/x"), "chat"),))


def _restart(rig):
    session, frames = rig
    MessageHandling._handle_message(
        session, {"op": "drain_for_restart", "boot_id": "boot", "force": True}, SimpleNamespace(emit=frames.append))
    return frames[-1]


def test_a_reply_on_the_session_owner_refuses_both_drains(rig, owner):
    # MUTATION: leave the owner out of claim_restart_drain or idle_hold and one of the two drains.
    owner.work = _replying()
    assert request(rig)["held_by"] == _restart(rig)["held_by"] == "chat_turn"
    owner.work = owner.work._replace(chats=())
    assert request(rig)["event"] == "draining"


def test_a_silent_session_owner_holds_a_restart_for_a_minute_only(rig, owner, monkeypatch):
    from agent_runtime.serve.lifecycle import serve_idle
    from agent_runtime.serve_process import drain_ops

    session, _ = rig
    ended, now = [], [1000.0]
    monkeypatch.setattr(serve_idle, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(drain_ops, "stop_session_owner", lambda root, **how: ended.append(how))
    owner.work = owner.work._replace(answered=False)
    refused = _restart(rig)
    assert (refused["held_by"], refused["session_owner"]) == ("chat_turn", "silent")
    now[0] += 61
    # Maintenance nobody asked for still waits; the person's restart goes through and says what it may cost.
    assert request(rig)["held_by"] == "chat_turn" and session.drain_state is None and not ended
    draining = _restart(rig)
    assert draining["event"] == "draining" and draining["reply_may_be_cut_off"] is True
    assert ended == [{"force": True}]


def test_a_reply_on_the_session_owner_keeps_the_busy_light_on(rig, owner):
    session, frames = rig
    session.liveness_pump_interval_seconds, session.pool_size = 0.01, 1
    owner.work = _replying()
    pump = threading.Thread(target=session._liveness_pump)
    pump.start()
    try:
        assert wait_until(lambda: frames and frames[-1]["held_by"] == "chat_turn")
        owner.work = owner.work._replace(chats=())
        assert wait_until(lambda: frames[-1]["held_by"] is None)
    finally:
        session.liveness_stop.set()
        pump.join(5)


def test_no_owner_starts_between_the_stop_and_the_drain(rig, tmp_path, monkeypatch):
    from agent_runtime.serve.lifecycle.owner_change import OwnerStop
    from agent_runtime.serve_process import drain_ops
    from hermes_cli.gateway_runtime import _update_fenced

    session, frames = rig
    session.drain_finished = threading.Event()
    monkeypatch.setattr(drain_ops, "_owner_root", lambda: tmp_path)
    answers = [OwnerStop("replying", 1, 2), OwnerStop("gone", 1)]
    asked = []
    monkeypatch.setattr(drain_ops, "stop_session_owner", lambda root, **how: asked.append(how) or answers.pop(0))
    monkeypatch.setattr("agent_runtime.serve.lifecycle.owner_change._other_roots", lambda root: [])

    def stop(**fields):
        frames.clear()
        MessageHandling._handle_message(
            session, {"op": "stop_session_owner", "id": "s", **fields}, SimpleNamespace(emit=frames.append))
        assert wait_until(lambda: frames)
        return frames[-1]

    assert stop(every_account=True) == {"event": "session_owner_stop", "id": "s", "state": "replying", "chats": 1,
                                        "other_accounts_chats": 2, "reason": None}
    assert wait_until(lambda: not _update_fenced({tmp_path}))  # left alone: chats go on starting it as before
    assert stop(force=True)["state"] == "gone"
    assert _update_fenced({tmp_path})
    session.drain_finished.set()
    assert wait_until(lambda: not _update_fenced({tmp_path}))
    assert asked == [{"force": False, "every_account": True}, {"force": True, "every_account": False}]


def test_only_this_computers_console_may_stop_the_session_owner():
    # MUTATION: take stop_session_owner out of OPS_GATEWAY_DENIED and a paired device is offered it.
    assert "stop_session_owner" in ops_manifest(transport="socket")["ops"]
    assert "stop_session_owner" not in ops_manifest(transport="gateway")["ops"]

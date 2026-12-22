"""Native room execution with real SQLite/session/journal state and deterministic turns.

The provider boundary is injected; room policy, workers, attempts, recovery,
leases, definitions and commands are the production implementations.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from agent_runtime.chats import is_auxiliary_chat, persona_chat_root_lease
from agent_runtime.discussions import NativeContext
from agent_runtime.discussions import DiscussionError
from agent_runtime.discussions import DiscussionService
from agent_runtime.discussions import DefinitionError, ParticipantRef
from tests.agent_runtime.discussion_principal import call as execute
from agent_runtime.chat_turn import transition_mission_chat_turn, MissionChatTurnPersistOutcome
from gateway import hosted_rooms
from agent_runtime.install_roots import get_hermes_head_home
from agent_runtime.serve import DISCUSSION_SUBSCRIPTIONS
from tests.agent_runtime.test_discussion_definition_store import access, write_definition
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_discussion_definitions import table_value

pytestmark = pytest.mark.timeout(180)


class ExecutionContext(NativeContext):
    def __init__(self, tmp_path):
        self.calls = []
        self.hold = threading.Event()
        self.entered = threading.Event()
        self.lose_callback = False
        self.clarify = False
        self.failure = False
        self.missing = set()
        self.profile = "shared"
        super().__init__(tmp_path / "runtime", tmp_path / "home", "install_A", invoke=self.model)

    def authorized_workspaces(self, owner, *, intent=None, workspace_id=None):
        return {key: self.workspace(key) for key in ([workspace_id] if workspace_id else ["ws"])}

    def workspace_current(self, reviewed, *, write):
        return reviewed == self.workspace(reviewed.id) and not (write and reviewed.archived)

    def workspace(self, workspace_id):
        if workspace_id != "ws":
            raise DiscussionError("workspace_not_found")
        return SimpleNamespace(id="ws", name="Workspace", archived=False, realm_id=None, created_at=1)

    def resolve(self, ref, workspace_id, *, require_placement=True, require_ready=True, visible=None):
        self.workspace(workspace_id)
        if ref.instance_id in self.missing:
            raise DiscussionError("instance_retired")
        if ref.install_id != self.install_id:
            raise DiscussionError("remote_members_not_supported")
        return {**ref.to_dict(), "persona_id": "shared_persona", "profile": self.profile, "display_name": "Same name"}

    def roster(self, workspace_id, *, purpose, claimed, visible):
        return [{**self.resolve(ParticipantRef("install_A", f"personainst_{i}"), workspace_id), "available": True,
                 "reason": None, "profile_ready": True, "seat": None, "role": None} for i in range(12)]

    def model(self, args):
        assert is_auxiliary_chat(args.persona_instance_id, args.session_id)
        assert get_hermes_head_home().resolve() == self.home
        self.calls.append(args)
        self.entered.set()
        if self.hold.is_set():
            from agent.interrupt_scope import track_in_interrupt_scope
            scope = SimpleNamespace(reason=None)
            def interrupted(message=None):
                scope.reason = message or "stopped"
            agent = SimpleNamespace(interrupt=interrupted)
            with track_in_interrupt_scope(agent):
                while self.hold.is_set() and scope.reason is None:
                    time.sleep(.01)
        else:
            scope = None
        with persona_chat_root_lease(args.session_id):  # a real turn holds it for its whole run
            metadata = {"root_chat_session_id": args.session_id}
            assert transition_mission_chat_turn(session_id=args.session_id, client_message_id=args.client_message_id,
                turn_id=args.client_message_id, state="executing", metadata=metadata) == MissionChatTurnPersistOutcome.PERSISTED
            if self.failure or (scope is not None and scope.reason):
                if scope is not None and scope.reason:
                    transition_mission_chat_turn(session_id=args.session_id, client_message_id=args.client_message_id,
                        turn_id=args.client_message_id, state="interrupted", metadata=metadata)
                return 1
            first = sum(call.session_id == args.session_id for call in self.calls) == 1
            question = {"question": "Which option?", "choices": ["A", "B"]} if self.clarify and first else None
            metadata.update(native_committed=True, stored_reply="Need your choice" if question else "A considered reply.",
                            auxiliary_result={"clarify": question})
            assert transition_mission_chat_turn(session_id=args.session_id, client_message_id=args.client_message_id,
                turn_id=args.client_message_id, state="projected", metadata=metadata) == MissionChatTurnPersistOutcome.PERSISTED
            if self.lose_callback:
                raise RuntimeError("transport vanished after native commit")
            args.payload_sink({"ok": True, "reply": metadata["stored_reply"]})
            return 0


# One engine per test, on purpose (lane SUITE2, 2026-09-24): this is an
# in-process DiscussionService over a per-test SQLite runtime, not a serve,
# and every test writes tables, runs and claims into it; its cost is the
# twelve-instance test's own work, not a boot.
#: The room-driver lease every in-process DiscussionService in these tests runs
#: with. A successor service adopts a room whose owner left a task running only
#: when this lease expires, so the production 30 s was paid in full by every
#: restart test (lane h2-sleep: 58 s of one file's 67). The driver renews only
#: between room cycles, so the lease must outlive the longest cycle: 1.5-2.7 s
#: with the doubled workers here on a quiet box (2026-10-18), hence 10 s.
TEST_LEASE_TTL = 10.0

#: Real native workers block a room cycle for 6.5 s on a quiet box, and at 5 s
#: the lease lapsed mid-turn and the turn never settled
#: (`test_real_group_compare_discuss_target_and_reopen`), so they keep production's.
NATIVE_LEASE_TTL = 30.0


def room_timings(active_poll: float = .02, *, lease_ttl: float = TEST_LEASE_TTL) -> dict[str, float]:
    """The one knob for a test DiscussionService's poll interval and lease."""
    return {"active_poll_interval": active_poll, "lease_ttl": lease_ttl}


@pytest.fixture
def engine(tmp_path):
    context = ExecutionContext(tmp_path)
    service = DiscussionService(context, feed=DISCUSSION_SUBSCRIPTIONS, **room_timings())
    service.start()
    yield service, context
    context.hold.clear()
    service.close()


def wait_until(predicate, timeout=45):
    """The discussion suites' wait: the fork's one load-scaled wait (FH-FORK-TIMING-TESTS-ON-THE-WAIT;
    RT-FLAKE-DISCUSSION-RUNTIME-CLARIFICATION-UNDER-LOAD and its siblings timed out here under load)."""
    return wait_for(predicate, timeout, interval=.02, what="the discussion condition")


def begin(service, count=2, key="start", table="table"):
    value = table_value(count)
    value["configuration"]["settings"]["allow_invitations"] = True
    saved = write_definition(service.definitions, 'table', 'save', 'ws', table, expect_revision=0, spec=value)
    return service.begin("ws", table, expect_revision=saved.revision, key=key, topic="Review the design", actor_id="operator", client_scope="a"*64)


def command(service, run, op, **body):
    view = service.view("ws", run["run_id"])
    return service.command("ws", run["run_id"], op, key=f"{op}-{view['run']['revision']}",
                           expect_revision=view["run"]["revision"], body=body, actor_id="operator")


def settled(service, run):
    view = service.view("ws", run["run_id"])
    return view if any(e["kind"] == "room.activity" for e in view["log"]["events"]) else None


# Twelve members' turns serialize on state.db: the linked SQLite (3.50.4) is in the
# WAL-reset-bug range, so the DB runs in DELETE mode and every member's open waits in
# ``sqlite_support._on_disk_journal_mode``'s PRAGMA (sampled 2026-10-10: ~31 of the
# test's thread-seconds). One settle took ~18 s alone and passed the 45 s default at
# 8 workers (v0.21.6 landing gate run 4), so this test's waits are bounded for that load.
_TWELVE_SETTLE_SECONDS = 150


@pytest.mark.slow_native
@pytest.mark.timeout(3 * _TWELVE_SETTLE_SECONDS + 60)
def test_twelve_same_profile_instances_run_distinct_sessions_and_end_retains_history(engine):
    service, ctx = engine
    run = begin(service, 12)
    view = wait_until(lambda: settled(service, run), _TWELVE_SETTLE_SECONDS)
    assert len(ctx.calls) == 12
    assert len({a.session_id for a in ctx.calls}) == 12
    assert len({a.persona_instance_id for a in ctx.calls}) == 12
    assert all(len(a.message.encode()) <= 12000 for a in ctx.calls)
    public = [e for e in view["log"]["events"] if e["kind"] == "message.member"]
    assert len(public) == 12
    assert len({e["payload"]["member_id"] for e in public}) == 12
    command(service, run, "end")
    wait_until(lambda: (v if (v := service.view("ws", run["run_id"]))["run"]["phase"] == "ended" else None), _TWELVE_SETTLE_SECONDS)
    hosted_rooms.prune_disbanded_rooms(service.store, placement=service.state.placement, now=time.time() + 365 * 86400)
    assert len([e for e in service.view("ws", run["run_id"])["log"]["events"] if e["kind"] == "message.member"]) == 12
    # End released both definition edit and embodied-instance claims.
    table = service.definitions.get(access('ws'), 'table', 'ws', 'table')
    updated = write_definition(service.definitions, 'table', 'save', 'ws', 'table', expect_revision=table.revision, spec=table.spec)
    second = service.begin("ws", "table", expect_revision=updated.revision, key="new-topic", topic="New topic", actor_id="operator", client_scope="a"*64)
    assert second["run_id"] != run["run_id"]
    wait_until(lambda: settled(service, second), _TWELVE_SETTLE_SECONDS)
    assert len(ctx.calls) == 24
    assert len({a.session_id for a in ctx.calls}) == 24


def test_a_room_view_reads_every_attempt_on_one_connection(engine, monkeypatch):
    # A view and an unresolved-check walk every task of the room; each task read its attempt and recovery
    # read it again, so a twelve-member view opened the attempt file 24 times, and run reads re-opened the
    # definition schema each op (FH-PREPUSH-TOUCHED-NAMED-HEAVY-OVER-BUDGET: the twelve-member test 37 -> 24 s).
    service, _ctx = engine
    run = begin(service, 3)
    wait_until(lambda: settled(service, run))
    # The room worker's own preparation reads the attempts too, and its last pass can still be running when the
    # room reads as settled (since v0.23.6 its store reads take long enough to straddle the count): stop it, so
    # only the view's and the check's own reads are counted.
    assert service.runtime.stop(timeout=5.0)
    # Native terminal callbacks run on a different executor. A callback may
    # still read its final receipt after the room scheduler sees settlement.
    # Drain those callbacks before installing the per-store connection spies.
    service.turns._pool.shutdown(wait=True)
    opens = {"attempts": 0, "definitions": 0}
    attempt_connect, definition_connect = service.attempts.connect, service.definitions._connect
    def counted(name, real):
        def connect():
            opens[name] += 1
            return real()
        return connect
    monkeypatch.setattr(service.attempts, "connect", counted("attempts", attempt_connect))
    monkeypatch.setattr(service.definitions, "_connect", counted("definitions", definition_connect))
    view = service.view("ws", run["run_id"])
    assert len(view["tasks"]) == 3 and all(t["attempt_stage"] == "terminal" for t in view["tasks"])
    assert opens == {"attempts": 1, "definitions": 0}
    assert service.state.unresolved(run["run_id"]) is False
    assert opens == {"attempts": 2, "definitions": 0}


def test_start_replay_and_busy_edit_are_transactional(engine):
    service, ctx = engine
    run = begin(service)
    replay = service.begin("ws", "table", expect_revision=1, key="start", topic="Review the design", actor_id="operator", client_scope="a"*64)
    assert replay["run_id"] == run["run_id"]
    with pytest.raises(DiscussionError, match="idempotency conflict"):
        service.begin("ws", "table", expect_revision=1, key="start", topic="DIFFERENT", actor_id="operator", client_scope="a"*64)
    with pytest.raises(DefinitionError, match="table_busy"):
        write_definition(service.definitions, 'table', 'save', 'ws', 'table', expect_revision=1, spec=table_value())
    with pytest.raises(DefinitionError, match="table_busy"):
        write_definition(service.definitions, 'table', 'delete', 'ws', 'table', expect_revision=1)
    wait_until(lambda: settled(service, run))
    assert len(ctx.calls) == 2


def test_two_tables_cannot_claim_one_embodied_instance(engine):
    service, _ctx = engine
    for name in ("left", "right"):
        write_definition(service.definitions, 'table', 'save', 'ws', name, expect_revision=0, spec=table_value())
    def submit(name):
        try:
            return service.begin("ws", name, expect_revision=1, key=name, topic="Go", actor_id="operator", client_scope="a"*64)["run_id"]
        except DiscussionError as exc:
            return exc.reason
    with ThreadPoolExecutor(2) as pool:
        result = list(pool.map(submit, ("left", "right")))
    assert result.count("instance_busy") == 1
    assert len(service.runs.owned()) == 1
    run = service.runs.owned()[0]
    wait_until(lambda: settled(service, run))


def test_lost_callback_after_commit_never_reexecutes_native_turn(engine):
    service, ctx = engine
    ctx.lose_callback = True
    run = begin(service)
    wait_until(lambda: settled(service, run))
    assert len(ctx.calls) == 2
    for _ in range(3):
        service.prepare(service.bindings()[0])
    assert len(ctx.calls) == 2
    assert all(t["status"] == "settled" for t in service.view("ws", run["run_id"])["tasks"])


def test_clarification_resumes_same_member_session_with_fresh_turn_identity(engine):
    service, ctx = engine
    ctx.clarify = True
    run = begin(service)
    question = wait_until(lambda: next((t for t in service.view("ws", run["run_id"])["tasks"] if t["question"]), None))
    first = ctx.calls[0]
    command(service, run, "answer", task_id=question["task_id"], generation=question["generation"], native_id=question["native_id"], answer="A")
    wait_until(lambda: len(ctx.calls) >= 2)
    assert ctx.calls[1].session_id == first.session_id
    assert ctx.calls[1].client_message_id != first.client_message_id
    assert ctx.calls[1].message == "A"
    other = wait_until(lambda: next((t for t in service.view("ws", run["run_id"])["tasks"] if t["question"] and t["task_id"] != question["task_id"]), None))
    command(service, run, "answer", task_id=other["task_id"], generation=other["generation"], native_id=other["native_id"], answer="B")
    view = wait_until(lambda: settled(service, run))
    assert len(ctx.calls) == 4
    assert all(t["status"] == "settled" for t in view["tasks"])


def test_waiting_question_pushes_without_a_room_journal_change(engine):

    service, context = engine
    context.clarify = True
    frames = []
    key = object()
    DISCUSSION_SUBSCRIPTIONS.register(key, frames.append, "ws")
    try:
        run = begin(service)
        view = wait_until(lambda: next((view for view in (service.view("ws", run["run_id"]),)
            if any(task["question"] for task in view["tasks"])), None), timeout=15)
        same_watermark = lambda frame: (frame["params"].get("run_id") == run["run_id"]
            and frame["params"]["latest_seq"] == view["log"]["latest_seq"])
        wait_until(lambda: sum(same_watermark(frame) for frame in frames) >= 2, timeout=15)
        frame = next(frame for frame in frames if same_watermark(frame))
        assert frame["method"] == "runtime.discussion.changed"
        assert set(frame["params"]) == {"workspace_id", "run_id", "revision", "phase", "latest_seq"}
        tasks = service.view("ws", run["run_id"])["tasks"]
        assert any(task["question"] and task["question"]["question"] == "Which option?" for task in tasks)
    finally:
        DISCUSSION_SUBSCRIPTIONS.release(key)


def test_missing_member_refuses_start_without_claims_or_model_calls(engine):
    service, ctx = engine
    ctx.missing.add("personainst_1")
    with pytest.raises(DiscussionError, match="instance retired"):
        begin(service)
    assert not service.runs.owned()
    assert not ctx.calls
    # Positive control: a retry with the same key works once admission is legal.
    ctx.missing.clear()
    run = service.begin("ws", "table", expect_revision=1, key="start", topic="Review the design", actor_id="operator", client_scope="a"*64)
    wait_until(lambda: settled(service, run))


def test_stop_is_exact_and_end_waits_for_turn_exit(engine):
    service, ctx = engine
    ctx.hold.set()
    run = begin(service)
    assert ctx.entered.wait(10)
    command(service, run, "end")
    ended = wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "ended")
    assert ended
    assert len(ctx.calls) == 1  # Unstarted second member never ran.
    assert not service.turns._live


def test_wire_shapes_validate_and_produce_real_authoring_response(engine):
    service, _ctx = engine
    record = execute(service, "table.save", {"client_scope": "a"*64, "idempotency_key": "save", "workspace_id": "ws", "table_id": "table", "expect_revision": 0, "spec": table_value()}, actor_id="operator")["record"]
    assert record["seat_plan"]["capacity"] == 2
    assert len(record["seat_plan"]["assignments"]) == 2
    for payload in ({"workspace_id": "ws", "caller": "admin"}, {"workspace_id": "ws", "limit": True}):
        with pytest.raises(DefinitionError):
            execute(service, "table.list", payload, actor_id="operator")
    assert execute(service, "capabilities", {}, actor_id="operator")["accepting"] is True


def test_the_lease_ttl_reaches_the_room_driver_and_production_keeps_thirty_seconds(tmp_path):
    """The test knob must be the lease the driver actually renews and waits out."""
    tuned = DiscussionService(ExecutionContext(tmp_path / "tuned"), **room_timings())
    default = DiscussionService(ExecutionContext(tmp_path / "default"))
    try:
        assert tuned.runtime.lease_ttl_seconds == TEST_LEASE_TTL
        assert default.runtime.lease_ttl_seconds == 30.0
    finally:
        tuned.close()
        default.close()


def test_room_settles_only_its_live_native_approval(engine):
    from approval.gate import resolve_gateway_approval
    from approval.gateway_wait import _await_gateway_decision
    from agent_runtime.chats.sessions.session_controls import _notify_root

    service, context = engine
    original = context.invoke
    answers = []
    first = iter((True,))
    session = []

    def model(args):
        if next(first, False):
            session.append(args.session_id)
            answer = _await_gateway_decision(
                args.session_id, lambda data: _notify_root(args.session_id, data),
                {"command": "fixture command", "description": "Confirm the fixture action"},
            )
            answers.append(answer["choice"])
        return original(args)

    context.invoke = model
    run = begin(service)
    run_id = run["run_id"]

    def pending():
        return next((task for task in service.view("ws", run_id)["tasks"] if task["question"]), None)

    try:
        task = wait_until(pending)
        request = task["question"]["request"]
        assert request["method"] == "approval" and request["params"]["command"] == "fixture command"
        response = {**{key: task[key] for key in ("task_id", "generation", "native_id")},
                    "workspace_id": "ws", "run_id": run_id, "expect_revision": run["revision"],
                    "client_scope": "a"*64, "idempotency_key": "room-approval", "request_id": request["id"], "result": {"choice": "deny"}}
        for patch, reason in (({"native_id": "wrong-turn"}, "stale_attempt"),
                              ({"request_id": "wrong-request"}, "approval_expired")):
            with pytest.raises(DiscussionError) as err:
                execute(service, "run.respond", {**response, **patch, "idempotency_key": reason,
                    "expect_revision": service.runs.get(run_id)["revision"]}, actor_id="operator")
            assert err.value.reason == reason
            assert pending()["question"]["request"]["id"] == request["id"]

        with pytest.raises(DiscussionError, match="stale revision"):
            execute(service, "run.respond", response, actor_id="operator")
        response["expect_revision"] = service.runs.get(run_id)["revision"]
        receipt = execute(service, "run.respond", response, actor_id="operator")["command_result"]
        assert receipt["state"] == "done" and receipt["operation"] == "respond"
        wait_until(lambda: settled(service, run))
        replay = execute(service, "run.respond", response, actor_id="operator")
        assert replay["command_result"]["state"] == "done"
        for actor, choice in (("another", "deny"), ("operator", "once")):
            with pytest.raises(DiscussionError, match="idempotency conflict"):
                execute(service, "run.respond", {**response, "result": {"choice": choice}}, actor_id=actor)
        assert answers == ["deny"]
        assert pending() is None
    finally:
        if session:
            resolve_gateway_approval(session[0], "deny")

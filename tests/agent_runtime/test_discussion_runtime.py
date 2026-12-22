"""Rooms over a real store with the session authority stood in for (``RoomAuthority``).

Room policy, workers, recovery, leases, definitions, commands and the members' turns' own client side
(``authority_members``) are the production implementations. The real authority: ``test_discussion_authority_members``.
"""
from __future__ import annotations

import asyncio
import itertools
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from agent_runtime.discussions import NativeContext
from agent_runtime.discussions import DiscussionError
from agent_runtime.discussions import DiscussionService
from agent_runtime.discussions import DefinitionError, ParticipantRef
from tests.agent_runtime.discussion_principal import call as execute
from gateway import hosted_rooms
from agent_runtime.serve import DISCUSSION_SUBSCRIPTIONS
from tests.agent_runtime.test_discussion_definition_store import access, write_definition
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_discussion_definitions import table_value

pytestmark = pytest.mark.timeout(180)


class _Turn:
    """One member turn: what ``ExecutionContext.invoke`` is handed, and answers with the reply's text."""

    def __init__(self, authority, chat, submission_id, text):
        self.authority, self.chat = authority, chat
        self.session_id, self.persona_instance_id = chat["session_id"], chat.get("agent")
        self.client_message_id, self.message = submission_id, text
        self.admission_id, self.generation = f"admission-{next(authority.ids)}", chat["execution_generation"]
        self.cancelled, self.answers = threading.Event(), queue.Queue()
        self.outcome, self.text, self.prompt, self.told = None, "", None, False

    def ask(self, kind, **shown):
        """Wait inside the turn for a person's answer; None when the turn is stopped first."""
        self.prompt = {"kind": kind, "prompt_id": f"prompt-{next(self.authority.ids)}",
                       "execution_generation": self.generation, **shown}
        self.authority.tell(self.session_id, kind + ".request", self.prompt)
        while not self.cancelled.is_set():
            try:
                return self.answers.get(timeout=.02)
            except queue.Empty:
                pass
        return None

    def app_function(self, method, params):
        self.authority.tell(self.session_id, "plugin.eternia-harness.app_function.request",
                            {"id": self.admission_id, "method": method, "params": params})
        return self.answers.get(timeout=60)

    def run(self):
        try:
            self.text = self.authority.context.invoke(self)
            self.outcome = "interrupted" if self.cancelled.is_set() else "completed"
        except Exception:
            self.outcome = "failed"
        self.prompt = None
        self.authority.tell(self.session_id, "message.complete", {})


class RoomAuthority:
    """The session authority as ``authority_members`` uses it (``AuthorityClient.converse``): chats and turns in memory,
    which outlive a room service as the authority's do. The same submission id is the same turn."""

    def __init__(self, context):
        self.context, self.ids, self.lock = context, itertools.count(1), threading.RLock()
        self.chats, self.turns, self.heard = {}, {}, []

    def converse(self, _home, verb, _subject=None, *, answers=False, timeout=None):
        events = queue.Queue()
        self.heard.append(events)

        async def rpc(method, **params):
            with self.lock:
                return getattr(self, "_" + method.removeprefix("plugin.eternia-harness.").replace(".", "_"))(
                    SimpleNamespace(**params, answers=answers))

        def heard():
            try:
                return events.get(timeout=.05)
            except queue.Empty:
                return None

        async def next_event(_seconds):
            return await asyncio.to_thread(heard)

        try:
            return asyncio.run(verb(rpc, next_event))
        finally:
            self.heard.remove(events)

    def tell(self, session_id, kind, payload):
        for events in list(self.heard):
            events.put({"type": kind, "session_id": session_id, "payload": payload})

    def _open(self, session_id):
        return [turn for turn in self.turns.values() if turn.session_id == session_id and turn.outcome is None]

    def _session_create(self, p):
        chat = next((chat for chat in self.chats.values() if chat["request_id"] == p.request_id), None)
        if chat is None:
            key = f"room-chat-{next(self.ids)}"
            chat = self.chats[key] = {"request_id": p.request_id, "session_id": key, "execution_generation": 0,
                                      "revision": 0, "info": {}}
        return {"session_id": chat["session_id"]}

    def _chat_owner_stamp(self, p):
        self.chats[p.session_id].update(agent=p.persona_instance_id, client_scope=p.client_scope)

    def _session_resume(self, p):
        running = self._open(p.session_id)
        return {**self.chats[p.session_id], "prompts": [turn.prompt for turn in running if turn.prompt],
                "pending": [{"admission_id": turn.admission_id, "status": "started",
                             "execution_generation": turn.generation} for turn in running]}

    def _session_context_breakdown(self, _p):
        return {"context_used": 0, "context_max": 0}

    def _client_capabilities(self, _p):
        return {}

    def _prompt_submit(self, p):
        turn = next((turn for turn in self.turns.values() if turn.client_message_id == p.submission_id), None)
        if turn is None:
            chat = self.chats[p.session_id]
            chat["execution_generation"] += 1
            turn = _Turn(self, chat, p.submission_id, p.text)
            self.turns[turn.admission_id] = turn
            threading.Thread(target=turn.run, daemon=True).start()
        return {"admission_id": turn.admission_id}

    def _prompt_receipt(self, p):
        turn = self.turns[p.admission_id]
        if turn.outcome is None:
            return {"status": "started", "admission_id": turn.admission_id}
        if self.context.lose_callback and not turn.told:
            turn.told = True
            raise ConnectionError("the connection went after the turn had ended")
        return {"status": "terminal", "admission_id": turn.admission_id, "outcome": turn.outcome,
                "result": {"final_response": turn.text}}

    def _prompt_cancel(self, p):
        self.turns[p.admission_id].cancelled.set()

    def _respond(self, p, answer):
        assert p.answers, "only a call that carries a person's answer settles a prompt"
        turn = next((turn for turn in self._open(p.session_id)
                     if turn.prompt and turn.prompt["prompt_id"] == p.prompt_id), None)
        if turn is None or turn.generation != p.execution_generation:
            return {"status": "expired"}
        kind, turn.prompt = turn.prompt["kind"], None
        turn.answers.put(answer)
        self.tell(p.session_id, kind + ".settled", {})
        return {"status": "resolved"}

    def _clarify_respond(self, p):
        return self._respond(p, p.answer)

    def _approval_respond(self, p):
        return self._respond(p, p.choice)

    def _session_mutate(self, p):
        chat = self.chats[p.session_id]
        assert (p.expected_revision, p.expected_generation) == (chat["revision"], chat["execution_generation"])
        chat["info"].update({"reasoning_effort": p.payload["effort"]} if p.operation == "reasoning" else p.payload)
        chat["revision"] += 1
        return {"status": "done"}

    def _app_functions_declare(self, _p):
        return {"token": "room"}

    def _app_functions_answer(self, p):
        self.turns[p.frame["id"]].answers.put(p.frame)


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
        self.invoke, self.authority = self.model, RoomAuthority(self)
        super().__init__(tmp_path / "runtime", tmp_path / "home", "install_A")

    def member_home(self, _member):
        return self.home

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

    def model(self, turn):
        self.calls.append(turn)
        self.entered.set()
        while self.hold.is_set() and not turn.cancelled.is_set():
            time.sleep(.01)
        if self.failure:
            raise RuntimeError("the turn failed")
        if self.clarify and sum(call.session_id == turn.session_id for call in self.calls) == 1:
            turn.ask("clarify", question="Which option?", choices=["A", "B"])
        return "A considered reply."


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


def room_service(context, **options) -> DiscussionService:
    return DiscussionService(context, authority=context.authority, **{**room_timings(), **options})


@pytest.fixture
def owner_on(monkeypatch):
    """This install's chats run on the session authority: without it no member's chat is opened."""
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    context = ExecutionContext(tmp_path)
    service = room_service(context, feed=DISCUSSION_SUBSCRIPTIONS)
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


def test_a_reply_whose_news_got_lost_is_taken_over_and_never_asked_for_again(engine):
    """MUTATION: give each attempt an id of its own (``authority_members.submission_id``) and every member is paid twice."""
    service, ctx = engine
    ctx.lose_callback = True
    run = begin(service)
    wait_until(lambda: settled(service, run))
    for _ in range(3):
        service.prepare(service.bindings()[0])
    assert len(ctx.calls) == 2
    assert all(t["status"] == "settled" for t in service.view("ws", run["run_id"])["tasks"])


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
    assert ctx.calls[0].outcome == "interrupted"


def test_a_stop_that_meets_the_reply_it_would_stop_still_stops_the_room(engine, monkeypatch):
    """MUTATION: let the driver's refusal through (``RoomCommands._cancel``) and the person's Stop is refused."""
    service, ctx = engine
    ctx.hold.set()
    run = begin(service)
    assert ctx.entered.wait(10)
    cancel = service.runtime.cancel

    def late(identity, **kwargs):
        ctx.hold.clear()  # the reply arrives between the room's look and its stop
        wait_until(lambda: service.view("ws", run["run_id"])["tasks"][0]["status"] == "settled")
        return cancel(identity, **kwargs)

    monkeypatch.setattr(service.runtime, "cancel", late)
    command(service, run, "stop")
    wait_until(lambda: service.runs.get(run["run_id"])["phase"] == "paused", timeout=10)
    assert len(ctx.calls) == 1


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
    tuned = room_service(ExecutionContext(tmp_path / "tuned"))
    default = DiscussionService(ExecutionContext(tmp_path / "default"), authority=None)
    try:
        assert tuned.runtime.lease_ttl_seconds == TEST_LEASE_TTL
        assert default.runtime.lease_ttl_seconds == 30.0
    finally:
        tuned.close()
        default.close()


def test_a_room_settles_only_its_live_approval(engine):
    """MUTATION: drop the prompt id's check (``authority_members.respond_approval``) and an old request's answer counts."""
    service, context = engine
    answers = []

    def model(turn):
        if not answers:
            answers.append(turn.ask("approval", command="fixture command", description="Confirm the fixture action",
                                    choices=["once", "session", "always", "deny"]))
        return context.model(turn)

    context.invoke = model
    run = begin(service)
    run_id = run["run_id"]

    def pending():
        return next((task for task in service.view("ws", run_id)["tasks"] if task["question"]), None)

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


def test_an_unanswered_approval_is_a_no(engine):
    """The room stops waiting with the turn's own limit; the command never runs and the next member speaks.

    MUTATION: read a stopped wait as ``once`` and the command runs."""
    service, context = engine
    service.runtime.turn_timeout_seconds, ran = 1.0, []

    def model(turn):
        if context.calls:
            return context.model(turn)
        context.calls.append(turn)
        if turn.ask("approval", command="rm -rf kept", description="Delete", choices=["once", "deny"]) == "once":
            ran.append(turn.message)
        return "too late"

    context.invoke = model
    run = begin(service)
    view = wait_until(lambda: settled(service, run))
    assert not ran and len(context.calls) == 2
    assert [task["status"] for task in view["tasks"]] == ["failed", "settled"]

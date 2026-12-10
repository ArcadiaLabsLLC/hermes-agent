"""Native discussion composition: one owned runtime, one existing hosted-room worker.

No widget/process lifetime owns a meeting. Durable command intents compose native
session admission with upstream scheduling. The public room log and the native
turn journal remain the authorities for conversation and execution respectively.
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from gateway import hosted_room_discussion as policy
from gateway import hosted_room_driver as driver
from gateway import hosted_rooms as rooms
from gateway.hosted_room_policy_checkpoint import HostedRoomPolicyCheckpoint
from gateway.hosted_room_message_intent import response_from_payload
from tui_gateway.hosted_room_driver import HostedRoomBinding, HostedRoomRuntime

from .attempt_store import AttemptStore
from .definition_store import DefinitionStore
from .native_context import NativeContext
from .session_rpc import NativeSessionRPC
from .run_store import DiscussionError, RunStore
from .room_definition import RoomSpec
from .executions import Executions
from .profile_groups import is_group_scope
from .room_state import PLACEMENT, RoomState
from .room_commands import RoomCommands
from .room_owner import room_client_scope

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: Why a legacy profile-group room refuses work (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT).
RETIRED_GROUP = "profile_group_retired"
#: What a legacy profile group still accepts: ending it, never work.
_RETIRED_GROUP_COMMANDS = frozenset({"stop", "end", "abandon"})


class DiscussionService:
    def __init__(self, context: NativeContext, *, active_poll_interval: float = 0.5, legacy_routes=None,
                 lease_ttl: float = 30.0) -> None:
        """``lease_ttl`` is the room driver lease's lifetime: a successor serve adopts a room
        whose previous owner left a task running only once that lease expires, so this
        bounds restart recovery (tests shorten it rather than wait the production 30 s).
        ``legacy_routes`` (tests) supplies the retired profile conversations' saved routes; by default
        they are opened under this service's root the first time an adoption needs them."""
        self.context = context
        self.db_path = context.home / "state.db"
        self.definitions = DefinitionStore(self.db_path)
        self.runs = RunStore(self.definitions)
        self.attempts = AttemptStore(self.db_path)
        # Constructors above do no I/O; this is called only after serve ownership.
        with closing(self.runs.connect()), closing(self.attempts.connect()):
            pass
        self._wal_keeper = self.runs.keep_wal()
        # The hosted room, its log and its driver tasks live behind the storage interface, in this
        # profile's own state.db (``placement='profile'``), beside the run tables above.
        from persistence_assembly import open_persistence, profile_scope
        self.store = open_persistence(profile_scope(home=context.home))
        # The checkpoint's DDL indexes hosted_room_events: open the room store (its schema) first.
        rooms.list_rooms(self.store, placement=PLACEMENT, limit=1)
        self.checkpoints = HostedRoomPolicyCheckpoint(self.store, placement=PLACEMENT, max_active_events=256)
        self._legacy_routes_factory = legacy_routes
        self._legacy_routes = None
        self.executions = Executions(context, self.attempts, approval_changed=self._announce_approval)
        self.turns = self.executions.instances.turns
        self.state = RoomState(self.store, context.install_id, self.runs,
            self.attempts, self.executions, self.checkpoints)
        self._lock = threading.RLock()
        self._started, self._closed, self._draining = False, False, False
        #: run id -> the (revision, phase, latest_seq) last announced to watching clients
        self._announced: dict[str, tuple] = {}
        self.runtime = HostedRoomRuntime(
            store=self.store, placement=PLACEMENT, rooms=self.bindings, turn_lock=self._turn_lock,
            transport_resolver=self.transport, prepare_room=self.prepare,
            publish_terminal=self.published, active_poll_interval_seconds=active_poll_interval,
            poll_interval_seconds=2.0, turn_timeout_seconds=1830.0, lease_ttl_seconds=lease_ttl)
        self.commands = RoomCommands(self.state, self.runtime, context)

    @staticmethod
    @contextmanager
    def _turn_lock(_profile: str) -> Iterator[None]:
        # Native admission acquires the exact session lease and profile runner
        # lock. A second profile lock here would serialize unrelated room input
        # waits and can deadlock recursive native delegation.
        yield

    def start(self) -> None:
        with self._lock:
            if self._closed:
                raise DiscussionError("runtime_stopping")
            try:
                self.state.sweep()  # Before the room worker can bind a room.
            except Exception:
                logger.warning("Discussion start-up clean-up failed", exc_info=True)
            self.runtime.start()
            self._started = True
            # Under the lock the room worker's ``bindings`` takes, so a legacy room is paused before it plans.
            from .group_migration import adopt_legacy_groups
            try:
                adopt_legacy_groups(self)
            except Exception:
                logger.warning("Legacy group adoption failed; the rooms are kept as they were", exc_info=True)

    def legacy_routes(self):
        """The retired profile conversations' saved routes (``conversations.legacy_routes``): what a legacy
        group's adoption and a compare import read a member's transcript from. Never runs a turn."""
        if self._legacy_routes_factory is not None:
            return self._legacy_routes_factory()
        if self._legacy_routes is None:
            from agent_runtime.conversations.legacy_routes import LegacyRoutes
            self._legacy_routes = LegacyRoutes(self.context.root, self.context.install_id)
        return self._legacy_routes

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self.executions.close()
        self.context.launcher.close()
        self.runtime.stop(timeout=5.0)
        self._wal_keeper.close()
        self.store.close()

    @property
    def accepting(self) -> bool:
        return self._started and not self._closed and not self._draining

    def begin_drain(self) -> None:
        with self._lock:
            self._draining = True

    @contextmanager
    def idle_drain(self) -> Iterator[None]:
        """Fence admission only if every owner accepts the idle claim."""
        with self._lock:
            if self._pending_runs():
                raise DiscussionError("busy")
            yield
            self._draining = True

    def pending_count(self) -> int:
        # Open rooms may schedule another round between native turns.
        with self._lock:
            return len(self._pending_runs())

    def _pending_runs(self) -> list[dict[str, Any]]:
        """Owned runs that may still schedule work; caller holds ``_lock``.

        A paused room with no pending or unresolved work cannot schedule another
        turn. Open native rooms still hold the fence between rounds.
        """
        return [run for run in self.runs.owned() if not self._quiescent_run(run)]

    def _quiescent_run(self, run: Mapping[str, Any]) -> bool:
        """A paused room, or an open profile group with no planned work.

        Never inferred from an empty task list: a queued command, a live or
        unresolved task, or a planner decision of ``task`` keeps the group
        pending; an unreadable room cannot prove idle.
        """
        if self.runs.pending(run["run_id"]) or self.state.unresolved(run["run_id"]):
            return False
        if run["phase"] == "paused" or run["initial"].get("compare_import", {}).get("state") == "pending":
            return True
        if "group" not in (run.get("initial") or {}) or run["phase"] != "open":
            return False
        try:
            decision = self._plan(run, self.state.room(run))
        except Exception:
            logger.warning("Discussion idle check could not plan %s", run["run_id"], exc_info=True)
            return False
        return decision.status != "task"

    def _plan(self, run: Mapping[str, Any], room: Mapping[str, Any]) -> policy.DiscussionDecision:
        snapshot = self.checkpoints.snapshot(room_id=run["run_id"], latest_seq=room["latest_seq"])
        active = [m["member_id"] for m in self.runs.members(run["run_id"]) if m["status"] == "active"]
        return policy.plan_next_task(room, list(snapshot.events), initial_watermarks=snapshot.watermarks,
            active_member_ids=active, **self.state.policy_args(run))

    def begin(self, workspace_id: str, table_id: str, *, expect_revision: int,
              key: str, topic: str, actor_id: str, client_scope: str | None = None) -> dict[str, Any]:
        if not self.accepting:
            raise DiscussionError("runtime_stopping")
        self.context.workspace(workspace_id)
        with self._lock:
            if not self.accepting:
                raise DiscussionError("runtime_stopping")
            run = self.runs.begin(workspace_id, table_id, expect_revision=expect_revision,
                key=key, topic=topic, actor_id=actor_id, resolve=self.context.resolve, client_scope=client_scope)
            # Durable admission ACK; initialization runs on the existing worker.
            self.context.launcher.bind(run["run_id"], client_scope=client_scope)
            self.runtime.wakeup()
            self.announce((run["run_id"],))
            return self.runs.get(run["run_id"])

    def begin_room(self, workspace_id: str, spec: RoomSpec, *, key: str,
                   topic: str, actor_id: str, client_scope: str | None = None) -> dict[str, Any]:
        self.context.workspace(workspace_id)
        with self._lock:
            if not self.accepting:
                raise DiscussionError("runtime_stopping")
            run = self.runs.begin_room(workspace_id, spec, key=key, topic=topic,
                actor_id=actor_id, resolve=self.context.resolve_room, client_scope=client_scope)
            self.context.launcher.bind(run["run_id"], client_scope=client_scope)
            self.runtime.wakeup()
            self.announce((run["run_id"],))
            return self.runs.get(run["run_id"])

    def validate_scope(self, scope: str) -> None:
        if not is_group_scope(scope):
            self.context.workspace(scope)

    def bindings(self) -> list[HostedRoomBinding]:
        with self._lock:
            if self._closed:
                return []
            result = []
            owned = self.runs.owned()
            for run in owned:
                try:
                    if self._bring_to_hosted(run):
                        result.append(HostedRoomBinding(run["run_id"], self.context.install_id, 1))
                except Exception as exc:
                    reason = getattr(exc, "reason", "initialization_failed")
                    self.runs.report_error(run["run_id"], reason)
                    logger.warning("Discussion initialization held: %s (%s)", run["run_id"], reason)
            self.announce(run["run_id"] for run in owned)
            return result

    def _bring_to_hosted(self, run) -> bool:
        """Bring one owned run to its hosted state; False when it is not (yet, or any longer) a room to bind."""
        if run["initial"].get("compare_import", {}).get("state") == "pending":
            return False
        if _never_opened_legacy_group(run):
            return False  # it has no room to keep, and none is made for it now
        if run["phase"] == "initializing":
            self.state.initialize(run)
        elif run["phase"] == "ending" and self._room_disbanded(run):
            self.runs.end(run["run_id"])
            return False
        return True

    def _room_disbanded(self, run) -> bool:
        """Repair a crash between disband and claim release: is this ending run's room already gone?"""
        try:
            return self.state.room(run, include_ended=True).get("disbanded_at") is not None
        except rooms.RoomNotFoundError:
            return not self.attempts.rows(run["run_id"])

    def transport(self, binding: HostedRoomBinding, task: Mapping[str, Any]) -> NativeSessionRPC:
        run = self.runs.get(binding.room_id)
        member = next((m for m in self.runs.members(binding.room_id)
                       if m["member_id"] == task["payload"]["target_member_id"]), None)
        if member is None:
            raise DiscussionError("member_not_found")
        return self.executions.for_run(run).transport(run, member, task)

    def prepare(self, binding: HostedRoomBinding) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                self._prepare(binding)
            finally:
                self.announce((binding.room_id,))

    def _prepare(self, binding: HostedRoomBinding) -> None:
        """``prepare``'s body; the caller holds ``_lock`` and announces what it changed."""
        run = self.runs.get(binding.room_id)
        if run["phase"] in {"initializing", "ended", "failed"}:
            return
        room = self.state.room(run)
        self.state.publish(run, room)
        self.commands.process(run)
        run = self.runs.get(binding.room_id)
        if run["phase"] != "open":
            return
        room = self.state.room(run)
        if self.state.unresolved(run["run_id"]):
            return
        decision = self._plan(run, room)
        if decision.status == "task" and decision.task is not None:
            for task in decision.ready_tasks or (decision.task,):
                driver.admit_task(self.store, task.identity, placement=PLACEMENT, payload=task.payload,
                                  clock=time.time)
        elif decision.status in {"settled", "bounded"}:
            rooms.append_event(self.store, placement=PLACEMENT, room_id=run["run_id"],
                event_id=f"dactivity:{decision.discussion_event_id}:{decision.reason}", kind="room.activity",
                actor={"kind": "gateway", "id": self.context.install_id},
                payload={"status": decision.status, "reason_code": decision.reason,
                    "thread_id": decision.thread_id, "discussion_event_id": decision.discussion_event_id},
                authority_gateway_id=self.context.install_id, authority_epoch=1)
        self.checkpoints.compact_completed(room_id=run["run_id"])
        driver.prune_published_terminal_tasks(self.store, placement=PLACEMENT, room_id=run["run_id"], clock=time.time)

    def published(self, binding: HostedRoomBinding, _task: Mapping[str, Any]) -> None:
        self.prepare(binding)
        self.runtime.wakeup()

    def command(self, workspace_id: str, run_id: str, operation: str, *, key: str,
                expect_revision: int, body: Mapping[str, Any], actor_id: str) -> dict[str, Any]:
        self.validate_scope(workspace_id)
        with self._lock:
            # Existing work must still accept answers and exact cancellation.
            continuation = operation in {"answer", "stop", "end", "remove", "abandon"}
            if self._closed or not self._started or (self._draining and not continuation):
                raise DiscussionError("runtime_stopping")
            self._refuse_work_on_a_retired_group(workspace_id, run_id, operation)
            if operation == "send" and (response := response_from_payload(body)) is not None:
                response.validate_audience((m["member_id"] for m in self.runs.members(run_id) if m["status"] == "active"),
                                           error=lambda _: DiscussionError("member_not_found"))
            admitted = self.runs.request(run_id, workspace_id, key=key, operation=operation,
                expect_revision=expect_revision, body={**body, "actor_id": actor_id})
            run = self.runs.get(run_id)
            if admitted and operation == "send":
                self.context.launcher.admit(run_id, key,
                    client_scope=room_client_scope(run))
            self.commands.process(run)
            self.runtime.wakeup()
            self.announce((run_id,))
            return self.state.view(workspace_id, run_id)

    def announce(self, run_ids: Iterable[str]) -> None:
        """Tell the clients watching each run's workspace that it moved, once per change.

        ``runtime.discussion.changed {workspace_id, run_id, revision, phase, latest_seq}``: a run's
        revision and phase move on its own writes, ``latest_seq`` on each room event (a message,
        an activity, a command's outcome). Called at the end of every service step that can write
        a run or its room, so a burst of writes inside one step is one notification, and a step
        that wrote nothing sends none. No text rides it; a client reads ``run.get`` for that."""
        from agent_runtime.serve_workspace_subscriptions import DISCUSSION_SUBSCRIPTIONS as feed

        if not feed.has_subscribers():
            return
        for run_id in run_ids:
            try:
                run = self.runs.get(run_id)
            except DiscussionError:
                continue
            if not feed.watching(run["workspace_id"]):
                continue
            change = self._change(run)
            mark = (change["revision"], change["phase"], change["latest_seq"])
            with self._lock:
                if self._announced.get(run_id) == mark:
                    continue
                if run["phase"] in {"ended", "failed"}:
                    self._announced.pop(run_id, None)
                else:
                    self._announced[run_id] = mark
            feed.publish(run["workspace_id"], change, {"client_scope": room_client_scope(run)})

    def _announce_approval(self, run_id: str) -> None:
        """An in-flight approval changes room activity without a journal write."""
        from agent_runtime.serve_workspace_subscriptions import DISCUSSION_SUBSCRIPTIONS as feed

        if not feed.has_subscribers():
            return
        try:
            run = self.runs.get(run_id)
        except DiscussionError:
            return
        if feed.watching(run["workspace_id"]):
            feed.publish(run["workspace_id"], self._change(run), {"client_scope": room_client_scope(run)})

    def _change(self, run: Mapping[str, Any]) -> dict[str, Any]:
        """One run as ``runtime.discussion.changed`` names it: ids, counters and phase, no text."""
        try:
            latest = rooms.room_state(self.store, placement=PLACEMENT, room_id=run["run_id"],
                                      include_disbanded=True)["latest_seq"]
        except rooms.HostedRoomError:  # no room yet (initializing) or gone: the run's own fields still say what moved
            latest = None
        return {"workspace_id": run["workspace_id"], "run_id": run["run_id"], "revision": run["revision"],
                "phase": run["phase"], "latest_seq": latest}

    def changes(self, workspace_id: str, *, client_scope: str | None = None,
                include_owned: bool = True) -> list[dict[str, Any]]:
        """Every live run a subscriber of ``workspace_id`` would hear about, as the notification names it."""
        return [self._change(room["run"]) for room in
                self.active(workspace_id, client_scope=client_scope, include_owned=include_owned)]

    def _refuse_work_on_a_retired_group(self, workspace_id: str, run_id: str, operation: str) -> None:
        """A legacy profile group runs nothing any more: it can be stopped or ended, never sent to."""
        if "group" in self.runs.get(run_id, workspace_id)["initial"] and operation not in _RETIRED_GROUP_COMMANDS:
            raise DiscussionError(RETIRED_GROUP)

    def view(self, workspace_id: str, run_id: str, *, since_seq: int = 0, limit: int = 100) -> dict[str, Any]:
        return self.state.view(workspace_id, run_id, since_seq=since_seq, limit=limit)

    def respond(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Resolve the owning live attempt's approval using Hermes' queue."""
        with self._lock:
            if self._closed or not self._started:
                raise DiscussionError("runtime_stopping")
            run_id, workspace_id = body["run_id"], body["workspace_id"]
            self._refuse_work_on_a_retired_group(workspace_id, run_id, "respond")
            result = body["result"]
            if set(result) != {"choice"} or not isinstance(result["choice"], str):
                raise DiscussionError("unsupported_answer")
            task = self.state.task(run_id, body["task_id"], body["generation"])
            row = self.executions.instances.row(run_id, task, record=False)
            if row is None or row["native_id"] != body["native_id"] or row["stage"] != "running":
                raise DiscussionError("stale_attempt")
            self.turns.respond_approval(row, body["request_id"], result["choice"])
            return self.state.view(workspace_id, run_id)

    def active(self, workspace_id: str, *, client_scope: str | None = None,
               include_owned: bool = True) -> list[dict[str, Any]]:
        """Bounded scene/status projection; no transcript duplication per polling client."""
        self.validate_scope(workspace_id)
        return [{"run": run, "members": self.runs.members(run["run_id"]),
                 "tasks": self.state.task_rows(run["run_id"])}
                for run in self.runs.owned() if run["workspace_id"] == workspace_id
                and (include_owned or room_client_scope(run) is None)
                and (client_scope is None or room_client_scope(run) == client_scope)]

def _never_opened_legacy_group(run: Mapping[str, Any]) -> bool:
    return "group" in run["initial"] and run["phase"] == "initializing"


_owner_lock = threading.RLock()
_owner: DiscussionService | None = None


def bind(root: Path, home: Path, install_id: str) -> DiscussionService:
    """Called only by the serve that owns the root: the socket-owner lock's holder, or the embedded serve
    (an app process holds one serve and no socket lane)."""
    global _owner
    with _owner_lock:
        if _owner is not None:
            if (_owner.context.root, _owner.context.home) != (root.resolve(), home.resolve()):
                raise DiscussionError("runtime_owner_conflict")
            return _owner
        _owner = DiscussionService(NativeContext(root, home, install_id))
        return _owner


def get_service() -> DiscussionService:
    with _owner_lock:
        if _owner is None:
            raise DiscussionError("discussion_service_unavailable")
        return _owner


def shutdown(*, root: Path) -> None:
    global _owner
    with _owner_lock:
        owner = _owner
        if owner is None or owner.context.root != root.resolve():
            return
        _owner = None
    owner.close()

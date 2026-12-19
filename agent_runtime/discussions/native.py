"""Instance-bound turns over the native Mission Control execution lane."""
from __future__ import annotations

import contextvars
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, Mapping

from agent.interrupt_scope import InterruptScope, bind_interrupt_scope
from agent_runtime.chats import auxiliary_chat
from agent_runtime.vocabulary import process_started, same_process, this_process
from agent_runtime.running_work import observe_turn_approvals
from .attempt_store import AttemptStore
from .native_context import NativeContext
from .run_values import DiscussionError

__layer__ = "lanes"  # runs instance-bound turns on its worker pool

log = logging.getLogger(__name__)

#: QA only (RT-FU-A-QA-RUN-CAN-HOLD-A-DISCUSSION-TURN-BEFORE-IT-STARTS-SO-A-SERVE-DEATH-LEAVES-IT-UNRESOLVED):
#: ``[[qa:hold_before_turn <seconds>]]`` in a discussion message holds each member's claimed attempt
#: before its native turn writes its first journal record, the one window a serve death leaves an
#: attempt unresolved (the boot sweep settles every journalled turn interrupted). Honoured only where
#: QA turn overrides are; a Stop or shutdown ends the hold.
_QA_HOLD = re.compile(r"\[\[qa:hold_before_turn (\d+(?:\.\d+)?)\]\]")
_QA_HOLD_CAP_SECONDS = 600.0


def _qa_hold_seconds(prompt: str) -> float:
    from agent_runtime.chat_turn import qa_turn_overrides_admitted

    found = _QA_HOLD.search(prompt)
    # MUTATION: drop the admission check and the off-QA case of test_discussion_qa_hold reddens.
    if found is None or not qa_turn_overrides_admitted():
        return 0.0
    return min(float(found.group(1)), _QA_HOLD_CAP_SECONDS)


class NativeTurns:
    """Process-local workers; accepted work and recovery coordinates live in SQLite."""
    def __init__(self, context: NativeContext, attempts: AttemptStore, *, max_seconds: float = 240,
                 activity_changed=None, stop_revoked=None) -> None:
        self._stop_revoked = stop_revoked
        self.context, self.attempts, self.max_seconds = context, attempts, max_seconds
        self._activity_changed = activity_changed
        self._approval_ids: dict[str, set[str]] = {}
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="native-discussion")
        self._lock = threading.RLock()
        self._live: dict[tuple[str, str, int, str], InterruptScope] = {}
        self._closed = False
        self.pid, self.started = this_process()
        if self.started is None:
            # Embedded hosts without a kernel fingerprint still have the process-local
            # birth stamp used by chat reservations. Negative values distinguish its
            # domain from persisted gateway fingerprints on every platform.
            self.started = -round(process_started(self.pid) * 100)

    def _key(self, row: Mapping[str, Any]) -> tuple[str, str, int, str]:
        return row["run_id"], row["task_id"], row["generation"], row["native_id"]

    def is_live(self, row: Mapping[str, Any]) -> bool:
        with self._lock:
            return self._key(row) in self._live

    def launch(self, run: Mapping[str, Any], member: Mapping[str, Any], row: Mapping[str, Any], on_terminal=None) -> None:
        key = self._key(row)
        with self._lock:
            if key in self._live:
                return
            if self._closed:
                raise DiscussionError("runtime_stopping")
            scope = InterruptScope()
            self._live[key] = scope
            try:
                # A clean Context prevents a caller's alternate profile from becoming
                # this background worker's implicit head. The owner is explicit below.
                self._pool.submit(contextvars.Context().run, self._execute, run, member, row, scope, on_terminal)
            except BaseException:
                self._live.pop(key, None)
                raise

    def _observe_approval(self, run, row, session_id, request_id, pending) -> None:
        if row["session_id"] != session_id:
            return
        with self._lock:
            if self._key(row) not in self._live:
                return
            ids = self._approval_ids.setdefault(row["native_id"], set())
            if pending:
                ids.add(request_id)
            else:
                ids.discard(request_id)
        if self._activity_changed is not None:
            self._activity_changed(run["run_id"])

    def approval_question(self, row: Mapping[str, Any]) -> dict[str, Any] | None:
        """Project one exact pending approval from the queue into room activity."""
        from agent_runtime.chats import pending_session_approvals

        with self._lock:
            ids = frozenset(self._approval_ids.get(row["native_id"], ()))
        if not ids:
            return None
        for approval in pending_session_approvals(row["session_id"]):
            if approval["id"] in ids:
                return {"request": {"id": approval["id"], "method": "approval", "params": {
                    "command": approval["command"], "description": approval["description"],
                    "choices": [choice["id"] for choice in approval["choices"]],
                }}}
        return None

    def respond_approval(self, row: Mapping[str, Any], request_id: str, choice: str) -> None:
        from approval.gate import resolve_gateway_approval
        from agent_runtime.chats import APPROVAL_CHOICES

        if choice not in APPROVAL_CHOICES:
            raise DiscussionError("invalid_approval_response")
        with self._lock:
            matches = request_id in self._approval_ids.get(row["native_id"], ())
        if not matches or resolve_gateway_approval(row["session_id"], choice, request_id=request_id) != 1:
            raise DiscussionError("approval_expired")

    def recover(self, row: Mapping[str, Any], *, fresh: bool = False, wait: bool = True,
                record: bool = True) -> dict[str, Any]:
        """``fresh``: ``row`` was read from the store just now, so it is not read again. ``wait`` is
        the adapter contract's (a read that never queues behind a dispatch); native recovery takes no lock to wait on.

        ``record=False`` is a VIEW: the journal's answer is folded into the returned row in memory and the
        receipt is not written, so a view never queues behind the room workers' ``synchronous=FULL`` commits
        (RT-FU-A-DISCUSSION-ROOM-VIEW-WRITES-RECEIPTS-AND-TIMES-OUT-UNDER-LOAD: a twelve-member room's view
        failed ``database is locked``). The write stays with the worker and the decision paths
        (``unresolved``, ``retry``, ``abandon``, ``interrupt``), which record before they decide, so a turn
        whose worker died is still recorded by the next decision."""
        current = dict(row) if fresh else self.attempts.get(*self._key(row)[:3]) or dict(row)
        if current["native_id"] != row["native_id"]:
            raise DiscussionError("stale_attempt")
        if current["stage"] in {"terminal", "waiting_input"}:
            return current
        answer = self._journal_answer(current, read_only=not record)
        if answer is None:
            return current
        if not record:
            return {**current, **answer}
        self.attempts.update(current, **answer)
        observed = self.attempts.get(*self._key(current)[:3]) or current
        if observed["native_id"] != current["native_id"]:
            raise DiscussionError("stale_attempt")
        return observed

    def _journal_answer(self, current: Mapping[str, Any], *, read_only: bool) -> dict[str, Any] | None:
        """What the turn journal proves about ``current``: its next ``stage`` with its ``receipt`` or
        ``question``, or ``None`` when it proves nothing yet."""
        record = self.context.journal(current["session_id"], current["native_id"], read_only=read_only)
        if record is not None and record.get("native_committed") is True:
            meta = record.get("auxiliary_result")
            if not isinstance(meta, dict) or "clarify" not in meta:
                return None  # Cannot prove whether a committed turn asked a question.
            question = meta["clarify"]
            if question:
                return {"stage": "waiting_input", "question": question}
            return {"stage": "terminal", "receipt": {
                "status": "settled", "text": record.get("stored_reply", ""),
                "settlement_id": current["native_id"], "message_id": current["native_id"]}}
        if record is not None and record.get("state") in {"interrupted", "failed", "budget_exhausted"}:
            return {"stage": "terminal", "receipt": {
                "status": "cancelled" if record["state"] == "interrupted" else "failed",
                "error": "Native turn " + record["state"], "text": "", "message_id": current["native_id"]}}
        return None

    def _execute(self, run, member, row, scope, callback) -> None:
        try:
            if not self.attempts.claim(row, pid=self.pid, started=self.started):
                return  # Another owner already accepted this exact native identity.
            row = dict(row, stage="running", owner_pid=self.pid, owner_started=self.started)
            if self._activity_changed is not None:
                self._activity_changed(run["run_id"])
            release = time.monotonic() + _qa_hold_seconds(row["prompt"])
            while scope.reason is None and time.monotonic() < release:
                time.sleep(min(0.05, max(0.0, release - time.monotonic())))
            payloads: list[dict[str, Any]] = []
            from .app_functions import discussion_launcher
            request = self.context.launcher.request_for(run["run_id"], row["task_id"])
            def on_approval(session_id, request_id, pending):
                self._observe_approval(run, row, session_id, request_id, pending)

            from agent_runtime.chats import ChatPrincipal, chat_principal_scope

            owner, workspace = run["owner_scope"], run["workspace_id"]
            from .native_context import owner_reader
            from agent_runtime.workspaces import Intent
            # Each turn sets the workspace's agents working: run intent, so a member demoted to pull stops here.
            # MUTATION: ask read intent here and test_discussion_realm_runs' demoted member's room takes a turn.
            authorized = self.context.authorized_workspaces(owner_reader(owner), intent=Intent.RUN,
                                                            workspace_id=workspace)
            if workspace not in authorized or authorized[workspace].archived:
                if self._stop_revoked is not None:
                    self._stop_revoked(run)
                self.attempts.update(row, stage="terminal", receipt={"status": "cancelled", "text": ""})
                return
            with (self.context.scope(), chat_principal_scope(ChatPrincipal(client_scope=owner)), auxiliary_chat(member["instance_id"], member["session_id"]),
                  bind_interrupt_scope(scope), discussion_launcher(request), observe_turn_approvals(on_approval)):
                live = self.context.resolve_member(run, member)
                if any(live[k] != member[k] for k in ("persona_id", "profile")):
                    raise DiscussionError("profile_binding_changed")
                if scope.reason is not None:
                    self.attempts.update(row, stage="terminal", receipt={"status": "cancelled", "text": ""})
                    return
                args = SimpleNamespace(
                    persona_id=member["persona_id"], persona_instance_id=member["instance_id"],
                    session_id=member["session_id"], clarify_token=None, new_session=False,
                    task_id=None, goal_id=None, title=None, message=row["prompt"],
                    provider=None, model=None, use_agent_default=False, surface_prompt="", intent_hint="chat",
                    requested_by="discussion:" + run["run_id"], client_message_id=row["native_id"],
                    stream=False, max_seconds=self.max_seconds, json=True, requested_by_session=None,
                    workspace_id=workspace, client_scope=owner, relay_chain=[], relay_deadline_epoch=None,
                    payload_sink=payloads.append)
                code = self.context.invoke(args)
            self._returned(row, scope, code, payloads[-1] if payloads else {})
        except DiscussionError as exc:
            if exc.reason == "stale_attempt":
                return
            self.attempts.update(row, stage="terminal", receipt={"status": "failed", "text": "", "error": exc.reason, "message_id": row["native_id"]})
        except Exception:
            # The call may have committed before raising. Never turn uncertainty
            # into a success or a fresh automatic execution.
            log.exception("Native discussion attempt failed before observation")
            current = self.recover(row)
            if current["stage"] not in {"terminal", "waiting_input"}:
                self.attempts.update(row, stage="uncertain")
        finally:
            with self._lock:
                self._live.pop(self._key(row), None)
                self._approval_ids.pop(row["native_id"], None)
            current = self.attempts.get(*self._key(row)[:3])
            if self._activity_changed is not None:
                self._activity_changed(run["run_id"])
            if (callback is not None and current is not None and current["stage"] == "terminal"
                    and current["native_id"] == row["native_id"] and row["stage"] == "running"):
                callback(current["receipt"])

    def _returned(self, row, scope, code, payload):
        if self.recover(row)["stage"] in {"terminal", "waiting_input"}:
            return
        # The turn may have run and no reply was recorded: its outcome is unknown to the run, not a failure.
        uncertain = payload.get("error_kind") == "chat_turn_may_have_run"
        if not code or uncertain:
            self.attempts.update(row, stage="uncertain")
            return
        # Returning from the exact interrupted worker confirms exit; requesting Stop did not.
        stopped = scope.reason is not None
        self.attempts.update(row, stage="terminal", receipt={
            "status": "cancelled" if stopped else "failed", "text": "",
            "error": None if stopped else str(payload.get("error_kind") or "native_turn_refused"),
            "message_id": row["native_id"]})

    def execution_absent(self, row: Mapping[str, Any], *, record: bool = True) -> bool:
        """Positive process-exit proof. A view supplies its already-folded attempt."""
        if self.is_live(row):
            return False
        current = self.recover(row) if record else row
        if current["stage"] in {"terminal", "pending", "waiting_input"}:
            return True
        if (current.get("owner_pid"), current.get("owner_started")) == (self.pid, self.started):
            # This owner's future left its finally; launch registers before claiming.
            return True
        pid, stamp = current.get("owner_pid"), current.get("owner_started")
        if type(pid) is not int or type(stamp) is not int:
            return False
        # A negative stamp is the embedded birth stamp, another clock: liveness is all it can prove.
        return same_process(pid, stamp if stamp >= 0 else None).gone

    def abandon(self, row: Mapping[str, Any]) -> None:
        """Operator-approved retirement of an unknown outcome, never a success."""
        if not self.execution_absent(row):
            raise DiscussionError("execution_still_live")
        current = self.attempts.get(*self._key(row)[:3])
        if (current is None or current["stage"] != row["stage"]
                or current["native_id"] != row["native_id"] or current["stage"] == "terminal"):
            raise DiscussionError("recovery_action_unavailable")
        abandoned = self.attempts.update(current, stage="terminal", receipt={"status": "failed", "text": "",
            "error": "indeterminate_outcome_explicitly_abandoned", "message_id": current["native_id"]})
        if not abandoned:
            raise DiscussionError("recovery_action_unavailable")

    def interrupt(self, row: Mapping[str, Any]) -> bool:
        with self._lock:
            scope = self._live.get(self._key(row))
        if scope is not None:
            scope.cancel("Discussion turn stopped by operator")
            return False  # Request is not acknowledgement. Wait for actual exit.
        current = self.recover(row)
        if current["stage"] == "waiting_input" or current["stage"] == "pending":
            if self.attempts.update(current, stage="terminal", receipt={"status": "cancelled", "text": ""}):
                return True
            current = self.attempts.get(*self._key(row)[:3])
        return bool(current and current["native_id"] == row["native_id"] and current["stage"] == "terminal"
                    and current["receipt"]["status"] == "cancelled")

    def close(self) -> None:
        with self._lock:
            self._closed = True
            scopes = list(self._live.values())
        for scope in scopes:
            scope.cancel("Discussion runtime shutting down")
        self._pool.shutdown(wait=False, cancel_futures=False)

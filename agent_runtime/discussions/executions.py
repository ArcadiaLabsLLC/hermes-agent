"""Select an execution adapter; both use the same room scheduler and command log."""
from __future__ import annotations

from .native import NativeTurns
from .session_rpc import NativeSessionRPC
from .run_values import DiscussionError

__layer__ = "lanes"


class SessionExecution:
    def __init__(self, context, attempts, turns):
        self.context, self.attempts = context, attempts
        self.turns = turns

    def transport(self, run, member, task):
        return NativeSessionRPC(self.turns, run, member, task)

    def row(self, run_id, task, attempts=None, *, record=True):
        """``task``'s attempt, recovered. ``attempts`` is the run's ``attempt_rows``, read once for a whole
        walk over its tasks; without it this reads the one row. Either way the row is fresh, so recovery
        does not read it again (a view over twelve tasks opened the attempt file 24 times). It never waits
        on an in-flight dispatch (``wait=False``); a decision that must observe uses ``is_live``/``recover``.
        ``record=False`` is a view's read: what the journal proves is folded in memory, never written."""
        key = (task["identity"].task_id, task["execution_generation"])
        row = attempts.get(key) if attempts is not None else self.attempts.get(run_id, *key)
        return self._recovered(row, record=record) if row is not None else None

    def _recovered(self, row, *, record):
        # ``record`` is the adapter contract: NativeTurns and RetiredGroupTurns fold a view in memory.
        # MUTATION: drop ``record=record`` and test_a_group_room_view_folds_and_never_writes reddens.
        return self.turns.recover(row, fresh=True, wait=False, record=record)

    def attempt_rows(self, run_id):
        """Every attempt of ``run_id`` on ONE connection, keyed ``(task_id, generation)`` for ``row``."""
        return {(row["task_id"], row["generation"]): row for row in self.attempts.rows(run_id)}

    def approval_question(self, row):
        return None

    def unresolved(self, row):
        """``row`` comes from ``row`` (recovered from a fresh read), so its re-check does not read it again."""
        return row is not None and (self.turns.is_live(row) or self.turns.recover(row, fresh=True)["stage"] != "terminal")

    def recovery_actions(self, run, task, row, *, accepting, record=False):
        """The exact recovery offers a native attempt can still take."""
        if (row is None or task["status"] not in {"indeterminate", "deferred"}
                or run["phase"] in {"initializing", "ended", "failed"}):
            return ()
        if not self.turns.execution_absent(row, record=record):
            return ()
        current = self.attempts.get(row["run_id"], row["task_id"], row["generation"]) if record else row
        if current is None or current["stage"] == "terminal":
            return ()
        return ("retry", "abandon") if accepting and run["phase"] not in {"stopping", "ending"} else ("abandon",)

    def retry(self, run, task, row):
        if "retry" not in self.recovery_actions(run, task, row, accepting=True, record=True):
            raise DiscussionError("recovery_action_unavailable")

    def abandon(self, run, task, row, body):
        if body["native_id"] != row["native_id"]:
            raise DiscussionError("stale_attempt")
        if "abandon" not in self.recovery_actions(run, task, row, accepting=False, record=True):
            raise DiscussionError("recovery_action_unavailable")
        self.turns.abandon(row)


class InstanceExecution(SessionExecution):
    def __init__(self, context, attempts, *, activity_changed=None):
        super().__init__(context, attempts, NativeTurns(context, attempts, activity_changed=activity_changed))

    def approval_question(self, row):
        return self.turns.approval_question(row)

    def initialize(self, run, members):
        for member in members:
            if run["table_id"] is not None:
                live = self.context.resolve_member(run, member)
                if any(live[k] != member[k] for k in ("persona_id", "profile")):
                    raise DiscussionError("profile_binding_changed")
            self.context.ensure_session(run, member)

    def answer(self, run, member, row, key, body, callback):
        row = self.attempts.answer(run["run_id"], body["task_id"], body["generation"],
            expected_native_id=body["native_id"], key=key, answer=body["answer"])
        self.turns.launch(run, member, row, callback)


class RetiredGroupTurns:
    """A legacy profile-group room's turns, after the profile-scoped conversation path was retired
    (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT, owner 2026-11-21 "yea retire the old
    path"). Nothing can run one: a turn the room still shows as unsettled ran on a worker that is gone,
    so it reads as failed ``profile_group_retired`` — which is what lets the room pause. Its room log
    and receipts are kept."""

    REASON = "profile_group_retired"

    def __init__(self, attempts):
        self.attempts = attempts

    def recover(self, row, *, fresh=False, wait=True, record=True):
        current = row if fresh else (self.attempts.get(row["run_id"], row["task_id"], row["generation"]) or row)
        if current["stage"] == "terminal":
            return current
        answer = {"stage": "terminal", "question": None, "receipt": {"status": "failed", "text": "",
                  "error": self.REASON, "message_id": current["native_id"]}}
        if not record:
            return {**current, **answer}
        # MUTATION: return the row unchanged here and test_a_retired_groups_unsettled_turn_reads_failed reddens.
        self.attempts.update(current, **answer)
        return self.attempts.get(current["run_id"], current["task_id"], current["generation"])

    def is_live(self, row):
        return False

    def execution_absent(self, row, *, record=True):
        return True

    def launch(self, run, member, row, on_terminal=None):
        raise DiscussionError(self.REASON)

    def interrupt(self, row):
        self.recover(row)
        return True

    def abandon(self, row):
        return None

    def close(self):
        return None


class RetiredGroupExecution(SessionExecution):
    def __init__(self, context, attempts):
        super().__init__(context, attempts, RetiredGroupTurns(attempts))

    def recovery_actions(self, run, task, row, *, accepting, record=False):
        return ()

    def initialize(self, run, members):
        raise DiscussionError(RetiredGroupTurns.REASON)  # never reached: ``_bring_to_hosted`` skips one


class Executions:
    def __init__(self, context, attempts, *, activity_changed=None):
        self.instances = InstanceExecution(context, attempts, activity_changed=activity_changed)
        self.retired_groups = RetiredGroupExecution(context, attempts)

    def for_run(self, run):
        return self.retired_groups if "group" in run["initial"] else self.instances

    def close(self):
        self.instances.turns.close()

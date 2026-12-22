"""The discussion execution adapter: native member turns on the room scheduler and command log."""
from __future__ import annotations

from .authority_members import AuthorityExecution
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
        # ``record`` is the adapter contract: NativeTurns folds a view in memory.
        return self.turns.recover(row, fresh=True, wait=False, record=record)

    def attempt_rows(self, run_id):
        """Every attempt of ``run_id`` on ONE connection, keyed ``(task_id, generation)`` for ``row``."""
        return {(row["task_id"], row["generation"]): row for row in self.attempts.rows(run_id)}

    def approval_question(self, row):
        return None

    def unresolved(self, row):
        """``row`` comes from ``row`` (recovered from a fresh read), so its re-check does not read it again."""
        return row is not None and (self.turns.is_live(row) or self.turns.recover(row, fresh=True)["stage"] != "terminal")

    def settle_dead(self, run_id, tasks, reconcile):
        """A turn whose serve died is a normal turn in a normal chat (owner 2026-12-21): the room's next command
        settles it failed, so a message, a stop or a removal is never held by it."""
        attempts = self.attempt_rows(run_id)
        for task in tasks:
            if task["status"] not in {"indeterminate", "deferred"}:
                continue
            row = self.row(run_id, task, attempts)
            if row is None or row["stage"] == "terminal" or not self.turns.execution_absent(row):
                continue
            try:
                self.turns.abandon(row)
            except DiscussionError:
                continue  # another owner settled it first
            reconcile(task["identity"])


class InstanceExecution(SessionExecution):
    def __init__(self, context, attempts, *, activity_changed=None, stop_revoked=None):
        super().__init__(context, attempts, NativeTurns(context, attempts, activity_changed=activity_changed, stop_revoked=stop_revoked))

    def approval_question(self, row):
        return self.turns.approval_question(row)

    def ensure_session(self, run, member):
        self.context.ensure_session(run, member)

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


    def member_model(self, _member, target):
        from agent_runtime.chat_verbs import operator_model_facts

        return operator_model_facts(target)

    def select_member_model(self, _member, request, _key, claim):
        from agent_runtime.chat_verbs import select_member_model

        select_member_model(request, claim=claim)


class Executions:
    def __init__(self, context, attempts, *, runs, store=None, authority=None, activity_changed=None, stop_revoked=None):
        told = {"activity_changed": activity_changed, "stop_revoked": stop_revoked}
        self.instances = (InstanceExecution(context, attempts, **told) if authority is None
                          else AuthorityExecution(context, runs, authority, store, **told))

    def for_run(self, run):
        return self.instances

    def close(self):
        self.instances.turns.close()

"""Every Work refusal, one enum (plan ``work-on-markdown-2026-10-18.md`` §6.1, §8).

The first six are the board wire's original refusals (``invalid_request`` .. ``work_outcome_unknown``);
the rest are the write path's step-table branches (§5) and the default brain's, then the dispatcher contracts' (B1 extended it with the scheduler's; each contract names
its own subset as ``REFUSALS`` in ``source.py``, ``executor.py`` and ``scheduler.py``).
"""

from __future__ import annotations

from enum import StrEnum

from agent_runtime.vocabulary import ERR_INVALID_PARAMS, ERR_NOT_FOUND, Refusal

__layer__ = "models"
__all__ = ["Reason", "WorkRefused"]


class Reason(StrEnum):
    INVALID = "invalid_request"
    OWNER_CHANGED = "work_owner_changed"
    UNAVAILABLE = "work_unavailable"
    CONFLICT = "idempotency_conflict"
    DENIED = "scope_denied"
    UNKNOWN = "work_outcome_unknown"
    ROW_GONE = "row_gone"
    ALREADY_TAKEN = "already_taken"
    NOT_CLAIMANT = "not_claimant"
    ID_EXISTS = "id_exists"
    PUSH_CONTENDED = "push_contended"
    PUSH_REFUSED = "push_refused"
    SLOT_UNBOUND = "slot_unbound"
    GRAMMAR_INVALID = "grammar_invalid"
    NOTE_MISSING = "note_missing"
    BRANCH_MISSING = "branch_missing"
    REMOTE_MISSING = "remote_missing"
    FETCH_FAILED = "fetch_failed"
    WORKTREE_FAILED = "worktree_failed"
    WORKTREE_DIRTY = "worktree_dirty"
    COMMIT_FAILED = "commit_failed"
    GIT_UNAVAILABLE = "git_unavailable"
    MACHINE_UNIDENTIFIED = "machine_identity_unavailable"
    NO_BRAIN = "no_brain"
    ASSIGNEE_UNKNOWN = "assignee_unknown"
    NOT_BUILT = "not_built"
    # The executor's refusals (dispatcher plan §2.2; W3 adds them, B1 extends the enum).
    PERSONA_UNAVAILABLE = "persona_unavailable"
    DRAIN_BEGUN = "drain_begun"
    GOAL_MODE_UNSUPPORTED = "goal_mode_unsupported"
    CAP_REACHED = "cap_reached"
    EXECUTOR_BUSY = "executor_busy"
    DOOR_UNBOUND = "door_unbound"
    # The scheduler's refusals (dispatcher plan §2.3; B1).
    SCHEDULE_INVALID = "schedule_invalid"
    AUTOMATION_OFF = "automation_off"
    NOT_OWNER_MACHINE = "not_owner_machine"
    # ``runtime.schedule.pause | resume`` on a key nothing is armed under.
    SCHEDULE_NOT_FOUND = "schedule_not_found"
    # The goal door's (dispatcher plan §5; B3): a verb that needs a goal on a root holding none.
    NO_GOAL = "no_goal"
    # The batch dispatcher's (dispatcher plan §3; B2): a plan that cannot be made, a lane with no
    # persona, a move the state table does not hold, a second landing on this machine, an unknown batch.
    PLAN_REFUSED = "plan_refused"
    PERSONA_UNRESOLVED = "persona_unresolved"
    STATE_TRANSITION_INVALID = "state_transition_invalid"
    LANDING_IN_PROGRESS = "landing_in_progress"
    BATCH_MISSING = "batch_missing"
    # ``approve`` with no green code-run gate receipt for the landing HEAD (RT-BATCH-GATE-RECEIPT).
    GATE_NOT_GREEN = "gate_not_green"
    # The default brain's promotion to a remote (p10-work §2.4, RT-WORK-DEFAULT-BRAIN-REMOTE).
    NEEDS_GIT_ACCOUNT = "needs_git_account"
    REMOTE_EXISTS = "remote_exists"
    GIT_HOST_UNSUPPORTED = "git_host_unsupported"
    TOKEN_SCOPE = "token_scope"
    HOST_UNREACHABLE = "host_unreachable"
    REMOTE_DIVERGED = "remote_diverged"
    URL_MISMATCH = "url_mismatch"
    # A lent skill set with a skill that does not resolve or cannot load (p10-work S1, RT-ETERNIA-SKILLS-LENDS-SKILLS).
    SKILLS_NOT_LOADABLE = "skills_not_loadable"
    # Hermes's worktree index stays unreadable after it was moved aside once (RT-WORK-INDEX-SELF-HEAL).
    INDEX_CORRUPT = "index_corrupt"
    # Hermes's worktree ``index.lock`` is held by a live git (a stale one is moved aside; RT-WORK-LIST-ONE-BOARD-REFUSAL).
    INDEX_LOCKED = "index_locked"
    # ``runtime.work.pull`` on a bound folder that is not a git checkout (RT-WORK-PULL-PROJECT-CHECKOUT).
    NOT_A_REPO = "not_a_repo"
    # ``runtime.work.move`` with a ``revision`` the row no longer carries (RT-WORK-MOVE-ROW-COLUMN).
    ROW_CHANGED = "row_changed"
    # ``runtime.work.claim`` of a subtask whose task is not READY (RT-QUEUE-TASKS-GRAMMAR; launcher plan
    # QUEUE_TASKS_AND_SUBTASKS_2026-11-09 D3): the task's status is the owner's lever over every subtask.
    TASK_NOT_READY = "task_not_ready"

    BOARD_STALE = "board_stale"
    ROW_ARCHIVED = "row_archived"
    DROP_NOT_ALLOWED = "drop_not_allowed"
    BATCH_OWNS_ROW = "batch_owns_row"
    ACTION_NOT_OFFERED = "action_not_offered"
    RUN_UNVERIFIED = "run_unverified"
    RESTART_UNSUPPORTED = "restart_unsupported"
    SYNC_CHANGED = "sync_changed"
    BATCH_SCOPE_CHANGED = "batch_scope_changed"
    BATCH_NOT_QUIESCENT = "batch_not_quiescent"
    BATCH_CLAIMS_UNRESOLVED = "batch_claims_unresolved"
    BATCH_HAS_WORK = "batch_has_work"
    WORKSPACE_NOT_FOUND = "workspace_not_found"
    REALM_PUBLISH_DENIED = "realm_publish_denied"
    BOARD_UNAVAILABLE = "board_unavailable"
    BOARD_LINK_LIMIT = "board_link_limit"
    BOARD_ALREADY_LINKED = "board_already_linked"
    BOARD_NOT_LINKED = "board_not_linked"
    LINKS_CHANGED = "links_changed"
    LINK_AUTHORITY_UNAVAILABLE = "link_authority_unavailable"
    TARGET_UNAVAILABLE = "target_unavailable"
    TARGET_CHANGED = "target_changed"
    CURSOR_INVALID = "cursor_invalid"
    COPY_NOT_ALLOWED = "copy_not_allowed"
    COPY_SOURCE_UNAVAILABLE = "copy_source_unavailable"


class WorkRefused(Refusal, ValueError):
    """A Work request refused with a typed ``reason`` (the wire word) and an optional ``detail``."""

    wire_codes = {Reason.NO_GOAL.value: ERR_NOT_FOUND, Reason.SCHEDULE_INVALID.value: ERR_INVALID_PARAMS}

    def __init__(self, reason: Reason, detail: str = "", *, data: dict | None = None) -> None:
        super().__init__(detail or reason.value)
        self.reason = reason
        self.detail = detail
        #: Typed fields the wire carries beside ``reason`` / ``detail`` (``rejected_skills``).
        self.data = dict(data or {})

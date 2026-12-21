"""Work on the workspace todo boards: tasks, their claims and outcomes, schedules, a task's
lanes landed together as a batch, and an agent authoring a git course.

The door of the fork feature ``work``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``boards/``: the workspace todo boards over the console RPC lane (scope and refusals, the board and writer
  adapters, authorization; the Task and batch RPC methods over them are the serve's ``rpc_methods/work_tasks.py`` and
  ``rpc_methods/batch.py``), the boards themselves (``boards/work_store/``: rows, claims, the
  writer, schedules, row turns) and a batch's landing (``boards/batch/``).
- ``course/``: an agent authoring a git course: the course's checkout, commits on an authoring branch and its pull
  request, and the persona tools over them (registered by ``tools/course_tool.py``).

Its modules:

- ``locations``: where work keeps its machine-local files: each workspace's work tree (default brain, worktrees,
  runs), armed schedules, and the git course checkouts with their authoring worktrees.
- ``tools/course_tool.py``: registers the course persona tools (checkout, commit, pull request) as a builtin
  toolset, the handlers calling ``course/course_tool``.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "SCHEDULE_MANAGE_SCHEMA": "agent_runtime.work.boards.work_store.schedule_tool",
    "activity": "agent_runtime.work.boards.work_store.activity",
    "apply": "agent_runtime.work.boards.work_store.grammar.edits",
    "archive_note_for": "agent_runtime.work.boards.work_store.grammar.notes",
    "archive_notes": "agent_runtime.work.boards.work_store.board",
    "assignee": "agent_runtime.work.boards.assignee",
    "BATCH_OPERATIONS": "agent_runtime.work.boards.batch.requests",
    "batch_request": "agent_runtime.work.boards.batch.requests",
    "blockers_of": "agent_runtime.work.boards.work_store.wake",
    "Board": "agent_runtime.work.boards.work_store.board",
    "board": "agent_runtime.work.boards.work_store.board",
    "board_rows": "agent_runtime.work.boards.work_store.board",
    "brain_dir_of": "agent_runtime.work.boards.work_store.board",
    "brain_paths": "agent_runtime.work.boards.work_store.brain_paths",
    "brain_paths_changed": "agent_runtime.work.boards.work_store.brain_paths:changed",
    "BRAIN_QUEUE_DIRS": "agent_runtime.work.boards.work_store.tasks",
    "brain_siblings": "agent_runtime.work.boards.work_store.close_step",
    "brains": "agent_runtime.work.boards.work_store.close_step",
    "checkout": "agent_runtime.work.course.course_authoring",
    "checkout_remote": "agent_runtime.work.boards.work_store.checkout_remote",
    "checkout_remote_state": "agent_runtime.work.boards.work_store.checkout_remote",
    "checkout_token": "agent_runtime.work.boards.work_store.worktrees",
    "Claim": "agent_runtime.work.boards.work_store.grammar.rows",
    "claim_mark": "agent_runtime.work.boards.work_store.grammar.defects",
    "close_and_step": "agent_runtime.work.boards.work_store.close_step",
    "commit": "agent_runtime.work.course.course_authoring",
    "course_authoring": "agent_runtime.work.course.course_authoring",
    "course_checkout_dir": "agent_runtime.work.locations",
    "course_tool": "agent_runtime.work.course.course_tool",
    "course_worktrees_dir": "agent_runtime.work.locations",
    "CourseRefusal": "agent_runtime.work.course.course_authoring",
    "CourseRefused": "agent_runtime.work.course.course_authoring",
    "declared_boards": "agent_runtime.work.boards.work_store.board",
    "default_board": "agent_runtime.work.boards.work_store.board",
    "default_brain": "agent_runtime.work.boards.work_store.default_brain",
    "default_brain_dir": "agent_runtime.work.locations",
    "DEFAULT_BRAIN_QUEUE_DIR": "agent_runtime.work.boards.work_store.board",
    "DEFAULT_BRAIN_SLOT": "agent_runtime.work.boards.work_store.board",
    "detach_left_remote": "agent_runtime.work.boards.work_store.brain_remote",
    "drop_worktrees": "agent_runtime.work.boards.work_store.worktrees",
    "engine": "agent_runtime.work.boards.work_store.engine",
    "engine_hooks": "agent_runtime.work.boards.serve_hooks",
    "ensure_default_brain": "agent_runtime.work.boards.work_store.default_brain",
    "execute": "agent_runtime.work.boards.work_store.schedule_ops",
    "field_waiters_of": "agent_runtime.work.boards.work_store.waits",
    "find": "agent_runtime.work.boards.work_store.grammar.rows",
    "git_shipped": "agent_runtime.work.boards.work_store.worktrees",
    "goal_turns": "agent_runtime.work.boards.work_store.goal_turns",
    "grammar": "agent_runtime.work.boards.work_store.grammar",
    "handle_schedule_manage": "agent_runtime.work.boards.work_store.schedule_tool",
    "home_scope": "agent_runtime.work.boards.work_store.engine",
    "IDENTITY_PAIRS": "agent_runtime.work.boards.work_store.brain_skeleton",
    "is_note_file": "agent_runtime.work.boards.work_store.queue_notes",
    "is_queue": "agent_runtime.work.boards.work_store.grammar.notes",
    "is_queue_archive": "agent_runtime.work.boards.work_store.grammar.notes",
    "KEY": "agent_runtime.work.boards.work_store.scheduler",
    "listing": "agent_runtime.work.boards.listing",
    "listing_line": "agent_runtime.work.boards.work_store.waits",
    "live_rows": "agent_runtime.work.boards.work_store.close_step",
    "make_checkout_remote": "agent_runtime.work.boards.work_store.checkout_remote",
    "model": "agent_runtime.work.boards.model",
    "note_history": "agent_runtime.work.boards.work_store.note_history",
    "note_label": "agent_runtime.work.boards.work_store.queue_notes",
    "note_paths": "agent_runtime.work.boards.work_store.queue_notes",
    "observed": "agent_runtime.work.boards.sync",
    "Op": "agent_runtime.work.boards.work_store.grammar.rows",
    "OPERATOR": "agent_runtime.work.boards.work_store.models",
    "OPS": "agent_runtime.work.boards.work_store.schedule_ops",
    "OUTCOME_REPO": "agent_runtime.work.boards.work_store.grammar.rows",
    "OutcomeKind": "agent_runtime.work.boards.work_store.grammar.rows",
    "owning_task": "agent_runtime.work.boards.work_store.tasks",
    "parked_task": "agent_runtime.work.boards.work_store.tasks",
    "parse_credential": "agent_runtime.work.course.course_authoring",
    "parse_note": "agent_runtime.work.boards.work_store.grammar.notes",
    "parse_row": "agent_runtime.work.boards.work_store.grammar.notes",
    "parse_waits": "agent_runtime.work.boards.work_store.grammar.waits",
    "PERSONAL_BOARD_ID": "agent_runtime.work.boards.work_store.board",
    "PersonaPrompt": "agent_runtime.work.boards.work_store.scheduler",
    "PersonaTurnExecutor": "agent_runtime.work.boards.work_store.persona_turn",
    "preferred": "agent_runtime.work.boards.work_store.board",
    "pull_checkout": "agent_runtime.work.boards.work_store.checkout_remote",
    "pull_request": "agent_runtime.work.course.course_authoring",
    "queue_dir_of": "agent_runtime.work.boards.work_store.queue_notes",
    "QUEUE_NOTE": "agent_runtime.work.boards.work_store.brain_skeleton",
    "read_activity": "agent_runtime.work.boards.work_store.activity",
    "read_binding": "agent_runtime.work.boards.work_store.board",
    "READ_METHOD_PARAMS": "agent_runtime.work.boards.model",
    "Reason": "agent_runtime.work.boards.work_store.reasons",
    "Receipt": "agent_runtime.work.boards.work_store.writer",
    "record_chat_turn": "agent_runtime.work.boards.work_store.activity",
    "record_view": "agent_runtime.work.boards.work_store.activity",
    "register_brain_paths_listener": "agent_runtime.work.boards.work_store.brain_paths",
    "REMOTE_OFFERED": "agent_runtime.work.boards.work_store.brain_remote",
    "REQUEST_ID": "agent_runtime.work.boards.work_store.writer",
    "ROW": "agent_runtime.work.boards.work_store.grammar.rows",
    "Row": "agent_runtime.work.boards.work_store.grammar.rows",
    "row_defects": "agent_runtime.work.boards.work_store.grammar.defects",
    "RowOp": "agent_runtime.work.boards.work_store.writer",
    "RowRef": "agent_runtime.work.boards.work_store.grammar.rows",
    "RunAssignment": "agent_runtime.work.boards.work_store.scheduler",
    "RunTask": "agent_runtime.work.boards.work_store.scheduler",
    "schedule_ops": "agent_runtime.work.boards.work_store.schedule_ops",
    "schedule_store": "agent_runtime.work.boards.work_store.schedule_store",
    "SCHEDULE_TOOLSET": "agent_runtime.work.boards.work_store.schedule_tool",
    "scheduler": "agent_runtime.work.boards.work_store.scheduler",
    "schedules_dir": "agent_runtime.work.locations",
    "SEPARATOR": "agent_runtime.work.boards.work_store.grammar.rows",
    "scheduler_hooks": "agent_runtime.work.boards.serve_hooks",
    "ServeTickScheduler": "agent_runtime.work.boards.work_store.serve_scheduler",
    "service": "agent_runtime.work.boards.service",
    "sibling_checkout": "agent_runtime.work.boards.work_store.sibling_queues",
    "sibling_has_commit": "agent_runtime.work.boards.work_store.sibling_queues",
    "SIBLING_QUEUE_DIRS": "agent_runtime.work.boards.work_store.tasks",
    "SIBLING_REPOS": "agent_runtime.work.boards.work_store.tasks",
    "sibling_rows": "agent_runtime.work.boards.work_store.sibling_queues",
    "siblings_visible": "agent_runtime.work.boards.work_store.tasks",
    "skeleton": "agent_runtime.work.boards.work_store.brain_skeleton",
    "split_segments": "agent_runtime.work.boards.work_store.grammar.rows",
    "start_schedule_ticker": "agent_runtime.work.boards.work_store.serve_scheduler",
    "Status": "agent_runtime.work.boards.work_store.grammar.rows",
    "store": "agent_runtime.work.boards.store",
    "subtasks_of": "agent_runtime.work.boards.work_store.tasks",
    "sync": "agent_runtime.work.boards.sync",
    "Synced": "agent_runtime.work.boards.sync",
    "synced": "agent_runtime.work.boards.sync",
    "task_holds_subtasks": "agent_runtime.work.boards.work_store.tasks",
    "task_of": "agent_runtime.work.boards.work_store.tasks",
    "task_refuses_done": "agent_runtime.work.boards.work_store.tasks",
    "tasks": "agent_runtime.work.boards.work_store.tasks",
    "text": "agent_runtime.work.boards.model",
    "this_machine": "agent_runtime.work.boards.work_store.brain_skeleton",
    "Trigger": "agent_runtime.work.boards.work_store.scheduler",
    "TriggerKind": "agent_runtime.work.boards.work_store.scheduler",
    "until_done": "agent_runtime.work.boards.work_store.until_done",
    "VERB_LOCK": "agent_runtime.work.course.course_authoring",
    "WaitTarget": "agent_runtime.work.boards.work_store.grammar.waits",
    "wire": "agent_runtime.work.boards.wire",
    "work_dir": "agent_runtime.work.locations",
    "WORK_DIRNAME": "agent_runtime.work.locations",
    "WORK_ID": "agent_runtime.work.boards.work_store.grammar.rows",
    "conversation_targets": "agent_runtime.work.boards.service",
    "WORK_METHODS": "agent_runtime.work.boards.model",
    "BATCH_METHOD_PARAMS": "agent_runtime.work.boards.model",
    "work_request": "agent_runtime.work.boards.service",
    "work_workspace_dir": "agent_runtime.work.locations",
    "work_worktree_dir": "agent_runtime.work.locations",
    "work_worktrees_dir": "agent_runtime.work.locations",
    "fire_row": "agent_runtime.work.boards.work_store.engine",
    "live_runs": "agent_runtime.work.boards.work_store.persona_turn",
    "WORK_ROW_SCHEMA": "agent_runtime.work.boards.row_tool",
    "WORK_ROW_TOOL": "agent_runtime.work.boards.row_tool",
    "handle_work_row": "agent_runtime.work.boards.row_tool",
    "WorkRefused": "agent_runtime.work.boards.work_store.reasons",
    "WorkScope": "agent_runtime.work.boards.model",
    "workspace_boards": "agent_runtime.work.boards.work_store.board",
    "workspace_ids": "agent_runtime.work.boards.work_store.board",
    "write_task_defects": "agent_runtime.work.boards.work_store.tasks",
    "writer": "agent_runtime.work.boards.work_store.writer",
    "Writer": "agent_runtime.work.boards.work_store.writer",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

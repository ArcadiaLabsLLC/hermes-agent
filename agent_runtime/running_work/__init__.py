"""Work agents hand each other and what runs in the background: dispatched tasks and their delivery, what is running
now, builds, and cancelling or restarting it.

The door of the fork feature ``running-work``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``running/``: what is running now: running work of every kind (the lanes, the rows, the projection, scoped and
  settled reads, approval and process presence), its builds (``running/builds/``), and cancelling or restarting it.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_append_approval_event": "agent_runtime.running_work.running.approval_presence",
    "_cancel_is_superseded": "agent_runtime.running_work.running.surface",
    "_CHECKPOINT_FILENAME": "agent_runtime.running_work.running.vocabulary",
    "_pid_identity": "agent_runtime.running_work.running.ownership",
    "_source": "agent_runtime.running_work.running.rows",
    "_STATE_DB_FILENAME": "agent_runtime.running_work.running.vocabulary",
    "_sub": "agent_runtime.running_work.running.lanes_build",
    "APPROVAL_PRESENCE_EVENT_TYPES": "agent_runtime.running_work.running.approval_presence",
    "approval_raised": "agent_runtime.running_work.running.approval_presence",
    "background_work_homes": "agent_runtime.running_work.running.ownership",
    "boot_builds": "agent_runtime.running_work.running.builds.sweep",
    "bounded_operator_text": "agent_runtime.running_work.running.rows",
    "build_extra": "agent_runtime.running_work.running.build_rows",
    "build_registry_record_paths": "agent_runtime.running_work.running.ownership",
    "build_row": "agent_runtime.running_work.running.build_rows",
    "build_rows": "agent_runtime.running_work.running.builds.sweep",
    "build_running_work": "agent_runtime.running_work.running.surface",
    "BUILD_RUNNING_WORK_EVENT_TYPES": "agent_runtime.running_work.running.builds.vocabulary",
    "BuildFacts": "agent_runtime.running_work.running.build_rows",
    "BuildLane": "agent_runtime.running_work.running.lanes_build",
    "cancel_work": "agent_runtime.running_work.running.surface",
    "control": "agent_runtime.running_work.running.builds.control",
    "detect": "agent_runtime.running_work.running.builds.detect",
    "DetectScan": "agent_runtime.running_work.running.builds.detect",
    "DispatchLane": "agent_runtime.running_work.running.lanes_chat",
    "ended": "agent_runtime.running_work.running.ended",
    "EVENT_APPROVAL_RAISED": "agent_runtime.running_work.running.approval_presence",
    "EVENT_APPROVAL_SETTLED": "agent_runtime.running_work.running.approval_presence",
    "EVENT_BUILD_LIVENESS_CHANGED": "agent_runtime.running_work.running.builds.vocabulary",
    "EVENT_PROCESS_ENDED": "agent_runtime.running_work.running.process_presence",
    "EVENT_PROCESS_STARTED": "agent_runtime.running_work.running.process_presence",
    "find_work_row": "agent_runtime.running_work.running.surface",
    "flutter_argv": "agent_runtime.running_work.running.builds.flutter_argv",
    "flutter_builds": "agent_runtime.running_work.running.builds.flutter_argv",
    "FlutterBuild": "agent_runtime.running_work.running.builds.flutter_argv",
    "history": "agent_runtime.running_work.running.builds.history",
    "install_process_presence": "agent_runtime.running_work.running.process_presence",
    "KIND_CHAT_TURN": "agent_runtime.running_work.running.vocabulary",
    "KIND_CRON_JOB": "agent_runtime.running_work.running.vocabulary",
    "KIND_DELEGATION": "agent_runtime.running_work.running.vocabulary",
    "KIND_DISPATCH": "agent_runtime.running_work.running.vocabulary",
    "KIND_MESSAGING_TURN": "agent_runtime.running_work.running.vocabulary",
    "KIND_SCHEDULED_TURN": "agent_runtime.running_work.running.vocabulary",
    "KIND_TERMINAL": "agent_runtime.running_work.running.vocabulary",
    "KIND_TOOL_CALL": "agent_runtime.running_work.running.vocabulary",
    "lanes_build": "agent_runtime.running_work.running.lanes_build",
    "lanes_cron_ledger": "agent_runtime.running_work.running.lanes_cron_ledger",
    "lanes_chat": "agent_runtime.running_work.running.lanes_chat",
    "lanes_process": "agent_runtime.running_work.running.lanes_process",
    "new_record": "agent_runtime.running_work.running.builds.registry",
    "observe_turn_approvals": "agent_runtime.running_work.running.approval_presence",
    "ownership": "agent_runtime.running_work.running.ownership",
    "parse_settled_revision": "agent_runtime.running_work.running.settled_dispatches:parse_revision",
    "PEEK_TAIL_LIMIT": "agent_runtime.running_work.running.vocabulary",
    "peek_work": "agent_runtime.running_work.running.surface",
    "PHASE_CHECKING": "agent_runtime.running_work.running.vocabulary",
    "PID_DEAD": "agent_runtime.running_work.running.vocabulary",
    "PID_RECYCLED": "agent_runtime.running_work.running.vocabulary",
    "PID_VERIFIED": "agent_runtime.running_work.running.vocabulary",
    "process_presence": "agent_runtime.running_work.running.process_presence",
    "PROCESS_PRESENCE_EVENT_TYPES": "agent_runtime.running_work.running.process_presence",
    "PROGRESS": "agent_runtime.running_work.running.builds.liveness",
    "projection": "agent_runtime.running_work.running.projection",
    "read_settled_dispatches": "agent_runtime.running_work.running.settled_dispatches",
    "readable_log_path": "agent_runtime.running_work.running.builds.registry",
    "recognizer_flutter": "agent_runtime.running_work.running.builds.recognizer_flutter",
    "registry": "agent_runtime.running_work.running.builds.registry",
    "registry_dir": "agent_runtime.running_work.running.builds.registry",
    "REGISTRY_DIR_ENV": "agent_runtime.running_work.running.builds.vocabulary",
    "REGISTRY_SCHEMA_VERSION": "agent_runtime.running_work.running.builds.vocabulary",
    "restart_build": "agent_runtime.running_work.running.builds.control",
    "RowContext": "agent_runtime.running_work.running.row_context",
    "running_work_in_scope": "agent_runtime.running_work.running.scoped",
    "running_work_listing": "agent_runtime.running_work.running.surface",
    "rows": "agent_runtime.running_work.running.rows",
    "RUNNING_WORK_SOURCES": "agent_runtime.running_work.running.vocabulary",
    "running_work_store_paths": "agent_runtime.running_work.running.ownership",
    "SCOPE_KEYS": "agent_runtime.running_work.running.scoped",
    "SOURCE_ANNOUNCED": "agent_runtime.running_work.running.builds.vocabulary",
    "SOURCE_OK": "agent_runtime.running_work.running.vocabulary",
    "SOURCE_UNAVAILABLE": "agent_runtime.running_work.running.vocabulary",
    "split_work_id": "agent_runtime.running_work.running.surface",
    "STATUS_RUNNING": "agent_runtime.running_work.running.vocabulary",
    "STATUS_STALLED": "agent_runtime.running_work.running.vocabulary",
    "STATUS_STALLING": "agent_runtime.running_work.running.vocabulary",
    "STATUS_UNKNOWN": "agent_runtime.running_work.running.vocabulary",
    "surface": "agent_runtime.running_work.running.surface",
    "sweep": "agent_runtime.running_work.running.builds.sweep",
    "TAIL_PREVIEW_LIMIT": "agent_runtime.running_work.running.vocabulary",
    "TerminalLane": "agent_runtime.running_work.running.lanes_process",
    "UNKNOWN_ARTIFACT_UNLOCATED": "agent_runtime.running_work.running.builds.unknowns",
    "UNKNOWN_SLOT_PROBE_UNKNOWN": "agent_runtime.running_work.running.builds.unknowns",
    "UNKNOWN_SLOT_UNBOUND_HERE": "agent_runtime.running_work.running.builds.unknowns",
    "UNKNOWN_STAGE_LINE_UNRECOGNIZED": "agent_runtime.running_work.running.builds.unknowns",
    "unknowns": "agent_runtime.running_work.running.builds.unknowns",
    "UnknownsIndex": "agent_runtime.running_work.running.builds.unknowns",
    "UnknownWorkKind": "agent_runtime.running_work.running.surface",
    "vocabulary": "agent_runtime.running_work.running.vocabulary",
    "work_row": "agent_runtime.running_work.running.rows",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

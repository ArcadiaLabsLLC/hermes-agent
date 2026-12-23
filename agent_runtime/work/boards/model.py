"""Immutable Work scope and bounded wire values.

A Work owner is a WORKSPACE (plan ``work-on-markdown-2026-10-18.md`` §6.2): its todo board is the
brain queue notes of every repo slot it binds. The general todo (plan ``general-todo-2026-10-25.md``
§2.2) adds a board ``kind``: ``workspace`` (that), ``personal`` (the operator's machine-local board, one
per namespace) and ``agent`` (a VIEW — the rows assigned to one persona instance across the boards it
can see; never an owner, never storage). A refusal is the work store's ``Reason`` / ``WorkRefused``
(``work_store/reasons.py``).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "models"
__all__ = ["BOARD_KINDS", "KIND_AGENT", "KIND_PERSONAL", "KIND_WORKSPACE", "OPERATIONS", "READ_METHOD_PARAMS",
           "WorkScope", "refuse_a_board_it_may_not_read", "text"]

#: The keys the three READ methods honour, published in the rpc manifest's ``params`` block so a passive
#: reader sees ``observe`` in the greeting before its first call (RT-WORK-OBSERVE-MANIFEST-PARAMS: an older
#: runtime answers ``capabilities`` by provisioning). Sorted; ``service`` / ``store`` / ``context`` read them.
_SCOPED = ("client_scope", "conversation", "install_id", "owner")
_READS: dict[str, tuple[str, ...]] = {
    "runtime.work.capabilities": ("observe",),
    "runtime.work.inspect": tuple(sorted((*_SCOPED, "board_kind", "history_month", "kind", "observe", "slot", "stale_ok", "task_id"))),
    "runtime.work.list": tuple(sorted((*_SCOPED, "board_kind", "history_month", "assignee", "group", "kind", "observe", "slot", "stale_ok", "status",
                                       "view"))),
}

#: What an owner advertises on the wire (``capabilities`` / ``context`` are not owner operations).
OPERATIONS = ("inspect", "start", "edit", "assign", "claim", "release", "set_status", "move", "answer", "pull", "done", "close", "create_brain", "lend_skills",
              "board_links", "link_board", "unlink_board", "copy_spec")
WORK_METHODS = ("capabilities", "context", "list", *OPERATIONS)
_LINKS = ("client_scope", "credential", "install_id", "owner", "workspace_id")
_CHANGE = tuple(sorted((*_LINKS, "board", "request_id", "revision")))
_CHANGES = {
    "runtime.work.board_links": _LINKS,
    "runtime.work.create_brain": ("client_scope", "install_id", "kind", "owner", "promote", "request_id", "slot"),
    "runtime.work.pull": ("client_scope", "install_id", "kind", "owner", "request_id", "slot", "sync_guard"),
    "runtime.work.link_board": _CHANGE,
    "runtime.work.unlink_board": _CHANGE,
    "runtime.work.copy_spec": ("board_kind", "client_scope", "install_id", "owner"),
    "runtime.operator.conversation.targets": tuple(sorted((*_SCOPED, "slot", "limit", "cursor"))),
    "runtime.work.start": tuple(sorted((*_SCOPED, "assignee", "body", "group", "kind", "note", "request_id",
                                        "slot", "target_id", "title"))),
}
_ROW = (*_SCOPED, "board_kind", "guard", "kind", "note", "request_id", "slot", "task_id")
_ROW_INPUTS = {
    "claim": ("goal_mode", "who"), "release": ("status", "who"), "edit": ("title", "body", "expected_raw", "who"),
    "assign": ("assignee", "expected_raw", "who"), "answer": ("answer", "line", "who"),
    "move": ("drop_id", "line", "persona_instance_id", "question", "reason", "revision", "to", "who"),
    "set_status": ("status", "expected_raw", "who"), "done": ("result", "expected_raw", "who"),
    "close": ("intent", "line", "result", "words", "who"), "lend_skills": ("mode", "skills", "who"),
}
READ_METHOD_PARAMS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    **_READS, **_CHANGES, **{f"runtime.work.{op}": tuple(sorted((*_ROW, *keys))) for op, keys in _ROW_INPUTS.items()},
})
_BATCH = ("batch_id", "client_scope", "install_id", "owner")
BATCH_METHOD_PARAMS = {
    "runtime.batch.status": _BATCH,
    "runtime.batch.stop": tuple(sorted((*_BATCH, "lane", "request_id", "review_id"))),
    "runtime.batch.release": (*_BATCH, "request_id", "review_id"),
}


KIND_WORKSPACE = "workspace"
KIND_PERSONAL = "personal"
KIND_AGENT = "agent"
#: Advertised as ``capabilities.board_kinds``; ``agent`` is answered by ``list`` with ``kind: agent``.
BOARD_KINDS = (KIND_WORKSPACE, KIND_PERSONAL, KIND_AGENT)


def text(value, *, maximum=256, multiline=False):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or "\0" in value or (not multiline and any(ord(c) < 32 for c in value))):
        raise WorkRefused(Reason.INVALID)
    return value


@dataclass(frozen=True)
class WorkScope:
    install: str
    workspace_id: str
    kind: str = KIND_WORKSPACE

    @property
    def owner(self):
        # A workspace owner keeps the fingerprint it always had; the personal board's carries its kind,
        # so it can never answer for a workspace that happens to share its id.
        if self.kind == KIND_WORKSPACE:
            return fingerprint([self.install, self.workspace_id])
        return fingerprint([self.install, self.kind, self.workspace_id])

    def wire(self, label):
        return {"owner": self.owner, "workspace_id": self.workspace_id, "kind": self.kind, "label": label,
                "operations": list(OPERATIONS)}


def binding(board):
    return fingerprint([str(board.checkout), board.clone_url, board.default_branch, board.brain_dir, board.is_default])


def refuse_a_board_it_may_not_read(scope, reads):
    """Refuses a board that is not there and, as one that is not there, a paired account's in a workspace it may not
    read. ``reads``: a workspace id -> True, False, or None when it could not be checked; None for this computer."""
    # MUTATION: leave out *reads* and test_a_paired_account_works_on_no_board_of_a_team_it_is_not_in lists its tasks.
    told = scope is not None and (reads is None or scope.kind != KIND_WORKSPACE or reads(scope.workspace_id))
    if told is None:
        raise WorkRefused(Reason.UNAVAILABLE)
    if not told:
        raise WorkRefused(Reason.OWNER_CHANGED)

"""Compare local content and the last known upstream independently. Never fetch during observation."""
from __future__ import annotations

from dataclasses import replace

from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.row_policy import offer
from agent_runtime.work.boards.work_store.board import notes
from agent_runtime.work.boards.work_store.checkout_remote import checkout_evidence
from agent_runtime.work.boards.work_store.reasons import Reason

__layer__ = "stores"


def _content(board, root):
    return {p.relative_to(root): p.read_text(encoding="utf-8") for p in notes(replace(board, read_root=root))}


def evidence(board, writer, at, principal):
    result = {"basis": "unknown", "checked_at": at, "checkout_head": None, "work_head": None,
              "upstream_head": None, "ahead": None, "behind": None, "dirty": None,
              "comparison": "unavailable", "pull": offer(Reason.SLOT_UNBOUND), "guard": None}
    if writer is None or not board.checkout or not board.read_root:
        return result
    try:
        work = writer._git(["rev-parse", "--verify", "HEAD"], repo=writer.worktree)
        result["work_head"] = work.stdout.strip() if work.returncode == 0 else None
        same = _content(board, board.checkout) == _content(board, board.read_root)
        result["comparison"] = "equal" if same else "different"
        state = checkout_evidence(board.checkout)
        if board.local:
            return {**result, **state, "basis": "local", "pull": offer(Reason.REMOTE_MISSING)}
        reason = (Reason.REMOTE_MISSING if state["behind"] is None else
                  Reason.WORKTREE_DIRTY if state["dirty"] is not False else
                  Reason.REMOTE_DIVERGED if state["ahead"] else
                  None if state["behind"] else Reason.ACTION_NOT_OFFERED)
        result.update(state, basis="last_fetched", pull=offer(reason),
                      guard=fingerprint([principal, board.slot, str(board.checkout), state]))
    except (OSError, UnicodeError):
        result.update(comparison="unavailable", pull=offer(Reason.UNAVAILABLE))
    return result

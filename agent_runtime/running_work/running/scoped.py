"""What is running now in ONE scope, lean: a chat's, an agent's or a workspace's running work.

Row ``RT-PKG-ETERNIA-FOLLOWS-RUNNING-AGENT-TURNS-WITH-ONE-CALL-OR-EVENT`` (Eternia follows running
work by one call, not the snapshot frame; owner 2026-12-03 "make sure we are doing rpc too not
reading from the big frame"). The call ``runtime.work.running.scoped`` answers with this.

* **One owner.** The rows are :func:`~agent_runtime.running_work.running.surface.build_running_work`'s,
  the projection the frame's ``running_work`` section carries; nothing is recomputed here. This
  module only picks the scope's rows and cuts each to its list facts.
* **Scoped** (Eternia runbook "A list call is lean and scoped"): at most one of ``session_id``
  (a chat: the row's owner session), ``persona_instance_id`` (an agent: the row's owner instance)
  or ``workspace_id``. A row's workspace is the one the row names (a chat turn, a request, a
  build), else its owner instance's lane workspace (:class:`RowContext`, the same reader the chat
  lane stamps rows with); a row with neither is in no workspace. With no scope, only the
  :data:`UNSCOPED_RECENT` most recently started rows.
* **Every kind, one call.** ``kind`` narrows to one kind (``chat_turn`` for the boards' live
  runs); there is no turns-only call.
* **A chat's scope is its work and what that work started.** ``session_id`` answers the rows the
  chat owns and every row under them by ``parent_work_id``, whoever owns it: the turn another
  agent runs for an agent request the chat sent (``dispatch:<id>``), and that turn's tool calls
  (row ``RT-PKG-A-CHATS-SCOPED-RUNNING-WORK-INCLUDES-THE-AGENTS-IT-STARTED``). The walk runs over
  the projection this call built; each row is taken once, so a parent cycle ends it. An agent's
  and a workspace's scope are their own rows only.
* **Lean.** Each row is :data:`LEAN_KEYS` plus ``owner``, ``workspace_id``, its kind's
  :data:`KIND_LEAN_KEYS` and the current tool's :data:`CURRENT_TOOL_KEYS` (what a collapsed
  running row shows: the current tool's command, the tool card's clock and limit, Steer, a tool
  call's quiet time and last output line; row
  ``RT-PKG-THE-SCOPED-RUNNING-WORK-ROWS-CARRY-WHAT-ETERNIA-SHOWS-AT-A-GLANCE``).
  The rest (plan, goal, pid, progress, any other kind's command and tail) is
  ``harness work peek``'s, by ``work_id``. Stop and promote are
  ``runtime.work.cancel`` and ``runtime.work.background.promote``, unchanged.
* **Followed by polling.** ``revision`` digests the answer's rows without their ticking keys
  (:data:`TICKING_KEYS`: ``elapsed_seconds``, a tool call's ``seconds_since_output`` and the
  current tool's ``elapsed_seconds``); a caller that sends it back as ``since_revision`` gets
  ``unchanged: true`` and no rows. ``generated_at`` is when the ticking keys were measured (the
  timebase). Why a poll and not a pushed notice: a running row's facts (its current tool, its
  status, a retained ended row leaving) move with no event a notice could ride, so a screen
  showing them re-reads on a clock anyway; the revision makes the quiet reads cheap.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from typing import Any

from agent_runtime.running_work.running.lanes_chat_turn import MODEL_ROUTE
from agent_runtime.running_work.running.lanes_schedule import without_absent_runs
from agent_runtime.running_work.running.row_context import RowContext
from agent_runtime.running_work.running.rows import _iso
from agent_runtime.running_work.running.surface import UnknownWorkKind, build_running_work, running_counts
from agent_runtime.running_work.running.vocabulary import KIND_CHAT_TURN, KIND_DISPATCH, KIND_TOOL_CALL, RUNNING_WORK_KINDS

__layer__ = "lanes"

__all__ = [
    "CURRENT_TOOL_KEYS",
    "KIND_LEAN_KEYS",
    "LEAN_KEYS",
    "SCOPE_KEYS",
    "TICKING_KEYS",
    "UNSCOPED_RECENT",
    "running_work_in_scope",
]

#: The scopes a caller may name, at most one per call.
SCOPE_KEYS = ("session_id", "persona_instance_id", "workspace_id")

#: With no scope the answer is only this many rows, the most recently started (owner 2026-12-03).
UNSCOPED_RECENT = 5

#: The row keys a list row shows, copied as the projection wrote them (absent stays absent).
LEAN_KEYS = (
    "work_id", "kind", "label", "title", "status", "outcome", "started_at", "finished_at",
    "elapsed_seconds", "parent_work_id", "cancellable", "background",
)

#: A kind's own keys its list row shows, copied the same way. A chat turn: whether a steer sent now
#: lands in it, whether it waits for a person (a turn on the session owner) and its model route (owner ruling
#: 2026-12-06). An agent request: where it runs. A tool call: how its card finds it, the tool, its
#: limit, its quiet time and its last output line (the card's clock and the agent's live activity word).
KIND_LEAN_KEYS = {
    KIND_CHAT_TURN: ("steerable", "waiting", MODEL_ROUTE),
    # The target's address and, on a paired machine, its name; facts, not ticking keys.
    KIND_DISPATCH: ("target_address", "target_machine_name"),
    KIND_TOOL_CALL: (
        "tool_call_id", "command", "tool_name", "timeout_seconds", "seconds_since_output", "tail_preview",
    ),
}

#: The current tool's keys a running row shows: what it is, the command it runs (``preview``, the
#: projection's bounded text; row ``RT-PKG-THE-SCOPED-RUNNING-ROW-CARRIES-ITS-CURRENT-TOOLS-COMMAND``),
#: its clock and limit, and promote's facts.
CURRENT_TOOL_KEYS = ("name", "call_id", "preview", "promotable", "elapsed_seconds", "timeout_seconds")

#: Keys that move with the clock alone, left out of ``revision`` (else every poll answers rows).
TICKING_KEYS = ("elapsed_seconds", "seconds_since_output")


def _workspace_of(row: dict[str, Any], context: RowContext) -> str | None:
    if "workspace_id" in row:
        return row.get("workspace_id") or None
    # MUTATION: return None here and test_a_workspace_holds_the_work_its_agents_own reddens.
    return context.workspace((row.get("owner") or {}).get("persona_instance_id")).get("workspace_id")


def _lean(row: dict[str, Any], workspace_id: str | None) -> dict[str, Any]:
    owner = row.get("owner") or {}
    lean = {key: row[key] for key in (*LEAN_KEYS, *KIND_LEAN_KEYS.get(row.get("kind"), ())) if key in row}
    lean["owner"] = {key: owner.get(key) for key in ("persona_id", "persona_instance_id", "session_id")}
    lean["workspace_id"] = workspace_id
    tool = row.get("current_tool")
    if isinstance(tool, dict):
        lean["current_tool"] = {key: tool.get(key) for key in CURRENT_TOOL_KEYS}
    return lean


def _in_scope(row: dict[str, Any], key: str, value: str, workspace_id: str | None) -> bool:
    if key == "workspace_id":
        return workspace_id == value
    return (row.get("owner") or {}).get(key) == value


def _with_descendants(rows: list[dict[str, Any]], held: set[str]) -> set[str]:
    """``held`` plus every row under one of them by ``parent_work_id``, at any depth the rows hold.

    Each row joins once, so a cycle of parents ends the walk; it is bounded by the rows given."""

    children: dict[str, list[str]] = {}
    for row in rows:
        parent = row.get("parent_work_id")
        if parent and row.get("work_id"):
            children.setdefault(str(parent), []).append(str(row["work_id"]))
    reached, frontier = set(held), list(held)
    while frontier:
        for child in children.get(frontier.pop(), ()):
            if child not in reached:
                reached.add(child)
                frontier.append(child)
    return reached


def _still(value: Any) -> Any:
    """``value`` without its ticking keys, at any depth (a row's own and its current tool's)."""

    if isinstance(value, dict):
        return {key: _still(item) for key, item in value.items() if key not in TICKING_KEYS}
    return value


def _revision(rows: list[dict[str, Any]], sources: dict[str, Any], counts: dict[str, int]) -> str:
    still = [_still(row) for row in rows]
    text = json.dumps([still, sources, counts], sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:16]


def running_work_in_scope(
    *, scope: tuple[str, str] | None = None, kind: str = "", since_revision: str = "",
    sees: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    """The scope's running work: ``{scope, rows, sources, counts, generated_at, revision}``; ``counts`` is
    ``surface.running_counts`` over the scope's rows (``runtime.work.running.list``'s shape).

    ``scope`` is ``(key, value)`` with ``key`` in :data:`SCOPE_KEYS`, or ``None`` for the
    :data:`UNSCOPED_RECENT` most recent rows. ``sources`` is each lane's health
    (``{status, reason?}``): an unreadable lane is said, never read as nothing running.
    ``sees`` leaves out the rows a paired account may not see (``build_running_work``).
    ``since_revision`` equal to the answer's revision -> ``{scope, unchanged: true,
    generated_at, revision}``. Raises :class:`UnknownWorkKind` for a kind no lane produces.
    """

    kind = str(kind or "").strip()
    if kind and kind not in RUNNING_WORK_KINDS:
        raise UnknownWorkKind(kind)
    generated_at = _iso(time.time())
    projection = build_running_work(sees=sees, asked=scope if scope and scope[0] != "workspace_id" else None)
    context = RowContext()
    every = [row for row in projection.get("rows") or [] if isinstance(row, dict)]
    placed = [(row, _workspace_of(row, context)) for row in every]
    held = None
    if scope is not None:
        held = {str(row.get("work_id")) for row, workspace_id in placed
                if _in_scope(row, scope[0], scope[1], workspace_id)}
        if scope[0] == "session_id":
            # Before the kind filter: a chat's request row leads to the turn it started.
            held = _with_descendants(every, held)
    rows: list[dict[str, Any]] = []
    for row, workspace_id in placed:
        if kind and row.get("kind") != kind:
            continue
        if held is not None and str(row.get("work_id")) not in held:
            continue
        rows.append(_lean(row, workspace_id))
    sources = {
        name: {key: entry.get(key) for key in ("status", "reason") if entry.get(key)}
        for name, entry in (projection.get("sources") or {}).items() if isinstance(entry, dict)
    }
    # The scope's own rows, counted before the unscoped recent cut (the list's shape and rule).
    # MUTATION: answer projection["counts"] and test_a_scoped_read_counts_only_its_scope reddens.
    counts = running_counts(rows, sources)
    if scope is None:
        rows.sort(key=lambda row: str(row.get("started_at") or ""), reverse=True)
        rows = rows[:UNSCOPED_RECENT]
    rows = without_absent_runs(rows)
    revision = _revision(rows, sources, counts)
    named = None if scope is None else {scope[0]: scope[1]}
    if since_revision and since_revision == revision:
        return {"scope": named, "unchanged": True, "generated_at": generated_at, "revision": revision}
    return {"scope": named, "rows": rows, "sources": sources, "counts": counts, "generated_at": generated_at,
            "revision": revision}

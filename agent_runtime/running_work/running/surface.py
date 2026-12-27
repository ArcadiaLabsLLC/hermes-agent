"""The running-now projection and its row lookup: the collector table, ``build_running_work``, the list, the
row lookup and the work-id split.

Unified ``running_work`` projection — what is running RIGHT NOW (never board tasks).

Words (owner 2026-11-12, RT-WORK-WORD-MEANS-TASKS-AND-RUNNING-THINGS): a **Task** is a row of a workspace
board (``agent_runtime/work``, ``runtime.work.list``); what this package projects is **running now**. The
two share the ``runtime.work.`` / ``harness work`` prefix by history only — separate id spaces, and each
method takes only its own kind.

One aggregator, six lanes (terminal background processes, background subagent
delegations, in-flight mission-chat turns — with, live, the foreground
``tool_call`` each is blocked on — detached agent-to-agent dispatches, MCP
background jobs such as a QA build, and cron jobs), producing ONE row vocabulary so an operator surface never has
to know which subsystem spawned a piece of work.

Connected MCP transports are deliberately NOT a lane. A warm connection is
capability infrastructure, not work: it can outlive the agent turn that admitted
it, can be reused by several persona instances, and has no single truthful
owner. Active MCP calls already travel with the owning chat turn's tool trace;
counting the connection itself made an idle runtime claim background motion.

Durable-first, and that is the whole architecture
-------------------------------------------------
The CLI snapshot lane, the serve process, and the stream are SEPARATE
PROCESSES. Every in-memory registry in this runtime (``process_registry``,
``async_delegation._records``, the cron scheduler's running-id set) lives only
inside the process that spawned the work. A
projection built from those registries alone would report an empty HUD from any
other lane and call it "nothing running" — the exact silent-lie class this
package exists to retire.

So each lane declares a DURABLE view (readable from anywhere: the
``processes.json`` checkpoint, the ``async_delegations`` table, the session
owner's store) and an optional LIVE enrichment.

Residency is not ownership — this cost a design iteration and is worth stating
plainly. The obvious liveness test, "is ``terminal_backends.process_registry`` in
``sys.modules``?", is WRONG here: an import anywhere drags ``terminal_backends.process_registry``,
``agent.subagents.background`` and ``cron.scheduler`` into a process, so residency is
true almost everywhere and proves nothing about who owns the work. What each
registry can honestly report is therefore split in two:

* **Durable-backed lanes** (terminal, delegation) merge live rows when the
  registry HAS any. A registry in a non-owning process returns an empty list,
  which enriches nothing and drops nothing, and the lane keeps reporting
  ``durable`` — it only claims ``live`` once live rows were actually observed.
* **Live-only lanes** (cron jobs) have no durable record at all, so they apply
  the rule *presence proves, absence proves nothing*: this process is the owner
  only if it holds cron pool/running-id state. Without that proof the lane
  reports ``unavailable``, because an empty
  ``get_running_job_ids()`` in a non-scheduler process is indistinguishable from
  "no cron jobs are running anywhere" and rendering it as the latter is exactly
  the silent lie this projection exists to retire.

``sys.modules.get(...)`` is still used as the cheap first gate — never
``import_module`` — so that a lane this process genuinely knows nothing about
costs nothing to skip, and so a read-only projection never constructs a tool
singleton as a side effect of being asked a question.

Five honesty rules, all prior operator rulings — do not relax
------------------------------------------------------------
1. **Fail-closed per source.** Every lane contributes a ``sources`` entry
   (``ok`` / ``unavailable`` + reason). A lane that cannot be read is REPORTED
   unavailable; it never degrades into a silently empty row list, because
   "nothing is running" and "I could not look" are different facts and an
   operator must be able to tell them apart.
2. **PID honesty.** A stored PID is not proof of life: the kernel recycles PID
   numbers, and this repo has already been bitten by a recycled number landing
   on an unrelated desktop process. Identity is verified against the
   ``host_start_time`` captured at spawn (the same guard
   ``process_registry._host_pid_is_ours`` applies before it will signal
   anything). A row whose identity cannot be PROVEN carries
   ``pid_verified: false`` and status ``unknown`` — never ``running``. A row
   whose identity is actively DISPROVEN (dead PID, or a recycled number) is not
   running work at all and is dropped through the accountant, never silently.
3. **Liveness honesty.** ``running`` means progress was observed, not that a
   record exists. Delegations carry the stale monitor's progress token, so a
   wedged child surfaces as ``stalled`` even before the 30s monitor sweep
   notices. Where no progress signal is readable (durable lane), ``progress``
   declares itself ``unavailable`` rather than reporting zeros that read as
   "idle".
4. **Bounded previews by design.** ``tail_preview`` is capped at
   :data:`TAIL_PREVIEW_LIMIT` characters and the truncation is declared
   ``by_design`` in the parity accounting, so a deliberate bound never trips the
   amber "lost data" pill.
5. **Owner honesty.** Every lane that can name a session resolves its owner
   through :func:`_owner_of` — one authority, shared with the dispatch-delivery
   lane — and NEVER derives one itself. A session that resolves to no persona
   instance ships an EMPTY owner block; it is never filled in with the parent's
   persona, the active instance, or any other plausible-looking stand-in.
   Consumers group by owner, so this rule cuts both ways and both halves are
   load-bearing: omitting a resolvable owner makes real work invisible (which is
   what a background ``delegate_task`` did on Mission Control's Activity
   surface — never appearing, not appearing late), and inventing an
   unresolvable one attributes work to an agent that is not doing it. A blank is
   renderable as "no owning agent"; a wrong name is not un-believable.

Path resolution and the HERMES_HOME flip
----------------------------------------
``persona_profile_context`` flips ``HERMES_HOME`` PROCESS-GLOBALLY for the
duration of a persona turn, and persona turns run inside the serve process —
the same process that builds snapshots on another thread. Resolving
``processes.json`` / ``state.db`` through ambient ``get_hermes_home()`` would
therefore read a different profile's files depending on what was mid-turn at
the instant the projection ran. Both durable stores resolve through the
head-home scope (:func:`agent_runtime.chats.sessions.chat_session_scope.resolve_chat_session_scope`),
the same durable pointer the chat lane uses, with ambient home as a declared
fallback only when that resolver itself fails.

Contract is wire; ambient is context — and they never share a string
--------------------------------------------------------------------
A source entry's ``status`` / ``lane`` / ``reason`` are CONTRACT: a consumer
branches on them, and this package owes them a stable vocabulary. Everything
else a lane could say about itself is AMBIENT — which directory the projection
resolved, what the filesystem under it happens to contain — machine-local
context, not a fact about work.

The first implementation concatenated the two into one ``detail`` prose string
(``"head_home=base; no state.db"``), and that mixing did not merely read badly:
it made the producer NON-DETERMINISTIC. Concretely, ``_collect_delegations``
runs before ``_collect_chat_turns`` and reported whether ``state.db`` existed;
the chat-turn lane's lazy import dragged
``model_tools`` → ``tools.registry.discover_builtin_tools()`` →
``terminal_backends.process_registry``'s module-scope singleton — whose constructor, at
the time, ran ``async_delegation.restore_undelivered_completions()`` and
CREATED that very ``state.db`` (retired since; see the end of this
docstring). So the FIRST build in a process said ``"; no state.db"`` and every
later build did not, for identical work and an identical contract — and under
pytest which answer you got was decided by whether some other test module had
already dragged that import chain in. A producer whose output depends on hidden
import state cannot be pinned honestly by anyone, which is why the mixing is the
bug rather than the prose.

The split this package now keeps:

* **Contract, on each source entry.** ``status``, ``lane``, ``reason``, the
  bounded ``detail`` an UNAVAILABLE lane attaches (already a bare machine token
  — an exception class name — never prose), and ``live_enrichment_error``: the
  typed exception class name recorded when a live enrichment raised while the
  durable answer survived. Absence of the last is unambiguous — the enrichment
  did not raise — which is why it is a bare token rather than a nullable block.
* **Ambient, in ONE clearly-named block.** :func:`_ambient_context`, published
  as ``ambient`` beside ``rows`` / ``sources`` / ``counts``. It names the
  resolved background-work home — provenance plus BASENAME only, because the
  error contract forbids absolute paths in operator messages — so "0 processes"
  can still be told apart from "0 processes *in the home I happened to
  resolve*", the diagnostic the writer/reader divergence above cost an entire
  build to learn. **No consumer is expected to depend on it, and nothing in
  this package branches on it.**
* **Off the wire entirely: store PRESENCE.** ``"no checkpoint file"``,
  ``"no state.db"`` and ``"no async_delegations table"`` were observations about
  storage LAYOUT, not about work — a durable lane answering ``ok`` with zero
  rows out of a named home is already the complete honest answer — and two of
  the three were perturbed by the import chain above, so they could never have
  been reported honestly at all.

This package is READ-ONLY with respect to every store it touches: it opens no
database it would have to create, marks no output consumed, and takes no lock a
writer could be waiting on. That invariant used to hold only for the stores
this package reads DIRECTLY: ``_collect_chat_turns``'s import chain reached a
tool singleton whose CONSTRUCTOR ran delegation recovery — creating
``state.db`` and reclassifying owner-dead delegations as an import side
effect. The build no longer imports that chain at all (upstream's constructor
restore is back since 2026-09-27, lane CARRY-DELETE), so the invariant holds
for the whole build in a cold process. It is pinned behaviourally (fresh-interpreter
subprocess: no ``state.db`` appears, and a seeded ownerless ``running``
delegation is not reclassified) in ``tests/agent_runtime/test_running_work.py``.
``model_tools``' module-scope ``discover_builtin_tools()`` call itself remains
eager — still an import-cost weakness, filed with measurements and a lazy-
discovery plan in
``docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/eager-tool-discovery-audit-2026-08-09.md``.

The package map (program rule 16; layout sheet ``running_work.md`` §1)
----------------------------------------------------------------------

Modules, lowest layer first; no module imports one above it (W0-G6)::

    agent_runtime/running_work/
      __init__.py       lanes   this docstring + map; re-exports the importers' and the tests' names
      vocabulary.py     models  PROJECTION, the limits, KIND_* / RUNNING_WORK_KINDS / _SOURCES, STATUS_*,
                                SOURCE_*, LANE_*, REASON_NOT_IN_PROCESS, the stale fallbacks, the two
                                store filenames (a vocabulary module: exempt from the floor)
      rows.py           policy  the row and source shape every lane emits: ISO stamps, progress, work_row,
                                the preview, the source entry, the per-lane cap, and LanePass (consider / drop / finish)
      ownership.py      stores  the head home,
                                the session owner (rule 5), the ambient block
      lanes_process.py  lanes   liveness is a PROCESS this runtime owns: TerminalLane, McpJobLane,
                                BackgroundToolCallLane (promoted long tool calls), cron
      ended.py          policy  ended agent work kept for a while: the retention window, the
                                outcome tables, mark_ended / is_ended
      lanes_delegation.py lanes background delegations, keyed on a chat session's durable
                                store: DelegationLane (DELEGATION_STATUS_BY_RECORD)
      lanes_chat_turn.py lanes  the in-flight mission-chat turn lane: ChatTurnLane
      owner_running.py  stores  the turns the session owner runs, each with what its chat's row says
      lanes_dispatch.py lanes   the detached-dispatch lane: DispatchLane
      chat_turn_facts.py lanes  what a chat-turn row reads beside the journal (titles, steer,
                                plan, run pass, the request a turn serves)
      lanes_schedule.py lanes   ScheduledTurnLane: a scheduler fire, read from the send-queue
                                entries whose origin names a schedule (RT-SCHEDULE-TURN-RUNNING-WORK)
      lanes_messaging.py lanes  MessagingTurnLane: a platform message, read from the send-queue
                                entries whose origin carries a messaging block
      surface.py        lanes   _COLLECTORS (the table over the lanes), build_running_work,
                                running_work_listing, find_work_row, split_work_id
      peek.py           lanes   peek_work: the bounded read-only look at one row, by kind
      cancel.py         lanes   cancel_work: the interrupt seam each kind's cancel goes to
      stop_restart.py   lanes   target_work_row (the replay guard), stop_running
      promote.py        lanes   promote_to_background

    entry point                                  opens
    build_running_work (snapshot, work list)     surface -> lanes_process -> lanes_delegation
    any one collector, followed on its own       its lane module -> rows -> ownership
    cancel_work (harness work cancel)            cancel -> surface -> lanes_process -> ownership
    peek_work                                    peek -> surface -> rows

A monkeypatch lands where a name is BOUND: ``_head_home`` / ``_module`` are
read by every lane module that imported them, so a stub on this package's
attribute reaches none of them — patch the binding module.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import ProjectionAccountant, Refusal

from agent_runtime.running_work.running.lanes_chat_turn import _collect_chat_turns
from agent_runtime.running_work.running.lanes_delegation import _collect_delegations
from agent_runtime.running_work.running.lanes_dispatch import _collect_dispatches
from agent_runtime.running_work.running.lanes_process import _collect_background_tool_calls, _collect_mcp_jobs, _collect_terminal
from agent_runtime.running_work.running.lanes_messaging import _collect_messaging_turns
from agent_runtime.running_work.running.lanes_schedule import (
    _collect_scheduled_turns, link_turns_to_their_runs, without_absent_runs)
from agent_runtime.running_work.running.approval_presence import pending_approvals
from agent_runtime.running_work.running.ownership import _ambient_context
from agent_runtime.running_work.running.rows import _source
from agent_runtime.running_work.running.vocabulary import KIND_CHAT_TURN, KIND_DELEGATION, KIND_DISPATCH, KIND_MCP_JOB, KIND_MESSAGING_TURN, KIND_SCHEDULED_TURN, KIND_TERMINAL, KIND_TOOL_CALL, RUNNING_WORK_KINDS, SOURCE_OK, SOURCE_UNAVAILABLE, STATUS_VALUES

__layer__ = "lanes"

__all__ = [
    "_COLLECTORS",
    "UnknownWorkKind",
    "build_running_work",
    "find_work_row",
    "running_counts",
    "running_work_listing",
    "split_work_id",
]


_COLLECTORS = (
    (KIND_TERMINAL, _collect_terminal, True),
    (KIND_DELEGATION, _collect_delegations, True),
    (KIND_CHAT_TURN, _collect_chat_turns, True),
    (KIND_DISPATCH, _collect_dispatches, True),
    (KIND_MCP_JOB, _collect_mcp_jobs, True),
    (KIND_TOOL_CALL, _collect_background_tool_calls, True),
    (KIND_SCHEDULED_TURN, _collect_scheduled_turns, True),
    (KIND_MESSAGING_TURN, _collect_messaging_turns, True),
)


def build_running_work(
    accountant: ProjectionAccountant | None = None, *, sees: Callable[[dict[str, Any]], Any] | None = None,
    asked: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """The ``running_work`` projection: rows + per-source health + counts + ambient.

    Never raises. A lane that blows up in an unforeseen way still yields an
    ``unavailable`` source entry, because a projection that can crash the
    snapshot build is worse than one that admits a blind spot.

    ``rows`` / ``sources`` / ``counts`` are CONTRACT. ``ambient`` is not: it is
    machine-local context (see :func:`_ambient_context`), carried in its own
    named block precisely so it can never again be concatenated into a field a
    consumer branches on.

    ``sees`` is a paired account's rule, a row as it may see it: one it answers with nothing is in no row, count or
    accounting.

    ``asked`` names the one chat or agent the caller keeps rows of (``ChatTurnLane``): ended turns of others may be
    left out. It takes rows away and shows none: ``sees`` is asked of every row that is left.
    """

    now = time.time()
    rows: list[dict[str, Any]] = []
    sources: dict[str, Any] = {}
    runs: dict[str, str] = {}  # each scheduled run's id, and the one its reader sees

    for name, collector, takes_now in _COLLECTORS:
        lane_accountant = accountant if sees is None else None
        kwargs: dict[str, Any] = {"accountant": lane_accountant, **({"now": now} if takes_now else {}),
                                  **({"asked": asked} if asked and name == KIND_CHAT_TURN else {})}
        try:
            lane_rows, source = collector(**kwargs)
        except Exception as exc:  # a lane must never break the frame
            lane_rows, source = [], _source(
                SOURCE_UNAVAILABLE,
                reason="collector_failed",
                detail=type(exc).__name__,
            )
        if sees is not None:
            # MUTATION: skip this and a paired device reads another account's running rows and counts.
            shown = [(row, seen) for row in lane_rows if (seen := sees(row))]
        else:
            shown = [(row, row) for row in lane_rows]
        lane_rows = [seen for _, seen in shown]
        if name == KIND_SCHEDULED_TURN:
            runs = {row["work_id"]: seen["work_id"] for row, seen in shown}
        if sees is not None and accountant is not None:
            accountant.consider(len(lane_rows))
            accountant.include(len(lane_rows))
        rows.extend(lane_rows)
        sources[name] = source
    link_turns_to_their_runs(rows, runs)

    return {
        "rows": rows,
        "sources": sources,
        "counts": running_counts(rows, sources),
        "ambient": _ambient_context(),
        # Each pending approval of this process's chats (RT-FU-A-PENDING-APPROVAL-ARRIVES-AS-AN-UPDATE).
        "pending_approvals": pending_approvals(),
    }


def running_counts(rows: list[dict[str, Any]], sources: dict[str, Any]) -> dict[str, int]:
    """``{total, <status>: n for each status present, unavailable_sources}`` over exactly ``rows``: the one
    count the projection, the list (its kind-filtered rows) and the scoped read (its scope's rows) answer."""

    counts = {"total": len(rows)}
    for status in STATUS_VALUES:
        matched = sum(1 for row in rows if row.get("status") == status)
        if matched:
            counts[status] = matched
    counts["unavailable_sources"] = sum(
        1 for entry in sources.values() if isinstance(entry, dict) and entry.get("status") != SOURCE_OK
    )
    return counts


def find_work_row(work_id: str) -> dict[str, Any] | None:
    """The single row matching ``work_id``, or None."""

    target = str(work_id or "").strip()
    if not target:
        return None
    for row in build_running_work().get("rows") or []:
        if row.get("work_id") == target:
            return row
    return None


def split_work_id(work_id: str) -> tuple[str, str]:
    """``("terminal", "sess-1")`` for ``"terminal:sess-1"``; ``("", "")`` if malformed.

    Split on the FIRST colon only — session ids and job ids may contain them.
    """

    text = str(work_id or "").strip()
    kind, sep, stable = text.partition(":")
    if not sep or kind not in RUNNING_WORK_KINDS or not stable:
        return "", ""
    return kind, stable


class UnknownWorkKind(Refusal, ValueError):
    """A ``kind`` filter that names no running-now kind; ``supported`` lists those that exist."""

    def __init__(self, kind: str):
        super().__init__(f"unknown work kind {kind!r}")
        self.kind = kind
        self.supported = list(RUNNING_WORK_KINDS)
        self.reason = "invalid_request"
        self.data = {"field": "kind", "supported": self.supported}


def running_work_listing(*, kind: str = "", limit: int | None = None, sort: str | None = None,
                         sees: Callable[[dict[str, Any]], Any] | None = None) -> dict[str, Any]:
    """``harness work list`` / ``runtime.work.running.list``: the running-now list envelope, ONE builder.

    The stage42 list envelope of the projection's rows (filtered by ``kind``, sorted by ``sort``, cut
    at ``limit`` with ``truncated``), plus the per-source health (``sources``), ``counts``, the
    projection's ``ambient`` block when it published one, and the accountant's ``completeness``.
    Raises :class:`UnknownWorkKind` for a kind no lane produces.
    """

    from agent_runtime.vocabulary import list_envelope, sort_rows

    kind = str(kind or "").strip()
    if kind and kind not in RUNNING_WORK_KINDS:
        raise UnknownWorkKind(kind)
    # The snapshot lane accounts its drops through the parity envelope; the list
    # accounts the same rows (exited PIDs, recycled PIDs, capped lanes) the same way.
    accountant = ProjectionAccountant("running_work")
    projection = build_running_work(accountant, sees=sees)
    rows = [row for row in projection["rows"] if not kind or row.get("kind") == kind]
    # Counted before the limit cut: a truncated list still says how much of its kind is running.
    # MUTATION: count projection["rows"] here and test_a_kind_filtered_list_counts_only_its_kind reddens.
    counts = running_counts(rows, projection["sources"])
    rows = sort_rows(rows, sort)
    truncated = False
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 and len(rows) > limit:
        rows, truncated = rows[:limit], True
    envelope = list_envelope("running_work", without_absent_runs(rows), truncated=truncated)
    # Health rides the SAME envelope as the rows: a reader of the rows without it
    # would read an unreadable lane as "nothing running".
    envelope["sources"] = projection["sources"]
    envelope["counts"] = counts
    # A diagnostic, attached only when published and never defaulted.
    ambient = projection.get("ambient")
    if isinstance(ambient, dict):
        envelope["ambient"] = ambient
    envelope["completeness"] = accountant.summary()
    return envelope

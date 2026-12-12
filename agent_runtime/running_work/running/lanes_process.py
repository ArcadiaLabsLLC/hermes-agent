"""The lanes whose liveness is a PROCESS this runtime owns: terminal
background processes (durable checkpoint + live registry), MCP background
jobs (durable checkpoint, owned by the process holding the MCP session),
promoted long tool calls (durable checkpoint, owned by the process whose worker
thread runs the call) and cron jobs (live with positive proof the scheduler runs here, else the scheduler's durable ledger)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from agent_runtime.upstream_doors import cron_pools_present
from agent_runtime.vocabulary import ProcessIdentity, ProjectionAccountant, same_process

from agent_runtime.running_work.running.ended import MAX_ENDED_ROWS_PER_LANE, ended_since, mark_ended, terminal_outcome
from agent_runtime.running_work.running.lanes_cron_ledger import collect_cron_ledger
from agent_runtime.running_work.running.ownership import _head_home, _owner_of
from agent_runtime.running_work.running.rows import (
    LanePass,
    _iso,
    _iso_from_naive_local,
    _module,
    _preview,
    _progress,
    _source,
    bounded_operator_text,
    elapsed_seconds,
    work_row,
)
from agent_runtime.running_work.running.vocabulary import (
    KIND_CRON_JOB,
    KIND_MCP_JOB,
    KIND_TERMINAL,
    KIND_TOOL_CALL,
    LANE_DURABLE,
    LANE_LIVE,
    REGISTRY_EXITED,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    STATUS_COMPLETED,
    STATUS_ERROR,
    STATUS_RUNNING,
    STATUS_UNKNOWN,
    _CHECKPOINT_FILENAME,
    _MCP_JOBS_FILENAME,
    _PROCESS_RESULTS_DIR,
    _TOOL_CALLS_FILENAME,
)

__layer__ = "lanes"


class TerminalLane(LanePass):
    """Durable ``processes.json`` checkpoint, enriched from the live registry.

    The checkpoint is written atomically on every start/exit and holds
    running-only entries with the ``host_start_time`` identity baseline, so it
    is the one lane that answers honestly from a cold CLI process.

    Phases: :meth:`read_durable` → :meth:`durable_row` per entry →
    :meth:`enrich_live` (:meth:`live_row` per registry session) →
    :meth:`LanePass.finish`.
    """

    kind = KIND_TERMINAL

    def __init__(self, *, now: float, accountant: ProjectionAccountant | None) -> None:
        super().__init__(now=now, accountant=accountant)
        self.rows: dict[str, dict[str, Any]] = {}
        self.lane = LANE_DURABLE
        self.live_error = ""

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        head, _provenance = _head_home()
        if head is None:
            return [], _source(
                SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="home_unresolved"
            )
        # Which home this resolved to rides `_ambient_context()`, once, for the whole
        # projection — it is machine-local context, not this lane's health.
        entries, refusal = self.read_durable(head)
        if refusal is not None:
            return [], refusal
        for entry in entries:
            self.durable_row(entry)
        self.enrich_live()
        self.ended_rows(head)
        return (
            self.finish(list(self.rows.values())),
            _source(SOURCE_OK, lane=self.lane, live_enrichment_error=self.live_error),
        )

    def read_durable(self, head: Path) -> tuple[list[Any], dict[str, Any] | None]:
        """The checkpoint's entries, or a typed ``unavailable`` source entry."""

        return _read_checkpoint(head / _CHECKPOINT_FILENAME)

    def durable_row(self, entry: Any) -> None:
        if not isinstance(entry, dict):
            return
        session_id = bounded_operator_text(entry.get("session_id"), limit=200)
        if not session_id:
            return
        self.consider()
        pid = entry.get("pid")
        verdict = same_process(pid, entry.get("host_start_time"))
        verified = verdict.verified
        if verdict is ProcessIdentity.DEAD:
            # The checkpoint says running; the kernel says the PID is gone.
            # A process that exited is not running work, and reporting it would
            # be exactly the liveness lie this projection exists to prevent.
            # Checkpoint lag between an exit and the next atomic write is the
            # normal steady state, so this is a bound, not lost data.
            self.drop(
                "process_exited",
                entity_id=session_id,
                detail="checkpoint row's PID no longer exists",
                by_design=True,
            )
            return
        if verdict is ProcessIdentity.RECYCLED:
            # Alive, but a DIFFERENT process now holds the number. Our work is
            # gone and the live process is a stranger we must never signal.
            # Reached ONLY on a real start-time mismatch — an unreadable probe
            # falls through below as unverified instead of being deleted here.
            self.drop(
                "pid_recycled",
                entity_id=session_id,
                detail="host_start_time mismatch; PID was recycled",
                by_design=True,
            )
            return
        started = entry.get("started_at")
        owning_session = bounded_operator_text(entry.get("session_key"), limit=200)
        # Same resolver, same rule as the delegation lane. A terminal spawned
        # outside a persona turn carries a gateway session key that no chat root
        # owns; it resolves to nothing and ships an empty owner, which is the
        # truthful answer rather than a lane-specific guess.
        owner_persona, owner_instance = _owner_of(owning_session, memo=self.owners)
        row = work_row(
            kind=KIND_TERMINAL,
            stable_id=session_id,
            label=bounded_operator_text(entry.get("command"), limit=120) or session_id,
            command=bounded_operator_text(entry.get("command"), limit=400),
            status=STATUS_RUNNING if verified else STATUS_UNKNOWN,
            source_lane=LANE_DURABLE,
            pid=pid,
            pid_verified=verified,
            persona_id=owner_persona,
            persona_instance_id=owner_instance,
            session_id=owning_session,
            started_at=_iso(started),
            elapsed_seconds=elapsed_seconds(
                float(started) if isinstance(started, (int, float)) else None, now=self.now
            ),
            progress=_progress(available=False),
            cancellable=True,
        )
        self.rows[row["work_id"]] = row

    def enrich_live(self) -> None:
        registry = _module("terminal_backends.process_registry")
        if registry is None:
            return
        try:
            sessions = registry.process_registry.list_sessions()
            # The lane is only "live" once the registry actually produced rows.
            # A resident-but-non-owning registry returns [], and labelling that
            # ``live`` would claim first-hand knowledge this process does not
            # have.
            if sessions:
                self.lane = LANE_LIVE
            for item in sessions:
                self.live_row(item)
        except Exception as exc:
            self.live_error = type(exc).__name__

    def live_row(self, item: Any) -> None:
        if not isinstance(item, dict):
            return
        session_id = bounded_operator_text(item.get("session_id"), limit=200)
        if not session_id:
            return
        work_id = f"{KIND_TERMINAL}:{session_id}"
        if str(item.get("status") or "") == REGISTRY_EXITED:
            # The live registry is authoritative about its own children:
            # an exited one is not running work, and it must also not
            # survive as a stale durable row from a checkpoint written
            # before the exit.
            if self.rows.pop(work_id, None) is not None:
                self.drop(
                    "process_exited",
                    entity_id=session_id,
                    detail="live registry reports exited",
                    by_design=True,
                )
            return
        existing = self.rows.get(work_id)
        if existing is None:
            self.consider()
            existing = self.rows[work_id] = work_row(
                kind=KIND_TERMINAL,
                stable_id=session_id,
                label=bounded_operator_text(item.get("command"), limit=120) or session_id,
                command=bounded_operator_text(item.get("command"), limit=400),
                status=STATUS_RUNNING,
                source_lane=LANE_LIVE,
                pid=item.get("pid"),
                # In-process ownership IS the identity proof: this
                # registry holds the handle it spawned, so no
                # start-time comparison is needed or possible.
                pid_verified=True,
                # The registry formats this with `time.localtime` and no
                # offset; every `started_at` on this wire is UTC.
                started_at=_iso_from_naive_local(item.get("started_at")),
                elapsed_seconds=int(item.get("uptime_seconds") or 0),
                cancellable=True,
            )
        else:
            existing["source_lane"] = LANE_LIVE
            existing["pid_verified"] = True
            existing["status"] = STATUS_RUNNING
            if item.get("uptime_seconds"):
                existing["elapsed_seconds"] = int(item["uptime_seconds"])
        existing["tail_preview"] = _preview(item.get("output_preview"), self.accountant)


    def ended_rows(self, head: Path) -> None:
        """Background processes that finished inside the retention window, from their receipts (D2).

        The receipt is written as the process finishes, by whichever process ran it, so a cold
        reader sees the same ended row the serve does; its file time is the finish time (the
        receipt has no stamp of its own). A process still listed as running keeps its running row.
        """

        cutoff = ended_since(self.now)
        receipts: list[tuple[float, Path]] = []
        try:
            for path in head.joinpath(*_PROCESS_RESULTS_DIR).glob("proc_*.json"):
                try:
                    finished = path.stat().st_mtime
                except OSError:
                    continue
                if finished >= cutoff:
                    receipts.append((finished, path))
        except OSError:
            return
        receipts.sort(reverse=True)
        for finished, path in receipts[:MAX_ENDED_ROWS_PER_LANE]:
            self.ended_row(path, finished)

    def ended_row(self, path: Path, finished: float) -> None:
        try:
            record = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return
        if not isinstance(record, dict):
            return
        session_id = bounded_operator_text(record.get("id"), limit=200)
        if not session_id or session_id != path.stem or f"{KIND_TERMINAL}:{session_id}" in self.rows:
            return
        self.consider()
        started = record.get("started_at")
        started = float(started) if isinstance(started, (int, float)) else None
        owning_session = bounded_operator_text(record.get("session_key"), limit=200)
        owner_persona, owner_instance = _owner_of(owning_session, memo=self.owners)
        row = work_row(
            kind=KIND_TERMINAL,
            stable_id=session_id,
            label=bounded_operator_text(record.get("command"), limit=120) or session_id,
            command=bounded_operator_text(record.get("command"), limit=400),
            status=STATUS_UNKNOWN,
            source_lane=LANE_DURABLE,
            persona_id=owner_persona,
            persona_instance_id=owner_instance,
            session_id=owning_session,
            started_at=_iso(started),
            progress=_progress(available=False),
            tail_preview=_preview(record.get("output"), self.accountant),
        )
        mark_ended(row, outcome=terminal_outcome(record.get("completion_reason"), record.get("exit_code")),
                   finished=finished, started=started)
        self.rows[row["work_id"]] = row


def _read_checkpoint(path: Path) -> tuple[list[Any], dict[str, Any] | None]:
    """A JSON-list checkpoint's entries, or a typed ``unavailable`` source entry."""

    try:
        if path.exists():
            entries = json.loads(path.read_text(encoding="utf-8"))
        else:
            # An absent checkpoint and a checkpoint listing nothing are the SAME
            # runtime fact — zero entries, proven — so the lane says `ok` with zero
            # rows either way. Which of the two it was is storage layout, and
            # reporting it here is what used to put a filesystem observation on a
            # contract field.
            entries = []
    except Exception as exc:
        return [], _source(
            SOURCE_UNAVAILABLE,
            lane=LANE_DURABLE,
            reason="checkpoint_unreadable",
            detail=f"{type(exc).__name__}",
        )
    if not isinstance(entries, list):
        return [], _source(
            SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="checkpoint_malformed"
        )
    return entries, None


#: An ``mcp_jobs.json`` entry's ``status`` (``agent_runtime/chat_tools/mcp_job_wake.py``'s ``ROW_*``) on this wire.
MCP_JOB_STATUS_BY_ROW = {"running": STATUS_RUNNING, "ready": STATUS_COMPLETED, "failed": STATUS_ERROR}


class McpJobLane(LanePass):
    """Durable ``mcp_jobs.json``: a job an MCP server runs for an agent, until its wake settles.

    The job runs in the MCP SERVER, so there is no job pid to prove; what can be proven is the
    entry's WRITER — the process holding the MCP session whose notification will wake the agent.
    A dead or recycled writer means the wake can never arrive: the row is dropped (by design).
    An unprovable writer leaves a ``running`` entry ``unknown``, as rule 2 says. A ``ready`` /
    ``failed`` entry is the writer's record of a notification it already received, so it ships
    as written. Expiry is the writer's own ``expires_at`` — one authority for the TTL.
    An entry whose ``checkpoint`` names another file was written for another home and reached
    this one by a copy (a profile clone, a backup restore): it is dropped (by design), so no
    upstream backup / clone / boot skip list has to know this file's name.
    """

    kind = KIND_MCP_JOB

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        head, _provenance = _head_home()
        if head is None:
            return [], _source(SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="home_unresolved")
        entries, refusal = _read_checkpoint(head / _MCP_JOBS_FILENAME)
        if refusal is not None:
            return [], refusal
        self.folded = _folded_mcp_jobs(head, self.now)
        self.checkpoint = _same_file_key(head / _MCP_JOBS_FILENAME)
        rows = [row for row in map(self.durable_row, entries) if row is not None]
        return self.finish(rows), _source(SOURCE_OK, lane=LANE_DURABLE)

    def durable_row(self, entry: Any) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        server = bounded_operator_text(entry.get("server"), limit=120)
        job_id = bounded_operator_text(entry.get("job_id"), limit=160)
        status = MCP_JOB_STATUS_BY_ROW.get(str(entry.get("status") or ""))
        if not server or not job_id or status is None:
            return None
        self.consider()
        stable_id = f"{server}:{job_id}"
        if (server, job_id) in getattr(self, "folded", ()):
            # Build plan §8: an announced build names this MCP job; its build row IS this job.
            self.drop("folded_into_build", entity_id=stable_id, detail="an announced build carries this job", by_design=True)
            return None
        if self.expired(entry, stable_id):
            return None
        written_for = entry.get("checkpoint")
        if written_for and _same_file_key(written_for) != getattr(self, "checkpoint", None):
            self.drop("mcp_job_foreign_home", entity_id=stable_id,
                      detail="written for another home's checkpoint; copied here", by_design=True)
            return None
        verdict = same_process(entry.get("pid"), entry.get("host_start_time"))
        verified = verdict.verified
        if verdict.gone:
            self.drop("mcp_job_owner_exited", entity_id=stable_id,
                      detail="the process holding the MCP session is gone", by_design=True)
            return None
        if status == STATUS_RUNNING and not verified:
            status = STATUS_UNKNOWN
        return self.row(entry, stable_id, status, verified)

    def expired(self, entry: dict[str, Any], stable_id: str) -> bool:
        expires = entry.get("expires_at")
        if isinstance(expires, (int, float)) and expires > self.now:
            return False
        self.drop("mcp_job_expired", entity_id=stable_id, detail="past the writer's expires_at", by_design=True)
        return True

    def row(self, entry: dict[str, Any], stable_id: str, status: str, verified: bool) -> dict[str, Any]:
        started = entry.get("started_at")
        started = float(started) if isinstance(started, (int, float)) else None
        elapsed_ms = _whole(entry.get("elapsed_ms"))
        if elapsed_ms is not None and status != STATUS_RUNNING:
            elapsed = elapsed_ms // 1000
        else:
            elapsed = elapsed_seconds(started, now=self.now)
        session = bounded_operator_text(entry.get("session_key"), limit=200)
        owner_persona, owner_instance = _owner_of(session, memo=self.owners)
        return work_row(
            kind=KIND_MCP_JOB, stable_id=stable_id,
            label=bounded_operator_text(entry.get("label"), limit=120) or stable_id,
            status=status, source_lane=LANE_DURABLE, pid_verified=verified,
            persona_id=owner_persona, persona_instance_id=owner_instance, session_id=session,
            started_at=_iso(started), elapsed_seconds=elapsed, progress=_progress(available=False),
            tail_preview=_preview(entry.get("failure_tail"), self.accountant), cancellable=False,
            extra=_mcp_job_extra(entry),
        )


def _same_file_key(path: Any) -> str:
    """One spelling per file, so the writer's recorded checkpoint and the reader's compare."""

    return os.path.normcase(os.path.realpath(str(path)))


def _mcp_job_extra(entry: dict[str, Any]) -> dict[str, Any]:
    """The ``mcp_job`` row's own keys, additive to the shared shape."""

    outcome = bounded_operator_text(entry.get("outcome"), limit=40)
    return {
        "server": bounded_operator_text(entry.get("server"), limit=120),
        "job_id": bounded_operator_text(entry.get("job_id"), limit=160),
        "job_kind": bounded_operator_text(entry.get("job_kind"), limit=40),
        "eta_ms": _whole(entry.get("eta_ms")),
        "expected_ms": _whole(entry.get("expected_ms")),
        "outcome": outcome or None,
        "finished_at": _iso(entry.get("finished_at")),
    }


def _folded_mcp_jobs(head: Path, now: float) -> set[tuple[str, str]]:
    """``(server, job_id)`` of every announced build naming an MCP job (build plan §8's dedupe key)."""

    try:
        from agent_runtime.running_work.running.builds.registry import mcp_job_keys
        from agent_runtime.running_work.running.builds.vocabulary import BUILD_REGISTRY_DIRNAME

        return mcp_job_keys(head / BUILD_REGISTRY_DIRNAME, now=now)
    except Exception:  # an unreadable registry folds nothing; the build lane says why
        return set()


def _whole(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return int(value)


def _collect_mcp_jobs(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The MCP-job lane's collector: one :class:`McpJobLane` pass."""

    return McpJobLane(now=now, accountant=accountant).collect()


#: ``tool_calls.json`` row status -> running_work status (``agent_runtime/chat_tools/long_tool_calls.py`` ROW_*).
TOOL_CALL_STATUS_BY_ROW = {"running": STATUS_RUNNING, "ready": STATUS_COMPLETED,
                           "failed": STATUS_ERROR, "cancelled": STATUS_ERROR,
                           # the boot sweep re-owned a call whose writer died (``sweep_orphaned_rows``)
                           "lost": STATUS_ERROR}


class BackgroundToolCallLane(McpJobLane):
    """Durable ``tool_calls.json``: a long tool call promoted to the background, until its wake settles.

    The call runs on a worker thread of the WRITER, so the writer's pid is the liveness proof, as
    for an MCP job: dead or recycled drops the row (its wake can never arrive), unprovable leaves a
    ``running`` row ``unknown``. Expiry and the foreign-home copy rule are the MCP lane's.
    """

    kind = KIND_TOOL_CALL

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        head, _provenance = _head_home()
        if head is None:
            return [], _source(SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="home_unresolved")
        entries, refusal = _read_checkpoint(head / _TOOL_CALLS_FILENAME)
        if refusal is not None:
            return [], refusal
        self.checkpoint = _same_file_key(head / _TOOL_CALLS_FILENAME)
        rows = [row for row in map(self.durable_row, entries) if row is not None]
        return self.finish(rows), _source(SOURCE_OK, lane=LANE_DURABLE)

    def durable_row(self, entry: Any) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        handle = bounded_operator_text(entry.get("handle"), limit=80)
        status = TOOL_CALL_STATUS_BY_ROW.get(str(entry.get("status") or ""))
        if not handle or status is None:
            return None
        self.consider()
        if self.expired(entry, handle):
            return None
        written_for = entry.get("checkpoint")
        if written_for and _same_file_key(written_for) != getattr(self, "checkpoint", None):
            self.drop("tool_call_foreign_home", entity_id=handle,
                      detail="written for another home's checkpoint; copied here", by_design=True)
            return None
        verdict = same_process(entry.get("pid"), entry.get("host_start_time"))
        verified = verdict.verified
        if verdict.gone:
            self.drop("tool_call_owner_exited", entity_id=handle,
                      detail="the process running the call is gone", by_design=True)
            return None
        if status == STATUS_RUNNING and not verified:
            status = STATUS_UNKNOWN
        return self.row(entry, handle, status, verified)

    def row(self, entry: dict[str, Any], stable_id: str, status: str, verified: bool) -> dict[str, Any]:
        started = entry.get("started_at")
        started = float(started) if isinstance(started, (int, float)) else None
        elapsed_ms = _whole(entry.get("elapsed_ms"))
        finished = elapsed_ms is not None and status != STATUS_RUNNING
        elapsed = elapsed_ms // 1000 if finished else elapsed_seconds(started, now=self.now)
        session = bounded_operator_text(entry.get("session_key"), limit=200)
        owner_persona, owner_instance = _owner_of(session, memo=self.owners)
        tool_name = bounded_operator_text(entry.get("tool_name"), limit=120)
        return work_row(
            kind=KIND_TOOL_CALL, stable_id=stable_id,
            label=bounded_operator_text(entry.get("label"), limit=120) or tool_name or stable_id,
            status=status, source_lane=LANE_DURABLE, pid_verified=verified,
            persona_id=owner_persona, persona_instance_id=owner_instance, session_id=session,
            started_at=_iso(started), elapsed_seconds=elapsed,
            progress=_progress(in_tool=tool_name, available=False),
            # Cancel sets the worker's interrupt bit in the writer process (``long_tool_calls.cancel``).
            cancellable=status == STATUS_RUNNING and not entry.get("cancel_requested"),
            extra={
                "background": True,
                "handle": stable_id,
                "tool_name": tool_name,
                "tool_call_id": bounded_operator_text(entry.get("tool_call_id"), limit=160),
                "outcome": None if status == STATUS_RUNNING else bounded_operator_text(entry.get("status"), limit=40),
                "cancel_requested": bool(entry.get("cancel_requested")),
                "finished_at": _iso(entry.get("finished_at")),
            },
        )


def _collect_background_tool_calls(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The promoted-tool-call lane's collector: one :class:`BackgroundToolCallLane` pass."""

    return BackgroundToolCallLane(now=now, accountant=accountant).collect()


def _collect_terminal(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The terminal lane's collector: one :class:`TerminalLane` pass."""

    return TerminalLane(now=now, accountant=accountant).collect()


def _cron_owned_here(scheduler: Any, running_ids: set) -> bool:
    """True when the cron scheduler's dispatch machinery lives in THIS process.

    Takes the already-read running ids rather than re-reading them, so a failure
    to read the scheduler is reported by the CALLER as ``scheduler_unreadable``
    instead of being swallowed here and rendered as ``not_in_process`` — those
    are different facts ("the scheduler broke" vs "I am not the scheduler") and
    only the first is actionable.

    The pools are created lazily by ``_submit_with_guard`` on the first tick and
    then persist, so their existence is durable proof of ownership for the life
    of the process — stronger than the running-id set alone, which empties
    between jobs and would make the lane flicker to ``unavailable`` in the gaps.
    """

    if running_ids:
        return True
    return cron_pools_present(scheduler)


def _collect_cron(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Currently-executing cron jobs — live-only, for a structural reason.

    ``scheduler.get_running_job_ids()`` reads a PROCESS-GLOBAL set owned by the
    scheduler's own thread pool. From any other process it returns an empty
    frozenset, which would render as "no cron jobs running" — a silent lie
    about a lane we simply cannot see. Module residency does not rescue this
    (``mission_chat_turns`` imports the scheduler transitively), so the lane
    demands positive proof that the scheduler runs HERE: a live running-id, or
    one of the dispatch pools the ticker creates on its first tick.

    A process that is NOT the scheduler (``harness serve``: cron runs in the gateway) answers from
    the scheduler's durable ledger instead (:mod:`.lanes_cron_ledger`), so the lane is ``ok`` on
    evidence rather than ``unavailable / not_in_process`` on every serve frame
    (RT-RUNNING-WORK-CRON-LANE-ALWAYS-UNAVAILABLE).
    """

    scheduler = _module("cron.scheduler")
    if scheduler is None:
        return collect_cron_ledger(now=now, accountant=accountant)
    try:
        running_ids = set(scheduler.get_running_job_ids())
    except Exception as exc:
        return [], _source(
            SOURCE_UNAVAILABLE,
            lane=LANE_LIVE,
            reason="scheduler_unreadable",
            detail=type(exc).__name__,
        )
    if not _cron_owned_here(scheduler, running_ids):
        return collect_cron_ledger(now=now, accountant=accountant)

    labels: dict[str, str] = {}
    jobs_mod = _module("cron.jobs")
    if jobs_mod is not None and running_ids:
        try:
            for job in jobs_mod.list_jobs(include_disabled=True) or []:
                if isinstance(job, dict) and job.get("id") in running_ids:
                    labels[str(job["id"])] = bounded_operator_text(
                        job.get("name") or job.get("prompt") or job.get("id"), limit=160
                    )
        except Exception:
            # Label enrichment is cosmetic; the running set is the fact.
            labels = {}

    rows: list[dict[str, Any]] = []
    for job_id in sorted(running_ids):
        job_id = bounded_operator_text(job_id, limit=200)
        if not job_id:
            continue
        if accountant is not None:
            accountant.consider()
        rows.append(
            work_row(
                kind=KIND_CRON_JOB,
                stable_id=job_id,
                label=labels.get(job_id) or job_id,
                status=STATUS_RUNNING,
                source_lane=LANE_LIVE,
                progress=_progress(available=False),
                cancellable=False,
            )
        )

    # Already in running-id order; the cap and the count are every lane's.
    capped = LanePass(now=0.0, accountant=accountant, kind=KIND_CRON_JOB).finish(rows, ordered=False)
    return capped, _source(SOURCE_OK, lane=LANE_LIVE)

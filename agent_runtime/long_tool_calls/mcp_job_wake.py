"""Fork-owned MCP job wake: an MCP server's "job finished" notification wakes the agent that started the job.

Owner ruling 2026-10-03: a QA build is a background task, like ``terminal(background=True,
notify_on_complete=True)``. When it finishes, the agent that started it is woken and continues.

The join, end to end:

1. A tool call's result names a running job (``build_job.job_id`` — the launcher QA server's
   ``launch_or_attach`` / ``open_app_tab`` while an isolated rebuild runs; ``job.job_id`` for any
   other server). :func:`routing_for_call` snapshots the caller's routing on the tool worker
   thread — the same fields a background ``terminal`` stamps on its completion — and
   :func:`observe_call_result` binds the job id to it.
2. The server later sends ``notifications/message`` whose ``data`` is a job-finished event
   (``event == "qa_build_finished"`` from logger ``stagec_qa_mcp_server.qa_build``, or any
   ``*_finished`` event with a ``job_id``). :func:`on_log_notification` queues its wake
   (:meth:`WakeRowStore.wake`) on ``process_registry.completion_queue`` — the queue every surface
   (the gateway, CLI, TUI, serve's persona-chat lane) already drains for finished background terminals.
3. :func:`format_job_finished` words what the agent is told.
4. Background work: every bound job is a row in ``<background-work home>/mcp_jobs.json`` — the
   checkpoint the ``running_work`` projection's ``mcp_job`` lane reads, beside ``processes.json``
   (``agent_runtime/running_work/running/lanes_process.py``). ``running`` on bind; ``ready``/``failed``
   (with elapsed and the redacted tail) on the finish notification; gone once a drain settles the
   wake (``settle_fork_completion_event``, called by upstream's ``complete_event_delivery`` ack), or past the row's
   own ``expires_at``.
   **Except a QA build** (``job_kind == qa_build``, build plan §8 step 3, row H9): its writer
   announces it into the build registry, so background work shows it as a ``build`` row and passes over
   the row here, which only says whom to tell when this process dies first (:func:`wake_lost_jobs`).

A job id wakes at most once: the binding is popped when the wake is queued. A notification for a
job id nobody bound — unknown, foreign, or already woken — is logged and dropped. A notification
that is not a job event is never touched here and stays log-only.

0. Before any of that, :func:`advertise_job_wake` makes the client's ``initialize`` declare
   ``capabilities.experimental["eternia.job_wake"] = {"version": 1}`` whenever the logging route
   that carries the wake is installed, so a server may answer "build started — end your turn, you
   will be woken" instead of telling the agent to block in a status poll. A server that does not
   know the key ignores it (``experimental`` is free-form in the spec).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from agent_runtime.vocabulary import ProcessIdentity, register_process_state, same_process

__layer__ = "stores"

logger = logging.getLogger("tools.mcp.client")

EVENT_TYPE = "mcp_job_finished"
QA_BUILD_LOGGER = "stagec_qa_mcp_server.qa_build"
QA_BUILD_FINISHED = "qa_build_finished"
_JOB_RESULT_KEYS = ("build_job", "job")
_SEARCH_DEPTH = 4
_MAX_ROUTES = 128
_ROUTE_TTL_S = 6 * 3600.0
_TAIL_CHARS = 4000
#: How long a FINISHED row stays in background work when no drain settles its wake (the gateway's
#: watch drain acknowledges nothing) — long enough to be seen, short enough not to become an archive.
_FINISHED_TTL_S = 30 * 60.0
CHECKPOINT_FILENAME = "mcp_jobs.json"
ROW_RUNNING, ROW_READY, ROW_FAILED = "running", "ready", "failed"
#: Its process died before it finished (RT-LONG-CALL-WAKE-LOST-ON-RESTART).
ROW_LOST = "lost"
#: The launcher QA server's build — woken here, SHOWN as a ``build`` row (build plan §8).
JOB_KIND_QA_BUILD = "qa_build"
_OK_OUTCOMES = frozenset({"ready", "finished", "completed", "succeeded", "done", "ok"})

JOB_WAKE_CAPABILITY = "eternia.job_wake"
JOB_WAKE_VERSION = 1

#: The routing a wake carries and its row keeps: the fields a background ``terminal`` stamps on its completion.
ROUTE_KEYS = ("session_key", "task_id", "owner_task_id", "parent_session_id")
#: What a wake carries in place of a text the redactor could not run on: never the raw text (fails closed).
REDACTION_FAILED = "[withheld: this text could not be redacted]"


class WakeRowStore:
    """One kind of background wake: what is in flight, its background-work rows, their checkpoint and the wake.

    The store owns its lock and its maps; nothing else writes them. ``live`` holds what has not woken yet (an
    MCP job's route, a long call's bracket); a row, keyed by ``key`` (read off a row or its wake event),
    outlives it until the wake is settled or the row expires. MCP jobs and promoted long tool calls are its
    two instances.
    """

    def __init__(self, event_type: str, key: Callable[[Mapping[str, Any]], Any], filename: str,
                 text: Callable[[Mapping[str, Any]], str]) -> None:
        self.event_type, self._key, self._filename, self._text = event_type, key, filename, text
        self.lock = threading.Lock()
        self.live: OrderedDict = OrderedDict()
        self.rows: OrderedDict = OrderedDict()
        self._writer: Optional[tuple[int, Any]] = None

    def writer(self) -> tuple[int, Any]:
        """This process's pid and spawn ticks, read once — the reader's proof the rows' owner still lives."""
        if self._writer is None:
            pid, start = os.getpid(), None
            try:
                from gateway.status import get_process_start_time
                start = get_process_start_time(pid)
            except Exception:
                start = None
            self._writer = (pid, start)
        return self._writer

    def clear(self) -> None:
        """Forget everything in flight, every row and the writer identity (a fresh import's state)."""
        with self.lock:
            self.live.clear()
            self.rows.clear()
            self._writer = None

    def row(self, routing: Mapping[str, Any], **fields: Any) -> dict:
        """A background-work row: *fields*, the routing, this process as its writer, and its checkpoint."""
        pid, start = self.writer()
        return {**fields, **{k: str(routing.get(k) or "") for k in ROUTE_KEYS},
                "pid": pid, "host_start_time": start, "checkpoint": str(routing.get("checkpoint") or "")}

    def wake(self, identity: str, routing: Mapping[str, Any], **fields: Any) -> dict:
        """Hand the wake to the session owner when it runs the chat here (``owner_wake``), else queue it on
        ``process_registry.completion_queue``, the queue every drain reads; returns it.

        Queued, it is upstream's ``watch_disabled`` notice: its ``message`` goes to the agent as written. *identity* is
        the drains' per-event key; the routing proves the owner the way a terminal's does."""
        from agent_runtime.long_tool_calls.owner_wake import tell_the_owners_chat
        from terminal_backends.process_registry import process_registry
        event = {**{k: str(routing.get(k) or "") for k in ROUTE_KEYS}, **fields, "fork_wake": self.event_type,
                 "type": "watch_disabled", "session_id": identity, "event_id": identity}
        event["message"] = self._text(event)
        # MUTATION: always queue it and test_authority_background_work's chat gets it as a notice it may have muted.
        if not tell_the_owners_chat(event, f"[IMPORTANT: {event['message']}]", self.settle):
            process_registry.completion_queue.put(event)
        return event

    def settle(self, evt: Any) -> bool:
        """The drain is done with this wake (delivered, steered, or dropped for good): retire its row.

        True when a row was removed. Any other event type, or a wake with no row, is a no-op."""
        if not isinstance(evt, Mapping) or evt.get("fork_wake") != self.event_type:
            return False
        with self.lock:
            row = self.rows.pop(self._key(evt), None)
            if row is not None:
                self.write_locked(row["checkpoint"])
        return row is not None

    def take_over_lost(self, homes: Iterable[Path], *, now: Callable[[], float] = time.time,
                       identity: Callable[[Any, Any], ProcessIdentity] = same_process) -> list[dict]:
        """The rows under *homes* whose ``(pid, host_start_time)`` is provably gone, now :data:`ROW_LOST` and this
        process's own (so the reader keeps them until their wake settles). One that had finished is taken over too: a
        row goes once its chat is told, and a chat told just before is not told again, by the wake's id. An unprovable
        pid is left alone, an expired row is left to expire and an unreadable file is skipped."""
        wall, (pid, start), taken = float(now()), self.writer(), []
        for path in (Path(home) / self._filename for home in homes):
            try:
                stored = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            mine = []
            for entry in stored if isinstance(stored, list) else ():
                if (not isinstance(entry, dict) or not self._key(entry) or entry.get("pid") == pid
                        or (entry.get("status") != ROW_LOST and (entry.get("expires_at") or wall + 1) <= wall)
                        or not identity(entry.get("pid"), entry.get("host_start_time")).gone):
                    continue
                if entry.get("status") == ROW_RUNNING:
                    entry.update(finished_at=wall,
                                 elapsed_ms=int(max(0.0, wall - float(entry.get("started_at") or wall)) * 1000))
                mine.append({**entry, "status": ROW_LOST, "pid": pid, "host_start_time": start, "checkpoint": str(path),
                             "expires_at": wall + _FINISHED_TTL_S})
            if mine:
                with self.lock:
                    self.rows.update({self._key(row): row for row in mine if self._key(row) not in self.rows})
                    self.write_locked(str(path))
                taken += mine
        return taken

    def write_locked(self, path: str) -> None:
        """Rewrite *path*: this process's rows for it, plus other writers' unexpired entries.

        A row this process re-owned replaces the dead writer's copy. Each row keeps its ``checkpoint``: the
        reader drops a row that names another file, so a copy of this file in another home (a profile clone,
        a backup restore) shows nothing."""
        if not path:
            return
        pid, wall = self.writer()[0], time.time()
        mine = [dict(row) for row in self.rows.values() if row["checkpoint"] == path]
        owned = {self._key(row) for row in mine}
        try:
            from utils import atomic_json_write
            try:
                stored = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                stored = []
            others = [e for e in stored if isinstance(e, dict) and e.get("pid") != pid and self._key(e) not in owned
                      and isinstance(e.get("expires_at"), (int, float)) and e["expires_at"] > wall] \
                if isinstance(stored, list) else []
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            atomic_json_write(path, others + mine)
        except Exception:
            logger.warning("background wake checkpoint %s could not be written", Path(path).name, exc_info=True)


def redacted(text: str) -> str:
    """*text* with its secrets redacted, or :data:`REDACTION_FAILED` when the redactor cannot run."""
    try:
        from agent.redact import redact_sensitive_text
        return redact_sensitive_text(text)
    except Exception:
        # MUTATION: return ``text`` here and test_a_wake_never_carries_text_the_redactor_could_not_run_on reddens.
        return REDACTION_FAILED


#: The process's MCP job wakes: the MCP call result, the log notification and the settle all meet here.
JOB_WAKES = WakeRowStore(EVENT_TYPE, lambda e: (str(e.get("server") or ""), str(e.get("job_id") or "")),
                         CHECKPOINT_FILENAME, lambda e: format_job_finished(e))
register_process_state(__name__, JOB_WAKES.clear, holds=("JOB_WAKES",))


def advertise_job_wake(session: Any) -> bool:
    """Make *session*'s capability ad carry ``experimental["eternia.job_wake"]``. True when installed.

    The SDK builds every ad (``initialize``, the stateless era's per-request capabilities, and our own
    pinned re-handshake) through ``ClientSession._build_capabilities`` with ``experimental=None``
    hard-coded, so the instance's builder is wrapped. A session without that builder (an older SDK,
    a double) is left alone and the server sees no declaration — the wake itself still works."""
    build = getattr(session, "_build_capabilities", None)
    if not callable(build) or getattr(build, "_eternia_job_wake", False):
        return False

    def _with_job_wake(version):
        caps = build(version)
        experimental = dict(getattr(caps, "experimental", None) or {})
        experimental[JOB_WAKE_CAPABILITY] = {"version": JOB_WAKE_VERSION}
        return caps.model_copy(update={"experimental": experimental})

    _with_job_wake._eternia_job_wake = True
    try:
        session._build_capabilities = _with_job_wake
    except Exception:
        logger.debug("MCP job-wake capability could not be declared", exc_info=True)
        return False
    return True


def routing_for_call(call_kwargs: Mapping[str, Any]) -> dict:
    """The caller's routing, read on the TOOL WORKER thread (contextvars do not cross to the MCP loop).

    Same fields and fallbacks a background ``terminal`` stamps on its completion, so every drain that
    can prove a terminal completion's owner proves this one the same way."""
    task_id = str(call_kwargs.get("task_id") or "")
    try:
        from approval.context import get_current_session_key
        session_key = get_current_session_key(default="") or task_id
    except Exception:
        session_key = task_id
    try:
        from gateway.session_context import get_session_env
        parent_session_id = get_session_env("HERMES_SESSION_ID", "")
    except Exception:
        parent_session_id = ""
    return {"session_key": session_key, "task_id": task_id, "owner_task_id": task_id,
            "parent_session_id": parent_session_id, "checkpoint": _checkpoint_path()}


def _checkpoint_path() -> str:
    """Where this call's rows go — resolved HERE, on the worker thread, because that is the
    thread a persona turn's head-home scope is recorded on (the same place a ``terminal``
    spawned by this turn resolves ``processes.json``). Empty when no home resolves."""
    try:
        from agent_runtime.install_roots import get_hermes_background_work_home
        return str(Path(get_hermes_background_work_home()) / CHECKPOINT_FILENAME)
    except Exception:
        logger.debug("MCP job checkpoint home unresolved", exc_info=True)
        return ""


def observe_call_result(server_name: str, result: Any, routing: Optional[dict]) -> None:
    """Bind every RUNNING job a tool result names to *routing*. Never raises; first binding wins."""
    if not routing:
        return
    try:
        for job_key, job in _running_jobs(result):
            _bind(server_name, job["job_id"], routing, _job_facts(server_name, job_key, job))
    except Exception:
        logger.debug("MCP job routing capture failed for '%s'", server_name, exc_info=True)


def _bind(server_name: str, job_id: str, routing: dict, facts: Optional[dict] = None) -> None:
    key = (server_name, job_id)
    with JOB_WAKES.lock:
        _expire_locked(time.monotonic())
        if key in JOB_WAKES.live:
            return  # the agent that STARTED the job is the one woken
        JOB_WAKES.live[key] = {**routing, "bound_at": time.monotonic()}
        JOB_WAKES.rows[key] = _running_row(server_name, job_id, routing, facts or {})
        while len(JOB_WAKES.live) > _MAX_ROUTES:
            dropped, _ = JOB_WAKES.live.popitem(last=False)
            JOB_WAKES.rows.pop(dropped, None)
            logger.warning("MCP job route cap reached; forgetting %s/%s", *dropped)
        JOB_WAKES.write_locked(routing.get("checkpoint", ""))
    logger.info("MCP server '%s': job %s will wake session %r when it finishes",
                server_name, job_id, routing.get("session_key"))


def _expire_locked(now: float) -> None:
    for key in [k for k, v in JOB_WAKES.live.items() if now - v["bound_at"] > _ROUTE_TTL_S]:
        JOB_WAKES.live.pop(key, None)
        logger.warning("MCP job %s/%s expired unwoken after %.0fs", key[0], key[1], _ROUTE_TTL_S)
    wall = time.time()
    for key in [k for k, row in JOB_WAKES.rows.items() if row["expires_at"] <= wall]:
        JOB_WAKES.write_locked(JOB_WAKES.rows.pop(key)["checkpoint"])


def _running_jobs(result: Any) -> list[tuple[str, dict]]:
    """``(result key, job block)`` for every RUNNING job named in the result; first mention wins."""
    found: list[tuple[str, dict]] = []
    for payload in _json_payloads(result):
        _collect_jobs(payload, found, _SEARCH_DEPTH)
    unique: dict[str, tuple[str, dict]] = {}
    for job_key, job in found:
        unique.setdefault(job["job_id"], (job_key, job))
    return list(unique.values())


def _job_facts(server_name: str, job_key: str, job: dict) -> dict:
    """What background work shows about a job, read off its block: label, timing, kind."""
    commit = str(job.get("commit") or "")[:7]
    if job_key == "build_job":
        label = f"QA build {commit}" if commit else "QA build"
    else:
        label = str(job.get("label") or f"{server_name} job {job['job_id']}")
    return {"label": label[:160], "job_kind": JOB_KIND_QA_BUILD if job_key == "build_job" else "",
            "eta_ms": _ms(job.get("eta_ms")), "expected_ms": _ms(job.get("expected_ms")),
            "elapsed_ms": _ms(job.get("elapsed_ms"))}


def _ms(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return int(value)


def _json_payloads(result: Any) -> list:
    payloads = []
    structured = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        payloads.append(structured)
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text.lstrip().startswith("{"):
            try:
                payloads.append(json.loads(text))
            except ValueError:
                continue
    return payloads


def running_jobs(node: Mapping[str, Any]) -> list[tuple[str, dict]]:
    """``(result key, job block)`` of each running job this one object of a tool result names."""
    return [(key, job) for key in _JOB_RESULT_KEYS
            if isinstance(job := node.get(key), dict) and isinstance(job.get("job_id"), str) and job["job_id"]
            and str(job.get("status") or "running") == "running"]


def _collect_jobs(node: Any, found: list, depth: int) -> None:
    if depth < 0 or not isinstance(node, dict):
        return
    found += running_jobs(node)
    for value in node.values():
        if isinstance(value, dict):
            _collect_jobs(value, found, depth - 1)
        elif isinstance(value, list):
            for item in value:
                _collect_jobs(item, found, depth - 1)


def on_log_notification(server_name: str, params: Any) -> bool:
    """Queue the wake for a job-finished notification. True only when a wake was queued.

    Not a job event: untouched (False). A job event with no bound route — unknown job, foreign
    job, or one already woken — is logged and dropped (False)."""
    try:
        data, logger_name = getattr(params, "data", None), str(getattr(params, "logger", None) or "")
        job_id = _finished_job_id(data, logger_name)
        if job_id is None:
            return False
        with JOB_WAKES.lock:
            route = JOB_WAKES.live.pop((server_name, job_id), None)
            if route is not None:
                _finish_row_locked((server_name, job_id), data)
        if route is None:
            logger.info("MCP server '%s': job %s finished but no call routed it here; not waking", server_name, job_id)
            return False
        tail = data.get("failure_tail")
        event = JOB_WAKES.wake(
            wake_identity(server_name, job_id), route, server=server_name, job_id=job_id,
            job_kind=JOB_KIND_QA_BUILD if logger_name == QA_BUILD_LOGGER else "",
            outcome=str(data.get("outcome") or "finished"), elapsed_ms=data.get("elapsed_ms"),
            failure_tail=redacted(tail[-_TAIL_CHARS:]) if isinstance(tail, str) else "",
            note=str(data.get("message") or "")[:_TAIL_CHARS])
        logger.info("MCP server '%s': job %s %s — wake queued for session %r",
                    server_name, job_id, event["outcome"], event["session_key"])
        return True
    except Exception:
        logger.debug("MCP job wake failed for '%s'", server_name, exc_info=True)
        return False


def _finished_job_id(data: Any, logger_name: str) -> Optional[str]:
    if not isinstance(data, dict):
        return None
    event, job_id = data.get("event"), data.get("job_id")
    if not (isinstance(job_id, str) and job_id and isinstance(event, str)):
        return None
    if logger_name == QA_BUILD_LOGGER:
        return job_id if event == QA_BUILD_FINISHED else None
    return job_id if event.endswith("_finished") else None


def wake_lost_jobs(homes: Iterable[Path], **proof: Any) -> None:
    """Tell each chat whose MCP job the process that listened for it died with: nobody hears its end now."""
    for row in JOB_WAKES.take_over_lost(homes, **proof):
        JOB_WAKES.wake(wake_identity(row["server"], row["job_id"]), row, server=row["server"], job_id=row["job_id"],
                       job_kind=str(row.get("job_kind") or ""), outcome=ROW_LOST,
                       note="The runtime restarted before its end reached you. Ask for it again if you "
                            "still need it.")


def wake_identity(server_name: str, job_id: str) -> str:
    """The wake's per-event identity: a 32-char digest of both names.

    Born when a readable ``mcp_job:<server>:<job>`` key made two wakes of one server on one day
    the same replay; this stays so the keys of wakes already queued do not move."""
    digest = hashlib.sha256(json.dumps([server_name, job_id]).encode("utf-8")).hexdigest()[:24]
    return f"mcp_job:{digest}"


def format_job_finished(evt: Mapping[str, Any]) -> str:
    """What the agent is told of a finished job."""
    job_id, outcome = evt.get("job_id", "?"), str(evt.get("outcome") or "finished")
    tail = str(evt.get("failure_tail") or "")
    if evt.get("job_kind") == JOB_KIND_QA_BUILD:
        if outcome == "ready":
            return f"QA build ready, job {job_id} — continue: call launch_or_attach/open_app_tab again."
        return (f"QA build {outcome}, job {job_id} — read the failure tail, fix that cause, "
                f"then call launch_or_attach again to start a new build.\nFailure tail:\n{tail or '(none reported)'}")
    message = str(evt.get("note") or "")
    return (f"MCP server {evt.get('server', '?')} job {job_id} finished ({outcome})."
            + (f"\n{message}" if message else "") + (f"\nFailure tail:\n{tail}" if tail else ""))


# Background-work rows: the ``mcp_job`` lane of ``running_work`` reads what these write.


def _running_row(server_name: str, job_id: str, routing: dict, facts: dict) -> dict:
    wall = time.time()
    return JOB_WAKES.row(
        routing, server=server_name, job_id=job_id, label=facts.get("label") or f"{server_name} job {job_id}",
        job_kind=facts.get("job_kind", ""), status=ROW_RUNNING, outcome=None,
        started_at=wall - (facts.get("elapsed_ms") or 0) / 1000.0, eta_ms=facts.get("eta_ms"),
        expected_ms=facts.get("expected_ms"), elapsed_ms=None, finished_at=None, failure_tail="",
        expires_at=wall + _ROUTE_TTL_S)


def _finish_row_locked(key: tuple[str, str], data: dict) -> None:
    row = JOB_WAKES.rows.get(key)
    if row is None:
        return
    outcome, wall, tail = str(data.get("outcome") or "finished"), time.time(), data.get("failure_tail")
    row.update(status=ROW_READY if outcome in _OK_OUTCOMES else ROW_FAILED, outcome=outcome, eta_ms=0,
               elapsed_ms=_ms(data.get("elapsed_ms")), finished_at=wall,
               failure_tail=redacted(tail[-_TAIL_CHARS:]) if isinstance(tail, str) else "",
               expires_at=wall + _FINISHED_TTL_S)
    JOB_WAKES.write_locked(row["checkpoint"])


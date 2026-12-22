"""Route a cancel of one piece of running work to its owning subsystem's interrupt seam (``cancel_work``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.running_work.running.ended import is_ended
from agent_runtime.running_work.running.owner_calls import (
    owner_client, ran_on_the_owner, stop_background_call, stop_call, stop_on_the_owner, turn_on_the_owner)
from agent_runtime.running_work.running.owner_running import sent_admission
from agent_runtime.vocabulary import bounded_operator_text
from agent_runtime.running_work.running.rows import _module
from agent_runtime.running_work.running.surface import find_work_row, split_work_id
from agent_runtime.running_work.running.vocabulary import KIND_CHAT_TURN, KIND_DELEGATION, KIND_DISPATCH, KIND_MESSAGING_TURN, KIND_TERMINAL, KIND_TOOL_CALL, KILL_NOT_FOUND, REASON_NOT_IN_PROCESS

__layer__ = "lanes"

__all__ = ["cancel_turn_dispatches", "cancel_work", "ended_on_the_owner"]


def _delegation_owned_here(mod: Any, delegation_id: str) -> bool:
    """True when THIS process holds the live record for ``delegation_id``.

    Ownership is per-record, not per-module: a process can hold some
    delegations and know nothing about others, and only the holder has the
    ``interrupt_fn`` that can actually stop the child.
    """

    try:
        return any(
            str((record or {}).get("delegation_id") or "") == delegation_id
            for record in mod.list_async_delegations()
        )
    except Exception:
        return False


def cancel_work(work_id: str, *, reason: str = "operator_cancel") -> dict[str, Any]:
    """Route a cancel to the owning subsystem's interrupt seam.

    Never a bare PID kill. Terminal work goes through
    ``process_registry.kill_process``, whose tree-kill is identity-guarded by
    the same ``host_start_time`` baseline this projection verifies; a delegation
    is interrupted alone, by id (``interrupt_delegation``), which lets the child unwind and
    deliver partial results through the normal finalize path. Kinds with no
    interrupt seam return a typed ``cancel_unsupported`` rather than pretending.
    """

    kind, stable = split_work_id(work_id)
    if not kind:
        return {"status": "error", "code": "invalid_request", "work_id": str(work_id or "")}

    row = find_work_row(work_id)
    if row is None:
        return {"status": "error", "code": "not_found", "work_id": work_id}
    if is_ended(row):
        # Listed for a while after it ended (RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE):
        # nothing is left to stop, and no seam is asked to stop it.
        return ended_on_the_owner(work_id) or {"status": "error", "code": "already_ended", "work_id": work_id, "kind": kind,
                "outcome": row.get("outcome")}

    canceller = _CANCELLERS.get(kind)
    if canceller is not None:
        return canceller(work_id, kind, stable, row, reason=reason)

    return {
        "status": "error",
        "code": "cancel_unsupported",
        "work_id": work_id,
        "kind": kind,
        "detail": f"{kind} work has no interrupt seam in v1",
    }


def _cancel_terminal(work_id: str, kind: str, stable: str, row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """Terminal work: ``process_registry.kill_process``, identity-guarded, in the owning process only."""
    registry = _module("terminal_backends.process_registry")
    session = None
    if registry is not None:
        try:
            session = registry.process_registry.get(stable)
        except Exception:
            session = None
    if session is None:
        # The row exists — it came from the durable checkpoint — but the
        # handle lives in another process, so there is nothing here to kill.
        # The same positive-ownership rule the read lanes apply: falling
        # through to `kill_process` would return `not_found` and report
        # "no such work" about work that is demonstrably running.
        return _stopped_by_the_owner(work_id, kind, stable) or {
            "status": "error",
            "code": "cancel_unavailable",
            "work_id": work_id,
            "detail": REASON_NOT_IN_PROCESS,
            "owning_lane": "serve",
        }
    try:
        # consume_output=False: a cancel is not the agent reading its
        # output, so it must not suppress the completion notification.
        result = registry.process_registry.kill_process(
            stable, source="harness.work_cancel", consume_output=False
        )
    except Exception as exc:
        return {
            "status": "error",
            "code": "cancel_failed",
            "work_id": work_id,
            "detail": type(exc).__name__,
        }
    killed = str(result.get("status")) != KILL_NOT_FOUND
    return {
        "status": "cancelled" if killed else "error",
        "code": "" if killed else "not_found",
        "work_id": work_id,
        "kind": kind,
        "result": bounded_operator_text(result.get("status"), limit=80),
    }


def _cancel_delegation(work_id: str, kind: str, stable: str, row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """ONE delegation, by its id, from the process that dispatched it — its siblings keep running."""
    mod = _module("agent.subagents.background")
    if mod is None or not _delegation_owned_here(mod, stable):
        # The interrupt callable lives in the record map of the process that
        # dispatched the child. From anywhere else the interrupt
        # matches nothing and returns 0, which the caller would otherwise
        # read as "the cancel failed" rather than "ask the owning lane".
        return _stopped_by_the_owner(work_id, kind, stable) or {
            "status": "error",
            "code": "cancel_unavailable",
            "work_id": work_id,
            "detail": REASON_NOT_IN_PROCESS,
            "owning_lane": "serve",
        }
    try:
        # By the row's own id: ``interrupt_for_session`` would stop every sub-agent the owning
        # session runs, and the operator pressed Stop on ONE (RT-STOP-ONE-DELEGATION-STOPS-SIBLINGS).
        interrupted = mod.interrupt_delegation(stable, reason=reason)
    except Exception as exc:
        return {
            "status": "error",
            "code": "cancel_failed",
            "work_id": work_id,
            "detail": type(exc).__name__,
        }
    if not interrupted:
        return {
            "status": "error",
            "code": "cancel_failed",
            "work_id": work_id,
            "detail": "that delegation is no longer running",
        }
    return {
        "status": "cancelled",
        "code": "",
        "work_id": work_id,
        "kind": kind,
        "interrupted": int(interrupted),
    }


def _stopped_by_the_owner(work_id: str, kind: str, stable: str) -> dict[str, Any] | None:
    """The answer for a command or a helper a turn on the session owner started, stopped where it runs; None when no
    owner runs it."""

    from agent_runtime.store import owner_work

    try:
        chat = dict(owner_work().background).get(stable)
        if chat is None:
            return None
        client = owner_client()
        stop = client.stop_process if kind == KIND_TERMINAL else client.stop_helper
        stopped = stop(chat.home, chat.session_id, stable)
    except Exception as exc:
        return {"status": "error", "code": "cancel_failed", "work_id": work_id, "detail": type(exc).__name__}
    # It was the owner's a moment ago and is not any more.
    return {"status": "cancelled", "code": "", "work_id": work_id, "kind": kind} if stopped else _already_over(work_id, kind)


def _already_over(work_id: str, kind: str) -> dict[str, Any]:
    """The Stop came after the end, in a dispatch's own word for it (``_DISPATCH_CANCEL_ANSWERED``)."""

    return {"status": "ok", "outcome": "already_finished", "work_id": work_id, "kind": kind}


def ended_on_the_owner(work_id: str, sees: Callable[[dict[str, Any]], bool] | None = None) -> dict[str, Any] | None:
    """The answer to a Stop of a reply or one of its commands that no row names any more, when the session owner ran it
    to its end; None when nothing says so. ``sees``: a paired account's rule, asked of the chat."""

    kind, stable = split_work_id(work_id)
    turn_id, _, call_id = stable.partition(":") if kind == KIND_TOOL_CALL else (stable, "", "")
    if kind not in (KIND_CHAT_TURN, KIND_TOOL_CALL) or (kind == KIND_TOOL_CALL and not call_id):
        return None
    chats = ran_on_the_owner(turn_id, call_id)
    # MUTATION: skip ``sees`` and a paired device learns that another account's turn ran.
    seen = any(sees is None or sees({"owner": {"session_id": chat}}) for chat in chats)
    return _already_over(work_id, kind) if seen else None


def _cancel_chat_turn(work_id: str, kind: str, stable: str, row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """A reply's row: the conversation's own Stop, ONE function (``agent_runtime.chat_turn.engine.turn_stop.stop_turn``).

    ``RT-STOP-REACHES-EVERY-RUNNING-REPLY-THROUGH-ONE-SEAM``: whoever started the reply, the Activity cancel
    and the chat's Stop reach it the same way and answer the same block (``outcome``, ``owner_observed``,
    ``ends``, ``stopped``); a pass of an until-done Work run ends the WHOLE run, as the chat's Stop does
    (``RT-WORK-CLAIM-RUNS-UNTIL-DONE``). ``status`` is ``cancelled`` when a reply was reached (running here,
    or told to stop as it starts) and ``cancel_requested`` when only the run was marked. A reply this process
    neither runs nor holds in its queue is ``cancel_unavailable`` (``REASON_NOT_IN_PROCESS``), as for every
    other kind of work owned by another process.
    """

    from agent_runtime.chat_turn import stop_turn

    session = str((row.get("owner") or {}).get("session_id") or "")
    stop = stop_turn(session, stable, reason=reason, cancel_dispatches=cancel_turn_dispatches,
                     on_owner=lambda: stop_on_the_owner(session, stable))
    if stop is None:
        return ended_on_the_owner(work_id) or {"status": "error", "code": "cancel_unavailable", "work_id": work_id, "kind": kind,
                "detail": REASON_NOT_IN_PROCESS, "owning_lane": "serve"}
    return {"status": "cancelled" if stop.owner_observed else "cancel_requested", "code": "", "work_id": work_id,
            "kind": kind, **stop.block()}


def cancel_turn_dispatches(session_id: str, turn_id: str, *, reason: str = "operator_stop") -> list[dict]:
    """Cancel every request the turn ``(session_id, turn_id)`` sent that is still in flight: what each Stop door
    hands ``chat_turn.stop_turn``. Each answers for itself: ``stopping`` (its turn gets its own Stop),
    ``cancelled`` (it waited; the entry goes) or ``already_finished``."""

    from agent_runtime.running_work.dispatch.agent_chat_dispatch.local import cancel_turn_requests

    return cancel_turn_requests(session_id, turn_id, reason=reason)


def _cancel_tool_call_arm(work_id: str, kind: str, stable: str, row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    if row.get("background"):
        return _cancel_background_tool_call(work_id, stable)
    return _cancel_tool_call(work_id, row, reason=reason)


def _cancel_background_tool_call(work_id: str, handle: str) -> dict[str, Any]:
    """A promoted long tool call: its worker's interrupt bit, in the process running it."""

    from agent_runtime.running_work.running.lanes_process import background_call_session_key

    lane = _module("agent_runtime.long_tool_calls.long_tool_calls")
    answer = lane.cancel(handle) if lane is not None else {
        "status": "error", "code": "not_owned_here", "detail": "this process does not run that call"}
    if answer.get("code") == "not_owned_here" and (key := background_call_session_key(handle)).startswith("agent:"):
        try:
            if not stop_background_call(key, handle):
                return _already_over(work_id, KIND_TOOL_CALL)
            answer = {"status": "cancel_requested", "code": "", "handle": handle}
        except Exception as exc:
            answer = {"status": "error", "code": "cancel_failed", "detail": type(exc).__name__}
    return {**answer, "work_id": work_id, "kind": KIND_TOOL_CALL}


def _cancel_tool_call(work_id: str, row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """RW2: stop ONE foreground command; its turn carries on (RT-STOP-TOOL-CALL-ENDS-WHOLE-TURN).

    Never a pid kill, and never ``agent.interrupt()`` (the soft stop ``/stop`` sends, which ends
    the whole turn): only the thread executing this call gets the interrupt bit
    (``live_turns.interrupt_tool_call``), so the command is killed (rc 130,
    ``[Command interrupted]``), the model reads that as the call's result and the reply goes on.
    ``stopped`` / ``turn_continues`` say so to the client; stopping the reply is the turn's own Stop.
    """

    from agent_runtime.chat_turn import interrupt_tool_call

    parent = str(row.get("parent_work_id") or "")
    turn_id, call_id = parent.partition(":")[2], str(row.get("tool_call_id") or "")
    if not interrupt_tool_call(turn_id, call_id, reason=reason):
        turn = turn_on_the_owner(str((row.get("owner") or {}).get("session_id") or ""), turn_id)
        try:
            stopped = turn is not None and stop_call(turn, call_id)
        except Exception as exc:
            return {"status": "error", "code": "cancel_failed", "work_id": work_id, "detail": type(exc).__name__}
        if turn is not None and not stopped:
            return _already_over(work_id, KIND_TOOL_CALL)
        if not stopped:
            return ended_on_the_owner(work_id) or {
                "status": "error",
                "code": "cancel_unavailable",
                "work_id": work_id,
                "detail": REASON_NOT_IN_PROCESS,
                "owning_lane": "serve",
            }
    return {
        "status": "cancelled",
        "code": "",
        "work_id": work_id,
        "kind": KIND_TOOL_CALL,
        "stopped": KIND_TOOL_CALL,
        "turn_continues": True,
        "parent_work_id": parent,
    }


def _cancel_dispatch(work_id: str, kind: str, stable: str, row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """A dispatch: ``agent_chat_dispatch.request_cancel``, which stops its turn or settles it unstarted.

    This only routes. ``not_owned_here`` remains for a process where the lane cannot be loaded at all.

    A Stop is an operator's act, not a projection read, so the lane is loaded when this
    process never dispatched anything: a serve restarted since a request's supervisor
    ended answered ``not_owned_here`` and left the request and what it started running
    (seen live 2026-11-20, lane w1118a-hstop) — the row's own settle and group end need
    only the store, which any process reads.
    """

    lane = _module("agent_runtime.running_work.dispatch.agent_chat_dispatch")
    if lane is None:
        try:
            import agent_runtime.running_work.dispatch.agent_chat_dispatch as lane
        except Exception:
            lane = None
    if lane is None:
        # The supervisor lives in that module; a process that never imported it
        # supervises nothing, so the row is simply not ours to stop.
        return {"status": "error", "code": "not_owned_here", "work_id": work_id, "kind": kind,
                "detail": "this process does not supervise that dispatch"}
    answer = lane.request_cancel(stable, reason=reason)
    outcome = str(answer.get("outcome") or "")
    detail = _DISPATCH_CANCEL_ANSWERED.get(outcome)
    if detail is None:
        return {"status": "error", "code": outcome or "cancel_failed", "work_id": work_id, "kind": kind,
                "detail": _DISPATCH_CANCEL_REFUSAL_DETAIL.get(outcome, str(answer.get("detail") or ""))}
    result = {"status": "ok", "outcome": outcome, "work_id": work_id, "kind": kind, "reason": reason}
    if "state" in answer:
        result["state"] = answer.get("state")
    if detail:
        result["detail"] = detail
    return result


def _cancel_messaging_turn(work_id: str, kind: str, stable: str, row: dict[str, Any], *, reason: str) -> dict[str, Any]:
    """A linked app's message on the session owner, waiting or running; the messages behind it go on. One still on the
    serve's own queue has no seam."""

    if not row["cancellable"]:
        return {"status": "error", "code": "cancel_unsupported", "work_id": work_id, "kind": kind,
                "detail": "this message is not on the session owner"}
    try:
        root, _, submission_id = stable.partition("/")
        sent = sent_admission(root, submission_id)
        was = owner_client().withdraw(sent[0], root, sent[1]) if sent is not None else ""
    except Exception as exc:
        return {"status": "error", "code": "cancel_failed", "work_id": work_id, "detail": type(exc).__name__}
    if not was:  # on its way to its chat's owner this moment
        return {"status": "error", "code": "cancel_failed", "work_id": work_id, "detail": "the message is not there yet"}
    return _already_over(work_id, kind) if was == "terminal" else {
        "status": "cancelled", "code": "", "work_id": work_id, "kind": kind}


#: The outcomes of ``request_cancel`` that ANSWER the cancel (``status: ok``), and the
#: sentence each carries ("" for none). Any other outcome is a typed refusal. A table,
#: not an ``if outcome ==`` ladder (W0-G5): the remote leg (D1.07) added three.
_DISPATCH_CANCEL_ANSWERED = {
    "stopping": "",
    "cancelled": "",
    "already_finished": "already finished; its result is kept",
    # A paired install had not started it; the row's mark stops this install sending it.
    "not_running": "the paired install had not started it; it will not be sent",
}

#: The sentence each typed dispatch-cancel refusal carries; ``peer_refused`` carries the far side's reason.
_DISPATCH_CANCEL_REFUSAL_DETAIL = {
    "not_owned_here": "this process does not supervise that dispatch",
    "peer_unreachable": "the paired install running it could not be reached; this install will not re-send it",
}


#: ``cancel_work``'s interrupt seams by work kind; a kind absent here is ``cancel_unsupported``.
_CANCELLERS = {
    KIND_CHAT_TURN: _cancel_chat_turn,
    KIND_TERMINAL: _cancel_terminal,
    KIND_DELEGATION: _cancel_delegation,
    KIND_TOOL_CALL: _cancel_tool_call_arm,
    KIND_DISPATCH: _cancel_dispatch,
    KIND_MESSAGING_TURN: _cancel_messaging_turn,
}

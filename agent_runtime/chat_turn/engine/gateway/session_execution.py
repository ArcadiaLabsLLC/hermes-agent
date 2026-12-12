"""Execution evidence on native sessions; SessionDB remains the durable owner."""
from __future__ import annotations
__layer__ = "lanes"

import json
import threading
from contextlib import nullcontext

from agent_runtime.chats import update_session_meta

_TERMINAL = frozenset({"complete", "interrupted", "error"})


def checkpoint_guard(session: dict):
    return session["history_lock"] if session.get("native_execution") else nullcontext()


def publish(sessions: dict, frame: dict, write):
    params = frame.get("params") or {}
    session = sessions.get(params.get("session_id")) if isinstance(params, dict) else None
    if session is None:
        return write(frame)
    with checkpoint_guard(session):
        stamp(session, frame)
        return write(frame)


def control(session: dict):
    """Fence provider interrupt against a later admission without holding history."""
    return session.setdefault("execution_control_lock", threading.RLock())


def _store(session, record):
    from agent_runtime.upstream_doors import tui_session_db

    with tui_session_db(session) as db:
        if db is None:
            raise RuntimeError("Execution storage is unavailable")
        def merge(raw):
            prior = json.loads(raw) if raw else {}
            value = {**prior, **record}
            if prior.get("status") in _TERMINAL:
                value["status"] = prior["status"]
                if "result" in prior:
                    value["result"] = prior["result"]
            value["cancel_requested"] = bool(prior.get("cancel_requested") or record["cancel_requested"])
            return json.dumps(value, separators=(",", ":"))
        return json.loads(update_session_meta(db, "native_execution:" + record["id"], merge))


def admit(session: dict, execution_id: str | None) -> None:
    """Called inside the native turn claim, before any provider work."""
    if not execution_id:
        session.pop("native_execution", None)
        return
    from agent_runtime.upstream_doors import tui_session_db

    with tui_session_db(session) as db:
        if db is None:
            raise RuntimeError("Execution storage is unavailable")
        key = "native_execution:" + execution_id
        record = {"id": execution_id, "session_key": session["session_key"],
                  "status": "running", "cancel_requested": False}
        def create(raw):
            if raw is not None:
                raise ValueError("Execution already admitted; recover its outcome instead of replaying it")
            return json.dumps(record, separators=(",", ":"))
        update_session_meta(db, key, create)
    session["native_execution"] = record


def submitted(session: dict) -> None:
    record = session.get("native_execution")
    user = session.get("_submit_user_row") or {}
    if record is not None and isinstance(user.get("_row_id"), int):
        record = {**record, "user_row_id": user["_row_id"]}
        session["native_execution"] = _store(session, record)


def uncertain(session: dict, execution_id: str) -> None:
    with session["history_lock"]:
        record = session.get("native_execution")
        if record is None or record["id"] != execution_id or record["status"] in _TERMINAL:
            return
        record = {**record, "status": "unknown"}
        session["native_execution"] = _store(session, record)


def rejected(session: dict) -> None:
    """Settle a known pre-dispatch rejection, only if its evidence can be saved."""
    record = session.get("native_execution")
    if record is not None:
        session["native_execution"] = _store(session, {**record, "status": "error"})


def stamp(session: dict, frame: dict) -> None:
    """The native event and terminal receipt share the history lock."""
    record = session.get("native_execution")
    if record is None or frame.get("method") != "event":
        return
    params = frame.get("params") or {}
    # Relayed compute events already carry their execution identity.
    if params.get("execution_id", record["id"]) != record["id"]:
        return
    params["execution_id"] = record["id"]
    payload = params.get("payload") or {}
    from agent_runtime.chat_turn.engine.gateway.inflight_recovery import record as record_inflight
    record_inflight(session, params.get("type"), payload)
    status = payload.get("status")
    if params.get("type") == "message.complete" and status in _TERMINAL:
        from agent_runtime.chat_turn.engine.gateway.execution_result import public_result
        record = {**record, "status": status, "result": public_result(payload)}
        session["native_execution"] = _store(session, record)


def snapshot(session: dict, execution_id: str | None) -> dict | None:
    live = session.get("native_execution")
    if live is not None and (not execution_id or live["id"] == execution_id):
        return dict(live)
    if not execution_id:
        return None
    from agent_runtime.upstream_doors import tui_session_db

    with tui_session_db(session) as db:
        if db is None:
            raise RuntimeError("Execution storage is unavailable")
        raw = db.state_meta.get("native_execution:" + execution_id)
        if raw is None:
            return None
        record = json.loads(raw)
        key = str(session.get("session_key") or "")
        if record["session_key"] != key and record["session_key"] not in db.lineage.lineage(key):
            raise ValueError("Execution belongs to another session")
    if record["status"] not in _TERMINAL:
        record["status"] = "unknown"
    return record


def request_stop(session: dict, expected: str) -> bool:
    """Latch intent without manufacturing an outcome. Caller holds control + history."""
    record = session.get("native_execution")
    if record is None or record["id"] != expected or record["status"] in _TERMINAL:
        return False
    record = {**record, "cancel_requested": True}
    session["native_execution"] = _store(session, record)
    return session["native_execution"]["status"] not in _TERMINAL


def interrupt(sid: str, session: dict, expected: str) -> bool:
    from agent_runtime.upstream_doors import tui_interrupt_session_turn

    with control(session):
        with session["history_lock"]:
            if not request_stop(session, expected):
                return False
        tui_interrupt_session_turn(sid, session, expected_execution_id=expected)
        return True


def host_interrupted(host, sid: str, session: dict, request_id, frame: dict) -> bool:
    """A compute-host interrupt naming ``expected_execution_id`` stops exactly that execution and
    acks it. False = no expected id: the host's own interrupt runs."""
    if not (expected := frame.get("expected_execution_id")):
        return False
    from tui_gateway.compute_host import now_ns
    host._reply("interrupt.ack", sid, request_id, applied=interrupt(sid, session, expected), applied_ns=now_ns())
    return True


def holds_session(session: dict) -> bool:
    """An unsettled native execution, or a settled one with prompts queued behind it, keeps its
    session from either reaper."""
    execution = session.get("native_execution")
    return bool(execution) and (execution.get("status") not in _TERMINAL
                                or bool(session.get("queued_prompt") or session.get("queued_prompts")))


def exact_interrupt_reply(params: dict, rid, sess_nowait, ok) -> dict | None:
    """session.interrupt with ``expected_execution_id``: stop exactly that execution, before any
    process-wide voice effect. ``None`` leaves the request to upstream's handler, which passes its
    own session lookup and reply builder."""
    expected = str(params.get("expected_execution_id") or "").strip()
    if not expected:
        return None
    session, err = sess_nowait(params, rid)
    if err:
        return err
    applied = interrupt(str(params.get("session_id") or ""), session, expected)
    return ok(rid, {"status": "interrupted" if applied else "not_interrupted", "interrupted": applied})


def adopt(session: dict, record: dict | None) -> bool:
    """A compute child adopts the parent's admitted receipt, never admits twice."""
    if record is None:
        session.pop("native_execution", None)
        return True
    evidence = snapshot(session, record["id"])
    if evidence is None:
        raise RuntimeError("Execution receipt is unavailable")
    if evidence["status"] in _TERMINAL:
        raise ValueError("Execution already settled")
    session["native_execution"] = {**evidence, "status": "running"}
    return not evidence["cancel_requested"]


def host_turn_adopted(host, emit, sid: str, request_id: str, session: dict, frame: dict) -> bool:
    """A compute-host turn start adopts the parent's execution record (under the history lock); a
    record it cannot adopt ends the turn interrupted. ``emit`` is the gateway's event emitter, handed
    in by the host (the upstream file keeps its own private reads). False = the host already replied."""
    if adopt(session, frame.get("native_execution")):
        return True
    from tui_gateway.compute_host import now_ns
    emit("message.complete", sid, {"text": "", "status": "interrupted"})
    host._reply("turn.end", sid, request_id, interrupted=True, ended_ns=now_ns())
    return False


def host_turn_persisted(host, emit, persist, sid: str, request_id: str, session: dict, frame: dict,
                        text) -> bool:
    """A native execution's user row is durable (``persist``, the gateway's submit-row writer) before
    its turn runs; a refused write ends the turn with the refusal. False = the host already replied."""
    if not session.get("native_execution"):
        return True
    refusal = persist(request_id, session, text, frame.get("display_kind"))
    if refusal is None:
        return True
    message = refusal["error"]["message"]
    emit("message.complete", sid, {"text": message, "status": "error"})
    host._reply("turn.error", sid, request_id, message=message)
    return False

"""The journal's five writes — persist, transition, resolve, stop, mark stale.

Every write goes through ``_mutate_session``, the ONE write chokepoint: the
session's lock held for the whole read-modify-write, the turn cap applied, and a
lock timeout returned as a typed outcome instead of a hang.
"""

from __future__ import annotations

from typing import Any, Callable, TypeVar

from agent_runtime.vocabulary import now_iso_micro
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import TURN_RECORD_SCHEMA_VERSION
from agent_runtime.providers import ACTIVE_MODEL_ROUTE, ModelRoute
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token

from agent_runtime.chat_turn.engine.mission_chat_turns.records import TURN_ENDED_AT_KEY, _safe_elements
from agent_runtime.chat_turn.engine.mission_chat_turns.journal_metadata import safe_journal_metadata
from agent_runtime.chat_turn.engine.mission_chat_turns.states import TERMINAL_TURN_STATES, INFLIGHT_TURN_STATES, TURN_STATE_PENDING, JOURNAL_TURN_STATES, LEGACY_TURN_STATES, TurnResolution, TURN_STATE_EXECUTING, TURN_STATE_INTERRUPTED, _JOURNAL_TRANSITIONS, _LEGACY_TO_JOURNAL_STATE, MissionChatTurnPersistOutcome, _record_state, _safe_turn_state, next_turn_state
from agent_runtime.chat_turn.engine.mission_chat_turns.storage import _apply_session_turn_cap, _gc_session_files, _read_session_map, _session_file_path, _session_lock_path, _write_session_file, try_session_lock

__layer__ = "stores"


_T = TypeVar("_T")


def persist_mission_chat_turn(
    *,
    session_id: str | None,
    client_message_id: str | None,
    turn_id: str | None,
    elements: list[dict[str, Any]] | None,
    state: str | None = None,
    write_ahead: bool = False,
    metadata: dict[str, Any] | None = None,
) -> MissionChatTurnPersistOutcome:
    session_key = safe_assignment_text(session_id, limit=240)
    message_key = safe_assignment_text(client_message_id, limit=240)
    if not session_key or not message_key:
        return MissionChatTurnPersistOutcome.SKIPPED_NO_KEYS
    requested_state = _safe_turn_state(state) if state is not None else None
    if state is not None and requested_state is None:
        return MissionChatTurnPersistOutcome.REJECTED_INVALID_STATE
    if state is None and not elements:
        return MissionChatTurnPersistOutcome.SKIPPED_EMPTY_LEGACY
    safe_elements = _safe_elements(elements)
    if state is None and not safe_elements:
        return MissionChatTurnPersistOutcome.SKIPPED_EMPTY_LEGACY
    stamps = _turn_stamps(session_key, message_key, turn_id, metadata)  # outside the lock; cached per process

    def _mutate(session: dict[str, Any]) -> tuple[bool, MissionChatTurnPersistOutcome]:
        existing = session.get(message_key)
        resolved_state = next_turn_state(
            _record_state(existing),
            requested_state,
            write_ahead=write_ahead,
        )
        if resolved_state is None:
            return False, MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION
        # C8 turn-start anchor: stamped ONCE at write-ahead (the moment the turn
        # begins) and carried unchanged through every later flush/terminal
        # persist, so replay can order turns by when they STARTED instead of
        # when they settled. Records that predate the anchor never get one
        # retro-stamped — they fall back to settle-time order (honest fallback,
        # no fabricated keys).
        started_at = (
            safe_assignment_text((existing or {}).get("started_at"), limit=80)
            if isinstance(existing, dict)
            else None
        )
        if write_ahead and not started_at:
            started_at = now_iso_micro()
        prior = dict(existing) if isinstance(existing, dict) else {}
        session[message_key] = {
            **stamps,
            **prior,
            "schema_version": TURN_RECORD_SCHEMA_VERSION,
            "turn_id": safe_assignment_token(turn_id) or safe_assignment_token(message_key),
            "state": resolved_state,
            "updated_at": now_iso_micro(),
            **({"started_at": started_at} if started_at else {}),
            "elements": safe_elements,
            **safe_journal_metadata(metadata),
        }
        return True, MissionChatTurnPersistOutcome.PERSISTED

    return _mutate_session(
        session_key,
        _mutate,
        timeout_result=MissionChatTurnPersistOutcome.SKIPPED_LOCK_TIMEOUT,
        protected_message=message_key,
    )


def _turn_stamps(session_key: str, message_key: str, turn_id: str | None,
                 metadata: dict[str, Any] | None) -> dict[str, Any]:
    """The turn's address and ``ran_by``, stamped on its FIRST write (RT-NAMING-ADDRESS-VALUE,
    RT-TURN-EDITION-STAMP). Absent stays absent: a segment that cannot be named writes no address."""

    from agent_runtime.install_roots import turn_address
    from agent_runtime.build_identity import ran_by

    meta = metadata if isinstance(metadata, dict) else {}
    address = turn_address(
        persona_instance_id=safe_assignment_text(meta.get("persona_instance_id"), limit=200),
        chat_id=safe_assignment_text(meta.get("root_chat_session_id"), limit=240) or session_key,
        turn_id=safe_assignment_token(turn_id) or safe_assignment_token(message_key),
    )
    return {**({"address": str(address)} if address is not None else {}), "ran_by": ran_by()}


def transition_mission_chat_turn(
    *,
    session_id: str | None,
    client_message_id: str | None,
    turn_id: str | None,
    state: str,
    metadata: dict[str, Any] | None = None,
    elements: list[dict[str, Any]] | None = None,
    started_at: str | None = None,
    origin: dict[str, str] | None = None,
) -> MissionChatTurnPersistOutcome:
    """Durably advance the exactly-once persona-chat journal.

    The record is keyed by stable root plus client id and also carries the turn
    id.  Invalid/backwards transitions fail closed; callers may safely repeat a
    transition to its current state after a crash.

    ``started_at`` is the turn's admission instant (``chat_turn_commit/turn_record.py``): the
    record's FIRST write stamps it as the turn's start; absent, that write's own clock does.
    A record that already has a start keeps it.
    """

    session_key = safe_assignment_text(session_id, limit=240)
    message_key = safe_assignment_text(client_message_id, limit=240)
    requested = _safe_turn_state(state)
    if not session_key or not message_key:
        return MissionChatTurnPersistOutcome.SKIPPED_NO_KEYS
    if requested not in JOURNAL_TURN_STATES:
        return MissionChatTurnPersistOutcome.REJECTED_INVALID_STATE
    stamps = _turn_stamps(session_key, message_key, turn_id, metadata)  # outside the lock; cached per process

    def _mutate(session: dict[str, Any]) -> tuple[bool, MissionChatTurnPersistOutcome]:
        existing = session.get(message_key)
        current = _record_state(existing) if isinstance(existing, dict) else None
        if current in LEGACY_TURN_STATES:
            current = _LEGACY_TO_JOURNAL_STATE.get(current)
        if requested not in _JOURNAL_TRANSITIONS.get(current, set()):
            return False, MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION
        now_iso = now_iso_micro()
        record = {**stamps, **existing} if isinstance(existing, dict) else dict(stamps)
        # Only admission may supply sender evidence. Never backfill from a replaying reader.
        if origin is not None:
            from agent_runtime.chat_turn.engine.mission_chat_turns.records import operator_origin

            installation, account = origin.get("install_id"), origin.get("client_scope")
            prior = record.get("execution_install"), record.get("execution_account")
            if (requested != TURN_STATE_PENDING
                    or origin != operator_origin(installation, account, session_key, turn_id, message_key)
                    or (existing and prior != (installation, account))):
                return False, MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION
            record.update(execution_install=installation, execution_account=account)
        if not record.get("started_at"):
            # MUTATION: stamp ``now_iso`` here regardless and test_turn_record's journal case reddens.
            record["started_at"] = safe_assignment_text(started_at, limit=80) or now_iso
        record.update(
            {
                "schema_version": TURN_RECORD_SCHEMA_VERSION,
                "turn_id": safe_assignment_token(turn_id) or safe_assignment_token(message_key),
                "state": requested,
                "updated_at": now_iso,
            }
        )
        if elements is not None:
            record["elements"] = _safe_elements(elements)
        else:
            record.setdefault("elements", [])
        record.update(safe_journal_metadata(metadata))
        session[message_key] = record
        return True, MissionChatTurnPersistOutcome.PERSISTED

    return _mutate_session(
        session_key,
        _mutate,
        timeout_result=MissionChatTurnPersistOutcome.SKIPPED_LOCK_TIMEOUT,
        protected_message=message_key,
    )


def record_active_model_route(
    *, session_id: str, client_message_id: str, turn_id: str, route: ModelRoute,
) -> bool:
    """Write the active route only on its existing executing turn, without moving the turn clock."""

    def _mutate(session: dict[str, Any]) -> tuple[bool, bool]:
        record = session.get(client_message_id)
        if not isinstance(record, dict) or record.get("turn_id") != turn_id:
            return False, False
        if _record_state(record) != TURN_STATE_EXECUTING:
            return False, False
        if record.get(ACTIVE_MODEL_ROUTE) == route:
            return False, True  # the previous append may have failed
        record[ACTIVE_MODEL_ROUTE] = route
        return True, True

    return _mutate_session(session_id, _mutate, timeout_result=False, protected_message=client_message_id)


def resolve_mission_chat_turn(
    *,
    session_id: str | None,
    client_message_id: str | None,
    turn_id: str | None,
    action: TurnResolution = TurnResolution.DISMISS,
    resolution_actor: str | None = None,
    resolution_reason: str | None = None,
) -> MissionChatTurnPersistOutcome:
    session_key = safe_assignment_text(session_id, limit=240)
    message_key = safe_assignment_text(client_message_id, limit=240)
    exact_turn = safe_assignment_token(turn_id)
    if not session_key or not message_key or not exact_turn:
        return MissionChatTurnPersistOutcome.SKIPPED_NO_KEYS

    def _mutate(session: dict[str, Any]) -> tuple[bool, MissionChatTurnPersistOutcome]:
        existing = session.get(message_key)
        if not isinstance(existing, dict):
            return False, MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION
        if (
            _record_state(existing) not in action.states
            or safe_assignment_token(existing.get("turn_id")) != exact_turn
        ):
            return False, MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION
        if existing.get("resolution") == action.value:
            return False, MissionChatTurnPersistOutcome.PERSISTED
        record = dict(existing)
        record.update(
            {
                "state": action.result_state,
                "updated_at": now_iso_micro(),
                "resolved_at": now_iso_micro(),
                "resolution": action.value,
                "resolution_actor": safe_assignment_text(
                    resolution_actor, limit=160
                )
                or "operator",
                "resolution_reason": safe_assignment_text(
                    resolution_reason, limit=320
                )
                or f"explicit {action.value}",
            }
        )
        session[message_key] = record
        return True, MissionChatTurnPersistOutcome.PERSISTED

    return _mutate_session(
        session_key,
        _mutate,
        timeout_result=MissionChatTurnPersistOutcome.SKIPPED_LOCK_TIMEOUT,
        protected_message=message_key,
    )


def stop_mission_chat_turn(
    *,
    session_id: str | None,
    client_message_id: str | None,
    turn_id: str | None,
    elements: list[dict[str, Any]] | None = None,
    metadata: dict[str, Any] | None = None,
) -> MissionChatTurnPersistOutcome:
    """Settle THIS turn as stopped: ``interrupted`` with ``stopped: True`` (RT-STOPPED-TURN-SETTLES-AS-A-REPLY).

    Called by the turn's own executor when the run returned interrupted (an operator Stop
    reached the agent's interrupt seam), so nothing is ambiguous and nothing needs resolving.
    ``interrupted`` is the state every reader already treats as "cut off before a reply was
    recorded" (the ``turn_interrupted`` marker, ``retry_of``, running work); ``stopped`` is what
    tells it apart from a crash. Only an in-flight record is flipped: a settled one is refused.
    """

    session_key = safe_assignment_text(session_id, limit=240)
    message_key = safe_assignment_text(client_message_id, limit=240)
    if not session_key or not message_key:
        return MissionChatTurnPersistOutcome.SKIPPED_NO_KEYS

    def _mutate(session: dict[str, Any]) -> tuple[bool, MissionChatTurnPersistOutcome]:
        existing = session.get(message_key)
        if not isinstance(existing, dict) or _record_state(existing) not in INFLIGHT_TURN_STATES:
            return False, MissionChatTurnPersistOutcome.REJECTED_STALE_TRANSITION
        record = dict(existing)
        record.update(
            {
                "turn_id": safe_assignment_token(turn_id) or safe_assignment_token(message_key),
                "state": TURN_STATE_INTERRUPTED,
                "updated_at": now_iso_micro(),
            }
        )
        if elements is not None:
            record["elements"] = _safe_elements(elements)
        record.update(safe_journal_metadata({**(metadata or {}), "stopped": True}))
        session[message_key] = record
        return True, MissionChatTurnPersistOutcome.PERSISTED

    return _mutate_session(
        session_key,
        _mutate,
        timeout_result=MissionChatTurnPersistOutcome.SKIPPED_LOCK_TIMEOUT,
        protected_message=message_key,
    )


def mark_stale_inflight_turns_interrupted(
    *,
    session_id: str | None,
    active_client_message_id: str | None,
) -> list[str]:
    """Flip a session's dead in-flight turn records to ``interrupted``.

    Callers MUST guarantee no live executor on the session: hold its root
    lease (``persona_chat_root_lease`` — held for a native turn's entire
    execution and released by the kernel when the executor dies), or run from
    a lane that already serializes sends per session. Under that guarantee
    every OTHER in-flight record —
    journal ``pending``/``executing`` as much as legacy
    ``running`` — is a corpse that can no longer settle itself (live incident
    2026-07-25: a reaped Launcher took its serve child down mid-turn and the
    QA relay record froze at ``executing`` forever, a permanently "running"
    console). ``interrupted`` is the one repair state the history projection
    renders as a typed ``turn_interrupted`` marker row. Only ``state`` and
    ``updated_at`` change: the record's facts (``provider_submitted``, its tool
    elements, ``stopped``) are what the executor wrote and stay as they are.
    """

    session_key = safe_assignment_text(session_id, limit=240)
    active_key = safe_assignment_text(active_client_message_id, limit=240)
    if not session_key:
        return []

    def _mutate(session: dict[str, Any]) -> tuple[bool, list[str]]:
        flipped: list[str] = []
        now_iso = now_iso_micro()
        for message_key, record in session.items():
            safe_key = safe_assignment_text(message_key, limit=240)
            if not safe_key or safe_key == active_key or not isinstance(record, dict):
                continue
            if _record_state(record) not in INFLIGHT_TURN_STATES:
                continue
            record["state"] = TURN_STATE_INTERRUPTED
            record["updated_at"] = now_iso
            flipped.append(safe_key)
        return bool(flipped), flipped

    # Lock timeout returns [] — this repair is opportunistic by design
    # (repair-on-next-write); the next send in the session retries it.
    return _mutate_session(
        session_key,
        _mutate,
        timeout_result=[],
        protected_message=active_key,
    )


def _stamp_endings(session: dict[str, Any], before: dict[str, str | None]) -> None:
    """``ended_at``: the write that moves a record into a terminal state stamps it with that write's own
    clock (its ``updated_at``), whichever of the five writes it was. A repeated terminal write never moves
    it; a settled turn reopened by a proven reply (``budget_exhausted`` -> ``native_committed``) is stamped
    again when it settles again."""

    for key, record in session.items():
        # MUTATION: drop the ``before`` check and test_turn_record_counts_and_span's stamp moves on a re-settle.
        if (isinstance(record, dict) and _record_state(record) in TERMINAL_TURN_STATES
                and before.get(key) not in TERMINAL_TURN_STATES):
            record[TURN_ENDED_AT_KEY] = record.get("updated_at") or now_iso_micro()


def _mutate_session(
    session_key: str,
    mutator: Callable[[dict[str, Any]], tuple[bool, _T]],
    *,
    timeout_result: _T,
    protected_message: str | None = None,
) -> _T:
    """Single write chokepoint for one chat session's turn file.

    Holds that session's exclusive cross-process file lock for the whole
    read-modify-write window so concurrent CLI turns in the SAME chat can never
    lose each other's records — while turns in DIFFERENT chats take different
    locks and never contend. On lock timeout the mutation is skipped and
    ``timeout_result`` is returned — a chat turn must never hang on a stuck
    lock; the skip is surfaced through the typed persist outcome.

    Every changed write applies the per-session turn cap (same lock, same
    atomic tmp-replace). When the write CREATES a new session file, a
    best-effort directory GC bounds the session count (see
    ``_gc_session_files``). Retention never evicts ``running`` records or the
    protected record being written, and it is invisible to the mutator result.
    """

    path = _session_file_path(session_key)
    changed = False
    created = False
    with try_session_lock(_session_lock_path(session_key)) as acquired:
        if not acquired:
            return timeout_result
        created = not path.exists()
        session = _read_session_map(path)
        before = {key: _record_state(record) for key, record in session.items()}
        changed, result = mutator(session)
        if changed:
            _stamp_endings(session, before)
            _apply_session_turn_cap(session, protected_message=protected_message)
            _write_session_file(path, session)
    # Bound the session-file count only when a new session file appeared — the
    # only moment the directory can grow. Runs OUTSIDE the session lock (it
    # takes the GC lock + non-blocking per-candidate locks; the just-written
    # session is protected), so the hot per-flush path (rewrites of an existing
    # session file) never pays for a directory scan.
    if changed and created:
        _gc_session_files(protected_session_key=session_key)
    return result

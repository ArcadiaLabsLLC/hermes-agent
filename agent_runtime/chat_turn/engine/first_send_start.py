"""The first send's start: ``runtime.chat.message`` with ``start`` reuses or places ONE instance, once.

Row ``RT-PKG-THE-FIRST-SEND-REUSES-OR-PLACES-ONE-INSTANCE-ONCE`` (owner approved G9 Phase 2, 2026-12-17;
lane decisions D1-D10, D9 the owner's 2026-12-18 ruling). A first message names its agent and where it
runs (``start = {install_id, workspace_id, target}``), and the accept itself picks the instance and the
chat, so the ack names both and the worker never mints or places:

* **The choice** is the one "reuse idle, else place" rule (``agents.idle_instances``, owner 2026-11-19),
  read and acted on under the agent's staffing fence (``store.agent_staffing_locks``), which every
  account of the install shares. ``target: "home"`` first takes Home's ready chat of the caller's
  account when it is this agent's (D9): kept on its instance when that one is idle, else moved to the
  predicate's idle pick, else to a newly placed one.
* **Frozen before effects.** The accept receipt records the choice in state ``allocating`` (W1) before
  anything is placed or minted (W2), then the instance and chat it got (W3), then ``accepted`` with the
  ack (``mark_accepted``). A retry of an ``allocating`` receipt resumes the frozen choice and never
  chooses again; the effects are idempotent on their own keys (``start-place:<turn digest>`` for the
  placement, ``send:<turn_request_id>`` for the mint), so a crash between any two writes ends with one
  instance and one chat. A definitive refusal at W2 forgets the receipt (no chat, a typed reason); an
  uncertain one keeps it and answers ``start_uncertain`` so the same id completes it.
* **The root.** A placed instance's own first chat is the send's (``adopted``); a reused instance gets a
  fresh root (``minted``); Home's ready chat stays the root wherever it moves (``home``). A resumed
  receipt follows its chat to the instance holding it now, so a move landed since is never undone.
* **Readiness** is answered from cached facts only (D3): ``unknown`` passes, a cached refused sign-in
  refuses ``auth_failed`` before W1.
* **Status before the chat is known** (D7): :func:`start_status` answers by ``turn_request_id`` from the
  receipt, owner-checked against the start's ``client_scope``.

``runtime.home.next_chat.ensure`` / ``get`` stay for what is not opening (D10): ensure keeps one hidden
chat warm for the picked agent before any message, and its ``session_id`` is what a model pick before the
first message targets. Opening and sending never go through them.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from agent_runtime.chat_turn.engine.chat_verb_names import ChatTurnInvalid
from agent_runtime.chat_turn.engine.chat_turn_reservations import (
    STATE_ALLOCATING,
    STATE_SETTLED,
    ChatTurnReservationError,
    forget_chat_turn,
    read_chat_turn_receipt,
    turn_request_digest,
)
from agent_runtime.vocabulary import HarnessLockUnavailable, safe_assignment_token

__layer__ = "lanes"

TARGET_NEW, TARGET_HOME = "new", "home"
START_TARGETS = (TARGET_NEW, TARGET_HOME)
CHOICE_REUSED, CHOICE_PLACED, CHOICE_HOME = "reused", "placed", "home"
ROOT_MINTED, ROOT_ADOPTED, ROOT_HOME = "minted", "adopted", "home"
#: Home's ready chat: kept on its idle instance, moved to an idle pick, or moved to a new seat.
HOME_KEEP, HOME_MOVE, HOME_PLACE = "keep", "move", "place"
REASON_UNCERTAIN = "start_uncertain"
_START_KEYS = frozenset({"install_id", "workspace_id", "target"})
#: Params a start cannot ride with: it picks the instance and the chat itself.
_START_CONFLICTS = (("session_id", "start_with_session"), ("persona_instance_id", "start_with_instance"),
                    ("new_session", "start_with_new_session"), ("retry_of", "start_with_retry"))
#: The start block's fields an ack and a status answer carry.
_PUBLIC = ("install_id", "workspace_id", "persona_id", "target", "choice", "persona_instance_id",
           "session_id", "root")


class StartRefused(ChatTurnReservationError):
    """A typed start refusal; ``code`` is the reason the client branches on. Nothing was created."""


def _after_write(step: str) -> None:
    """Called after each durable step (``W1``, ``W2``, ``W3``). A no-op; tests crash here."""


@dataclass(frozen=True)
class StartRequest:
    install_id: str
    workspace_id: str
    target: str
    persona_id: str
    client_scope: str | None
    turn_request_id: str

    @property
    def admission_scope(self) -> str:
        """A start admits under its own key, never a chat's, so placing waits on no history lock."""
        return f"start:{turn_request_digest(self.turn_request_id)}"

    @property
    def tokens(self) -> tuple[str, ...]:
        """What the accept receipt fingerprints beside the message: another place is another send."""
        return ("--start", self.install_id, self.workspace_id, self.target)

    def admit(self, reservation: Any, request: Any) -> tuple[dict[str, Any], list[str]]:
        """This start's accept step (:func:`admit_start`): the start the send carries brings it, so the
        turn service runs it without importing the first send."""
        return admit_start(reservation, request)


def parse_start(params: dict, turn_request_id: str, persona_id: str) -> StartRequest | None:
    """``start`` validated at the door, or ``None``; refused before any write."""

    raw = params.get("start")
    if raw is None:
        return None
    for key, reason in _START_CONFLICTS:
        if params.get(key) not in (None, False, ""):
            raise ChatTurnInvalid(reason, f"invalid params: start picks the chat itself; drop {key}")
    # MUTATION: accept any target and test_a_refused_start_creates_nothing reddens.
    if (not isinstance(raw, dict) or set(raw) != _START_KEYS or raw.get("target") not in START_TARGETS
            or any(not isinstance(raw[key], str) or safe_assignment_token(raw[key]) != raw[key]
                   for key in ("install_id", "workspace_id"))):
        raise ChatTurnInvalid("start_invalid", "invalid params: start must be exactly "
                              "{install_id, workspace_id, target: \"new\" | \"home\"} with token ids")
    from agent_runtime.chats import request_client_scope

    return StartRequest(raw["install_id"], raw["workspace_id"], raw["target"], persona_id,
                        request_client_scope(params), turn_request_id)


# ── the accept step ──────────────────────────────────────────────────────────


def admit_start(reservation: Any, request: Any) -> tuple[dict[str, Any], list[str]]:
    """Choose, freeze and act for a first send, inside its accept receipt lock.

    Answers the ack's extra fields and the worker's argv (the message plus ``--session-id``). Raises
    :class:`StartRefused`. Called between ``verify_payload`` and ``mark_accepted``.
    """

    start: StartRequest = request.start
    frozen = reservation.record.start if reservation.record.state == STATE_ALLOCATING else None
    readiness = _readiness(start.persona_id)
    if frozen is None:
        _start_admit(start, readiness)
    keys = _fence_keys(start, frozen)
    from agent_runtime.store import agent_staffing_locks

    try:
        with agent_staffing_locks(keys):
            if frozen is None:
                frozen = _choose(start, keys)
                reservation.mark_allocating(frozen)
                _after_write("W1")
            frozen = _act(reservation, request, frozen)
    except HarnessLockUnavailable as exc:
        raise StartRefused(REASON_UNCERTAIN, "The agent is being staffed by another send. Retry with the same id.") from exc
    readiness["prewarm"] = _prewarm(start.persona_id)
    extra = {"start": public_start(frozen), "queued": False, "queue_position": None, "readiness": readiness}
    return extra, [*request.argv, "--session-id", frozen["session_id"], *request.delivery_flags]


def public_start(frozen: dict[str, Any]) -> dict[str, Any]:
    return {key: frozen.get(key) for key in _PUBLIC}


def _start_admit(start: StartRequest, readiness: dict[str, Any]) -> None:
    """W0: every check that refuses with nothing written."""

    from agent_runtime.agents import action_target_refusal, install_id
    from agent_runtime.store import WorkspaceStore

    if not install_id() or install_id() != start.install_id:
        raise StartRefused("installation_changed", "Installation changed. Nothing was sent.")
    try:
        workspace = WorkspaceStore().get(start.workspace_id)
    except Exception:
        workspace = None
    if workspace is None or workspace.archived or workspace.id != start.workspace_id:
        raise StartRefused("workspace_not_found", "Workspace unavailable. Nothing was sent.")
    reason = action_target_refusal("place", start.persona_id, client_scope=start.client_scope)
    if reason:
        raise StartRefused(reason, "This agent cannot start a chat here. Nothing was sent.")
    # MUTATION: pass a cached refused sign-in and test_a_refused_start_creates_nothing reddens.
    if readiness["provider"] == "not_ready" and readiness.get("reason") == "auth_failed":
        raise StartRefused("auth_failed", "The agent's provider sign-in was refused. Nothing was sent.")


def _readiness(persona_id: str) -> dict[str, Any]:
    """Cached provider facts only (D3): never a profile walk on the accept."""

    from agent_runtime.agents import cached_provider_readiness, resolve_persona

    try:
        persona = resolve_persona(persona_id)
    except Exception:
        persona = None
    verdict = cached_provider_readiness(persona) if persona is not None else {"provider": "unknown", "reason": None}
    return {"provider": verdict["provider"], "reason": verdict.get("reason"), "profile": "unknown"}


def _prewarm(persona_id: str) -> str | None:
    try:
        from agent_runtime.chat_turn.engine.persona_prewarm_hook import request_send_prewarm

        outcome = request_send_prewarm(persona_id)
    except Exception:
        return None
    return None if outcome is None else (outcome.result or {}).get("state")


def _fence_keys(start: StartRequest, frozen: dict[str, Any] | None) -> set[tuple[str, str, str]]:
    """The send's agent in its workspace, plus Home's ready chat's holder's workspace when it may move."""

    keys = {(start.install_id, start.persona_id, start.workspace_id)}
    holder_ws = (frozen or {}).get("holder_workspace_id") if frozen else _home_holder_workspace(start)
    if holder_ws:
        keys.add((start.install_id, start.persona_id, holder_ws))
    return keys


def _home_record(start: StartRequest) -> dict[str, Any] | None:
    if start.target != TARGET_HOME or not start.client_scope:
        return None
    from agent_runtime.chats import ready_chat

    try:
        record = ready_chat({"client_scope": start.client_scope})
    except Exception:
        return None
    return record if record.get("session_id") and record.get("persona_id") == start.persona_id else None


def _start_instance(instance_id: str | None) -> Any:
    from agent_runtime.agents import PersonaInstanceStore

    try:
        return PersonaInstanceStore().get(instance_id) if instance_id else None
    except Exception:
        return None


def _home_holder_workspace(start: StartRequest) -> str | None:
    record = _home_record(start)
    instance = _start_instance(record.get("persona_instance_id")) if record else None
    return getattr(instance, "workspace_id", None) or None


def _idle_ids(persona_id: str, workspace_id: str | None) -> list[str]:
    from agent_runtime.agents import idle_instances

    return [instance.id for instance in idle_instances(persona_id, workspace_id)] if workspace_id else []


def _choose(start: StartRequest, keys: set[tuple[str, str, str]]) -> dict[str, Any]:
    """The one choice, read under the fence: Home's ready chat (D9), else reuse idle, else place."""

    digest = turn_request_digest(start.turn_request_id)
    frozen: dict[str, Any] = {
        "install_id": start.install_id, "workspace_id": start.workspace_id, "persona_id": start.persona_id,
        "client_scope": start.client_scope, "target": start.target, "place_key": f"start-place:{digest}",
        "mint_key": f"send:{start.turn_request_id}", "persona_instance_id": None, "session_id": None, "root": None,
    }
    home = _home_record(start)
    if home is not None:
        holder = _start_instance(home.get("persona_instance_id"))
        holder_ws = getattr(holder, "workspace_id", None)
        if holder_ws and (start.install_id, start.persona_id, holder_ws) not in keys:
            raise StartRefused(REASON_UNCERTAIN, "Home's ready chat moved while it was read. Retry with the same id.")
        frozen.update(choice=CHOICE_HOME, home_session_id=home["session_id"], holder_workspace_id=holder_ws,
                      holder_instance_id=home.get("persona_instance_id"))
        if holder is not None and holder.id in _idle_ids(start.persona_id, holder_ws):
            return {**frozen, "home_action": HOME_KEEP, "reused_instance_id": holder.id}
        pick = [i for i in _idle_ids(start.persona_id, start.workspace_id) if i != frozen["holder_instance_id"]]
        if pick:
            return {**frozen, "home_action": HOME_MOVE, "reused_instance_id": pick[0]}
        return {**frozen, "home_action": HOME_PLACE}
    idle = _idle_ids(start.persona_id, start.workspace_id)
    if idle:
        return {**frozen, "choice": CHOICE_REUSED, "reused_instance_id": idle[0]}
    return {**frozen, "choice": CHOICE_PLACED}


# ── the effects (W2) and the record (W3) ─────────────────────────────────────


def _act(reservation: Any, request: Any, frozen: dict[str, Any]) -> dict[str, Any]:
    """W2 then W3, or a resumed W3 that follows its chat to its holder now."""

    if frozen.get("session_id"):
        return {**frozen, "persona_instance_id": _holder_of(frozen["session_id"]) or frozen["persona_instance_id"]}
    try:
        instance_id, session_id, root = _effect(frozen)
    except StartRefused as exc:
        if exc.code != REASON_UNCERTAIN:
            # A definitive refusal leaves no chat; the receipt goes so a retry chooses afresh.
            forget_chat_turn(request.turn_request_id)
        raise
    except (OSError, HarnessLockUnavailable) as exc:
        raise StartRefused(REASON_UNCERTAIN, "The start could not finish. Retry with the same id.") from exc
    _after_write("W2")
    frozen = {**frozen, "persona_instance_id": instance_id, "session_id": session_id, "root": root}
    reservation.mark_allocating(frozen)
    _after_write("W3")
    return frozen


def _effect(frozen: dict[str, Any]) -> tuple[str, str, str]:
    choice = frozen["choice"]
    if choice == CHOICE_REUSED:
        instance_id = frozen["reused_instance_id"]
        return instance_id, _start_mint(frozen, instance_id), ROOT_MINTED
    if choice == CHOICE_PLACED:
        instance_id, session_id = _place(frozen)
        return instance_id, session_id, ROOT_ADOPTED
    session_id = frozen["home_session_id"]
    action = frozen["home_action"]
    target = frozen.get("reused_instance_id") if action != HOME_PLACE else _place(frozen)[0]
    if action != HOME_KEEP:
        _start_move(session_id, target)
    from agent_runtime.chats import promote_on_send

    promote_on_send(session_id)
    return target, session_id, ROOT_HOME


@contextmanager
def _start_chat_db(*, session_id: str | None = None, persona_instance_id: str | None = None,
             persona_id: str | None = None) -> Iterator[Any]:
    from agent_runtime.chats import SessionDbAccess, open_chat_session_db, resolve_conversation_chat_scope

    scope = resolve_conversation_chat_scope(session_id=session_id, persona_instance_id=persona_instance_id,
                                            persona_id=persona_id)
    db = open_chat_session_db(scope, access=SessionDbAccess.WRITE)
    if db is None:
        raise StartRefused(REASON_UNCERTAIN, "The chat store is unavailable. Retry with the same id.")
    with closing(db):
        yield db


def _start_mint(frozen: dict[str, Any], instance_id: str) -> str:
    """A fresh root on the reused instance, idempotent on ``send:<turn_request_id>``."""

    from agent_runtime.agents import PersonaInstanceStore, RetiredPersonaInstanceError
    from agent_runtime.chats import ConversationOwnerError, PersonaChatMintError, PersonaChatPersistenceError
    from agent_runtime.chats import mint_chat_root

    try:
        with _start_chat_db(persona_instance_id=instance_id, persona_id=frozen["persona_id"]) as db:
            minted = mint_chat_root(instance_store=PersonaInstanceStore(), session_db=db,
                                    persona_id=frozen["persona_id"], persona_instance_id=instance_id,
                                    idempotency_key=frozen["mint_key"], select=True,
                                    client_scope=frozen["client_scope"])
    except RetiredPersonaInstanceError as exc:
        raise StartRefused("instance_retired", "The chosen instance was retired. Nothing was sent.") from exc
    except PersonaChatPersistenceError as exc:
        raise StartRefused(REASON_UNCERTAIN, "The chat could not be stored yet. Retry with the same id.") from exc
    except PersonaChatMintError as exc:
        raise StartRefused(exc.code, "The chat could not be started. Nothing was sent.") from exc
    except ConversationOwnerError as exc:
        raise StartRefused(exc.reason, "The chat could not be started. Nothing was sent.") from exc
    return minted.session_id


def _place(frozen: dict[str, Any]) -> tuple[str, str]:
    """One more seat in the send's workspace, idempotent on ``start-place:<turn digest>``."""

    from agent_runtime.agents import place_agent_seat

    outcome = place_agent_seat({
        "persona_id": frozen["persona_id"], "workspace_id": frozen["workspace_id"],
        "idempotency_key": frozen["place_key"],
        **({"client_scope": frozen["client_scope"]} if frozen["client_scope"] else {}),
    })
    if outcome.refusal is not None:
        data = outcome.refusal.data or {}
        # ``rolled_back`` is the create's own word for "nothing stands": anything else may have landed.
        reason = (data.get("reason") or "place_refused") if data.get("rolled_back", True) else REASON_UNCERTAIN
        raise StartRefused(reason, str(outcome.refusal.message))
    return outcome.result["persona_instance_id"], outcome.result["default_chat_session_id"]


def _start_move(session_id: str, target: str) -> None:
    """Home's ready chat onto ``target``; the caller already holds both agents' staffing fences."""

    from agent_runtime.agents import RetiredPersonaInstanceError
    from agent_runtime.chats import ChatMoveRefused, PersonaChatBusyError, move_chat

    try:
        with _start_chat_db(session_id=session_id) as db:
            move_chat(session_db=db, session_id=session_id, to_instance_id=target, requested_by="first_send",
                      staffing_held=True)
    except RetiredPersonaInstanceError as exc:
        raise StartRefused("instance_retired", "The chosen instance was retired. Nothing was sent.") from exc
    except ChatMoveRefused as exc:
        raise StartRefused(str(exc.error_kind), exc.error) from exc
    except PersonaChatBusyError as exc:
        raise StartRefused("chat_busy", "Home's ready chat is busy. Nothing was sent.") from exc


def _holder_of(session_id: str) -> str | None:
    """The instance holding ``session_id`` now (a move since the choice is followed, never undone)."""

    from agent_runtime.chats import persona_chat_session_owner

    try:
        with _start_chat_db(session_id=session_id) as db:
            return persona_chat_session_owner(db, session_id)
    except Exception:
        return None


# ── status by turn_request_id, before the client knows the chat (D7) ────────


def start_status(params: dict) -> dict[str, Any]:
    """``runtime.operator.conversation.status`` without ``session_id``: the start's own receipt.

    ``{turn_request_id, outcome, start, queue_position, admitted, ...}`` where ``outcome`` is
    ``not_recorded`` | ``allocating`` | ``queued`` | ``unsettled`` | ``finished`` | ``stopped``, and once the
    chat is known the execution status fields. Refuses (``StartRefused``) another account's start as
    ``conversation_owner_changed``, a receipt with no start as ``conversation_identity_required``.
    """

    from agent_runtime.chats import ConversationOwnerError, request_client_scope

    key = params.get("turn_request_id")
    if not isinstance(key, str) or not key.strip():
        raise StartRefused("conversation_identity_required", "Name the turn by its turn_request_id.")
    try:
        scope = request_client_scope(params)
    except ConversationOwnerError as exc:
        raise StartRefused(exc.reason, "Invalid conversation owner.") from exc
    record = read_chat_turn_receipt(key)
    if record is None:
        return {"turn_request_id": key, "outcome": "not_recorded", "admitted": False, "start": None,
                "queue_position": None}
    start = record.start
    if not start:
        raise StartRefused("conversation_identity_required", "This turn names its chat; ask with session_id.")
    # MUTATION: drop the owner check and test_a_first_send_places_one_instance_and_its_retry_is_the_same_ack reddens.
    if start.get("client_scope") != scope:
        raise StartRefused("conversation_owner_changed", "This turn belongs to another account.")
    if "install_id" in params and params["install_id"] != start.get("install_id"):
        raise StartRefused("installation_changed", "Installation changed.")
    answer = {"turn_request_id": key, "start": public_start(start), "queue_position": None,
              "admitted": record.state != STATE_ALLOCATING}
    if record.state == STATE_ALLOCATING:
        return {**answer, "outcome": "allocating"}
    return {**answer, **_execution(start["session_id"], key, record)}


def _execution(session_id: str, key: str, record: Any) -> dict[str, Any]:
    from agent_runtime.chat_turn.engine.chat_root_send_queue import position
    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record
    from agent_runtime.chat_turn.engine.operator_execution import execution_status

    if mission_chat_turn_record(session_id=session_id, client_message_id=key) is not None:
        return {**execution_status(session_id, key), "queue_position": position(session_id, key) or None}
    queued = position(session_id, key)
    if queued:
        return {"outcome": "queued", "queue_position": queued}
    if record.state == STATE_SETTLED:
        return {"outcome": "stopped" if record.exit_code == 130 else "finished"}
    return {"outcome": "unsettled"}

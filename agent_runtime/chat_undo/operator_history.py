"""Preview/apply history controls on one explicitly addressed operator chat."""
from __future__ import annotations

from agent_runtime.upstream_doors import conversation_messages, session_record_row
from agent_runtime.chats import chat_in, owner_row
from persistence.conversation.messages import ConversationRequest, TranscriptView

from contextlib import ExitStack, closing, contextmanager
from enum import StrEnum
import hashlib
import json
import re
import uuid

from agent_runtime.chats import chat_session_db
from agent_runtime.chat_undo import history_controls
from agent_runtime.chats import resume_tip
from agent_runtime.chats import require_session_owner
from agent_runtime.chat_settings import STANDING_RULE_CONFIG_KEY
from agent_runtime.vocabulary import HarnessLockUnavailable
from agent_runtime.store import chat_history_admission_lock, chat_history_mutation_lock
from agent_runtime.chat_history import OperatorConversationRefused, inspection_identity, operator_session_read
from agent_runtime.chats import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.turn_requests import chat_may_be_busy
from agent_runtime.chat_undo.history_cancellation import require_not_cancelled

__layer__ = "lanes"


class HistoryAction(StrEnum):
    BRANCH = "branch"
    REWIND = "rewind"


def _action(params):
    try:
        return HistoryAction(params.get("action"))
    except ValueError as exc:
        raise OperatorConversationRefused("invalid_history_action") from exc


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def _scopes(params):
    return sorted({params["session_id"], params["persona_instance_id"], f"persona:{params['persona_id']}"})


def require_history_idle(params):
    session = params["session_id"]
    from agent_runtime.chat_undo.history_recovery import pending_history_operation
    pending = pending_history_operation(session)
    if pending is not None and pending != params.get("operation_id"):
        raise OperatorConversationRefused("history_recovery_required")
    if chat_may_be_busy(session):
        raise OperatorConversationRefused("conversation_busy")


@contextmanager
def history_write_scope(params):
    """Fence history writes while serializing only the brief admission check.

    Translate acquisition refusals here, never errors from the caller after a
    mutation: an exception after ``yield`` may follow a committed write.
    """
    with ExitStack() as writer, ExitStack() as admission:
        try:
            for scope in _scopes(params):
                writer.enter_context(chat_history_mutation_lock(scope))
                admission.enter_context(chat_history_admission_lock(scope))
            writer.enter_context(persona_chat_root_lease(params["session_id"], observer_kind="history_control"))
        except (HarnessLockUnavailable, PersonaChatBusyError) as exc:
            raise OperatorConversationRefused("conversation_busy") from exc
        require_history_idle(params)
        admission.close()
        yield


#: What upstream calls the row of a report that starts a turn no person sent: a helper's result, an ended command, ...
_REPORT_KINDS = frozenset({"async_delegation_complete", "process_complete", "internal_notification"})


def _starts_by_itself(rows, at):
    """Whether row *at* is such a report and starts a turn. One that came while tools ran belongs to the turn it is in."""
    row, before = rows[at], rows[at - 1] if at else {}
    return (row.get("role") == "user" and row.get("display_kind") in _REPORT_KINDS
            and before.get("role") != "tool" and not before.get("tool_calls"))


def stored_turn_id(db, client_message_id):
    """The id a turn's rows and its file record carry. A person's message is stored under its admission's id, a report
    that starts a turn under its own: a client that saw the turn run knows it by the admission."""
    held = db.admissions.get(admission_id=client_message_id)
    # MUTATION: answer the given id alone and test_a_report_is_found_by_the_id_its_turn_ran_under reddens.
    return held.request_id if held is not None and held.principal_id.startswith("automation:") else client_message_id


def _ended_by_a_stop(row):
    metadata = row.get("display_metadata")
    return row.get("role") == "assistant" and isinstance(metadata, dict) and metadata.get("interrupted") is True


def displayed_reply_boundary(db, tip, row_id=None, client_message_id=None):
    """Locate one ended turn, answered or stopped, in the same visible history that branch copies."""
    from session_rules.turns import user_originated_turn_view
    from agent_runtime.chat_history import logical_persona_chat_client_message_id
    from agent_runtime.chat_turn import persisted_row_is_reply

    if row_id is None:
        client_message_id = stored_turn_id(db, client_message_id)
    # The marker a messaging app's owner writes behind a new chat's first answer (its model and tools) ends no turn.
    # MUTATION: keep it and test_a_reply_to_a_helpers_result_is_a_turn_of_its_own reads an unfinished reply.
    rows = [row for row in conversation_messages(
        db, tip, ConversationRequest(include_row_ids=True, view=TranscriptView.DISPLAY, include_lineage=True)
    ) if row.get("role") != "session_meta"]
    # MUTATION: start at the person's messages alone and test_a_reply_to_a_helpers_result_is_a_turn_of_its_own reddens.
    starts = [i for i, row in enumerate(rows) if user_originated_turn_view(row) is not None or _starts_by_itself(rows, i)]
    matches = []
    for ordinal, (start, end) in enumerate(zip(starts, [*starts[1:], len(rows)])):
        prompt, last = rows[start], rows[end - 1]
        prompt_id = logical_persona_chat_client_message_id(prompt.get("message_id"))
        reply_id = last.get("message_id") if last.get("role") == "assistant" else None
        reply_turn = logical_persona_chat_client_message_id(reply_id)
        # A rotated prompt copy can lose its platform id. A typed reply still
        # identifies its turn exactly. Never borrow a different prompt's id.
        typed_reply_turn = reply_turn if reply_turn != reply_id else None
        if row_id is not None:
            matched = prompt["_row_id"] == row_id
        else:
            matched = (prompt_id or typed_reply_turn) == client_message_id
        if matched:
            if prompt_id and typed_reply_turn and prompt_id != typed_reply_turn:
                raise OperatorConversationRefused("target_unavailable")
            matches.append((ordinal, prompt, last))
    if len(matches) != 1:
        raise OperatorConversationRefused("target_unavailable")
    ordinal, prompt, last = matches[0]
    answered = last.get("role") == "assistant" and last.get("content") and persisted_row_is_reply(last)
    # MUTATION: ask for an answer alone and test_a_stopped_reply_is_branched_and_goes_on reddens.
    if not answered and not _ended_by_a_stop(last):
        raise OperatorConversationRefused("reply_not_complete")
    return dict(row_id=prompt["_row_id"], boundary_row_id=last["_row_id"], ordinal=ordinal,
                draft="", earlier_turns=ordinal + 1, affected_turns=0)


def _target(db, session_id, row_id=None, client_message_id=None, *, after_reply=False, branch=False):
    from session_rules.turns import retryable_user_text, user_originated_turn_view
    from agent_runtime.vocabulary import extract_runtime_context_envelope, extract_skill_preload_envelope
    from agent_runtime.chat_history import safe_display_body_text, INTERNAL_SCAFFOLDING_MARKERS
    from agent_runtime.chat_history import logical_persona_chat_client_message_id

    tip = resume_tip(db, session_id)
    # A branch copies the whole visible history across native compressed ancestry
    # (branch-across-compressed-ancestry plan): it addresses and pins the lineage's
    # DISPLAY rows. Rewind stays on the tip's live rows, as it always has.
    lineage = dict(include_lineage=True, view=TranscriptView.DISPLAY) if branch else {}

    def revision_of():
        if branch:
            return history_controls.branch_history_revision(db, session_id)
        return history_controls.history_control_revision(db, tip)

    revision = revision_of()
    if after_reply:
        return dict(tip=tip, revision=revision, **displayed_reply_boundary(db, tip, row_id, client_message_id))
    stored = conversation_messages(db, tip, ConversationRequest(include_row_ids=True, **lineage))
    users = [row for row in stored if user_originated_turn_view(row) is not None]
    matched = [row for row in users if (
        row.get("_row_id") == row_id if row_id is not None else
        logical_persona_chat_client_message_id(row.get("message_id")) == client_message_id)]
    if len(matched) != 1:
        raise OperatorConversationRefused("target_unavailable")
    target = matched[0]
    # A repaired user/user pair or a compaction carrier is not the prompt the
    # Console selected. Refuse rather than silently combine/remove another ask.
    repaired = [
        row
        for row in conversation_messages(
            db, tip, ConversationRequest(include_row_ids=True, repair_alternation=True, **lineage)
        )
        if user_originated_turn_view(row) is not None
    ]
    view = next((row for row in repaired if row.get("_row_id") == target["_row_id"]), None)
    if view is None or view.get("content") != target.get("content"):
        raise OperatorConversationRefused("target_requires_compaction_review")
    if user_originated_turn_view(target).get("content") != target.get("content"):
        raise OperatorConversationRefused("target_requires_compaction_review")
    try:
        draft = retryable_user_text(target.get("content"))
    except ValueError as exc:
        raise OperatorConversationRefused("prompt_attachments_not_restorable") from exc
    draft, _ = extract_runtime_context_envelope(draft)
    draft, _ = extract_skill_preload_envelope(draft)
    if not isinstance(draft, str) or not draft.strip() or "[Operator attached " in draft:
        raise OperatorConversationRefused("prompt_attachments_not_restorable")
    if any(marker in draft for marker in INTERNAL_SCAFFOLDING_MARKERS) or target.get("finish_reason"):
        raise OperatorConversationRefused("target_unavailable")
    _, redaction = safe_display_body_text(draft, fallback="", limit=64000)
    if redaction != "safe" or len(draft) > 64000:
        raise OperatorConversationRefused("prompt_not_restorable")
    if revision_of() != revision:
        raise OperatorConversationRefused("history_changed")
    ordinal = next(i for i, row in enumerate(repaired) if row["_row_id"] == target["_row_id"])
    return dict(tip=tip, revision=revision, row_id=target["_row_id"], ordinal=ordinal,
                draft=draft, earlier_turns=ordinal, affected_turns=len(repaired) - ordinal)


def _plan(params, session, with_a_guest):
    action = _action(params)
    # A branch is the owner's own chat, with all their tools: a guest's words would stand in it as if they were theirs.
    # MUTATION: drop it and test_a_guests_chat_is_not_branched makes a branch with Ana's words in it.
    if action == HistoryAction.BRANCH and with_a_guest(
            session.scope.head_home, chat_in(session.db, params["session_id"]).root):
        raise OperatorConversationRefused("chat_of_a_guest")
    row_id, client_id = params.get("row_id"), params.get("client_message_id")
    if row_id is not None and (type(row_id) is not int or row_id <= 0):
        raise OperatorConversationRefused("invalid_history_target")
    if row_id is None and (not isinstance(client_id, str) or not client_id or len(client_id) > 240):
        raise OperatorConversationRefused("invalid_history_target")
    boundary = params.get("boundary", "before_user_message")
    if boundary not in {"before_user_message", "after_reply"} or (boundary == "after_reply" and action != HistoryAction.BRANCH):
        raise OperatorConversationRefused("invalid_history_target")
    target = _target(session.db, params["session_id"], row_id, client_id, after_reply=boundary == "after_reply",
                     branch=action == HistoryAction.BRANCH)
    target["boundary"] = boundary
    identity = inspection_identity(params, session.owner)
    target["settings_revision"] = _digest([session.row.get("model_config"), session.row.get("cwd")])
    return {**identity, "action": action.value, **target,
            "preview_token": _digest({**identity, "action": action, **target})}


def preview_operator_history(params, *, with_a_guest):
    """``with_a_guest(home, chat)``: whether a chat, by its first row, is with somebody else on a messaging app."""
    with operator_session_read(params) as (_, session):
        require_history_idle(params)
        return _plan(params, session, with_a_guest)


def _receipt_key(params):
    key = params.get("operation_id")
    if not isinstance(key, str) or re.fullmatch(r"[A-Za-z0-9_-]{16,100}", key) is None:
        raise OperatorConversationRefused("invalid_operation_id")
    return "operator_history:" + _digest([params["session_id"], params.get("client_scope"), key])


def _replay(db, key, request_digest):
    raw = db.state_meta.get(key)
    if raw is None:
        return None
    record = json.loads(raw)
    if record["request_digest"] != request_digest:
        raise OperatorConversationRefused("operation_payload_changed")
    return _with_branch_entry(db, {**record["result"], "replayed": True})


def operator_history_status(params):
    key = _receipt_key(params)
    with operator_session_read(params) as (_, session):
        raw = session.db.state_meta.get(key)
        return {**inspection_identity(params, session.owner), "operation_id": params["operation_id"],
                "state": "applied" if raw else "not_recorded",
                "result": _with_branch_entry(session.db, json.loads(raw)["result"]) if raw else None}


def _with_branch_entry(db, result):
    if result["action"] != HistoryAction.BRANCH:
        return result
    from agent_runtime.chat_history import chat_history_row
    child = result["result_session_id"]
    row = session_record_row(db, child)
    if row is None:
        raise OperatorConversationRefused("branch_unavailable")
    entry = chat_history_row(row, persona_id=result["persona_id"], instance_id=result["persona_instance_id"],
                         session_id=child, session_db=db)
    return {**result, "branch": entry}


def operator_history_origin(params):
    from agent_runtime.chat_history import chat_history_row
    with operator_session_read(params) as (_, session):
        config = json.loads(session.row.get("model_config") or "{}")
        source = config.get("_branched_from")
        row = owner_row(session.db, source) if source else None
        origin = None
        if row is not None:
            require_session_owner(row, params.get("client_scope"))
            origin = chat_history_row(row, persona_id=params["persona_id"], instance_id=params["persona_instance_id"],
                                  session_id=source, session_db=session.db)
        return {**inspection_identity(params, session.owner), "origin": origin}


def apply_operator_history(params, *, with_a_guest):
    from persistence.sqlite._state.errors import (SessionActiveWriteGuardError, SessionTurnLeaseLostError,
                                                  SessionCompressionInProgressError, CompressionSessionClosedError)

    key = _receipt_key(params)
    request_digest = _digest(params)
    with operator_session_read(params) as (_, session):
        replay = _replay(session.db, key, request_digest)
        if replay is not None:
            return replay
        scope = session.scope
    try:
        with history_write_scope(params):
            with operator_session_read(params) as (_, session):
                require_not_cancelled(session.db, key)
                replay = _replay(session.db, key, request_digest)
                if replay is not None:
                    return replay
                plan = _plan(params, session, with_a_guest)
                if plan["preview_token"] != params.get("preview_token"):
                    raise OperatorConversationRefused("history_changed")
                config = _own_config(params, session)
                title = session.row.get("title") or "Conversation"
            db = chat_session_db.open_chat_session_db(scope, access=chat_session_db.SessionDbAccess.WRITE)
            if db is None:
                raise OperatorConversationRefused("session_db_unavailable")
            with closing(db):
                require_session_owner(owner_row(db, params["session_id"]), params.get("client_scope"))
                return _with_branch_entry(db, _apply_native(db, params, plan, config, title, key, request_digest))
    except history_controls.HistoryControlError as exc:
        raise OperatorConversationRefused(exc.reason) from exc
    except (SessionActiveWriteGuardError, SessionTurnLeaseLostError, SessionCompressionInProgressError) as exc:
        raise OperatorConversationRefused("conversation_busy") from exc
    except CompressionSessionClosedError as exc:
        raise OperatorConversationRefused("history_changed") from exc


def _own_config(params, session):
    """What a branch keeps of the chat's metadata. For a chat the session owner has opened, that is the model and effort
    picked for it as they are now; what the owner wrote there about its own runs stays behind."""
    from agent_runtime.chat_verbs import inspect_operator_settings
    from agent_runtime.old_chats import unsettled_config
    from agent_runtime.upstream_doors import session_next_run

    config = json.loads(session.row.get("model_config") or "{}")
    if session_next_run(session.db, params["session_id"]) is None:
        return config
    model = inspect_operator_settings(params)["model"]
    picked = {"provider": model["chat_provider"], "model": model["chat_model"],
              "reasoning_effort": model["chat_reasoning_effort"], "source": "session"}
    # MUTATION: answer ``config`` and test_a_branch_takes_a_message_at_once's branch runs the agent's model.
    return unsettled_config(config, picked if model["chat_model"] or model["chat_reasoning_effort"] else None)


def _take_limits_along(params, child):
    """A branch is held as its chat is: its level and how it asks, which are kept by chat id beside the chats. Before the
    chat is there, so it is never there without them; of a branch that then fails they name no chat."""
    from agent_runtime.chat_settings import SessionControlStore
    from agent_runtime.chat_tools import ChatToolPermissionStore

    controls = SessionControlStore()
    try:
        # MUTATION: leave either out and test_a_branch_is_limited_as_its_chat_is reddens.
        ChatToolPermissionStore().copy(persona_id=params["persona_id"], session_id=params["session_id"], to=child)
        if (asks := controls.read(params["session_id"]).get("approval_mode")) is not None:
            controls.update(child, "approval_mode", asks)
    except (OSError, ValueError, HarnessLockUnavailable) as exc:
        raise OperatorConversationRefused("permissions_unreadable") from exc


def _apply_native(db, params, plan, config, title, key, request_digest):
    result = {**inspection_identity(params, params.get("client_scope")), "action": plan["action"],
              "operation_id": params["operation_id"], "draft": plan["draft"], "replayed": False,
              "result_session_id": params["session_id"], "affected_turns": plan["affected_turns"]}
    if plan["action"] == HistoryAction.BRANCH:
        child = f"persona_chat_{params['persona_instance_id']}_{uuid.uuid4().hex[:12]}"
        result["result_session_id"] = child
        # Explicit branch root: do not inherit compression/default-root/cache identity, nor the standing rule
        # (a branch starts without it; a move and a rewind keep it).
        # MUTATION: drop STANDING_RULE_CONFIG_KEY here and the branch-strips row reddens.
        # Of a chat from an app it is a normal chat: nothing in it goes there.
        for name in ("mission_chat_root_id", "_reset_from", "_delegate_from", "cache_scope_id",
                     STANDING_RULE_CONFIG_KEY, "channel_source", "channel_sender", "channel_key"):
            config.pop(name, None)
        config.update(_branched_from=params["session_id"], persona_id=params["persona_id"],
                      persona_instance_id=params["persona_instance_id"],
                      mission_chat_root_id=child, history_source_session=params["session_id"])
    receipt = (key, json.dumps({"request_digest": request_digest, "result": result}))
    if plan["action"] == HistoryAction.BRANCH:
        _take_limits_along(params, child)
        history_controls.branch_before_message(db, params["session_id"], plan.get("boundary_row_id", plan["row_id"]),
            child_session_id=child,
            after_reply=plan["boundary"] == "after_reply",
            expected_history_digest=plan["revision"], operation_receipt=receipt,
            model_config=config, title=f"{title[:160]} · branch")
    else:
        # Undo is upstream's pinned rewind; the payload digest and the receipt share its write.
        history_controls.rewind_user_turn(db, plan["tip"], plan["ordinal"],
            expected_history_digest=plan["revision"], operation_receipt=receipt)
    return result

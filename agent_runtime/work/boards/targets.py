"""Resolve opaque Work destinations against the current account's operator chat directory."""
from __future__ import annotations

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.vocabulary import NotFound
from agent_runtime.work.boards.assignee import _assignee_token
from agent_runtime.work.boards.context import resolve
from agent_runtime.work.boards.links import account, authorize
from agent_runtime.work.boards.model import KIND_PERSONAL, binding, text
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.sync import observed
from agent_runtime.work.boards.work_store import board as storage
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.agents import effective_workspace_id

__layer__ = "lanes"

_KEYS = ("persona_id", "persona_instance_id", "workspace_id", "session_id")


def _reachable(scope, token):
    try:
        instance = PersonaInstanceStore().get(token)
    except (NotFound, KeyError, OSError, ValueError):
        return False
    return scope.kind == KIND_PERSONAL or effective_workspace_id(instance, active_workspace_id=None) == scope.workspace_id


def _queues(scope, slot):
    authorize(scope)
    for board in observed(scope.workspace_id, slot=slot).boards:
        if slot is not None and slot != board.slot:
            continue
        if board.bound_here and board.brain_dir and board.read_root:
            for path in storage.notes(board):
                yield board.slot, path.relative_to(board.read_root).as_posix(), binding(board), path.stem


def _directory(scope, client):
    from agent_runtime.chat_history import list_instance_conversations

    cursor = None
    while True:
        try:
            page = list_instance_conversations({"client_scope": client, "install_id": scope.install,
                                                "limit": 100, "before": cursor})
        except (OSError, ValueError) as exc:
            raise WorkRefused(Reason.TARGET_UNAVAILABLE) from exc
        yield from page["conversations"]
        cursor = page["next_cursor"]
        if not cursor:
            return


def _destinations(scope, params, caller, *, slot=None, selected=None):
    client = account(params)
    queues = list(_queues(scope, slot))
    if not queues:
        return
    for chat in _directory(scope, client):
        if not chat.get("openable") or not chat.get("persona_instance_id"):
            continue
        destination = {"kind": "operator", **{k: chat.get(k) for k in _KEYS}}
        validated = False
        for key, note, stamp, label in queues:
            token = fingerprint([params["_principal"], scope.owner, destination, key, note, stamp])
            if selected is not None and token != selected:
                continue
            if not validated:
                try:
                    target = resolve(destination, client, caller, scope.install)
                except WorkRefused:
                    break
                if not target.can_start or not _reachable(scope, chat["persona_instance_id"]):
                    break
                validated = True
            same = all(params["conversation"].get(k) == destination[k] for k in _KEYS)
            yield ({"target_id": token, "label": chat.get("title") or chat["persona_id"],
                    "kind": "this_chat" if same else "other_chat", "agent_label": chat["persona_id"],
                    "board_label": key, "queue_label": label},
                   {"slot": key, "note": note, "assignee": target.assignee})


def targets(scope, params, caller, context):
    if context is None:
        raise WorkRefused(Reason.INVALID)
    limit = params.get("limit", 50)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise WorkRefused(Reason.INVALID)
    cursor = text(params["cursor"]) if "cursor" in params else None
    slot = text(params["slot"]) if "slot" in params else None
    result = []
    next_cursor = None
    for choice, _ in _destinations(scope, params, caller, slot=slot):
        if cursor:
            if cursor == fingerprint(["after", slot, choice["target_id"]]):
                cursor = None
            continue
        if len(result) == limit:
            next_cursor = fingerprint(["after", slot, result[-1]["target_id"]])
            break
        result.append(choice)
    if cursor:
        raise WorkRefused(Reason.CURSOR_INVALID)
    return {"source": {"can_start": context.can_start, "reason": None if context.can_start else Reason.UNAVAILABLE},
            "targets": result, "cursor": next_cursor}


def route(scope, params, caller, context):
    if context is None or not context.can_start:
        raise WorkRefused(Reason.TARGET_UNAVAILABLE)
    client = account(params)
    source = params["conversation"]
    if "target_id" in params:
        if set(params) - {"install_id", "owner", "client_scope", "request_id", "conversation", "target_id",
                          "title", "body", "group", "_principal", "_actor", "_runs", "_turns", "_reads"}:
            raise WorkRefused(Reason.INVALID)
        token = text(params["target_id"])
        chosen = next(_destinations(scope, params, caller, selected=token), None)
        if not chosen:
            raise WorkRefused(Reason.TARGET_CHANGED)
        routing = chosen[1]
    else:
        routing = {}

    def verify(board, note):
        account(params)
        resolve(source, client, caller, scope.install)
        if routing:
            fresh = next(_destinations(scope, params, caller, selected=token), None)
            if not fresh or fresh[1] != routing or (board.slot, note) != (routing["slot"], routing["note"]):
                raise WorkRefused(Reason.TARGET_CHANGED)
        else:
            authorize(scope)
            assigned = params.get("assignee", context.assignee)
            if assigned is not None and not _reachable(scope, _assignee_token(assigned or context.assignee)):
                raise WorkRefused(Reason.TARGET_UNAVAILABLE)

    return {**params, **routing, "_verify_destination": verify}

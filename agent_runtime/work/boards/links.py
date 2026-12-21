"""Workspace links refer to existing boards. No task authority is conferred by a link."""
from __future__ import annotations

from agent_runtime.chats import ConversationOwnerError, current_chat_principal, request_client_scope
from agent_runtime.realm_membership import RealmSyncCredential
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.vocabulary import NotFound
from agent_runtime.work.boards.model import KIND_WORKSPACE, binding, text
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.row_policy import offer
from agent_runtime.work.boards.sync import observed
from agent_runtime.work.boards.work_store import board as storage
from agent_runtime.work.boards.work_store.links import LIMIT, refusal, transact
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.workspaces import SlotRefused, require_publish_right, require_workspace

__layer__ = "lanes"


def account(params):
    try:
        principal = current_chat_principal()
        client = request_client_scope(params)
        if principal:
            principal.require_live()
            if principal.client_scope != client:
                raise WorkRefused(Reason.DENIED)
        if not client:
            raise WorkRefused(Reason.DENIED)
        return client
    except ConversationOwnerError as exc:
        raise WorkRefused(Reason.DENIED) from exc


def authorize(scope, credential=None):
    if scope.kind != KIND_WORKSPACE:
        return
    try:
        require_workspace(scope.workspace_id)
        require_publish_right(scope.workspace_id, credential)
    except SlotRefused as exc:
        reason = Reason.WORKSPACE_NOT_FOUND if exc.reason == "workspace_not_found" else Reason.REALM_PUBLISH_DENIED
        raise WorkRefused(reason) from exc
    except (NotFound, OSError, RealmSyncError, ValueError) as exc:
        raise WorkRefused(Reason.REALM_PUBLISH_DENIED) from exc


def board_key(scope, board):
    return scope.install, scope.owner, board.slot


def identity(key):
    return dict(zip(("install_id", "owner", "slot"), key, strict=True))


def inventory(scopes, label, credential):
    found = {}
    for source in scopes:
        try:
            authorize(source, credential)
            for board in observed(source.workspace_id).boards:
                if board.bound_here and board.brain_dir and storage.notes(board):
                    found[board_key(source, board)] = (binding(board), label(source))
        except (WorkRefused, OSError, ValueError):
            continue
    return found


def links(operation, scope, params, scopes, label):
    client = account(params)
    if scope.kind != KIND_WORKSPACE or text(params.get("workspace_id")) != scope.workspace_id:
        raise WorkRefused(Reason.DENIED)
    try:
        credential = RealmSyncCredential.parse(params["credential"]) if "credential" in params else None
    except RealmSyncError as exc:
        raise WorkRefused(Reason.REALM_PUBLISH_DENIED) from exc
    authorize(scope, credential)
    change = None
    if operation != "board_links":
        raw = params.get("board")
        if not isinstance(raw, dict) or set(raw) != {"install_id", "owner", "slot"}:
            raise WorkRefused(Reason.INVALID)
        key = tuple(text(raw[k]) for k in ("install_id", "owner", "slot"))
        if key[0] != scope.install:
            raise WorkRefused(Reason.BOARD_UNAVAILABLE)
        change = (operation == "link_board", key, text(params.get("revision")), text(params.get("request_id")))
    choices = inventory(scopes, label, credential)
    linked, revision, changed = transact(fingerprint([client, scope.owner]),
                                        {k: v[0] for k, v in choices.items()}, change, lambda: account(params))

    def entry(key):
        stamp, owner_label = choices.get(key, (None, None))
        available = stamp is not None and linked.get(key, stamp) == stamp
        return {"board": identity(key), "label": key[2] if available else None,
                "owner_label": owner_label if available else None, "available_here": available,
                "reason": None if available else Reason.BOARD_UNAVAILABLE,
                "link": offer(refusal(True, key in linked, available, len(linked))),
                "unlink": offer(refusal(False, key in linked, available, len(linked)))}

    return {"workspace_id": scope.workspace_id, "revision": revision, "limit": LIMIT,
            "linked": [entry(k) for k in linked], "available": [entry(k) for k in choices if k not in linked],
            **({"changed": changed} if change else {})}

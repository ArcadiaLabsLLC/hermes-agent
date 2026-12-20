"""Console Realms routes. Authorization belongs to the dispatcher, reviewed state to the Realms facade."""

from __future__ import annotations

import threading
from functools import partial
from typing import Any, Callable

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.serve.rpc.serve_rpc.param_readers import read_flag, read_strings, read_text

from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    RpcContext,
    defer_or_inline,
    defer_read,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = ["REALM_LANE_ONLY_METHODS", "REALM_METHODS", "REASON_CODES", "operator_realm_row"]

#: ``data.reason`` -> JSON-RPC code.
REASON_CODES: dict[str, int] = {
    **dict.fromkeys(("invalid_cursor", "invalid_limit"), ERR_INVALID_PARAMS),
    **dict.fromkeys(("skill_not_found", "realm_not_found", "workspace_not_found", "version_has_no_realm_subtree"),
                    ERR_NOT_FOUND),
    **dict.fromkeys(("installation_changed", "stale_revision", "row_changed", "stale_profile_revision",
                     "target_mismatch", "publish_right_required", "realm_not_cloned", "history_limit_reached",
                     "skill_stays_local", "skill_name_taken"), ERR_CONFLICT),
    "invalid_request": ERR_INVALID_PARAMS,
    "confirmation_required": ERR_INVALID_PARAMS,
    "not_found": ERR_NOT_FOUND,
    "version_not_found": ERR_NOT_FOUND,
    "sync_auth_failed": ERR_CONFLICT,
    "membership_denied": ERR_CONFLICT,
    "role_insufficient": ERR_CONFLICT,
    "sync_conflict": ERR_CONFLICT,
    "sync_behind": ERR_CONFLICT,
    "sync_not_adopted": ERR_CONFLICT,
    # Someone else published first (RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE): a
    # precondition the caller can clear by pulling, never a transport failure.
    "sync_push_rejected": ERR_CONFLICT,
    "sync_secret_excluded": ERR_CONFLICT,
    "sync_remote_unreachable": ERR_HANDLER_FAILED,
    "realm_revoked": ERR_CONFLICT,
    # A re-join while the local copy's owed re-key cannot run (``realm_rekey_triggers``); retryable.
    "realm_busy": ERR_CONFLICT,
    # ``runtime.realm.publishing.push`` with no publishing repository connected (no publishing credential).
    "publishing_not_connected": ERR_CONFLICT,
    # ``runtime.realm.publishing.push`` whose folder no longer holds exactly the confirmed ``paths``; ``data.added``
    # / ``data.removed`` name the difference (RT-REALM-PUBLISHING-PUSH-SENDS-ONLY-THE-CONFIRMED-LIST).
    "publishing_list_changed": ERR_CONFLICT,
    # ``runtime.realm.publishing.push`` on a device whose realm sync runs the pure-Python git (a phone): it has no
    # git program to publish a folder with (RT-PHONE-REALM-PUBLISHING-SAYS-NOT-ON-THIS-DEVICE). Not retryable here.
    "publishing_not_on_this_device": ERR_CONFLICT,
}


class _Refused(Exception):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def _refusal(rid: Any, reason: str, message: str, details: dict | None = None, retryable: bool = False) -> dict:
    data = {"reason": reason, "retryable": bool(retryable), **(details or {})}
    return err(rid, REASON_CODES.get(reason, ERR_HANDLER_FAILED), message, data)


def _run_verb(rid: Any, call: Callable[[], dict]) -> dict:
    """Run one verb and render its typed refusal; anything untyped propagates."""
    from agent_runtime.skills import SkillGrantRefused
    from agent_runtime.vocabulary import HarnessLockUnavailable, NotFound
    from agent_runtime.realms import ProfileArtifactResolveError
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realms import RealmSelectionInvalid
    from agent_runtime.realms import RecordHoldResolveError

    try:
        return ok(rid, call())
    except HarnessLockUnavailable:
        return _refusal(rid, "realm_busy", "Another writer holds this installation.", retryable=True)
    except SkillGrantRefused as exc:
        return _refusal(rid, exc.reason.value, exc.message, {"detail": exc.detail} if exc.detail else {})
    except _Refused as exc:
        return _refusal(rid, exc.reason, str(exc))
    except RealmSyncError as exc:
        return _refusal(rid, exc.code, str(exc), exc.safe_details, exc.retryable)
    except (ProfileArtifactResolveError, RecordHoldResolveError, RealmSelectionInvalid) as exc:
        return _refusal(rid, exc.code, str(exc))
    except NotFound:
        # Never the store's message: it is the realm JSON's ABSOLUTE PATH, which
        # the argv lane also keeps off every operator-visible surface.
        return _refusal(rid, "not_found", "Realm not found.")


# ── param readers: ``agent_runtime.serve.rpc.serve_rpc.param_readers``, refusing _Refused("invalid_request") ──


def _params(params: Any) -> dict:
    return params if isinstance(params, dict) else {}


def _invalid_request(key: str, sentence: str) -> _Refused:
    return _Refused("invalid_request", sentence)


#: A present value must be non-blank on this lane (``empty_ok=False``).
_param_text = partial(read_text, refuse=_invalid_request, empty_ok=False)
_param_flag = partial(read_flag, refuse=_invalid_request)
_param_strings = partial(read_strings, refuse=_invalid_request)


def _credential(params: dict):
    """The inline credential, parsed by the argv lane's own parser, or None."""
    from agent_runtime.realm_kit import RealmSyncCredential

    raw = params.get("credential")
    return None if raw is None else RealmSyncCredential.parse(raw)


def _confirmed(params: dict) -> bool:
    """argv's ``_require_yes`` predicate: ``yes or dry_run``."""
    if not (_param_flag(params, "yes") or _param_flag(params, "dry_run")):
        raise _Refused("confirmation_required", "This destructive operation requires yes.")
    return True


def _realm(params: dict) -> str:
    return _param_text(params, "realm_id", required=True)


# ── the ten verbs ────────────────────────────────────────────────────────────


def _request(name, p, *, context=None):
    from agent_runtime.realms import realm_request

    if name != "adopt":
        _realm(p)
    owner = _rekey_reader(context) if name in {"adopt", "revoked"} else None
    stamp = _occurred_at(p) if name == "revoked" else None
    context = context or RpcContext()
    return realm_request(name, p, caller=context.caller, authority=context.authority, owner=owner, occurred_at=stamp)


def _publishing_push(p: dict) -> dict:
    """Params: ``realm_id``, ``folder`` (an absolute path on THIS install's disk — the folder is read where
    hermes runs), ``credential`` (the backend's ``POST /api/realms/{id}/publishing-host/credential`` answer,
    inline; absent = ``publishing_not_connected``), ``branch`` (default ``gh-pages``), ``dry_run``, ``yes``,
    ``paths`` (the dry run's ``paths`` the player confirmed; required with ``yes``: absent =
    ``confirmation_required``, a folder whose list differs now = ``publishing_list_changed``)."""
    from agent_runtime.realms import realm_publishing_push

    realm_id, folder = _realm(p), _param_text(p, "folder", required=True)
    branch, confirmed_paths = _param_text(p, "branch"), _param_strings(p, "paths")
    _confirmed(p)
    return realm_publishing_push(realm_id, folder, credential=_credential(p), branch=branch,
                                 dry_run=_param_flag(p, "dry_run"), confirmed_paths=confirmed_paths)


def _occurred_at(p: dict):
    """``occurred_at`` as an aware datetime (a naive one is read as UTC), or None when absent."""
    from datetime import datetime

    text = _param_text(p, "occurred_at")
    if text is None:
        return None
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        raise _Refused("invalid_request", "occurred_at must be an ISO 8601 time") from None
    if stamp.tzinfo is None:
        raise _Refused("invalid_request", "Event time needs a timezone.")
    return stamp


#: method name -> verb body. One table, so a test can iterate it and a verb is
#: registered by adding a row. The params each honours are on its body above.
REALM_METHODS: dict[str, Callable[[dict], dict]] = {
    "runtime.realm.sync.history": partial(_request, "sync.history"),
    "runtime.realm.sync.status": partial(_request, "sync.status"),
    "runtime.realm.sync.pull": partial(_request, "sync.pull"),
    "runtime.realm.sync.publish": partial(_request, "sync.publish"),
    "runtime.realm.sync.revert": partial(_request, "sync.revert"),
    "runtime.realm.sync.resolve": partial(_request, "sync.resolve"),
    "runtime.realm.agents.show": partial(_request, "agents.show"),
    "runtime.realm.agents.set": partial(_request, "agents.set"),
    "runtime.realm.adopt": partial(_request, "adopt"),
}

#: Method-lane-only realm verbs (no argv twin): ``runtime.realm.revoked`` is the
#: launcher recording backend ``realm.revoked`` — hermes holds no realtime
#: subscription of its own.
REALM_LANE_ONLY_METHODS: dict[str, Callable[[dict], dict]] = {
    "runtime.realm.revoked": partial(_request, "revoked"),
    # RT-REALM-PUBLISHING-PUSHES-A-FOLDER: a method only (every new write verb is one; no argv twin).
    "runtime.realm.publishing.push": _publishing_push,
}


#: Realm verbs run OFF the reader loop (``RpcContext.spawn_reply``) and one at a
#: time among themselves. ``status`` fetches the realm remote and walks every
#: store for drift: live 2026-10-06 01:25:01-04:18 local, one inline status held
#: the dispatcher 2.5 s and the operator's first chat send queued behind it
#: (``send_to_admit_ms=2564``, the chat-turn lock written 50 ms after the status
#: sidecar). The lock keeps what the inline lane gave for free: two realm verbs
#: never share the sync repo at once.
_REALM_VERB_LOCK = threading.Lock()


def _rekey_reader(context: RpcContext | None):
    """Authenticate against the live pairing, including on deferred work. Wire params grant nothing."""
    from agent_runtime.serve.authorization.callers import is_machine_owner
    from agent_runtime.devices import lookup_device, peer_store_root
    from agent_runtime.install_roots import read_install_identity
    from agent_runtime.install_roots import roots
    from agent_runtime.realms import RekeyOwner
    from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_DEVICE, NotFound

    caller = (context or RpcContext()).caller
    if is_machine_owner(caller):
        return None
    if caller.kind != CALLER_DEVICE or not caller.device_id:
        raise NotFound("resource unavailable")
    device = lookup_device(peer_store_root(), caller.device_id)
    install = read_install_identity(roots.store_root())
    if (not install.install_id or not device or device.revoked or device.expired or not device.client_scope
            or device.kind != DEVICE_KIND_DEVICE or device.device_id != caller.device_id
            or not caller.machine_id or device.machine_id != caller.machine_id):
        raise NotFound("resource unavailable")
    return RekeyOwner(install.install_id, device.client_scope)


def operator_realm_row(row: dict | None, context: RpcContext | None) -> dict | None:
    """Raw re-key history is shown only where the workspace access rule allows it (``AccessCheck.rekey_history``,
    the one owner check ``runtime.realm.list`` reads too). Devices use the resource-checked batch read."""
    from agent_runtime.serve.rpc.serve_rpc.account_fence import access_check

    if row is not None and "rekeyed_from" in row and not access_check({}, context).rekey_history():
        return {**row, "rekeyed_from": None}
    return row


@method("runtime.realm.agent_rekeys.resolve", tier=TIER_READ)
def _runtime_realm_agent_rekeys_resolve(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Resolve prior placements on this install. Hidden and unknown resources have the same refusal."""
    from agent_runtime.agents import MAX_RESOLVE_IDS
    from agent_runtime.install_roots import roots, runtime_resolution_scope
    from agent_runtime.realms import resolve_agent_rekeys
    from agent_runtime.vocabulary import NotFound, looks_like_persona_instance_id
    from agent_runtime.serve.rpc.serve_rpc.read_frames import ID_LIMIT, bad_param, client_scope_param, params_refused

    name = "runtime.realm.agent_rekeys.resolve"
    refused = params_refused(rid, name, params)
    if refused:
        return refused
    source = params.get("realm_id")
    ids = params.get("persona_instance_ids")
    if not isinstance(source, str) or not source or roots.safe_path_token(source, fallback=None) != source:
        return bad_param(rid, "realm_id")
    if (not isinstance(ids, list) or not 1 <= len(ids) <= MAX_RESOLVE_IDS
            or not all(looks_like_persona_instance_id(item) and item.strip() == item and len(item) <= ID_LIMIT
                       for item in ids)):
        return err(rid, ERR_INVALID_PARAMS, f"Expected 1-{MAX_RESOLVE_IDS} instance ids.",
                   {"reason": "invalid_params", "param": "persona_instance_ids"})
    if not client_scope_param(params)[0]:
        return bad_param(rid, "client_scope")

    def answer() -> dict:
        try:
            with runtime_resolution_scope():
                reader = _rekey_reader(context)
                rows = resolve_agent_rekeys(source, ids, reader=reader)
                if reader is not None and _rekey_reader(context) != reader:
                    raise NotFound("resource unavailable")
                results = []
                for row in rows:
                    result = {"requested_id": row.requested_id, "status": row.status.value}
                    if (copy := row.replacement) is not None:
                        result.update(realm_id_was=copy.realm_id_was, realm_id=copy.realm_id,
                                      persona_instance_id_was=copy.persona_instance_id_was,
                                      persona_instance_id=copy.persona_instance_id, at=copy.at.isoformat())
                    results.append(result)
                return ok(rid, {"results": results})
        except NotFound:
            return err(rid, ERR_NOT_FOUND, "Resource unavailable.", {"reason": "not_found"})
        except Exception:
            return err(rid, ERR_HANDLER_FAILED, "Cannot read realm transitions.", {"reason": "handler_failed"})

    return defer_read(rid, name, context, answer)


def _register(name: str, body: Callable[[dict], dict]) -> None:
    @method(name, tier=TIER_CONSOLE)
    def _handler(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
        def _answer() -> dict:
            with _REALM_VERB_LOCK:
                call = partial(body, context=context) if body is not _publishing_push else body
                return _run_verb(rid, lambda: call(_params(params)))

        return defer_or_inline(rid, name, context, _answer)

    _handler.__name__ = "_runtime_" + name.removeprefix("runtime.").replace(".", "_")
    _handler.__doc__ = f"``{name}`` — the argv verb's envelope; see :mod:`agent_runtime.realms.membership.realm_verbs`."


for _name, _body in (*REALM_METHODS.items(), *REALM_LANE_ONLY_METHODS.items()):
    _register(_name, _body)

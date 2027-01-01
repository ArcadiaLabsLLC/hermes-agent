"""Console Realms routes. Authorization belongs to the dispatcher, reviewed state to the Realms facade."""

from __future__ import annotations

import threading
from functools import partial
from typing import Any, Callable

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ, Refusal
from agent_runtime.serve_methods import read_flag, read_strings, read_text

from agent_runtime.serve_methods import ERR_INVALID_PARAMS, RpcContext, defer_or_inline, defer_read, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import changes, reads

__layer__ = "lanes"

_MAX_RIGHTS = 10000

__all__ = ["REALM_LANE_ONLY_METHODS", "REALM_METHODS", "operator_realm_row"]

class _Refused(Refusal):
    wire_codes = {"confirmation_required": ERR_INVALID_PARAMS}

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


# ── param readers: ``agent_runtime.serve_methods.serve_rpc.param_readers``, refusing _Refused("invalid_request") ──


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
    from agent_runtime.realm_membership import RealmSyncCredential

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


def _files_looked(p: dict) -> dict:
    """The person looked at ``files`` (``{path: content}``, as a refusal's ``contents`` or a pull's ``files_with_keys``
    named them) and says they hold no password or key: what leaves for ``place`` (``realm`` | ``website``) of
    ``realm_id`` no longer stops over them, as they are now. This computer's console alone
    (``LOCAL_CONSOLE_METHODS``), and no command has it."""
    from agent_runtime.realm_git import note_looked
    from agent_runtime.store import RealmStore

    realm, files = RealmStore().get(_realm(p)), p.get("files")
    if set(p) - _FILES_LOOKED_PARAMS or not isinstance(files, dict) or any(
            not isinstance(text, str) for pair in files.items() for text in pair):
        raise _Refused("invalid_request", "files must map each path to its content mark.")
    note_looked(realm.id, _param_text(p, "place", required=True), files)
    return {"realm_id": realm.id, "looked_at": len(files)}


_FILES_LOOKED_PARAMS = {"realm_id", "place", "files", "client_scope"}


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
    "runtime.realm.files.looked": _files_looked,
    # What the next publish would send, file by file, from this computer's copy alone (``realm_sync.changes``).
    "runtime.realm.sync.changes": partial(_request, "sync.changes"),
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
    from agent_runtime.serve_methods import is_machine_owner
    from agent_runtime.devices import lookup_device, peer_store_root
    from agent_runtime.install_roots import read_install_identity
    from agent_runtime.install_roots import roots
    from agent_runtime.realm_rekey import RekeyOwner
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
    from agent_runtime.rpc_methods.account_fence import access_check

    if row is not None and "rekeyed_from" in row and not access_check({}, context).rekey_history():
        return {**row, "rekeyed_from": None}
    return row


@method("runtime.realm.rights.set", tier=TIER_CONSOLE)
def _runtime_realm_rights_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """What the account this computer's Eternia is signed in to may publish, as the backend told Eternia:
    ``{client_scope, rights: {realm_id: bool}}`` replaces all that was known, ``rights: null`` forgets it (a sign-out).
    Kept in memory, read only where the backend cannot be asked (``realm_membership.known_rights``). This computer's
    console alone (``LOCAL_CONSOLE_METHODS``). An account that is not this namespace's is refused."""

    from agent_runtime.devices import is_namespace_account
    from agent_runtime.realm_membership import remember_publish_rights
    from agent_runtime.rpc_methods.read_frames import client_scope_param

    if set(params) != {"client_scope", "rights"}:
        return err(rid, ERR_INVALID_PARAMS, "client_scope and rights are required, and nothing else.",
                   {"reason": "invalid_params"})
    good, scope = client_scope_param(params)
    if not good or not scope:
        return err(rid, ERR_INVALID_PARAMS, "client_scope must name an account.",
                   {"reason": "invalid_params", "param": "client_scope"})
    rights = params["rights"]
    if rights is not None and not (isinstance(rights, dict) and len(rights) <= _MAX_RIGHTS and all(
            isinstance(key, str) and key and type(value) is bool for key, value in rights.items())):
        return err(rid, ERR_INVALID_PARAMS, "rights must map realm ids to true or false.",
                   {"reason": "invalid_params", "param": "rights"})
    if rights is not None and not is_namespace_account(scope):
        return err(rid, ERR_INVALID_PARAMS, "This runtime belongs to another account.", {"reason": "account_mismatch"})
    remember_publish_rights(scope, rights)
    return ok(rid, {"known": None if rights is None else len(rights)})


@method("runtime.realm.rights.get", tier=TIER_CONSOLE)
def _runtime_realm_rights_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """``{realm_id}`` -> ``{only_read}``: whether the account this computer's Eternia spoke for reads the realm and is
    known not to publish it. Asked by this install's other processes (``serve.realm_only_read_on_the_serve``), which
    Eternia tells nothing, before they add an agent; ``false`` when nobody could say or the realm is not here. This
    computer's console alone (``LOCAL_CONSOLE_METHODS``)."""

    from agent_runtime.serve_methods import defer_or_inline
    from agent_runtime.store import RealmStore
    from agent_runtime.workspace_access import account_may_only_read

    realm_id = params.get("realm_id")
    if set(params) != {"realm_id"} or not isinstance(realm_id, str) or not realm_id:
        return err(rid, ERR_INVALID_PARAMS, "realm_id is required, and nothing else.", {"reason": "invalid_params"})

    def answer() -> dict:
        realm = next((item for item in RealmStore().list_all(include_archived=True) if item.id == realm_id), None)
        return ok(rid, {"only_read": realm is not None and account_may_only_read(realm) is True})

    # The backend may be asked, so off the reader lane.
    return defer_or_inline(rid, "runtime.realm.rights.get", context, answer)


@method("runtime.realm.agent_rekeys.resolve", tier=TIER_READ)
def _runtime_realm_agent_rekeys_resolve(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Resolve prior placements on this install. Hidden and unknown resources have the same refusal."""
    from agent_runtime.agents import MAX_RESOLVE_IDS
    from agent_runtime.install_roots import roots, runtime_resolution_scope
    from agent_runtime.realm_rekey import resolve_agent_rekeys
    from agent_runtime.vocabulary import NotFound, looks_like_persona_instance_id
    from agent_runtime.rpc_methods.read_frames import ID_LIMIT, bad_param, client_scope_param, params_refused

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

    return defer_read(rid, name, context, answer)


#: The realm verbs that change the realm they name (its shared copy, or this install's copy of it).
_CHANGE_THE_REALM = frozenset({
    "runtime.realm.sync.pull", "runtime.realm.sync.publish", "runtime.realm.sync.revert", "runtime.realm.sync.resolve",
    "runtime.realm.agents.set", "runtime.realm.publishing.push",
})


#: The ones that tell of the realm they name.
_TELL_OF_THE_REALM = frozenset({
    "runtime.realm.sync.changes", "runtime.realm.sync.history", "runtime.realm.sync.status", "runtime.realm.agents.show",
})


def _register(name: str, body: Callable[[dict], dict]) -> None:
    @method(name, tier=TIER_CONSOLE)
    @reads(*(("realm_id",) if name in _TELL_OF_THE_REALM else ()))
    @changes(*(("realm_id",) if name in _CHANGE_THE_REALM else ()), pulls=name == "runtime.realm.sync.pull")
    def _handler(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
        def _answer() -> dict:
            with _REALM_VERB_LOCK:
                call = partial(body, context=context) if body not in (_publishing_push, _files_looked) else body
                return ok(rid, call(_params(params)))

        return defer_or_inline(rid, name, context, _answer)

    _handler.__name__ = "_runtime_" + name.removeprefix("runtime.").replace(".", "_")
    _handler.__doc__ = f"``{name}`` — the argv verb's envelope; see :mod:`agent_runtime.realms.membership.realm_verbs`."


for _name, _body in (*REALM_METHODS.items(), *REALM_LANE_ONLY_METHODS.items()):
    _register(_name, _body)

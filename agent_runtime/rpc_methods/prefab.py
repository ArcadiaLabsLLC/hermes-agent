"""``runtime.prefab.list`` / ``get`` / ``set`` / ``clear`` / ``share`` -- a profile's prefab shelf, and a realm's.

The map catalogue's sibling (``rpc_methods/map.py``), keyed by ``(profile,
prefab_id)``: the launcher's ``UserPrefabStore`` keeps one shelf per signed-in
profile, so every verb names the profile and never falls back to a default one. That shelf is private;
``share`` copies one of its prefabs to a realm, whose shelf the other verbs reach by ``realm_id``.
Everything writes through ``PrefabStore`` (``agent_runtime/office/prefabs.py``) and
answers ``prefab_document_row``, so the ``sha256`` a caller reads on ``.list`` /
``.get`` is the token ``.set`` / ``.clear`` compare-and-set on.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.rpc_methods.office_read import log_office_write
from agent_runtime.serve_methods import ParamRefused, _correlation_id_param, _map_expect_param, _text_param
from agent_runtime.serve_methods import ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
from agent_runtime.serve_methods import method

__layer__ = "lanes"

__all__ = [
    "_runtime_prefab_clear",
    "_runtime_prefab_get",
    "_runtime_prefab_list",
    "_runtime_prefab_set",
    "_runtime_prefab_share",
]


def _shelf_or_error(rid: Any, params: dict) -> tuple[dict[str, str] | None, dict | None]:
    """Whose shelf: ``{"profile": …}``, or ``{"realm_id": …}`` for the prefabs shared to a realm. Exactly one of them."""

    named = {key: found for key in ("profile", "realm_id") if (found := _text_param(params, key)) is not None}
    if len(named) != 1:
        return None, err(rid, ERR_INVALID_PARAMS, "invalid params: name one shelf, by profile or by realm_id",
                         {"reason": "profile_required" if not named else "one_shelf_only"})
    return named, None


def _store(shelf: dict[str, str]):
    from agent_runtime.office import PrefabStore

    return PrefabStore.shared(shelf["realm_id"]) if "realm_id" in shelf else PrefabStore(shelf["profile"])


def _address_or_error(
    rid: Any, params: dict, *, profile_only: bool = False
) -> tuple[tuple[dict[str, str], str] | None, dict | None]:
    """``((shelf, prefab_id), None)`` or ``(None, error_frame)`` -- one spelling for every verb of one prefab. A verb that
    writes from or to a person's own shelf takes no other (*profile_only*)."""

    if profile_only:
        profile = _text_param(params, "profile")
        shelf = {"profile": profile} if profile is not None else None
        refusal = None if shelf else err(rid, ERR_INVALID_PARAMS, "invalid params: profile must be a non-empty string",
                                         {"reason": "profile_required"})
    else:
        shelf, refusal = _shelf_or_error(rid, params)
    if refusal is not None:
        return None, refusal
    prefab_id = _text_param(params, "prefab_id")
    if prefab_id is None:
        return None, err(rid, ERR_INVALID_PARAMS, "invalid params: prefab_id must be a non-empty string",
                         {"reason": "prefab_id_required", **shelf})
    return (shelf, prefab_id), None


@method("runtime.prefab.list", tier=TIER_CONSOLE)
def _runtime_prefab_list(rid: Any, params: dict, context=None) -> dict:
    """One profile's shelf WITHOUT the bytes: ``{profile, prefabs: [row, ...], count}``.

    Params: ``profile`` (required). Console tier for ``runtime.map.list``'s
    reason: the rows are the operator's own authored vocabulary.
    """

    from agent_runtime.office import prefab_document_row

    shelf, refusal = _shelf_or_error(rid, params)
    if refusal is not None:
        return refusal
    store = _store(shelf)
    rows = [prefab_document_row(shelf, token, store.read(token)) for token in store.list_prefab_tokens()]
    return ok(rid, {**shelf, "prefabs": rows, "count": len(rows)})


@method("runtime.prefab.get", tier=TIER_CONSOLE)
def _runtime_prefab_get(rid: Any, params: dict, context=None) -> dict:
    """ONE prefab's row plus ``document`` (the stored bytes as a string).

    Params: ``profile`` or ``realm_id``, ``prefab_id``. ``4001`` ``prefab_not_found`` when the
    shelf holds no such prefab: the document IS the shelf entry, as for a map.
    """

    from agent_runtime.office import prefab_document_row

    address, refusal = _address_or_error(rid, params)
    if refusal is not None:
        return refusal
    shelf, prefab_id = address
    raw = _store(shelf).read(prefab_id)
    if raw is None:
        return err(rid, ERR_NOT_FOUND, f"unknown prefab: {prefab_id}",
                   {"reason": "prefab_not_found", **shelf, "prefab_id": prefab_id})
    return ok(rid, prefab_document_row(shelf, prefab_id, raw, full=True))


@method("runtime.prefab.set", tier=TIER_CONSOLE)
def _runtime_prefab_set(rid: Any, params: dict, context=None) -> dict:
    """Store one prefab VERBATIM, optionally compare-and-set.

    Params: ``profile``, ``prefab_id``, ``document`` (the launcher's prefab wire
    as a string), ``expect_sha256`` (optional: hex, ``null`` for "nothing
    stored", omitted for unconditional), ``correlation_id`` (optional).

    Result: the ``.list`` row plus ``changed``. Errors: ``-32602``
    ``profile_required`` / ``prefab_id_required`` / ``document_required`` /
    ``expect_sha256_invalid`` / a ``PrefabDocumentError`` code /
    ``label_taken`` (``held_by``); ``4090`` ``sha256_mismatch``.
    """

    from agent_runtime.office import prefab_document_row

    address, refusal = _address_or_error(rid, params, profile_only=True)
    if refusal is not None:
        return refusal
    shelf, prefab_id = address
    document = params.get("document")
    if not isinstance(document, str):
        return err(rid, ERR_INVALID_PARAMS, "invalid params: document must be a string",
                   {"reason": "document_required", **shelf, "prefab_id": prefab_id})
    try:
        expect_provided, expect_sha256 = _map_expect_param(params)
        correlation_id = _correlation_id_param(params)
    except ParamRefused as bad:
        return bad.frame(rid, **shelf, prefab_id=prefab_id)
    raw = document.encode("utf-8")
    outcome = _store(shelf).save(prefab_id, raw, expect_sha256=expect_sha256, expect_provided=expect_provided)
    row = prefab_document_row(shelf, prefab_id, raw)
    row["changed"] = bool(outcome["changed"])
    log_office_write(op="runtime.prefab.set", correlation_id=correlation_id, **shelf,
                     prefab_id=prefab_id, bytes=row["bytes"], sha256=row["sha256"], changed=row["changed"])
    if correlation_id is not None:
        row["correlation_id"] = correlation_id
    return ok(rid, row)


@method("runtime.prefab.clear", tier=TIER_CONSOLE)
def _runtime_prefab_clear(rid: Any, params: dict, context=None) -> dict:
    """Remove one prefab from the shelf, optionally compare-and-set. Params as ``.get``. One taken off a realm's shelf
    leaves the realm with the next publish; the prefab it was copied from stays on its own shelf.

    Result: ``{profile | realm_id, prefab_id, cleared}`` -- ``cleared: false`` when nothing
    was stored, an accepted no-op so a retry converges.
    """

    address, refusal = _address_or_error(rid, params)
    if refusal is not None:
        return refusal
    shelf, prefab_id = address
    try:
        expect_provided, expect_sha256 = _map_expect_param(params)
        correlation_id = _correlation_id_param(params)
    except ParamRefused as bad:
        return bad.frame(rid, **shelf, prefab_id=prefab_id)
    outcome = _store(shelf).remove(prefab_id, expect_sha256=expect_sha256, expect_provided=expect_provided)
    cleared = bool(outcome["changed"])
    log_office_write(op="runtime.prefab.clear", correlation_id=correlation_id, **shelf,
                     prefab_id=prefab_id, cleared=cleared)
    result: dict[str, Any] = {**shelf, "prefab_id": prefab_id, "cleared": cleared}
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)


@method("runtime.prefab.share", tier=TIER_CONSOLE)
def _runtime_prefab_share(rid: Any, params: dict, context=None) -> dict:
    """Copy one prefab of the person's own shelf to a realm's, under the same id. Its members get it with the next
    publish; ``.clear`` with the ``realm_id`` takes it back.

    Params: ``profile``, ``prefab_id``, ``realm_id``. Result: the copy's row plus ``changed``. Errors: ``4001``
    ``prefab_not_found`` or no such realm; ``-32602`` ``label_taken`` when the realm has another prefab of that name.
    """

    from agent_runtime.office import PrefabStore, prefab_document_row
    from agent_runtime.store import RealmStore

    address, refusal = _address_or_error(rid, params, profile_only=True)
    if refusal is not None:
        return refusal
    shelf, prefab_id = address
    named = _text_param(params, "realm_id")
    if named is None:
        return err(rid, ERR_INVALID_PARAMS, "invalid params: realm_id must be a non-empty string",
                   {"reason": "realm_id_required", **shelf, "prefab_id": prefab_id})
    realm = RealmStore().get(named)
    outcome = PrefabStore(shelf["profile"]).share(prefab_id, realm.id)
    if outcome is None:
        return err(rid, ERR_NOT_FOUND, f"unknown prefab: {prefab_id}",
                   {"reason": "prefab_not_found", **shelf, "prefab_id": prefab_id})
    row = prefab_document_row({"realm_id": realm.id}, prefab_id, PrefabStore.shared(realm.id).read(prefab_id))
    row["changed"] = bool(outcome["changed"])
    log_office_write(op="runtime.prefab.share", correlation_id=None, realm_id=realm.id, **shelf,
                     prefab_id=prefab_id, sha256=row["sha256"], changed=row["changed"])
    return ok(rid, row)

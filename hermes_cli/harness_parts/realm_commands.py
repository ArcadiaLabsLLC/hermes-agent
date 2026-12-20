"""``hermes harness realm``: realm rows, activation, and the realm-sync verbs.

Separate because realm sync (``agent_runtime.realm_sync``) is its own lane with
its own credential and selection envelopes.
"""

from __future__ import annotations


import uuid

from hermes_time import now
from agent_runtime.vocabulary import list_flag_or_empty
from agent_runtime.vocabulary import emit_json
from agent_runtime.vocabulary import NotFound
from agent_runtime.install_roots import attach_root_observability
from agent_runtime.realms import realm_verbs
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.workspace_admin import (
    activate_realm,
    realm_row as _scope_realm_row,
    reconcile_active_workspace_to_realm as _scope_reconcile_active_workspace_to_realm,
)
from agent_runtime.store import RealmStore
from hermes_cli.harness_parts.errors import require_yes, emit_harness_error
from agent_runtime.vocabulary import list_envelope, object_envelope, sort_rows
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"
__all__ = [
    "_cmd_realm_adopt",
    "_cmd_realm_agents_set",
    "_cmd_realm_agents_show",
    "_cmd_realm_archive",
    "_cmd_realm_bind_server",
    "_cmd_realm_create",
    "_cmd_realm_default",
    "_cmd_realm_list",
    "_cmd_realm_show",
    "_cmd_realm_sync_held",
    "_cmd_realm_sync_history",
    "_cmd_realm_sync_publish",
    "_cmd_realm_sync_pull",
    "_cmd_realm_sync_remote_clear",
    "_cmd_realm_sync_remote_set",
    "_cmd_realm_sync_resolve",
    "_cmd_realm_sync_revert",
    "_cmd_realm_sync_status",
    "_cmd_realm_unarchive",
    "_cmd_realm_use",
    "_realm_agent_selection_envelope",
    "_realm_row",
    "_realm_sync_credential",
    "_realm_sync_subtree",
    "_reconcile_active_workspace_to_realm",
]


#: MOVED to `agent_runtime.workspace_admin.scope_activation` with `_workspace_row`, for the same
#: reason and in the same landing — see the note there.
_realm_row = _scope_realm_row


def _cmd_realm_list(args) -> int:
    rows = [_realm_row(item) for item in RealmStore().list_all()]
    emit_envelope(list_envelope("realm", sort_rows(rows, getattr(args, "sort", None))), args=args)
    return 0


def _cmd_realm_show(args) -> int:
    item = RealmStore().get(args.realm_id)
    emit_envelope(object_envelope("realm", _realm_row(item, full=True)), args=args)
    return 0


def _cmd_realm_create(args) -> int:
    if getattr(args, "dry_run", False):
        row = {"id": f"realm_dry_{uuid.uuid4().hex[:6]}", "name": args.name, "server_id": args.server, "workspaces": 0, "sync": None, "updated_at": now()}
        emit_envelope(object_envelope("realm", row), args=args, default_output="json")
        return 0
    item = RealmStore().create(name=args.name, server_id=args.server)
    emit_envelope(object_envelope("realm", _realm_row(item)), args=args, default_output="json")
    return 0


def _cmd_realm_bind_server(args) -> int:
    if getattr(args, "dry_run", False):
        item = RealmStore().get(args.realm_id)
    else:
        item = RealmStore().bind_server(args.realm_id, args.server_id)
    row = _realm_row(item)
    if getattr(args, "dry_run", False):
        row["server_id"] = args.server_id
    emit_envelope(object_envelope("realm", row), args=args, default_output="json")
    return 0


def _cmd_realm_use(args) -> int:
    # Same shared decision as `_cmd_workspace_use`, reconcile included — see
    # `agent_runtime.workspace_admin.scope_activation.activate_realm` for why the workspace
    # reconcile lives inside the shared function rather than at each door.
    row = activate_realm(args.realm_id, issued_at=getattr(args, "issued_at", None))
    emit_envelope(object_envelope("realm", row), args=args, default_output="json")
    return 0


def _cmd_realm_default(args) -> int:
    """``harness realm default <id>``: the account's default realm (``runtime.realm.set_default``'s twin)."""
    from agent_runtime.workspace_admin import DefaultRealmRefused, default_realm_row

    try:
        row = default_realm_row(args.realm_id)
    except DefaultRealmRefused as exc:
        return emit_harness_error(exc, args=args, code=exc.reason.value)
    emit_envelope(attach_root_observability(object_envelope("realm", row)), args=args, default_output="json")
    return 0


def _cmd_realm_archive(args) -> int:
    """``harness realm archive <id>``: put an empty realm away (``runtime.realm.archive``'s twin)."""
    from agent_runtime.workspace_admin import RealmManageRefused, archive_realm

    try:
        row, changed = archive_realm(args.realm_id)
    except RealmManageRefused as exc:
        return emit_harness_error(exc, args=args, code=exc.reason.value)
    envelope = attach_root_observability(object_envelope("realm", {**row, "changed": changed}))
    emit_envelope(envelope, args=args, default_output="json")
    return 0


def _cmd_realm_unarchive(args) -> int:
    """``harness realm unarchive <id>``: archive's reverse (``runtime.realm.unarchive``'s twin)."""
    from agent_runtime.workspace_admin import RealmManageRefused, unarchive_realm

    try:
        row, changed = unarchive_realm(args.realm_id)
    except RealmManageRefused as exc:
        return emit_harness_error(exc, args=args, code=exc.reason.value)
    envelope = attach_root_observability(object_envelope("realm", {**row, "changed": changed}))
    emit_envelope(envelope, args=args, default_output="json")
    return 0


#: MOVED to `agent_runtime.workspace_admin.scope_activation` (plan WS4): `activate_realm` calls
#: it, so the reconcile happens on BOTH doors by construction rather than
#: because each door remembered. `_cmd_workspace_delete` still calls it
#: directly — a delete of the active workspace reconciles for the same reason a
#: realm switch does, and that is not an activation.
_reconcile_active_workspace_to_realm = _scope_reconcile_active_workspace_to_realm


def _realm_sync_credential(args):
    """Parse the launcher-brokered credential from --credential-file or the
    HERMES_REALM_SYNC_CREDENTIAL env fallback; None when neither is set."""
    from agent_runtime.realm_kit import load_realm_sync_credential

    return load_realm_sync_credential(getattr(args, "credential_file", None))


def _cmd_realm_adopt(args) -> int:
    from agent_runtime.install_roots import roots
    from agent_runtime.realms import set_serve_liveness
    from agent_runtime.install_roots import another_serve_is_live

    # A re-join may re-key a local copy first; this argv child leaves that to a serve live on the store.
    set_serve_liveness(lambda: another_serve_is_live(roots.store_root()))
    try:
        data = realm_verbs.realm_adopt(
            _realm_sync_credential(args),
            server_id=getattr(args, "server", None),
            dry_run=bool(getattr(args, "dry_run", False)),
            sort=getattr(args, "sort", None),
        )
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(data, args=args, default_output="json")
    return 0


def _cmd_realm_sync_status(args) -> int:
    try:
        data = realm_verbs.realm_sync_status(args.realm_id, credential=_realm_sync_credential(args))
    except NotFound as exc:
        # An unknown realm id is an ARGUMENT error, not a crash — and the store's
        # message is the realm JSON's ABSOLUTE PATH, which the error contract
        # forbids on an operator-visible surface.
        return emit_harness_error(exc, args=args, code="not_found")
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(data, args=args, default_output="json")
    return 0


def _cmd_realm_sync_remote_set(args) -> int:
    """RT-HARNESS-REALM-SET-BACKUP-REMOTE: the same adoption a ``local:`` credential's git_url takes."""
    from agent_runtime.realm_sync import set_realm_backup_remote

    return _emit_realm_remote(args, lambda: set_realm_backup_remote(args.realm_id, args.git_url))


def _cmd_realm_sync_remote_clear(args) -> int:
    from agent_runtime.realm_sync import clear_realm_backup_remote

    return _emit_realm_remote(args, lambda: clear_realm_backup_remote(args.realm_id))


def _emit_realm_remote(args, verb) -> int:
    try:
        data = verb()
    except NotFound as exc:
        return emit_harness_error(exc, args=args, code="not_found")
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(attach_root_observability(data), args=args, default_output="json")
    return 0


def _cmd_realm_sync_history(args) -> int:
    """H1: the realm's published versions from the local clone — read-only, no fetch, no credential."""
    from agent_runtime.realm_sync import realm_sync_history

    try:
        data = realm_sync_history(args.realm_id, limit=getattr(args, "limit", 50), cursor=args.cursor)
    except NotFound as exc:
        return emit_harness_error(exc, args=args, code="not_found")
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    # An empty history from the wrong root reads as "never published" — the
    # envelope says which root answered.
    emit_envelope(attach_root_observability(data), args=args, default_output="json")
    return 0


def _cmd_realm_sync_pull(args) -> int:
    try:
        data = realm_verbs.realm_sync_pull(
            args.realm_id, credential=_realm_sync_credential(args), dry_run=bool(getattr(args, "dry_run", False))
        )
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(data, args=args, default_output="json")
    return 0


def _cmd_realm_sync_publish(args) -> int:
    if not require_yes(args):
        return 8
    try:
        data = realm_verbs.realm_sync_publish(
            args.realm_id, credential=_realm_sync_credential(args), dry_run=bool(getattr(args, "dry_run", False))
        )
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(data, args=args, default_output="json")
    return 0


#: MOVED to ``agent_runtime.realms.membership.realm_verbs`` with the resolve verb that reads it.
_realm_sync_subtree = realm_verbs.realm_sync_subtree


def _cmd_realm_sync_held(args) -> int:
    from agent_runtime.realms import local_review

    try:
        result = local_review("held", args.realm_id, workspace_id=args.workspace_id)
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(result, args=args, default_output="json")
    return 0


def _cmd_realm_sync_resolve(args) -> int:
    """Resolve ONE hold — a profile file or a workspace/realm record.

    Dispatched on the KEY inside ``agent_runtime.realms.membership.realm_verbs.realm_sync_resolve``.
    ``--yes``-gated, and ``--dry-run`` writes nothing.
    """

    from agent_runtime.realm_families import ProfileArtifactResolveError
    from agent_runtime.realm_sync import RecordHoldResolveError

    if not require_yes(args):
        return 8
    try:
        from agent_runtime.realms import local_review
        envelope = local_review("sync.resolve", args.realm_id, workspace_id=args.workspace_id, family=args.family,
                                key=args.key, take=args.take, dry_run=args.dry_run, yes=args.yes,
                                expected_hold_revision=args.expected_hold_revision)
    except (RealmSyncError, ProfileArtifactResolveError, RecordHoldResolveError) as exc:
        return emit_harness_error(exc, args=args, code=exc.code)
    emit_envelope(attach_root_observability(envelope), args=args, default_output="json")
    return 0


def _realm_revert_coordinator_refusal(args, selection: dict) -> dict | None:
    """An agent's terminal reverting realm changes asks you before it archives an agent or a desk.

    The revert's ``archive_local`` arm retires a locally-authored instance the realm lacks and
    archives a desk (``realm_revert_writes._archive_local_only``). Each one the revert WOULD archive
    is read from its dry plan, before any write, and judged by the one removal review
    (``chat_coordinator._coordinator_removal_refusal``, review w1118a.64 D8) — ``--dry-run``
    included, as the office door does. The operator's own shell runs no plan and is never asked;
    the ``runtime.realm.sync.revert`` RPC (Eternia's transport) does not pass through here.
    """

    from agent_runtime.chat_tools import OFFICE_ACTOR_REMOVE_ACTION
    from agent_runtime.office import OfficeStore
    from agent_runtime.realms import OUTCOME_ARCHIVED_LOCAL_ONLY
    from agent_runtime.realm_kit import SyncFamily
    from hermes_cli.harness_parts.persona.chat_coordinator import _coordinator_removal_refusal

    def _desk_seat(workspace: str, actor_key: str) -> str | None:
        try:
            return OfficeStore().get_actor(workspace, actor_key).persona_instance_id
        except Exception:
            return None

    def _removals():
        plan = realm_verbs.realm_sync_revert(args.realm_id, dry_run=True, **selection)
        for row in plan.get("items") or []:
            if row.get("outcome") != OUTCOME_ARCHIVED_LOCAL_ONLY:
                continue
            # MUTATION: skip the instance arm and
            # test_an_agents_terminal_realm_revert_that_would_archive_an_agent_asks_you reddens.
            if row.get("family") == SyncFamily.PERSONA_INSTANCE:
                yield "persona.instance.retire", row.get("item_key")
            elif row.get("family") == SyncFamily.OFFICE_ACTOR:
                yield OFFICE_ACTOR_REMOVE_ACTION, _desk_seat(row.get("container"), row.get("item_key"))

    return _coordinator_removal_refusal(args, _removals)


def _cmd_realm_sync_revert(args) -> int:
    """`realm sync revert` — the SECOND exit from unpublished local changes.

    Gated on ``--yes`` like publish/resolve: destructive of LOCAL state
    (archive-never-delete, so recoverable, but the operator still has to mean
    it). Local-only — no ``--credential-file``; the upstream it reverts to is the
    subtree the last pull put on disk. ``--to <sha>`` restores one published
    version and writes no baseline.
    """

    if not require_yes(args):
        return 8
    selection = {
        "items": list_flag_or_empty(args, "items"),
        "revert_all": bool(getattr(args, "revert_all", False)),
        "to": getattr(args, "to", None),
    }
    try:
        refused = _realm_revert_coordinator_refusal(args, selection)
        if refused is not None:
            print(emit_json(refused) if getattr(args, "json", False) else refused["status"])
            return 2
        envelope = realm_verbs.realm_sync_revert(
            args.realm_id, dry_run=bool(getattr(args, "dry_run", False)), **selection
        )
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(envelope, args=args, default_output="json")
    return 0


#: MOVED to ``agent_runtime.realms.membership.realm_verbs`` (lane h-twins): the method twins
#: ``runtime.realm.agents.*`` render the same envelopes, so they are built once
#: below both doors.
_realm_agent_selection_envelope = realm_verbs.realm_agent_selection_envelope


def _cmd_realm_agents_show(args) -> int:
    from agent_runtime.realms import local_review
    from hermes_cli.harness_parts.cli_authority import cli_authority

    try:
        result = local_review("agents.show", args.realm_id, credential=_realm_sync_credential(args),
                              authority=cli_authority("runtime.realm.agents.show").authority)
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args)
    emit_envelope(attach_root_observability(result), args=args, default_output="json")
    return 0


def _cmd_realm_agents_set(args) -> int:
    import json
    from agent_runtime.realms import local_review
    from hermes_cli.harness_parts.cli_authority import cli_authority

    try:
        options = {key: True for key, flag in (("none", args.publish_none), ("workspace", args.publish_workspace)) if flag}
        if args.agents is not None:
            options["agents"] = json.loads(args.agents)
        envelope = local_review("agents.set", args.realm_id, credential=_realm_sync_credential(args),
                                authority=cli_authority("runtime.realm.agents.set").authority,
                                expected_selection_revision=args.expected_selection_revision,
                                dry_run=args.dry_run, **options)
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args, code=exc.code)
    except ValueError as exc:
        return emit_harness_error(exc, args=args, code="invalid_request")
    emit_envelope(attach_root_observability(envelope), args=args, default_output="json")
    return 0

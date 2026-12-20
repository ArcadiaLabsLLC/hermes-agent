"""``hermes harness workspace``: list, show, create, delete, use, rename, archive, unarchive, move-realm, roster.

Separate because the workspace store (``agent_runtime.store.WorkspaceStore``) is
one store with one verb family.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from hermes_time import now
from hermes_cli.profiles import list_profiles
from agent_runtime.vocabulary import list_flag_or_empty
from agent_runtime.store import load_agent_runtime_config
from agent_runtime.agents import ensure_persisted_personas
from agent_runtime.vocabulary import NotFound, WorkspaceDeleteBlocked
from agent_runtime.realm_sync import sync_artifacts_for_workspace_agent
from agent_runtime.install_roots import attach_root_observability
from agent_runtime.workspace_admin import activate_workspace, workspace_row as _scope_workspace_row
from agent_runtime.store import WorkspaceStore
from hermes_cli.harness_parts.errors import require_yes, emit_harness_error
from agent_runtime.vocabulary import list_envelope, object_envelope, sort_rows
from hermes_cli.harness_parts.operation_result import emit_envelope


__layer__ = "lanes"
__all__ = [
    "_cmd_workspace_add_agent",
    "_cmd_workspace_archive",
    "_cmd_workspace_create",
    "_cmd_workspace_delete",
    "_cmd_workspace_list",
    "_cmd_workspace_move_realm",
    "_cmd_workspace_remove_agent",
    "_cmd_workspace_rename",
    "_cmd_workspace_show",
    "_cmd_workspace_unarchive",
    "_cmd_workspace_use",
    "_known_persona_ids",
    "_validate_roster_persona",
    "_workspace_agent_sync_warnings",
    "_workspace_row",
]


#: MOVED to `agent_runtime.workspace_admin.scope_activation` by plan WS4, and imported back
#: under its old private name so every call site below is unchanged. The reason
#: is the second door: `runtime.workspace.use` answers with THIS row, and a row
#: the method lane could only reach by re-deriving would be the S48 twin all
#: over again. It is a re-key of `agent_runtime.snapshot.workspace_summary`, so
#: agent_runtime is where it always belonged.
_workspace_row = _scope_workspace_row


def _cmd_workspace_list(args) -> int:
    rows = [_workspace_row(item) for item in WorkspaceStore().list_all()]
    emit_envelope(list_envelope("workspace", sort_rows(rows, getattr(args, "sort", None))), args=args)
    return 0


def _cmd_workspace_show(args) -> int:
    item = WorkspaceStore().get(args.workspace_id)
    emit_envelope(object_envelope("workspace", _workspace_row(item, full=True)), args=args)
    return 0


def _cmd_workspace_create(args) -> int:
    # The DECISION is `agent_runtime.workspace_admin.workspace_create`'s, not this handler's —
    # `runtime.workspace.create` reaches the same plan/apply pair, so the argv
    # verb and the method lane cannot drift about realm join, template copy or
    # activation. All that is left here is the dry run and the envelope.
    from agent_runtime.workspace_admin import (
        TemplateWorkspaceNotFound,
        WorkspaceCreationReason,
        WorkspaceCreationRefused,
        apply_workspace_create,
        plan_workspace_create,
    )

    dry_run = getattr(args, "dry_run", False)
    try:
        plan = plan_workspace_create(
            args.name,
            realm_id=args.realm,
            template_workspace_id=getattr(args, "from_workspace", None),
            copy_scopes=getattr(args, "copy", None),
            agent_ids=list_flag_or_empty(args, "agent"),
            blueprint=args.blueprint,
            isolation=args.isolation,
            max_lanes=args.max_lanes,
            land_in_default=True,
        )
    except TemplateWorkspaceNotFound as exc:
        return emit_harness_error(exc, args=args, code="template_workspace_not_found")
    except ValueError as exc:
        return emit_harness_error(exc, args=args, code="invalid_request")
    if dry_run:
        row = {"id": f"ws_dry_{uuid.uuid4().hex[:6]}", "name": args.name, "realm_id": plan.realm_id, "agents": len(list_flag_or_empty(args, "agent")), "goals": 0, "isolation": args.isolation or "soft", "updated_at": now()}
        if plan.template is not None:
            row["template_workspace_id"] = plan.template.id
            row["copy_scopes"] = list(plan.scopes)
        emit_envelope(object_envelope("workspace", row), args=args, default_output="json")
        return 0
    try:
        _item, row, warnings = apply_workspace_create(plan)
    except WorkspaceCreationRefused as exc:
        if exc.reason == WorkspaceCreationReason.REALM_NOT_FOUND:
            return emit_harness_error(exc.__cause__ or exc, args=args, code="not_found")
        return emit_harness_error(exc, args=args, code=exc.reason.value, message=exc.message)
    emit_envelope(object_envelope("workspace", row, warnings=warnings), args=args, default_output="json")
    return 0


def _cmd_workspace_delete(args) -> int:
    if not require_yes(args):
        return 8
    store = WorkspaceStore()
    try:
        item = store.get(args.workspace_id)
    except NotFound as exc:
        return emit_harness_error(exc, args=args)
    if getattr(args, "dry_run", False):
        row = _workspace_row(item, full=True)
        row["deleted"] = False
        row["dry_run"] = True
        emit_envelope(object_envelope("workspace", row), args=args, default_output="json")
        return 0
    # One implementation with ``runtime.workspace.delete``: the cascade, then the
    # active pointer's fall back to the realm's default.
    from agent_runtime.workspace_admin import delete_workspace

    try:
        row, _flags = delete_workspace(item.id)
    except WorkspaceDeleteBlocked as exc:
        return emit_harness_error(exc, args=args, code=exc.code)
    emit_envelope(object_envelope("workspace", row), args=args, default_output="json")
    return 0


def _cmd_workspace_use(args) -> int:
    # The DECISION is `agent_runtime.workspace_admin.scope_activation`'s, not this handler's —
    # `runtime.workspace.use` reaches the same function, so the argv verb and
    # the method lane cannot drift about what `applied` / `superseded` /
    # `duplicate` mean (plan WS4). All that is left here is the envelope.
    row = activate_workspace(args.workspace_id, issued_at=getattr(args, "issued_at", None))
    emit_envelope(object_envelope("workspace", row), args=args, default_output="json")
    return 0


def _known_persona_ids() -> set[str]:
    """Persona definition ids across every `.hermes` profile (Add-agent source)."""
    known: set[str] = set()
    for profile in list_profiles():
        try:
            personas = ensure_persisted_personas(load_agent_runtime_config(Path(profile.path) / "config.yaml"))
        except Exception:
            continue
        known.update(persona.id for persona in personas)
    try:
        known.update(persona.id for persona in ensure_persisted_personas(load_agent_runtime_config()))
    except Exception:
        pass
    return known


def _validate_roster_persona(persona_id: str) -> None:
    """Reject an unknown persona before it pollutes a workspace roster.

    Adding an agent is meant to sync that agent's skills/soul/memory/context —
    a non-existent persona has none, so this must fail rather than silently
    persist garbage (`persona_not_found`, exit 3).
    """
    if persona_id not in _known_persona_ids():
        raise NotFound(f"persona not found: {persona_id}")


def _cmd_workspace_add_agent(args) -> int:
    try:
        _validate_roster_persona(args.persona_id)
    except NotFound as exc:
        return emit_harness_error(exc, args=args, code="persona_not_found")
    if getattr(args, "dry_run", False):
        item = WorkspaceStore().get(args.workspace_id)
        row = _workspace_row(item)
        roster_agent_ids = list(dict.fromkeys([*item.agent_ids, args.persona_id]))
        row["roster_agent_ids"] = roster_agent_ids
        row["roster_agent_count"] = len(roster_agent_ids)
        warnings = _workspace_agent_sync_warnings(item.id, args.persona_id)
        emit_envelope(object_envelope("workspace", row, warnings=warnings), args=args, default_output="json")
        return 0
    item = WorkspaceStore().add_agent(args.workspace_id, args.persona_id)
    warnings = _workspace_agent_sync_warnings(item.id, args.persona_id)
    emit_envelope(object_envelope("workspace", _workspace_row(item), warnings=warnings), args=args, default_output="json")
    return 0


def _workspace_agent_sync_warnings(workspace_id: str, persona_id: str) -> list[dict]:
    artifacts = sync_artifacts_for_workspace_agent(workspace_id, persona_id)
    if not artifacts:
        return []
    return [
        {
            "code": "realm_sync_set_updated",
            "message": "Workspace agent artifacts are now included in the realm sync allowlist.",
            "artifact_count": len(artifacts),
            "artifacts": artifacts,
        }
    ]


def _cmd_workspace_remove_agent(args) -> int:
    if not require_yes(args):
        return 8
    if getattr(args, "dry_run", False):
        item = WorkspaceStore().get(args.workspace_id)
    else:
        item = WorkspaceStore().remove_agent(args.workspace_id, args.persona_id)
    emit_envelope(object_envelope("workspace", _workspace_row(item)), args=args, default_output="json")
    return 0


def _cmd_workspace_rename(args) -> int:
    if getattr(args, "dry_run", False):
        item = WorkspaceStore().get(args.workspace_id)
    else:
        item = WorkspaceStore().rename(args.workspace_id, args.name)
    row = _workspace_row(item)
    if getattr(args, "dry_run", False):
        row["name"] = args.name
    emit_envelope(object_envelope("workspace", row), args=args, default_output="json")
    return 0


def _cmd_workspace_archive(args) -> int:
    if not require_yes(args):
        return 8
    if getattr(args, "dry_run", False):
        item = WorkspaceStore().get(args.workspace_id)
    else:
        item = WorkspaceStore().archive(args.workspace_id)
    emit_envelope(object_envelope("workspace", _workspace_row(item, full=True)), args=args, default_output="json")
    return 0


def _cmd_workspace_unarchive(args) -> int:
    """``harness workspace unarchive <id>``: archive's reverse (``runtime.workspace.unarchive``'s twin)."""
    from agent_runtime.workspace_admin import WorkspaceManageRefused, unarchive_workspace

    if getattr(args, "dry_run", False):
        row = _workspace_row(WorkspaceStore().get(args.workspace_id), full=True)
        row["restored"] = False
    else:
        try:
            row, restored = unarchive_workspace(args.workspace_id)
        except WorkspaceManageRefused as exc:
            return emit_harness_error(exc, args=args, code=exc.reason.value)
        row["restored"] = restored
    emit_envelope(attach_root_observability(object_envelope("workspace", row)), args=args, default_output="json")
    return 0


def _cmd_workspace_move_realm(args) -> int:
    """``harness workspace move-realm <workspace_id> <realm_id> [--confirm-leave-realm <id or name>]
    [--credential-file <path>]`` (``runtime.workspace.move_realm``'s twin). The two options are for a move OUT
    of a server-bound realm: the realm the workspace leaves, named, and the credential that may publish to it."""
    from agent_runtime.realm_kit import load_realm_sync_credential
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.workspace_admin import WorkspaceManageRefused, move_workspace_realm

    try:
        row, flags = move_workspace_realm(
            args.workspace_id, args.realm_id, confirm_leave_realm=getattr(args, "confirm_leave_realm", None),
            credential=load_realm_sync_credential(getattr(args, "credential_file", None)))
    except WorkspaceManageRefused as exc:
        message = None
        if exc.reason.value == "workspace_move_confirm_required":
            message = (f"Moving this workspace out of the shared realm \"{exc.details['owner_realm_name']}\" "
                       f"({exc.details['owner_realm_id']}) removes it for that realm's other members; "
                       "pass --confirm-leave-realm with that realm's id or name.")
        return emit_harness_error(exc, args=args, code=exc.reason.value, message=message)
    except RealmSyncError as exc:
        return emit_harness_error(exc, args=args, code=exc.code)
    envelope = attach_root_observability(object_envelope("workspace", {**row, **flags}))
    emit_envelope(envelope, args=args, default_output="json")
    return 0

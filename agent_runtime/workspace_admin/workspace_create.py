"""Workspace creation — ONE implementation, two doors.

``harness workspace create`` (argv) and ``runtime.workspace.create`` (the method
lane) are the same operation reached two ways, so the decision lives here and
both doors call it: :func:`plan_workspace_create` resolves the request (realm,
template, copy scopes, the template's roster/settings under explicit overrides)
without writing anything, and :func:`apply_workspace_create` performs it —
store create, realm join, template content copy, activation inside the ACTIVE
realm — and renders the argv verb's row.

The method door adds one thing on top, :func:`create_workspace`: a receipt that
fences replay of one idempotency key. The receipt is written only after the plan
resolved, so a refused request (unknown realm, unknown template) never burns
its key into ``workspace_creation_unresolved``.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import ERR_CONFLICT, NotFound, Refusal
from agent_runtime.store import workspace_create_lock, workspace_realm_assign_lock
from agent_runtime.vocabulary import Realm
from agent_runtime.office import OfficeStore
from agent_runtime.workspace_admin.scope_activation import workspace_row
from agent_runtime.vocabulary import read_json, write_json_atomic
from agent_runtime.store import RealmStore, WorkspaceStore, lift_deleted_workspace
from agent_runtime.workspace_admin.workspace_template import COPY_SCOPES, CONTENT_COPY_SCOPES, copy_workspace_content, normalize_copy_scopes

__layer__ = "lanes"


class WorkspaceCreationReason(StrEnum):
    INVALID = "invalid_workspace_creation"
    CONFLICT = "idempotency_conflict"
    UNRESOLVED = "workspace_creation_unresolved"
    ARCHIVED = "workspace_archived"
    REALM_NOT_FOUND = "realm_not_found"
    REALM_ARCHIVED = "realm_archived"
    TEMPLATE_NOT_FOUND = "template_workspace_not_found"


class WorkspaceCreationRefused(Refusal, ValueError):
    #: A missing realm or template answered a conflict on the creation door, never a missing thing.
    wire_codes = {"realm_not_found": ERR_CONFLICT, "template_workspace_not_found": ERR_CONFLICT}

    def __init__(self, reason: WorkspaceCreationReason):
        self.reason = reason
        super().__init__(reason.value)

    @property
    def message(self) -> str:
        if self.reason == WorkspaceCreationReason.REALM_ARCHIVED:
            return "The selected realm was archived. Choose a live realm and try again."
        return "Workspace creation needs review."


class WorkspaceRealmReason(StrEnum):
    """``runtime.workspace.assign_realm``'s refusals (RT-WORKSPACE-REALM-ASSIGN-VERB)."""

    INVALID = "invalid_request"
    WORKSPACE_NOT_FOUND = "workspace_not_found"
    REALM_NOT_FOUND = "realm_not_found"
    ARCHIVED = "workspace_archived"
    REALM_ARCHIVED = "realm_archived"
    OWNED = "workspace_owned_by_other_realm"


class WorkspaceRealmRefused(Refusal, ValueError):
    def __init__(self, reason: WorkspaceRealmReason, *, owner_realm_id: str | None = None):
        self.reason = reason
        self.owner_realm_id = owner_realm_id
        self.data = {} if owner_realm_id is None else {"owner_realm_id": owner_realm_id}
        super().__init__(reason.value)


class TemplateWorkspaceNotFound(NotFound):
    """The ``--from-workspace`` / ``template_workspace_id`` does not resolve."""


@dataclass(frozen=True)
class WorkspaceCreatePlan:
    name: str
    realm_id: str | None
    template: Any  # Workspace | None
    scopes: tuple[str, ...]
    agent_ids: tuple[str, ...]
    blueprint: str | None
    isolation: str | None
    max_lanes: int | None


def plan_workspace_create(
    name: str,
    *,
    realm_id: str | None = None,
    template_workspace_id: str | None = None,
    copy_scopes: list[str] | tuple[str, ...] | None = None,
    agent_ids: list[str] | tuple[str, ...] = (),
    blueprint: str | None = None,
    isolation: str | None = None,
    max_lanes: int | None = None,
    land_in_default: bool = False,
) -> WorkspaceCreatePlan:
    """Resolve a create request without writing. The write validates the destination.
    Raises :class:`TemplateWorkspaceNotFound` for an unknown template;
    copy scopes without a template are a ``ValueError``.

    ``land_in_default`` (both create doors pass it; RT-ACCOUNT-DEFAULT-REALM): a request naming no
    realm lands in the account's default realm (``default_realm.default_realm_id``). The
    conversations workspace does not pass it and stays realm-less."""
    if not realm_id and land_in_default:
        from agent_runtime.workspace_admin.default_realm import default_realm_id

        realm_id = default_realm_id()
    template = None
    scopes: tuple[str, ...] = ()
    if template_workspace_id:
        try:
            template = WorkspaceStore().get(template_workspace_id)
        except NotFound as exc:
            raise TemplateWorkspaceNotFound(str(exc)) from None
        scopes = normalize_copy_scopes(list(copy_scopes) if copy_scopes else None)
    elif copy_scopes:
        raise ValueError("--copy requires --from-workspace")
    # Template settings/roster feed the create itself; explicit values always
    # win over the template so the operator can override any copied field.
    agents = list(agent_ids)
    if template is not None:
        if "agents" in scopes and not agents:
            agents = list(template.agent_ids or [])
        if "settings" in scopes:
            blueprint = template.default_blueprint_id if blueprint is None else blueprint
            isolation = template.isolation if isolation is None else isolation
            max_lanes = template.max_concurrent_lanes if max_lanes is None else max_lanes
    return WorkspaceCreatePlan(name, realm_id, template, scopes, tuple(agents), blueprint, isolation, max_lanes)


def _creation_realm(realm_id: str | None) -> Realm | None:
    if not realm_id:
        return None
    try:
        realm = RealmStore().get(realm_id)
    except NotFound as exc:
        raise WorkspaceCreationRefused(WorkspaceCreationReason.REALM_NOT_FOUND) from exc
    if realm.archived:
        raise WorkspaceCreationRefused(WorkspaceCreationReason.REALM_ARCHIVED)
    return realm


def apply_workspace_create(
    plan: WorkspaceCreatePlan, *, workspace_id: str | None = None, write_receipt: Callable[[], None] | None = None,
):
    """Admit creation against the same membership state as archive, then finish the template and activation."""
    store = WorkspaceStore()
    with workspace_realm_assign_lock():
        _creation_realm(plan.realm_id)
        if write_receipt is not None:
            write_receipt()
        item = store.create(
            name=plan.name,
            agent_ids=list(plan.agent_ids),
            default_blueprint_id=plan.blueprint,
            isolation=plan.isolation or "soft",
            max_concurrent_lanes=plan.max_lanes,
            realm_id=plan.realm_id,
            workspace_id=workspace_id,
        )
        _join_realm(item)
    # Office content copies AFTER the workspace exists, through the
    # store chokepoints, so every copied artifact rides its contract event.
    warnings: list[dict] = []
    copied = None
    if plan.template is not None:
        content_scopes = tuple(scope for scope in plan.scopes if scope in CONTENT_COPY_SCOPES)
        if content_scopes:
            outcome = copy_workspace_content(plan.template.id, item.id, scopes=content_scopes)
            copied = outcome["copied"]
            warnings.extend(outcome["warnings"])
    # A workspace created inside the ACTIVE realm becomes active immediately —
    # the operator expects to land in the workspace they just created.
    # (workspace.created / workspace.activated are emitted by the store.)
    if item.realm_id and item.realm_id == RealmStore().active_id():
        store.set_active(item.id)
    return item, _workspace_row(item, plan, copied), warnings


def _join_realm(item) -> None:
    """List ``item`` in its realm and lift its id off the realm's delete ledger, saved once.

    The id is minted from the idempotency key, so a fixed-key caller (the QA seed) re-creates an id the
    realm deleted; without the lift the realm lists it shared AND removed and its publish ships neither
    (RT-REALM-OWNER-RECORD-LISTS-A-WORKSPACE-IT-DELETED). A create is the owner's intent, as a restore is."""
    # Workspace creation emits events. Preserve unrelated realm edits made since admission.
    realm = _creation_realm(item.realm_id)
    if realm is None:
        return
    # MUTATION: drop the lift and test_a_create_whose_id_the_realm_deleted_lifts_it_off_the_ledger reds.
    changed = lift_deleted_workspace(realm, item.id)
    if item.id not in realm.workspace_ids:
        realm.workspace_ids.append(item.id)
        changed = True
    if changed:
        RealmStore().save(realm)


def _workspace_row(item, plan: WorkspaceCreatePlan, copied) -> dict:
    row = workspace_row(item)
    if plan.template is not None:
        row["template_workspace_id"] = plan.template.id
        row["copy_scopes"] = list(plan.scopes)
        if copied is not None:
            row["copied"] = copied
    return row


def conversations_workspace():
    """One native home for non-spatial conversations; never moves an agent."""
    return create_workspace("Conversations", "harness:conversations-workspace:v1")[0]


def _valid_request(name, key, realm_id, template_workspace_id, copy_scopes) -> bool:
    if (not isinstance(name, str) or not name.strip() or len(name) > 120 or
            any(ord(c) < 32 for c in name) or not isinstance(key, str) or not 1 <= len(key) <= 128):
        return False
    for value in (realm_id, template_workspace_id):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            return False
    if copy_scopes is not None:
        if not isinstance(copy_scopes, list) or any(scope not in COPY_SCOPES for scope in copy_scopes):
            return False
        if copy_scopes and template_workspace_id is None:
            return False
    return True


def _fingerprint(name, realm_id, template_workspace_id, copy_scopes) -> str:
    # A name-only request keeps the original name-only fingerprint so receipts
    # written before the widening (the conversations workspace) still replay.
    if realm_id is None and template_workspace_id is None and copy_scopes is None:
        return hashlib.sha256(name.encode()).hexdigest()
    canonical = json.dumps(
        {"name": name, "realm_id": realm_id, "template_workspace_id": template_workspace_id,
         "copy_scopes": copy_scopes}, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def create_workspace(
    name: str,
    key: str,
    *,
    realm_id: str | None = None,
    template_workspace_id: str | None = None,
    copy_scopes: list[str] | None = None,
    land_in_default: bool = False,
):
    """The method door: a receipt fences replay; the workspace record remains
    the sole authority. Returns ``(workspace, row, warnings)``. The receipt's fingerprint is the
    REQUEST's (``realm_id`` as sent), so a replay of a no-realm create matches whatever the default
    realm has become since."""
    if not _valid_request(name, key, realm_id, template_workspace_id, copy_scopes):
        raise WorkspaceCreationRefused(WorkspaceCreationReason.INVALID)
    name = name.strip()
    digest = hashlib.sha256(key.encode()).hexdigest()
    fingerprint = _fingerprint(name, realm_id, template_workspace_id, copy_scopes)
    identity = "ws_" + digest[:32]
    receipt_path = roots.store_root() / "workspace_creates" / f"{digest}.json"
    store = WorkspaceStore()
    with workspace_create_lock(digest):
        expected_receipt = {"workspace_id": identity, "fingerprint": fingerprint}
        if receipt_path.exists():
            receipt = read_json(receipt_path)
            if receipt != expected_receipt:
                raise WorkspaceCreationRefused(WorkspaceCreationReason.CONFLICT)
            with workspace_realm_assign_lock():
                try:
                    existing = store.get(identity)
                except NotFound:
                    # A crash before create or a later deletion is not permission to recreate.
                    raise WorkspaceCreationRefused(WorkspaceCreationReason.UNRESOLVED) from None
                if existing.archived:
                    raise WorkspaceCreationRefused(WorkspaceCreationReason.ARCHIVED)
                # A replay heals a realm join a crash interrupted; it never re-copies
                # template content and never re-activates (that was the first call's).
                _join_realm(existing)
            OfficeStore().ensure_surface(identity)
            row = workspace_row(existing)
            if template_workspace_id is not None:
                row["template_workspace_id"] = template_workspace_id
                row["copy_scopes"] = list(normalize_copy_scopes(copy_scopes))
            return existing, row, []
        try:
            plan = plan_workspace_create(
                name, realm_id=realm_id, template_workspace_id=template_workspace_id, copy_scopes=copy_scopes,
                land_in_default=land_in_default)
        except TemplateWorkspaceNotFound:
            raise WorkspaceCreationRefused(WorkspaceCreationReason.TEMPLATE_NOT_FOUND) from None
        created, row, warnings = apply_workspace_create(
            plan, workspace_id=identity,
            write_receipt=lambda: write_json_atomic(receipt_path, expected_receipt),
        )
        OfficeStore().ensure_surface(identity)
        return created, row, warnings


def assign_workspace_realm(workspace_id: Any, realm_id: Any) -> tuple[dict, bool]:
    """Home a realm-less workspace in ``realm_id``: the workspace's ``realm_id`` back-reference and the
    realm's ``workspace_ids`` forward entry, under one lock (RT-WORKSPACE-REALM-ASSIGN-VERB).

    A workspace already owned by ANOTHER realm (its ``realm_id``, or any realm listing it) is refused,
    never moved. Assigning the realm that already owns it heals a missing half and answers
    ``assigned: false``. The back-reference is written first, so a crash between the two writes leaves a
    workspace whose replay heals the forward list. Returns ``(workspace_row, assigned)``.
    """

    for value in (workspace_id, realm_id):
        if not isinstance(value, str) or not value.strip() or len(value) > 256 or any(ord(c) < 32 for c in value):
            raise WorkspaceRealmRefused(WorkspaceRealmReason.INVALID)
    workspaces, realms = WorkspaceStore(), RealmStore()
    with workspace_realm_assign_lock():
        try:
            workspace = workspaces.get(workspace_id)
        except NotFound:
            raise WorkspaceRealmRefused(WorkspaceRealmReason.WORKSPACE_NOT_FOUND) from None
        try:
            realm = realms.get(realm_id)
        except NotFound:
            raise WorkspaceRealmRefused(WorkspaceRealmReason.REALM_NOT_FOUND) from None
        if workspace.archived:
            raise WorkspaceRealmRefused(WorkspaceRealmReason.ARCHIVED)
        if realm.archived:
            raise WorkspaceRealmRefused(WorkspaceRealmReason.REALM_ARCHIVED)
        owners = {workspace.realm_id} if workspace.realm_id else set()
        owners |= {item.id for item in realms.list_all(include_archived=True) if workspace.id in item.workspace_ids}
        other = sorted(owners - {realm.id})
        if other:
            raise WorkspaceRealmRefused(WorkspaceRealmReason.OWNED, owner_realm_id=other[0])
        assigned = workspace.realm_id != realm.id
        if assigned:
            workspace.realm_id = realm.id
            workspace = workspaces.save(workspace)
        realm_changed = lift_deleted_workspace(realm, workspace.id)
        if workspace.id not in realm.workspace_ids:
            realm.workspace_ids.append(workspace.id)
            realm_changed = True
        if realm_changed:
            realms.save(realm)
    return workspace_row(workspace), assigned or realm_changed

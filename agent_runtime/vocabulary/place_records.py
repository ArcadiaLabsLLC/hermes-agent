"""The workspace and realm records, with a realm's skill tombstones, workspace lifts and publish modes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


__layer__ = "models"


@dataclass(slots=True)
class Workspace:
    id: str
    slug: str
    name: str
    created_at: datetime
    updated_at: datetime
    agent_ids: list[str] = field(default_factory=list)
    default_blueprint_id: str | None = None
    isolation: str = "soft"
    max_concurrent_lanes: int | None = None
    realm_id: str | None = None
    archived: bool = False
    # The workspace's own skills, sorted skill-pointer texts (``local/<skill>``, ``realm/<realm>/<skill>``;
    # ``agent_runtime.skills``). A write touches the workspace only, never its realm.
    skills: list[str] = field(default_factory=list)
    schema_version: int = 1


@dataclass(slots=True)
class WorkspaceLift:
    """One "this workspace id was taken back OFF the delete ledger" record.

    ``deleted_workspace_ids`` stays a bare-id ledger — the ids are freshly
    minted and never re-creatable, so an id that sits there forever blocks
    nothing. What a bare id
    cannot express is a LIFT. ``default_scope`` removes the reserved local
    default workspace's id from that ledger when it turns up there, and under
    the RD-11 set-union merge a removal is an ABSENCE — indistinguishable from
    "that peer never heard about this delete" — so the next pull from any member
    still carrying the id put it straight back, and the lift stayed local until
    the cap aged it out (MEASURED 2026-08-31 by W2-H5; RULED 2026-09-04: a
    restore that never reaches peers reads as a failed restore).

    A lift is therefore a POSITIVE marker with a clock, and it travels in the realm JSON so it can
    win a merge on its own timestamp. ``deleted_at`` is what a LATER re-delete
    of the same id stamps here, so this is a per-workspace state register rather
    than a one-way flag: a fresh re-delete outranks a stale lift by the same
    comparison that makes a fresh lift outrank a stale delete, and an equal
    transition time resolves to the DELETE (a lift that loses a tie is one
    explicit verb away from being re-run; a delete that loses one is a
    resurrected workspace).
    """

    workspace_id: str
    restored_at: datetime
    deleted_at: datetime | None = None


@dataclass(slots=True)
class Realm:
    id: str
    slug: str
    name: str
    created_at: datetime
    updated_at: datetime
    server_id: str | None = None
    # Stable identity minted by the membership backend. This is a pointer,
    # never a copy of a member's local/stale default workspace contents.
    default_workspace_id: str | None = None
    default_workspace_name: str = "Default"
    default_workspace_version: int = 0
    workspace_ids: list[str] = field(default_factory=list)
    # Resurrection-guard ledger (ids only, bounded): workspaces DELETED from
    # this realm. Travels inside the realm JSON through realm sync so a member
    # that still holds a local copy neither republishes it nor re-adopts it on
    # pull (the Board.archived_card_ids / OfficeSurface.archived_actor_keys
    # idiom, lifted to workspace granularity).
    deleted_workspace_ids: list[str] = field(default_factory=list)
    # The PROPAGATING lift markers for the ledger above (see WorkspaceLift).
    # ADDITIVE at schema_version 1: a
    # bump would refuse every older member's realm load, so the compat cost is
    # instead an old member's save stripping the field — which degrades a lift
    # to exactly the local-until-age-out behaviour it replaces, never worse.
    # Written only at store.lift_deleted_workspace / workspace_manage.remove_workspace;
    # merged only by realm_sync.merge_workspace_lift_ledgers.
    workspace_lifts: list[WorkspaceLift] = field(default_factory=list)
    # Which persona definitions publish to this realm. ``workspace`` preserves
    # the pre-selection behavior: every persona required by a workspace roster
    # or Office placement travels. ``selected`` adds the explicit
    # ``agent_selection`` set while required references remain pinned so a
    # pulled workspace/office can never point at an absent persona definition.
    # The explicit list is preserved when switching back to workspace mode.
    agent_publish_mode: str = "workspace"  # "workspace" | "selected"
    agent_selection: list[str] = field(default_factory=list)
    sync_manifest_ref: str | None = None
    archived: bool = False
    schema_version: int = 1


#: ``Realm.agent_publish_mode``'s two values; :func:`validate_agent_publish_mode`
#: is the one reader.
REALM_AGENT_PUBLISH_MODES = ("workspace", "selected")


def validate_agent_publish_mode(mode: str) -> None:
    """Refuse a mode ``Realm.agent_publish_mode`` does not know (the store's
    selection chokepoint asks this before it writes)."""

    if mode not in REALM_AGENT_PUBLISH_MODES:
        raise ValueError(f"invalid agent_publish_mode: {mode!r}")

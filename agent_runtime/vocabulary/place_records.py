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
    # The workspace's own skills, sorted slugs (``agent_runtime.skills``: adding one also puts it in
    # the workspace's realm, whose list its agents are granted).
    skills: list[str] = field(default_factory=list)
    schema_version: int = 1


@dataclass(slots=True)
class SkillTombstone:
    """One "this shared skill is deleted realm-wide" record.

    A RECORD rather than a bare id — the one place the ``deleted_workspace_ids``
    lift cannot be verbatim. Workspace ids are freshly minted, so a bare-id set
    can never block a legitimate re-creation; skill slugs are re-creatable
    NAMES, so the ledger must carry when the delete happened and be lifted by an
    explicit verb rather than out-aged by a same-name author.

    ``deleted_hash`` is the package content hash at delete time when a local
    copy existed to hash. It is receipts and forensics ("the thing you are
    restoring is/isn't the bytes you deleted") and is NEVER consulted to admit a
    package: an auto-supersede would let any member authoring a same-name skill
    silently override a realm-wide delete.

    ``restored_at`` makes this a per-slug STATE REGISTER rather than a bare
    delete record (RD-11, 2026-08-31). Before the union merge, ``restore_skill``
    removed the entry — an absence, which a union of two ledgers cannot tell
    apart from "the other member never heard about this delete", so every
    restore would have been silently undone by the next pull from a member who
    still held the tombstone. A restore is therefore a POSITIVE marker that can
    win a merge on its own timestamp. An entry with ``restored_at`` set blocks
    nothing (see ``store.active_skill_tombstones``) and is settled history the
    ledger cap prunes first; a later delete of the same slug REPLACES the whole
    entry, so ``restored_at`` returns to ``None`` rather than lingering beside a
    newer ``deleted_at``.
    """

    slug: str
    deleted_at: datetime
    deleted_hash: str | None = None
    restored_at: datetime | None = None


@dataclass(slots=True)
class WorkspaceLift:
    """One "this workspace id was taken back OFF the delete ledger" record.

    ``deleted_workspace_ids`` stays a bare-id ledger — the ids are freshly
    minted and never re-creatable, so an id that sits there forever blocks
    nothing (see :class:`SkillTombstone` for the asymmetry). What a bare id
    cannot express is a LIFT. ``default_scope`` removes the reserved local
    default workspace's id from that ledger when it turns up there, and under
    the RD-11 set-union merge a removal is an ABSENCE — indistinguishable from
    "that peer never heard about this delete" — so the next pull from any member
    still carrying the id put it straight back, and the lift stayed local until
    the cap aged it out (MEASURED 2026-08-31 by W2-H5; RULED 2026-09-04: a
    restore that never reaches peers reads as a failed restore).

    A lift is therefore a POSITIVE marker with a clock, exactly like
    ``SkillTombstone.restored_at``, and it travels in the realm JSON so it can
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
    # ADDITIVE at schema_version 1, for the same reason skill_tombstones is: a
    # bump would refuse every older member's realm load, so the compat cost is
    # instead an old member's save stripping the field — which degrades a lift
    # to exactly the local-until-age-out behaviour it replaces, never worse.
    # Written only at store.lift_deleted_workspace / workspace_manage.remove_workspace;
    # merged only by realm_sync.merge_workspace_lift_ledgers.
    workspace_lifts: list[WorkspaceLift] = field(default_factory=list)
    # The same resurrection guard for shared SKILLS, at record granularity (see
    # SkillTombstone). Travels in the realm JSON like the ledger above so a
    # member holding a live canonical copy of a deleted skill neither
    # republishes it nor re-adopts it on pull. ADDITIVE at schema_version 1 —
    # a bump would refuse every older member's realm load (serde.upgrade), so
    # the compat cost is instead an old member's save stripping the field.
    # Written only at RealmStore.tombstone_skill / restore_skill; matched only
    # through store.skill_tombstoned, never by open-coded slug comparison.
    skill_tombstones: list[SkillTombstone] = field(default_factory=list)
    # Which shared skills publish to this realm. Mode "all" (default,
    # back-compat) publishes every skill in the shared catalog including
    # future ones; "selected" publishes exactly skill_selection (empty list =
    # publish none). Travels realm-wide via realm sync (NOT an authority
    # field) — the selection is realm truth, converged last-publisher-wins.
    # Kept sorted + deduped at every write chokepoint
    # (RealmStore.set_skill_selection); slugs unknown to a member's local
    # catalog are preserved, never stripped, on an unrelated save.
    skill_publish_mode: str = "all"  # "all" | "selected"
    skill_selection: list[str] = field(default_factory=list)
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


REALM_SKILL_PUBLISH_MODES = ("all", "selected")


def validate_skill_publish_mode(mode: str) -> None:
    """Refuse a mode ``Realm.skill_publish_mode`` does not know — the agent
    twin's exact shape, asked by ``RealmStore.set_skill_selection``."""

    if mode not in REALM_SKILL_PUBLISH_MODES:
        raise ValueError(f"invalid skill_publish_mode: {mode!r}")

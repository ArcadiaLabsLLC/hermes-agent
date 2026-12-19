"""The chat-side wrappers that do the I/O, then call the pure resolvers.

``situational_hud_for_instance`` (the stores, the scoped roster, the board
digest, the paired installs). Best-effort: each returns ``{}`` on failure — a
HUD decorates a turn, it never blocks one. ``capability_block_for_persona``
lives in ``capability_account`` (stores), where ``chat_lane_bundle`` can read it.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.console.hud.hud import resolve_situational_hud

__layer__ = "lanes"


def installs_block() -> list[dict[str, Any]]:
    """The paired-install rows for the HUD. Best effort, and it DIALS NOTHING.

    Wrapped here rather than at each feeder so both — the chat turn and the
    observability snapshot — resolve it through one call, and so the "``[]`` on
    any failure" guarantee is stated once. The peer store lives at the HEAD
    home's root and never the ambient one (``gateway_targets.peer_store_root``'s
    argument): ``HERMES_HOME`` is flipped process-globally for the length of
    every persona turn, which is exactly when this runs.
    """

    try:
        from agent_runtime.devices import peer_store_root
        from agent_runtime.devices import installs_hud_block

        return installs_hud_block(peer_store_root())
    except Exception:
        return []


def _board_digest_for_workspace(workspace_id: str | None) -> dict[str, Any] | None:
    """Count open (non-done) cards on the active workspace's default board, by
    typed column kind. Returns ``None`` when there is no board or no open cards,
    so a workspace with no board contributes no HUD line. One store read per chat
    turn (chat-side wrapper only — never on the snapshot's per-lane hot path)."""

    if not workspace_id:
        return None
    try:
        from agent_runtime.board import defaults as board_models
        from agent_runtime.board import BoardStore

        store = BoardStore()
        board_id = board_models.default_board_id(workspace_id)
        if not store.exists(board_id):
            return None
        board = store.get(board_id)
        kind_by_column = {column.column_id: column.kind for column in board.columns}
        counts: dict[str, int] = {}
        for card in store.list_cards(board_id):
            kind = kind_by_column.get(card.column_id, "custom")
            counts[kind] = counts.get(kind, 0) + 1
        digest = {key: counts.get(key, 0) for key in ("queued", "active", "review")}
        return digest if any(digest.values()) else None
    except Exception:
        return None


def lane_workspace_for_instance(instance: Any, *, workspace_store: Any = None) -> Any:
    """The workspace this lane's turn is in, read from the store (``LaneWorkspace``).

    The lane's OWN workspace when it carries a pointer, else the active one.
    Best-effort like every wrapper here: a store that cannot be read answers an
    empty ``LaneWorkspace`` rather than failing a turn.
    """

    from agent_runtime.workspaces import LaneWorkspace, lane_workspace

    if instance is None:
        return LaneWorkspace()
    try:
        if workspace_store is None:
            from agent_runtime.store import WorkspaceStore

            workspace_store = WorkspaceStore()
        return lane_workspace(
            instance,
            active_workspace_id=workspace_store.active_id(),
            workspaces=workspace_store.list_all(include_archived=True),
        )
    except Exception:
        return LaneWorkspace()


def situational_hud_for_instance(
    instance: Any,
    *,
    turn_budget: dict[str, Any] | None = None,
    capability: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Chat-side convenience: load the ambient runtime facts for one lane and
    resolve the situational HUD dict.

    The snapshot path resolves the same projection from data it already has
    loaded; this wrapper does the store I/O for a single mission-chat turn, then
    calls the same pure `resolve_situational_hud` (one authority). The chat
    caller renders THIS dict into the fed block AND records it verbatim on the
    turn's observability row, so the Mission Control CONTEXT peek shows exactly
    the object that was injected — parity by construction, not by later
    re-derivation. Best-effort: returns {} on any failure so a chat turn is
    never blocked by situational-HUD assembly."""

    if instance is None:
        return {}
    try:
        # Deferred imports keep module load order robust (context_builder, the
        # stores, and daemon all pull sizeable graphs).
        from agent_runtime.workspaces import workspace_scope
        from agent_runtime.agents import PersonaInstanceStore
        from agent_runtime.store import RealmStore, WorkspaceStore

        # The FULL roster stays available for identity (steering) resolution; the
        # ADDRESSABLE roster fed to advertising/thread-count is scoped to this
        # lane's own workspace, has runtime-global canonical plumbing rows
        # excluded (instance = in-level placement — the "On level" block lists
        # ONLY what is actually placed on this level), and has each persona's
        # surviving canonical row shadowed behind any in-scope placement. So a
        # placement in another workspace is never offered here, and an unplaced
        # persona no longer advertises its canonical row onto every level.
        from agent_runtime.agents import offered, persona_profiles  # RT-RELAY-TO-ROSTER-AGENT-WITHOUT-PROFILE

        identity_roster = offered(PersonaInstanceStore().list_all(), persona_profiles())

        realm_store = RealmStore()
        # The scope line names the lane's OWN workspace when it carries a pointer
        # (fallback: the active workspace), so it matches the scoped roster. One
        # resolution: the turn's context record reads the same function.
        scope = lane_workspace_for_instance(instance, workspace_store=WorkspaceStore())
        scope_workspace_id = scope.id
        scoped_roster = workspace_scope.addressable_roster(
            identity_roster,
            scope_workspace_id=scope_workspace_id,
            self_id=getattr(instance, "id", None),
        )
        realm = next(
            (
                getattr(item, "name", None)
                for item in realm_store.list_all(include_archived=True)
                if getattr(item, "id", None) == realm_store.active_id()
            ),
            None,
        )

        return resolve_situational_hud(
            instance,
            realm=realm,
            workspace=scope.name,
            roster=scoped_roster,
            identity_roster=identity_roster,
            board=_board_digest_for_workspace(scope_workspace_id),
            turn_budget=turn_budget,
            capability=capability,
            installs=installs_block(),
        )
    except Exception:
        return {}

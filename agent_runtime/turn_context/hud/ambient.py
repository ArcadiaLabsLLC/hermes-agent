"""The chat-side wrapper that does the I/O, then calls the pure resolver.

``situational_hud_for_instance`` reads the stores, the scoped roster and the paired installs, each on its own: one that
cannot be read is logged and named under ``unread``, and the rest of the situation stands.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from agent_runtime.turn_context.hud.hud import resolve_situational_hud

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: What the scope line says in place of a name nobody could read; "no realm" would be a claim.
_UNKNOWN = "unknown"


def _installs() -> list[dict[str, Any]]:
    """The paired-install rows. It DIALS NOTHING.

    The peer store lives at the HEAD home's root and never the ambient one
    (``gateway_targets.peer_store_root``'s argument): ``HERMES_HOME`` is flipped
    process-globally for the length of every persona turn, which is exactly when
    this runs.
    """

    from agent_runtime.devices import installs_hud_block, peer_store_root

    return installs_hud_block(peer_store_root())


def _lane_workspace(instance: Any, workspace_store: Any = None) -> Any:
    """The workspace this lane's turn is in: its OWN when it carries a pointer, else the active one."""

    from agent_runtime.agents import lane_workspace

    if workspace_store is None:
        from agent_runtime.store import WorkspaceStore

        workspace_store = WorkspaceStore()
    return lane_workspace(
        instance,
        active_workspace_id=workspace_store.active_id(),
        workspaces=workspace_store.list_all(include_archived=True),
    )


def lane_workspace_for_instance(instance: Any, *, workspace_store: Any = None) -> Any:
    """:func:`_lane_workspace`, best-effort: no instance or a store that cannot be read answers an empty
    ``LaneWorkspace``."""

    from agent_runtime.agents import LaneWorkspace

    if instance is None:
        return LaneWorkspace()
    try:
        return _lane_workspace(instance, workspace_store)
    except Exception:
        return LaneWorkspace()


def _active_realm_name() -> str | None:
    from agent_runtime.store import RealmStore

    store = RealmStore()
    active = store.active_id()
    return next((getattr(item, "name", None) for item in store.list_all(include_archived=True)
                 if getattr(item, "id", None) == active), None)


def _offered_roster() -> list[Any]:
    from agent_runtime.agents import PersonaInstanceStore, offered, persona_profiles  # RT-RELAY-TO-ROSTER-AGENT-WITHOUT-PROFILE

    return offered(PersonaInstanceStore().list_all(), persona_profiles())


def situational_hud_for_instance(
    instance: Any,
    *,
    turn_budget: dict[str, Any] | None = None,
    capability: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load the ambient runtime facts for one lane and resolve the situational HUD dict (``{}`` for no instance).

    The names of the facts that could not be read stand under ``unread``. Nothing is claimed in their place: an
    unread roster gives no steering line, since "standalone" would be a guess.
    """

    if instance is None:
        return {}
    from agent_runtime.agents import LaneWorkspace, workspace_scope

    unread: list[str] = []

    def read(name: str, ask: Callable[[], Any], instead: Any) -> Any:
        try:
            return ask()
        # MUTATION: raise it and test_one_unreadable_store_costs_only_itself's agent is told nothing of its situation.
        except Exception:
            logger.warning("the %s could not be read for this turn", name, exc_info=True)
            unread.append(name)
            return instead

    # The scope line names the lane's OWN workspace when it carries a pointer (fallback: the active workspace), so it
    # matches the scoped roster.
    scope = read("workspace", lambda: _lane_workspace(instance), LaneWorkspace(
        id=workspace_scope.effective_workspace_id(instance, active_workspace_id=None), name=_UNKNOWN))
    realm = read("realm", _active_realm_name, _UNKNOWN)
    # The FULL roster stays available for identity (steering) resolution; the ADDRESSABLE one fed to
    # advertising/thread-count is scoped to this lane's own workspace (``workspace_scope.addressable_roster``).
    everyone = read("agents here", _offered_roster, None)
    installs = read("paired computers", _installs, [])
    here: list[Any] = []
    if everyone is not None and scope.id is None and "workspace" in unread:
        # MUTATION: scope it by no workspace and the same test's agent is offered an agent of another one.
        unread.append("agents here")
    elif everyone is not None:
        here = workspace_scope.addressable_roster(
            everyone, scope_workspace_id=scope.id, self_id=getattr(instance, "id", None))
    hud = resolve_situational_hud(
        instance,
        realm=realm,
        workspace=scope.name,
        roster=here,
        identity_roster=everyone or [],
        turn_budget=turn_budget,
        capability=capability,
        installs=installs,
    )
    if everyone is None:
        hud.pop("steering", None)
    if unread:
        hud["unread"] = unread
    return hud

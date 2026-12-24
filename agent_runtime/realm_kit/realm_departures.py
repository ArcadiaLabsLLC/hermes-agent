"""When a workspace left a server's realm, from the times the leave and the move write, on every build. What a build did
not stop sending then is stopped by them later: a shared chat (``workspace_chat_export``), a task board
(``left_board.let_go_if_left``)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from agent_runtime.realm_kit.rekey_journal import read_rekey_journal
from agent_runtime.realm_kit.revocation import read_realm_shared_from
from agent_runtime.store import RealmStore, WorkspaceStore

__layer__ = "stores"
__all__ = ["Departure", "departures"]


@dataclass(frozen=True)
class Departure:
    """A moment a workspace left a server's realm."""

    at: datetime
    #: The server it left, None when no record says which.
    server_id: str | None
    #: The person moved the workspace out; False when the realm itself was left.
    moved: bool
    #: The workspace is in a realm of that server (again).
    back: bool


def departures(workspace_id: str) -> list[Departure]:
    """Every time the workspace left a server's realm: the leave (the realm's ``shared_from`` and its owed re-key, both
    still there after a re-join) and the move (the new realm's lift of the workspace, beside the old one's delete
    ledger). A workspace no server ever held has none."""

    realm_id = WorkspaceStore().get(workspace_id).realm_id
    realms = {realm.id: realm for realm in RealmStore().list_all(include_archived=True)}
    here = realms.pop(realm_id or "", None)
    if here is None:
        return []
    found: list[tuple[datetime | None, str | None, bool]] = []
    # MUTATION: read either one alone and test_a_chat_an_older_build_left_shared_stops_at_its_next_turn reddens.
    origin = read_realm_shared_from(here.id) or {}
    found.append((_left_moment(origin.get("left_at")), origin.get("server_id"), False))
    found.append((_left_moment((read_rekey_journal(here.id) or {}).get("owed_at")), None, False))
    for realm in realms.values():
        origin = read_realm_shared_from(realm.id) or {}
        # MUTATION: count a realm that never had a server and test_a_chat_in_a_workspace_no_server_ever_held_goes_on reddens.
        server_id = realm.server_id or origin.get("server_id")
        if server_id is None or workspace_id not in (realm.deleted_workspace_ids or []):
            continue
        # A realm left before the workspace moved on was the person's own by then: the leave is what counts.
        left = None if realm.server_id else _left_moment(origin.get("left_at"))
        for lift in here.workspace_lifts or []:
            if lift.workspace_id == workspace_id:
                at = lift.restored_at if left is None else min(left, lift.restored_at)
                found.append((at, server_id, at == lift.restored_at))
    return [Departure(at, server_id, moved, back=bool(here.server_id) and server_id in (None, here.server_id))
            for at, server_id, moved in found if at is not None and not (moved and server_id == here.server_id)]


def _left_moment(text: Any) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)

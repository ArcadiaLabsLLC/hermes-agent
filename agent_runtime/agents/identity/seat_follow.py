"""A seat's office placement and chats name the agent its instance record names.

Seen 2026-11-20 on the owner's install (launcher rows
``MC-OFFICE-SEATS-STILL-NAME-THE-SHIPPED-NEKO-AFTER-THE-SORT`` and
``MC-SHIPPED-NEKO-CHAT-HISTORY-LISTS-THE-BETA-COPYS-CHATS``): re-pointing a seat at
another agent (``agent_duplicate._repoint``, which ``persona sort-shipped``'s
``copy`` runs) patched only the instance record. The seat's office actor kept the
old agent's ``persona_id`` and name, and its chats kept the old agent's
``model_config.persona_id`` stamp — the stamp the history list filters an agent's
chats by (``instance_history._history_page``) — so the Beta seats' desks named the
shipped Neko and their chats listed under her.

The instance record is the authority. :func:`follow_seat` brings the seat's office
actors (the actor's and its items' ``persona_id``, the agent item's name) and its
chats' stamps to it; :func:`stray_seats` is the read-only scan for seats already
out of step (an install sorted before this landed), which ``persona sort-shipped``
plans and applies. A chat with no stamp already follows the roster and is left
alone; nothing is deleted.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Any

__layer__ = "stores"

__all__ = ["SeatDrift", "follow_seat", "seat_drift", "stray_seats"]


@dataclass(frozen=True)
class SeatDrift:
    """What of one seat still names another agent than its record does."""

    instance_id: str
    persona_id: str
    #: ``"<workspace>/<actor key>"`` of each office actor that names another agent.
    office_actors: tuple[str, ...] = ()
    #: Ids of the seat's chats stamped with another agent.
    chats: tuple[str, ...] = ()
    #: ``{"actor": "<workspace>/<actor key>", "error": <reason>}`` per office actor whose write
    #: was refused (a realm-sync conflict hold, an unresolved workspace); the rest still move.
    office_failed: tuple[dict[str, str], ...] = ()

    def __bool__(self) -> bool:
        return bool(self.office_actors or self.chats or self.office_failed)

    def receipt(self) -> dict[str, Any]:
        receipt = {"instance_id": self.instance_id, "persona_id": self.persona_id,
                   "office_actors": list(self.office_actors), "chats": len(self.chats)}
        if self.office_failed:
            receipt["office_failed"] = list(self.office_failed)
        return receipt


def _stale_actor(actor: Any, instance: Any) -> bool:
    if actor.persona_instance_id != instance.id:
        return False
    return actor.persona_id != instance.persona_id or any(
        item.persona_id != instance.persona_id for item in actor.items)


def _stale_actors(office: Any, instance: Any) -> list[Any]:
    return [actor for workspace_id in office.list_workspaces()
            for actor in office.scan_actors(workspace_id).actors if _stale_actor(actor, instance)]


def _chat_scopes(instance: Any) -> list[Any]:
    """The instance's own chat head and the process head, each once (the history list reads both)."""

    from agent_runtime.chats import resolve_instance_chat_scope, resolve_process_chat_scope

    scopes: dict[str, Any] = {}
    for scope in (resolve_instance_chat_scope(instance), resolve_process_chat_scope()):
        scopes.setdefault(str(scope.db_path), scope)
    return list(scopes.values())


@contextmanager
def _seat_chat_db(scope: Any, *, write: bool) -> Iterator[Any]:
    from agent_runtime.chats import SessionDbAccess, chat_session_db_read_scope, open_chat_session_db

    if not write:
        with chat_session_db_read_scope(scope) as reader:
            yield reader
        return
    db = open_chat_session_db(scope, access=SessionDbAccess.WRITE)
    if db is None:
        yield None
        return
    with closing(db):
        yield db


def _moved_from(instance: Any) -> str | None:
    """The agent a seat was moved away from, when its record still says so: the
    ``based_on`` of the copy it now sits under (``persona sort-shipped``'s Beta copy)."""

    from agent_runtime.agents.identity.agent_store import AgentStore

    try:
        based_on = AgentStore().get(instance.persona_id).based_on
    except Exception:  # no record (a template seat, an unreadable file): nothing to follow from
        return None
    origin = based_on.get("id") if isinstance(based_on, dict) else None
    return origin if isinstance(origin, str) and origin and origin != instance.persona_id else None


def _stale_chat_ids(db: Any, instance: Any, moved_from: str) -> list[str]:
    """The seat's chats stamped with ``moved_from``. Only that agent's stamp moves: a chat
    the seat holds under any other stamp was bound to it some other way and is left alone
    (seen 2026-11-20: a probe instance's chat bound by an id-prefix match to ``personainst_qa``)."""

    from agent_runtime.upstream_doors import session_db_read_all
    from agent_runtime.chats import instance_session_clause

    clause, args = instance_session_clause(instance.id)
    rows = session_db_read_all(
        db, "SELECT id FROM sessions WHERE (model_config IS NULL OR json_valid(model_config)) AND " + clause
        + " AND json_extract(model_config,'$.persona_id')=? ORDER BY id", [*args, moved_from])
    return [row["id"] for row in rows]


def _stale_chats(instance: Any, moved_from: str | None) -> list[tuple[Any, list[str]]]:
    if not moved_from or moved_from == instance.persona_id:
        return []
    found = []
    for scope in _chat_scopes(instance):
        with _seat_chat_db(scope, write=False) as db:
            ids = _stale_chat_ids(db, instance, moved_from) if db is not None else []
        if ids:
            found.append((scope, ids))
    return found


def seat_drift(instance: Any, *, office: Any = None) -> SeatDrift:
    """Read only: what of ``instance`` still names another agent than its record — any
    office actor naming another agent, and the chats stamped with the agent it was moved
    away from (its copy's ``based_on``)."""

    from agent_runtime.office import OfficeStore

    actors = _stale_actors(office or OfficeStore(), instance)
    chats = [chat for _, ids in _stale_chats(instance, _moved_from(instance)) for chat in ids]
    return SeatDrift(instance.id, instance.persona_id,
                     tuple(f"{actor.workspace_id}/{actor.actor_key}" for actor in actors), tuple(sorted(chats)))


def stray_seats() -> list[SeatDrift]:
    """Read only: every seat whose office actor or chats name another agent than its record."""

    from agent_runtime.office import OfficeStore
    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore

    office = OfficeStore()
    drifts = (seat_drift(instance, office=office) for instance in PersonaInstanceStore().scan_all().instances)
    return sorted((drift for drift in drifts if drift), key=lambda drift: drift.instance_id)


def _follow_actor(office: Any, actor: Any, instance: Any) -> None:
    items = [{
        "item_id": item.item_id, "kind": item.kind, "persona_id": instance.persona_id,
        "position": list(item.position), "folder": item.folder, "scale": item.scale,
        "pet_slug": item.pet_slug,
        "display_name": instance.display_name if item.kind == "agent" else item.display_name,
    } for item in actor.items]
    office.upsert_actor(actor.workspace_id, {
        "persona_id": instance.persona_id, "persona_instance_id": instance.id,
        "backing_profile": actor.backing_profile, "items": items,
    }, updated_by="harness", expect_revision=actor.revision)


def _restamp(db: Any, ids: list[str], persona_id: str) -> None:
    from agent_runtime.upstream_doors import session_db_execute_write

    marks = ",".join("?" * len(ids))
    session_db_execute_write(db, lambda conn: conn.execute(
        f"UPDATE sessions SET model_config=json_set(model_config,'$.persona_id',?) WHERE id IN ({marks})",
        [persona_id, *ids]))


def follow_seat(instance_id: str, *, moved_from: str | None = None) -> SeatDrift:
    """Bring the seat's office actors and chat stamps to the agent its record names.

    ``moved_from`` is the agent the seat was just moved away from (the re-point knows
    it); absent, it is the seat's copy's ``based_on`` (the repair of an earlier move).

    Returns what it moved (falsy when the seat was already in step); an office actor
    whose write is refused is named under ``office_failed`` and the rest still move.
    """

    from agent_runtime.office import OfficeStore
    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore

    instance = PersonaInstanceStore().get(instance_id)
    office = OfficeStore()
    followed: list[str] = []
    failed: list[dict[str, str]] = []
    for actor in _stale_actors(office, instance):
        key = f"{actor.workspace_id}/{actor.actor_key}"
        try:
            _follow_actor(office, actor, instance)
        except Exception as exc:  # one refused desk must not strand the seat's chats; it is named
            failed.append({"actor": key, "error": type(exc).__name__})
        else:
            followed.append(key)
    moved: list[str] = []
    for scope, ids in _stale_chats(instance, moved_from or _moved_from(instance)):
        with _seat_chat_db(scope, write=True) as db:
            if db is not None:
                _restamp(db, ids, instance.persona_id)
                moved.extend(ids)
    return SeatDrift(instance.id, instance.persona_id, tuple(followed), tuple(sorted(moved)), tuple(failed))

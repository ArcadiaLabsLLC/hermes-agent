"""``WorkspaceStore`` — create / save / set_active / add-remove agent / rename /
archive. The delete cascade is ``workspace_manage.remove_workspace``.
"""

from __future__ import annotations

import uuid

from hermes_time import now

from agent_runtime.install_roots import paths
from agent_runtime.vocabulary import AlreadyExists
from agent_runtime.store.events import EventLog
from agent_runtime.store.locks import _file_lock
from agent_runtime.vocabulary import Workspace
from agent_runtime.vocabulary import safe_id
from agent_runtime.store.store_events import emit_store_event
from .base import (
    _dedupe_ids,
    _list_models,
    _read_model,
    _safe_display_name,
    _slugify,
    _write_model,
    apply_activation,
    read_model_json,
    read_pointer,
)

__layer__ = "stores"


def _brain_paths_changed(reason: str) -> None:
    """The workspace half of ``agent_runtime.install_roots.brain_paths.changed`` (RT-BRAIN-PATHS-PLAIN-LIST)."""

    from agent_runtime.install_roots import changed

    changed(reason)


class WorkspaceStore:
    def __init__(self, event_log: EventLog | None = None):
        self.event_log = event_log or EventLog()

    def create(
        self,
        *,
        name: str,
        agent_ids: list[str] | None = None,
        default_blueprint_id: str | None = None,
        isolation: str = "soft",
        max_concurrent_lanes: int | None = None,
        realm_id: str | None = None,
        workspace_id: str | None = None,
    ) -> Workspace:
        clean_name = _safe_display_name(name)
        if not clean_name:
            raise ValueError("workspace name is required")
        clean_isolation = str(isolation or "soft").strip().lower()
        if clean_isolation not in {"soft", "hard"}:
            raise ValueError("invalid_isolation")
        ts = now()
        slug = _slugify(clean_name)
        item = Workspace(
            id=safe_id(workspace_id) or f"ws_{slug}_{uuid.uuid4().hex[:6]}",
            slug=slug,
            name=clean_name,
            agent_ids=_dedupe_ids(agent_ids or []),
            default_blueprint_id=safe_id(default_blueprint_id),
            isolation=clean_isolation,
            max_concurrent_lanes=max_concurrent_lanes if max_concurrent_lanes is None else max(1, int(max_concurrent_lanes)),
            realm_id=safe_id(realm_id),
            created_at=ts,
            updated_at=ts,
        )
        path = paths.workspace_path(item.id)
        if path.exists():
            raise AlreadyExists(item.id)
        _write_model(path, item)
        _brain_paths_changed("workspace.created")
        emit_store_event(
            self.event_log,
            "workspace.created",
            {"workspace_id": item.id, "name": item.name, "realm_id": item.realm_id},
            domain="store",
        )
        return self.get(item.id)

    def get(self, workspace_id: str) -> Workspace:
        return _read_model(Workspace, paths.workspace_path(workspace_id))

    def list_all(self, *, include_archived: bool = False) -> list[Workspace]:
        items = _list_models(Workspace, paths.workspaces_dir())
        if not include_archived:
            items = [item for item in items if not item.archived]
        return sorted(items, key=lambda item: (item.name.lower(), item.id))

    def save(self, item: Workspace, *, emit_event: bool = True) -> Workspace:
        with _file_lock(paths.store_root() / "workspace_write_locks" / f"{paths.safe_path_token(item.id)}.lock", timeout_seconds=2.0):
            return self._save_unlocked(item, emit_event=emit_event)

    def _save_unlocked(self, item: Workspace, *, emit_event: bool = True) -> Workspace:
        """``emit_event=False`` is for named mutators (rename/archive/…) that
        append their own, more specific event — never for skipping emission."""
        item.updated_at = now()
        _write_model(paths.workspace_path(item.id), item)
        _brain_paths_changed("workspace.updated")
        if emit_event:
            emit_store_event(
                self.event_log,
                "workspace.updated",
                {"workspace_id": item.id, "change": "saved", "name": item.name},
                domain="store",
            )
        return self.get(item.id)

    def set_active(self, workspace_id: str | None, *, issued_at: str | None = None) -> dict:
        value = safe_id(workspace_id)
        name = self.get(value).name if value else None
        return apply_activation(
            paths.active_workspace_path(),
            "workspace_id",
            value,
            issued_at,
            name=name,
            event_type="workspace.activated",
            event_log=self.event_log,
        )

    def active_id(self) -> str | None:
        return read_pointer(paths.active_workspace_path(), "workspace_id")

    def active_intent_issued_at(self) -> str | None:
        """The supersede basis stored ALONGSIDE the active workspace pointer.

        ``set_active`` writes it on every applied write; this reads it back.
        The one caller is ``scope_activation``'s straddle heal: when a realm
        switch's reconcile is refused ``superseded``, the workspace pointer is
        owned by a strictly newer explicit gesture, and re-parking the realm
        pointer under the REALM intent's (older) basis would be refused in turn
        — leaving the two pointers in different realms with nothing to heal
        them. The winning gesture's own basis is the only one that carries, and
        this is where it is recorded.

        ``None`` when the pointer file is missing, unreadable, or predates the
        field. The caller then lets ``set_active`` stamp ``now()``, which is the
        fail-open direction ``_resolve_activation_write`` already takes when
        either side has no parseable basis.
        """

        try:
            raw = read_model_json(paths.active_workspace_path())
        except Exception:
            return None
        value = raw.get("intent_issued_at")
        return value if isinstance(value, str) and value.strip() else None

    def add_agent(self, workspace_id: str, persona_id: str) -> Workspace:
        item = self.get(workspace_id)
        persona = safe_id(persona_id)
        if persona and persona not in item.agent_ids:
            item.agent_ids.append(persona)
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "workspace.updated",
            {"workspace_id": item.id, "change": "agent_added", "persona_id": persona},
            domain="store",
        )
        return item

    def remove_agent(self, workspace_id: str, persona_id: str) -> Workspace:
        item = self.get(workspace_id)
        persona = safe_id(persona_id)
        item.agent_ids = [value for value in item.agent_ids if value != persona]
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "workspace.updated",
            {"workspace_id": item.id, "change": "agent_removed", "persona_id": persona},
            domain="store",
        )
        return item

    def rename(self, workspace_id: str, name: str) -> Workspace:
        item = self.get(workspace_id)
        item.name = _safe_display_name(name)
        item.slug = _slugify(item.name)
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "workspace.updated",
            {"workspace_id": item.id, "change": "renamed", "name": item.name},
            domain="store",
        )
        return item

    def archive(self, workspace_id: str) -> Workspace:
        item = self.get(workspace_id)
        item.archived = True
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "workspace.archived",
            {"workspace_id": item.id, "name": item.name},
            domain="store",
        )
        return item

    def unarchive(self, workspace_id: str) -> Workspace:
        """Bring an archived workspace back (archive's reverse). An unarchived one is returned as it
        stands: no write, no event."""
        item = self.get(workspace_id)
        if not item.archived:
            return item
        item.archived = False
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "workspace.updated",
            {"workspace_id": item.id, "change": "unarchived", "name": item.name},
            domain="store",
        )
        return item

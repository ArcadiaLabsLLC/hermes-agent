"""``WorkspaceStore`` — create / save / add-remove agent / rename; its active pointer and archive are
``base.ActiveArchiveStore``'s. The delete cascade is ``workspace_manage.remove_workspace``.
"""

from __future__ import annotations

import uuid

from hermes_time import now

from agent_runtime.install_roots import roots
from agent_runtime.store.locations import active_workspace_path, workspace_path, workspaces_dir
from agent_runtime.vocabulary import AlreadyExists
from agent_runtime.store.locks import _file_lock
from agent_runtime.vocabulary import Workspace
from agent_runtime.vocabulary import safe_id
from agent_runtime.store.store_events import emit_store_event
from .base import ActiveArchiveStore, _dedupe_ids, _safe_display_name, _slugify, _write_model, read_model_json

from agent_runtime.store.locks import realm_write_lock

__layer__ = "stores"


class WorkspaceStore(ActiveArchiveStore):
    _kind = "workspace"
    _model = Workspace
    _path = staticmethod(workspace_path)
    _dir = staticmethod(workspaces_dir)
    _active_path = staticmethod(active_workspace_path)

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
        path = workspace_path(item.id)
        if path.exists():
            raise AlreadyExists(item.id)
        _write_model(path, item)
        emit_store_event(
            self.event_log,
            "workspace.created",
            {"workspace_id": item.id, "name": item.name, "realm_id": item.realm_id},
            domain="store",
        )
        return self.get(item.id)

    @realm_write_lock()
    def save(self, item: Workspace, *, emit_event: bool = True) -> Workspace:
        with _file_lock(roots.store_root() / "workspace_write_locks" / f"{roots.safe_path_token(item.id)}.lock", timeout_seconds=2.0):
            return self._save_unlocked(item, emit_event=emit_event)

    def _save_unlocked(self, item: Workspace, *, emit_event: bool = True) -> Workspace:
        """``emit_event=False`` is for named mutators (rename/archive/…) that
        append their own, more specific event — never for skipping emission."""
        item.updated_at = now()
        _write_model(workspace_path(item.id), item)
        if emit_event:
            emit_store_event(
                self.event_log,
                "workspace.updated",
                {"workspace_id": item.id, "change": "saved", "name": item.name},
                domain="store",
            )
        return self.get(item.id)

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
            raw = read_model_json(active_workspace_path())
        except Exception:
            return None
        value = raw.get("intent_issued_at")
        return value if isinstance(value, str) and value.strip() else None

    @realm_write_lock()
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

    @realm_write_lock()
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

    @realm_write_lock()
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

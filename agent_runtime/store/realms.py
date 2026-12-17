"""``RealmStore`` — create / save / archive / bind_server, the agent publish
selection, and set_active.
"""

from __future__ import annotations

import uuid

from hermes_time import now

from agent_runtime.store.locations import active_realm_path, default_realm_path, realm_path, realms_dir
from agent_runtime.vocabulary import AlreadyExists
from agent_runtime.store.events import EventLog
from agent_runtime.vocabulary import (
    Realm,
    validate_agent_publish_mode,
)
from agent_runtime.vocabulary import safe_id
from agent_runtime.store.store_events import emit_store_event
from .base import (
    _list_models,
    _read_model,
    _safe_display_name,
    _slugify,
    _write_model,
    apply_activation,
    read_pointer,
)
from .ledgers import (
    _normalize_agent_selection,
)

from agent_runtime.store.locks import realm_write_lock

__layer__ = "stores"


class RealmStore:
    def __init__(self, event_log: EventLog | None = None):
        self.event_log = event_log or EventLog()

    def create(
        self,
        *,
        name: str,
        server_id: str | None = None,
        realm_id: str | None = None,
        default_workspace_id: str | None = None,
        default_workspace_name: str = "Default",
        default_workspace_version: int = 0,
    ) -> Realm:
        clean_name = _safe_display_name(name)
        if not clean_name:
            raise ValueError("realm name is required")
        ts = now()
        slug = _slugify(clean_name)
        item = Realm(
            id=safe_id(realm_id) or f"realm_{slug}_{uuid.uuid4().hex[:6]}",
            slug=slug,
            name=clean_name,
            server_id=safe_id(server_id),
            default_workspace_id=safe_id(default_workspace_id),
            default_workspace_name=_safe_display_name(default_workspace_name) or "Default",
            default_workspace_version=max(0, int(default_workspace_version)),
            created_at=ts,
            updated_at=ts,
        )
        path = realm_path(item.id)
        if path.exists():
            raise AlreadyExists(item.id)
        _write_model(path, item)
        emit_store_event(
            self.event_log,
            "realm.created",
            {"realm_id": item.id, "name": item.name, "server_id": item.server_id},
            domain="store",
        )
        return self.get(item.id)

    def get(self, realm_id: str) -> Realm:
        return _read_model(Realm, realm_path(realm_id))

    def list_all(self, *, include_archived: bool = False) -> list[Realm]:
        items = _list_models(Realm, realms_dir())
        if not include_archived:
            items = [item for item in items if not item.archived]
        return sorted(items, key=lambda item: (item.name.lower(), item.id))

    @realm_write_lock()
    def save(self, item: Realm, *, emit_event: bool = True) -> Realm:
        """``emit_event=False`` is for callers that append their own, more
        specific event in the same mutation (bind_server, realm adopt)."""
        item.updated_at = now()
        _write_model(realm_path(item.id), item)
        if emit_event:
            emit_store_event(
                self.event_log,
                "realm.updated",
                {"realm_id": item.id, "change": "saved"},
                domain="store",
            )
        return self.get(item.id)

    @realm_write_lock()
    def archive(self, realm_id: str) -> Realm:
        """Recoverably remove a Realm from live selectors and projections."""

        item = self.get(realm_id)
        if item.archived:
            return item
        item.archived = True
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "realm.archived",
            {"realm_id": item.id, "name": item.name},
            domain="store",
        )
        return item

    @realm_write_lock()
    def unarchive(self, realm_id: str) -> Realm:
        """Bring an archived realm back (archive's reverse). A live one is returned as it stands:
        no write, no event."""
        item = self.get(realm_id)
        if not item.archived:
            return item
        item.archived = False
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "realm.updated",
            {"realm_id": item.id, "change": "unarchived"},
            domain="store",
        )
        return item

    @realm_write_lock()
    def bind_server(self, realm_id: str, server_id: str) -> Realm:
        item = self.get(realm_id)
        item.server_id = safe_id(server_id)
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "realm.updated",
            {"realm_id": item.id, "change": "server_bound", "server_id": item.server_id},
            domain="store",
        )
        return item

    @realm_write_lock()
    def set_agent_selection(
        self, realm_id: str, *, mode: str, selection: list[str], dry_run: bool = False
    ) -> Realm:
        """Single write chokepoint for Realm persona-definition selection.

        ``workspace`` keeps the explicit list intact but publishes only the
        definitions required by synced workspace/Office references.
        ``selected`` publishes the explicit set plus those required references.
        Unknown persona ids are preserved and reported by the CLI envelope.
        """
        validate_agent_publish_mode(mode)
        item = self.get(realm_id)
        if mode == "selected":
            item.agent_selection = _normalize_agent_selection(selection)
        item.agent_publish_mode = mode
        if dry_run:
            return item
        item = self.save(item, emit_event=False)
        emit_store_event(
            self.event_log,
            "realm.updated",
            {
                "realm_id": item.id,
                "change": "agent_selection",
                "mode": mode,
                "selection_count": len(item.agent_selection),
            },
            domain="store",
        )
        return item

    def set_active(self, realm_id: str | None, *, issued_at: str | None = None) -> dict:
        value = safe_id(realm_id)
        name = self.get(value).name if value else None
        return apply_activation(
            active_realm_path(),
            "realm_id",
            value,
            issued_at,
            name=name,
            event_type="realm.activated",
            event_log=self.event_log,
        )

    def active_id(self) -> str | None:
        return read_pointer(active_realm_path(), "realm_id")

    def set_default_pointer(self, realm_id: str) -> bool:
        """Write the account's default-realm pointer; False (no write, no event) when it already names
        ``realm_id``. The decision — which realm may be the default, and what the default is while the
        pointer is unset — is ``agent_runtime.realms.membership.default_realm``'s; this is only the file and its event."""
        item = self.get(realm_id)
        if self.default_pointer_id() == item.id:
            return False
        _write_model(default_realm_path(), {"realm_id": item.id, "updated_at": now()})
        emit_store_event(
            self.event_log,
            "realm.updated",
            {"realm_id": item.id, "change": "default_realm_set"},
            domain="store",
        )
        return True

    def default_pointer_id(self) -> str | None:
        """The stored pointer, unresolved: ``None`` until one was set."""
        return read_pointer(default_realm_path(), "realm_id")

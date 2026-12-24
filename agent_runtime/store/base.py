"""The store's floor: the model files (read / write / list — ``_write_model`` is
the ONE model writer), the slug and display-name bounds, the active-pointer
compare-and-set.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, TypeVar

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.vocabulary import NotFound
from agent_runtime.store.events import EventLog
from agent_runtime.store.locations import lock_dir
from agent_runtime.store.locks import _file_lock, realm_write_lock
from agent_runtime.vocabulary import from_jsonable, read_json, safe_id, to_jsonable
from agent_runtime.store.store_events import emit_store_event

__layer__ = "stores"


T = TypeVar("T")


def _safe_display_name(value) -> str:
    return " ".join(str(value or "").split())[:160]


def _slugify(value) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return slug[:80] or "item"


def _dedupe_ids(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        clean = safe_id(value)
        if clean and clean not in result:
            result.append(clean)
    return result


def read_model_json(path: Path) -> dict:
    """``serde.read_json`` with the store's missing-file contract: a model file
    that is not there is :class:`~agent_runtime.vocabulary.errors.NotFound`, the exception
    every store caller already catches."""

    try:
        return read_json(path)
    except FileNotFoundError:
        raise NotFound(str(path)) from None


def read_pointer(path: Path, key: str) -> str | None:
    """One active pointer (``key`` of the pointer file at ``path``), or ``None``
    when the file is missing or unreadable — the read ``active_id()`` performs,
    shared so a store write never has to construct a store to re-read one."""

    try:
        raw = read_model_json(path)
    except Exception:
        return None
    return safe_id(raw.get(key))


def _read_model(cls: type[T], path: Path) -> T:
    record = from_jsonable(cls, read_model_json(path))
    if record is None:
        # MUTATION: answer it and test_a_broken_record's file holding ``null`` fails the whole list.
        raise ValueError(f"{path.name} holds no record")
    return record


def _write_model(path: Path, model) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json_write(path, to_jsonable(model), indent=2, sort_keys=True)


def _parse_intent_basis(value):
    """Parse an ISO-8601 UTC intent basis into a datetime; None when absent or
    unparseable (fail-open — a malformed basis must never block a scope
    switch, it just loses supersede protection for that one write)."""
    if not value:
        return None
    try:
        from datetime import datetime

        text = str(value).strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except Exception:
        return None


#: The three answers of the active-pointer compare-and-set. Plain constants, not
#: an Enum: the words ride the RPC result as ``reason`` and are spelled by
#: ``scope_activation`` and the launcher (fork-hygiene row 2026-09-25).
ACTIVATION_APPLY = "apply"
ACTIVATION_SUPERSEDED = "superseded"
ACTIVATION_DUPLICATE = "duplicate"


def _resolve_activation_write(pointer_path: Path, key: str, value: str | None, issued_at: str | None) -> tuple[str, str | None, str]:
    """Compare-and-set decision for an active-pointer write.

    Mutation intents carry the wall-clock instant the operator issued them
    (``issued_at``). Transport can deliver an intent twice (serve timeout →
    CLI fallback re-runs the same argv) or late (a wedged serve child drains
    an abandoned request minutes later) — the intent's basis, not its arrival
    order, decides who wins. Returns ``(decision, current_value, basis)``:

    - ``apply``      — write the pointer and emit the activation event.
    - ``superseded`` — a strictly newer intent already owns the pointer; do
      not write, do not emit.
    - ``duplicate``  — the exact same intent (same basis, same target) was
      already applied; do not write, do not emit (exact-once event feed).

    A caller with no basis (human at a terminal, legacy callers) is stamped
    ``now()`` so the basis timeline always advances and manual actions win.
    """
    basis = issued_at or now()
    try:
        current = read_model_json(pointer_path)
    except Exception:
        return ACTIVATION_APPLY, None, basis
    current_value = safe_id(current.get(key))
    incoming = _parse_intent_basis(basis)
    stored = _parse_intent_basis(current.get("intent_issued_at"))
    if incoming is None or stored is None:
        return ACTIVATION_APPLY, current_value, basis
    if incoming < stored:
        return ACTIVATION_SUPERSEDED, current_value, basis
    if incoming == stored and value == current_value:
        return ACTIVATION_DUPLICATE, current_value, basis
    return ACTIVATION_APPLY, current_value, basis


def activate_together(targets: list[tuple["ActiveArchiveStore", str | None]], *, issued_at: str | None = None) -> dict:
    """The ONE active-pointer write: each ``(store, item id)`` parked under one intent, all of them or none.

    The first target is what the caller asked for; the others are what it implies. A strictly newer intent on any
    pointer, or the first target already applied by this same intent, refuses the whole: nothing is written or
    emitted, and the answer is the first pointer as it stands. Applied, every pointer is written before the first
    ``<kind>.activated`` event, so whoever an event wakes reads the settled pointers. An item that does not read
    raises before anything is written.
    """

    basis = issued_at or now()
    named = [(store, value := safe_id(item_id), store.get(value).name if value else None) for store, item_id in targets]
    with _file_lock(lock_dir() / "active_scope.lock"):
        answers = [_resolve_activation_write(store._active_path(), f"{store._kind}_id", value, basis)
                   for store, value, _ in named]
        first, value, _ = named[0]
        key = f"{first._kind}_id"
        # MUTATION: look at the first answer alone and test_a_selection_older_than_the_realm's keeps moves the workspace.
        refused = (ACTIVATION_SUPERSEDED if any(answer[0] == ACTIVATION_SUPERSEDED for answer in answers)
                   else answers[0][0] if answers[0][0] != ACTIVATION_APPLY else None)
        if refused is not None:
            return {key: answers[0][1], "applied": False, "reason": refused, f"requested_{key}": value}
        for store, item_id, _ in named:
            _write_model(store._active_path(), {f"{store._kind}_id": item_id, "updated_at": now(), "intent_issued_at": basis})
    for store, item_id, name in named:
        payload = {f"{store._kind}_id": item_id, "name": name} if item_id else {"cleared": True}
        emit_store_event(store.event_log, f"{store._kind}.activated", payload, domain="store")
    return {key: value, "applied": True}


def _list_models(cls: type[T], directory: Path, unreadable: list[str] | None = None) -> list[T]:
    """The directory's records. One that cannot be read raises, or, with *unreadable* given, its file's name goes
    there and the others are answered."""
    if not directory.exists():
        return []
    items: list[T] = []
    for path in directory.glob("*.json"):
        try:
            items.append(_read_model(cls, path))
        except NotFound:
            # Archive moves are evidence-preserving but not invisible to UI polls:
            # a file can disappear after glob() and before read_text().
            continue
        except Exception:
            if unreadable is None:
                raise
            unreadable.append(path.stem)
    return sorted(items, key=lambda item: item.id)


class ActiveArchiveStore:
    """What ``WorkspaceStore`` and ``RealmStore`` share: read and list a record, the active pointer, and
    archive and unarchive. A subclass names its record (``_kind``, ``_model``), where records sit
    (``_path``, ``_dir``) and its active pointer (``_active_path``). Archiving an archived record and
    unarchiving a live one write nothing and emit nothing."""

    _kind: str
    _model: type
    _path: Callable[[str], Path]
    _dir: Callable[[], Path]
    _active_path: Callable[[], Path]

    def __init__(self, event_log: EventLog | None = None):
        self.event_log = event_log or EventLog()

    def get(self, item_id: str):
        return _read_model(self._model, self._path(item_id))

    def list_all(self, *, include_archived: bool = False) -> list:
        items = _list_models(self._model, self._dir())
        if not include_archived:
            items = [item for item in items if not item.archived]
        return sorted(items, key=lambda item: (item.name.lower(), item.id))

    def scan_all(self) -> tuple[list, list[str]]:
        """Every record that can be read (archived too), and the file names of those that cannot."""
        unreadable: list[str] = []
        return _list_models(self._model, self._dir(), unreadable), unreadable

    def set_active(self, item_id: str | None, *, issued_at: str | None = None) -> dict:
        return activate_together([(self, item_id)], issued_at=issued_at)

    def active_id(self) -> str | None:
        return read_pointer(self._active_path(), f"{self._kind}_id")

    @realm_write_lock()
    def archive(self, item_id: str):
        return self._set_archived(item_id, True, f"{self._kind}.archived", {})

    @realm_write_lock()
    def unarchive(self, item_id: str):
        return self._set_archived(item_id, False, f"{self._kind}.updated", {"change": "unarchived"})

    def _set_archived(self, item_id: str, archived: bool, event_type: str, payload: dict):
        item = self.get(item_id)
        if item.archived == archived:
            return item
        item.archived = archived
        item = self.save(item, emit_event=False)
        emit_store_event(self.event_log, event_type, {f"{self._kind}_id": item.id, **payload, "name": item.name},
                         domain="store")
        return item

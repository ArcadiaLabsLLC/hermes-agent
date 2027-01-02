"""Puts a fork function in place of a named upstream one, before any other module can copy the old one. Stdlib only.

A row names a module and what to do to it. :func:`on_import` does it as that module's import ends, before the import
statement returns. Upstream's bytes stay as they are, and a row whose function upstream dropped raises
:class:`RebindStale` where the module is imported.

Used by the phone's stand-ins (``agent_runtime/phone/spawn_stand_ins.py``) and by ``hermes_cli/fork_install/shipped_plugins.py``, which a process
reaches before its dependencies do: nothing here needs one.
"""

from __future__ import annotations

import importlib
import importlib.abc
import logging
import sys
import threading
import types
from collections.abc import Callable, Hashable
from typing import Any

__layer__ = "models"
__all__ = ["RebindStale", "forget_rebind", "function_in", "on_import", "or_leave", "owner_in", "when_whole"]

Rebind = Callable[[types.ModuleType], None]


class RebindStale(LookupError):
    """A row names a function its module does not have (upstream renamed or moved it)."""


def function_in(module: types.ModuleType, qualname: str) -> tuple[Any, str, types.FunctionType, type | None]:
    """``(owner, name, function, wrapper)`` of ``func`` or ``Class.method``; *wrapper* is ``staticmethod``,
    ``classmethod`` or None."""

    owner, name = owner_in(module, qualname)
    raw = vars(owner).get(name)
    wrapper = type(raw) if isinstance(raw, (staticmethod, classmethod)) else None
    function = raw.__func__ if wrapper else raw
    if not isinstance(function, types.FunctionType):
        raise RebindStale(f"{module.__name__}.{qualname}: {module.__name__} defines no function {qualname!r}")
    return owner, name, function, wrapper


def owner_in(module: types.ModuleType, qualname: str) -> tuple[Any, str]:
    """The module or class that holds *qualname*, and its last name."""

    *owners, name = qualname.split(".")
    owner: Any = module
    for part in owners:
        owner = getattr(owner, part, None)
        if not isinstance(owner, type):
            raise RebindStale(f"{module.__name__}.{qualname}: {part!r} is not a class in {module.__name__}")
    return owner, name


class _RebindingLoader(importlib.abc.Loader):
    """The module's own loader, then the rows for it."""

    def __init__(self, loader: importlib.abc.Loader, rows: tuple[Rebind, ...]) -> None:
        self._loader, self._rows = loader, rows

    def create_module(self, spec):
        return self._loader.create_module(spec)

    def exec_module(self, module) -> None:
        self._loader.exec_module(module)
        for rebind in self._rows:
            rebind(module)

    def __getattr__(self, name: str):  # get_source, is_package, get_resource_reader, …
        return getattr(self._loader, name)


class _RebindOnImport(importlib.abc.MetaPathFinder):
    def __init__(self) -> None:
        self.rows: dict[str, dict[Hashable, Rebind]] = {}

    def find_spec(self, name, path=None, target=None):
        rows = self.rows.get(name)
        if rows is None:
            return None
        # Only the finders behind this one: two of these hooks (this module loaded twice) would ask each other for ever.
        path_now = list(sys.meta_path)
        for finder in path_now[path_now.index(self) + 1:] if self in path_now else path_now:
            if not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is not None:
                if spec.loader is not None and hasattr(spec.loader, "exec_module"):
                    spec.loader = _RebindingLoader(spec.loader, tuple(rows.values()))
                return spec
        return None


_LOCK = threading.RLock()


def _installed_finder() -> _RebindOnImport | None:
    """The one hook this process carries, read off ``sys.meta_path`` itself: the import system holds the
    state (which rows rebind on import), so no module global shadows it and a removed hook is simply gone."""
    return next((finder for finder in sys.meta_path if isinstance(finder, _RebindOnImport)), None)


def on_import(module: str, key: Hashable, rebind: Rebind) -> None:
    """Call *rebind* with *module* each time it is imported from now on. One row per *key*: a later one replaces it.
    A module that is loaded already is the caller's to rebind."""

    with _LOCK:
        finder = _installed_finder()
        if finder is None:
            sys.meta_path.insert(0, finder := _RebindOnImport())
        finder.rows[module] = {**finder.rows.get(module, {}), key: rebind}


def when_whole(module: str, key: Hashable, change: Rebind, *, wait: bool = False) -> None:
    """*change* the module once its import has ended: now, or then. It must bear being called twice.

    Another thread may be importing it at this moment. Then it is loaded in part, and what is read from it may not be
    there yet. *wait*: return only when that import has ended and the change is made, for a rule that protects somebody;
    only where the module's own import never waits for the caller."""

    on_import(module, key, change)
    if wait:
        # MUTATION: leave it out and test_the_approval_rules_are_hung_before_anyone_can_ask finds steps that are not ours.
        importlib._bootstrap._lock_unlock_module(module)  # what the import statement itself waits with
    # An import holds its module's lock from before it looks for rows until the module is whole. Looked at in this order,
    # a free lock and no module mean that the import is still to begin, and will find the row.
    # MUTATION: answer False and test_a_module_loaded_at_the_same_moment_is_changed_too reddens.
    under_way = _import_under_way(module)
    loaded = sys.modules.get(module)
    # MUTATION: change it at once and test_a_module_another_thread_still_imports_is_changed_when_whole reddens.
    if loaded is not None and not getattr(getattr(loaded, "__spec__", None), "_initializing", False):
        change(loaded)
    elif loaded is not None or under_way:
        # The import statement waits for the other thread's to end. Not here: that one may be waiting for this one.
        threading.Thread(target=_change_once_over, args=(module, change), name=f"when-whole-{key}", daemon=True).start()


def or_leave(change: Rebind) -> Rebind:
    """*change* for :func:`when_whole` where it only saves time or memory: a name of the original that is gone leaves the
    original's way, and the log says so. Otherwise the error ends the import of that module, or our plugin's
    registration, and Hermes does not serve. Never around a rule that protects somebody. *change* reads before it sets."""

    def change_or_leave(module: types.ModuleType) -> None:
        try:
            change(module)
        except (AttributeError, LookupError) as gone:
            # MUTATION: raise it and test_hermes_starts_without_a_name_we_change raises.
            logging.getLogger(__name__).warning("%s goes the original's way, %s does not fit it any more: %s",
                                                module.__name__, change.__name__, gone)

    return change_or_leave


def _import_under_way(module: str) -> bool:
    """Whether a thread holds *module*'s import lock. A module nobody imports has none."""

    held = importlib._bootstrap._module_locks.get(module)
    lock = held() if held is not None else None
    return lock is not None and lock.owner is not None


def _change_once_over(module: str, change: Rebind) -> None:
    importlib._bootstrap._lock_unlock_module(module)
    if (loaded := sys.modules.get(module)) is not None:  # an import that failed leaves none; the next one finds the row
        change(loaded)


def forget_rebind(module: str, key: Hashable) -> None:
    """Undo :func:`on_import` (tests)."""

    with _LOCK:
        finder = _installed_finder()
        if finder is None or key not in finder.rows.get(module, {}):
            return
        kept = {name: rebind for name, rebind in finder.rows[module].items() if name != key}
        if kept:
            finder.rows[module] = kept
        else:
            del finder.rows[module]
        if not finder.rows:
            sys.meta_path.remove(finder)

"""Which plugins a program of Eternia's loads: each once for each agent, and a provider's when somebody asks for one.

Owner rulings 2026-11-22/23: "it should load only the plugins it uses", "load each plugin once", and on the upstream
footprint: "its fine as long as its a thin entry into upstream code". The thin entries are
``hermes_cli.plugins.set_plugin_load_filter`` and ``PluginManager.load_admitted``; every decision about WHICH lives here.

A plugin is held back only when its record PROVES that it brings nothing but providers (an image, video or speech
service, a web search, a browser, delegation), or that it signs people in to upstream's web dashboard. Anything else
stays loaded: a tool, a hook, middleware, a secret source, a messaging platform, any state not named here, a plugin
that registered nothing where it was recorded. So no list of tools ever lacks one for it.

What is held back comes when it is asked for, in the asking agent's home alone:

- whoever reads a kind of provider, in a turn or outside one, gets all of that kind loaded first
  (:func:`_load_what_is_asked_for`);
- the web dashboard, mounted when a web request asks for it, is not there before all that signs people in to it is
  (:func:`_load_the_dashboards_sign_ins`).

What a plugin brings is read off what it REGISTERS, never off its manifest's names. Each says it itself, once: the
program that first loads it writes down every ``PluginContext.register_*`` call and every other piece of manager state
the load grew, with a mark of the plugin's files. One that nobody has written down, or whose files changed, is loaded
and recorded. Hermes's own plugins are kept once for all agents (``<root>/state/plugin_uses.json``), a person's own in
the home they lie in.
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import function_in, register_process_state, when_whole

__layer__ = "stores"

logger = logging.getLogger(__name__)

#: 4: a tool is one registration among the others, and its name is not kept.
PLUGIN_USES_SCHEMA_VERSION = 4

#: The record, under the home it is of.
RECORD_PARTS = ("state", "plugin_uses.json")

#: A registration that brings a provider, and the label of the registry it goes to.
PROVIDER_KINDS = {"register_image_gen_provider": "Image gen", "register_video_gen_provider": "Video gen",
                  "register_web_search_provider": "Web", "register_browser_provider": "Browser",
                  "register_browser_page_backend": "Browser page backend", "register_tts_provider": "TTS",
                  "register_delegation_provider": "Delegation"}
#: Plugins of these folders sign people in to upstream's web dashboard.
DASHBOARD_ONLY = "dashboard_auth/"
#: Manager state a load grows as bookkeeping for a registration recorded by name above.
BOOKKEEPING_STATE = frozenset(
    {"_ownership_ledger", "_registration_order", "_plugin_tool_names", "_plugin_platform_names"}
)

RECEIPT = "plugin_uses op=%s home=%s loaded=%d pid=%d"
RECORDED_RECEIPT = "plugin_uses op=recorded plugin=%s registers=%d pid=%d"

_lock = threading.RLock()
_state: dict[str, Any] = {
    "enabled": False,
    "dashboard": False,  # upstream's web dashboard is loaded here
    "untrace": None,  # restores the live recording's patches
}
#: home -> the kinds of provider asked for in it.
_asked: dict[str, set[str]] = {}
#: (home, kind) whose held plugins are loaded.
_brought: set[tuple[str, str]] = set()
#: a plugin's folder, name and version -> the mark of its files, taken once per process.
_marks: dict[tuple[str | None, str, str], str] = {}
#: home -> its record, read once per process.
_records: dict[str, dict[str, dict[str, Any]]] = {}
#: home -> {plugin key: its row} for the plugins this home's discoveries held back.
_held: dict[str, dict[str, dict[str, Any] | None]] = {}
#: plugin key -> registrations of a load in progress.
_loading: dict[str, set[str]] = {}


def _reset() -> None:
    with _lock:
        untrace = _state["untrace"]
        _state.update(enabled=False, dashboard=False, untrace=None)
        for kept in (_asked, _brought, _records, _marks, _held, _loading):
            kept.clear()
    if untrace is not None:
        untrace()
    plugins = sys.modules.get("hermes_cli.plugins")
    if plugins is not None:
        plugins.set_plugin_load_filter(None)


register_process_state(__name__, _reset, holds=("_state", "_asked", "_brought", "_records", "_marks", "_held", "_loading"))


# ── recording ────────────────────────────────────────────────────────────────


def _manager_state_sizes(manager: Any) -> dict[str, int]:
    return {
        name: len(value)
        for name, value in vars(manager).items()
        if isinstance(value, (dict, list, set)) and name != "_plugins"
    }


def _trace_registrations(
    on_register: Callable[[str, str], None],
    on_load: Callable[[Any, Any, set[str]], None],
) -> Callable[[], None]:
    """Report every ``register_*`` call and every plugin load; returns the undo.

    ``on_register(plugin key, method name)`` runs before the call;
    ``on_load(manager, manifest, grown state names)`` after each load.
    """

    from contextlib import contextmanager

    from hermes_cli import plugins as plugin_mod
    from hermes_cli.plugins_context import PluginContext

    originals: dict[str, Any] = {}
    for name in dir(PluginContext):
        method = getattr(PluginContext, name)
        if not name.startswith("register_") or not callable(method):
            continue
        originals[name] = method

        def traced(self, *args, _name=name, _method=method, **kwargs):
            on_register(self.plugin_id, _name)
            return _method(self, *args, **kwargs)

        setattr(PluginContext, name, traced)
    @contextmanager
    def observe(manager, manifest):
        before = _manager_state_sizes(manager)
        yield
        after = _manager_state_sizes(manager)
        on_load(manager, manifest, {name for name in after if after[name] != before.get(name)} - BOOKKEEPING_STATE)

    plugin_mod.set_plugin_load_observer(observe)

    def untrace() -> None:
        plugin_mod.set_plugin_load_observer(None)
        for name, method in originals.items():
            setattr(PluginContext, name, method)

    return untrace


# ── the record ───────────────────────────────────────────────────────────────


def _home_key(home: Path | str) -> str:
    return str(Path(home).resolve())


def record_path(home: Path | str) -> Path:
    return Path(home).joinpath(*RECORD_PARTS)


def _record_home(manifest: Any, home: Path | str) -> Path:
    from hermes_constants import get_default_hermes_root

    return get_default_hermes_root(home=Path(home)) if getattr(manifest, "source", "") == "bundled" else Path(home)


def _files_mark(manifest: Any) -> str:
    """Of what the plugin's code and manifest say, so an update that leaves a plugin as it is leaves its record too."""

    path = getattr(manifest, "path", None)
    of = (path, getattr(manifest, "name", ""), str(getattr(manifest, "version", "")))
    with _lock:
        if of in _marks:
            return _marks[of]
    mark = hashlib.sha256(of[2].encode())
    for at, folders, names in os.walk(path) if path else ():
        folders[:] = sorted(name for name in folders if name != "__pycache__")
        for name in sorted(names):
            if name.endswith((".py", ".yaml", ".yml")):
                # MUTATION: leave the files out and test_a_plugin_is_recorded_on_first_load_then_held holds an edited one.
                mark.update(name.encode() + b"\0" + Path(at, name).read_bytes())
    with _lock:
        return _marks.setdefault(of, mark.hexdigest()[:16])


def _record(home: Path) -> dict[str, dict[str, Any]]:
    key = _home_key(home)
    with _lock:
        if key in _records:
            return _records[key]
    rows = _read_rows(record_path(home))
    with _lock:
        return _records.setdefault(key, rows)


def _read_rows(path: Path) -> dict[str, dict[str, Any]]:
    """The rows of a record; an older record's are no rows, so its plugins are recorded anew."""

    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        # MUTATION: take any version and test_an_older_record_holds_nothing_back loses a plugin's tool.
        plugins = record.get("plugins") if record.get("schema_version") == PLUGIN_USES_SCHEMA_VERSION else None
    except (OSError, ValueError, AttributeError):
        return {}
    return {
        str(key): row for key, row in (plugins if isinstance(plugins, dict) else {}).items()
        if isinstance(row, dict) and isinstance(row.get("of"), str) and isinstance(row.get("registers"), list)
    }


def _write_row(key: str, manifest: Any, home: Path | str, registers: set[str]) -> None:
    from agent_runtime.vocabulary import write_json_atomic

    try:
        entry = {"of": _files_mark(manifest), "registers": sorted(registers)}
    except OSError:  # its files are being replaced: recorded by the next start
        return
    of = _record_home(manifest, home)
    path = record_path(of)
    with _lock:
        if _record(of).get(key) == entry:
            return
        _record(of)[key] = entry
        # merge onto the file: another selecting process may have recorded meanwhile
        merged = {**_read_rows(path), key: entry}
        try:
            write_json_atomic(path, {"schema_version": PLUGIN_USES_SCHEMA_VERSION, "plugins": dict(sorted(merged.items()))})
        except OSError:
            logger.debug("what plugin %s registers was not written down", key, exc_info=True)
            return
    logger.info(RECORDED_RECEIPT, key, len(registers), os.getpid())


def _row_of(key: str, manifest: Any, home: Path | str) -> dict | None:
    """What the plugin registers; None where nobody wrote it down since its files last changed."""

    row = _record(_record_home(manifest, home)).get(key)
    try:
        return row if row is not None and row["of"] == _files_mark(manifest) else None
    except OSError:
        return None


def _needed(key: str, row: dict | None, kinds: set[str]) -> bool:
    if row is None:
        return True  # not written down: loaded, and recorded as it loads
    if key.startswith(DASHBOARD_ONLY):
        return _state["dashboard"]
    # MUTATION: treat an unnamed registration as droppable and test_only_providers_wait reddens.
    return not row["registers"] or any(PROVIDER_KINDS.get(name, name) in kinds or name not in PROVIDER_KINDS
                                       for name in row["registers"])


# ── the live recording ───────────────────────────────────────────────────────


def _live_register(key: str, name: str) -> None:
    with _lock:
        _loading.setdefault(key, set()).add(name)


def _live_load(manager: Any, manifest: Any, grew: set[str]) -> None:
    from hermes_cli.plugins_discovery import manifest_key

    key = manifest_key(manifest)
    with _lock:
        registers = _loading.pop(key, set())
    home = getattr(manager, "home_path", None)
    if home is not None:
        # MUTATION: drop this write and test_a_plugin_is_recorded_on_first_load_then_held loads it again.
        _write_row(key, manifest, home, registers | {f"state:{name}" for name in grew})


def _start_live_recording() -> None:
    with _lock:
        if _state["untrace"] is not None:
            return
        _state["untrace"] = _trace_registrations(_live_register, _live_load)


# ── the filter ───────────────────────────────────────────────────────────────


def _admits(manifest: Any) -> bool:
    from hermes_cli.plugins_discovery import manifest_key
    from hermes_constants import get_hermes_home

    home, key = get_hermes_home(), manifest_key(manifest)  # the manager's own home: discovery runs inside its home scope
    row, at = _row_of(key, manifest, home), _home_key(home)
    with _lock:
        # MUTATION: take every home's and test_what_one_agent_uses_loads_nothing_for_another loads it for both.
        if _needed(key, row, _asked.get(at, set())):
            return True
        _held.setdefault(at, {})[key] = row
    return False


def enable_selective_load() -> None:
    """Hold back what nobody has asked for, in THIS process: called before anything discovers."""

    from hermes_cli import plugins as plugin_mod

    _state["enabled"] = True
    _start_live_recording()
    plugin_mod.set_plugin_load_filter(_admits)
    when_whole("agent.provider_registry", "held-providers", _load_what_is_asked_for)
    when_whole("hermes_cli.web_server", "its-sign-ins", _load_the_dashboards_sign_ins)


def _load_what_is_asked_for(registries: Any) -> None:
    """Whoever reads a kind of provider finds all of it."""

    for name in ("merged", "get_provider", "registry_generation"):
        owner, last, read, _wrapper = function_in(registries, f"ProviderRegistry.{name}")
        if hasattr(read, "__wrapped__"):
            continue

        @functools.wraps(read)
        def whole(self, *args, _read=read, **kwargs):
            # MUTATION: leave it out and test_whoever_asks_for_a_provider_finds_all_of_its_kind finds none.
            if _state["enabled"] and self.label in _KINDS:
                _bring(self.label)
            return _read(self, *args, **kwargs)

        setattr(owner, last, whole)
    for module in [module for name, module in sys.modules.items() if name.endswith("_registry")]:
        for name, kept in list(vars(module).items()):  # a registry's module took its reads when it was imported
            if isinstance(getattr(kept, "__self__", None), registries.ProviderRegistry):
                setattr(module, name, getattr(kept.__self__, kept.__name__))


_KINDS = frozenset(PROVIDER_KINDS.values())


def _bring(kind: str) -> None:
    """Load what the active home holds back of *kind*."""

    from hermes_cli.plugins_loader import in_plugin_load_worker
    from hermes_constants import get_hermes_home

    home = _home_key(get_hermes_home())
    if (home, kind) in _brought or in_plugin_load_worker():  # a plugin that asks as it loads: its loader holds the lock
        return
    with _lock:
        _asked.setdefault(home, set()).add(kind)
    _load_what_is_needed_now()
    _brought.add((home, kind))


def _load_what_is_needed_now() -> None:
    """Load the plugins the active home held back and needs by now, beside the ones it has."""

    from hermes_cli import plugins as plugin_mod
    from hermes_constants import get_hermes_home

    home, manager = _home_key(get_hermes_home()), plugin_mod.get_plugin_manager()
    # MUTATION: take no lock and test_two_chats_of_one_agent_at_once_both_get_its_providers has one that is short of some.
    with manager._discovery_lock:
        with _lock:
            held = _held.get(home, {})
            needed = [key for key, row in held.items() if _needed(key, row, _asked.get(home, set()))]
            if not needed:
                return
            del _held[home]  # the load below gates every held plugin again
        manager.load_admitted()
    logger.info(RECEIPT, "load", Path(home).name, len(needed), os.getpid())


def _load_the_dashboards_sign_ins(_web_server: Any) -> None:
    """Before whoever imports the dashboard gets it, in every home as a start that holds nothing back does. What fails
    here fails that import, and the gateway answers that it has no dashboard."""

    from contextvars import Context

    from hermes_cli.plugins import discover_plugins
    from hermes_constants import get_process_hermes_home, set_hermes_home_override

    def load(home: str) -> None:
        set_hermes_home_override(home)
        discover_plugins()
        _load_what_is_needed_now()

    if not _state["enabled"]:
        return
    with _lock:
        _state["dashboard"] = True
        homes = [*_held]
    # MUTATION: load none and test_the_dashboard_is_not_there_before_its_sign_ins finds it without one.
    for home in dict.fromkeys([*homes, _home_key(get_process_hermes_home())]):
        Context().run(load, home)

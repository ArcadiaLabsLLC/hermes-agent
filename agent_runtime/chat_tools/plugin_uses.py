"""Which plugins a readied agent uses, so a process loads only those, each once.

Owner rulings 2026-11-22/23: "it should load only the plugins it uses", "load
each plugin once, and only the ones the readied agent uses", and on the upstream
footprint: "its fine as long as its a thin entry into upstream code". The thin
entries are ``hermes_cli.plugins.set_plugin_load_filter`` and
``PluginManager.load_admitted``; every decision about WHICH plugins lives here.

What a plugin uses is read off what it REGISTERS, never off its manifest's
names: ``eternia-harness`` registers ``skill_search`` into the builtin ``skills``
toolset, which no manifest field says. So each plugin says it itself, once: the selecting process that
first loads it writes down what it registered (:func:`_trace_registrations`: each ``PluginContext.register_*``
call, a tool by name under its toolset, and every other piece of manager state the load grew), with a mark of
the plugin's files. The next start reads that and holds the plugin back. A plugin nobody has written down, or
whose files changed, is loaded and recorded, so what an agent can do is answered in full from the first start
on; only that start holds more in memory. Hermes's own plugins are kept once for all agents
(``<root>/state/plugin_uses.json``), a person's own in the home they lie in.

A plugin is held back only when its record PROVES nothing readied needs it:
everything it registers is a tool in a toolset no readied agent uses, a provider
for such a toolset (an image or video backend, a web search or browser backend,
TTS, delegation), or it signs people in to upstream's web dashboard, which a serve
is not. Anything else — a hook, middleware, provider access, a secret
source, skills, a messaging platform, any state not named here, or a plugin that
registered nothing where it was recorded — is admitted.

A question about NAMES (which tools a toolset holds, which toolset a tool is in) is
answered for a held plugin by its record (:func:`held_tools`), so it loads nothing.

The serve selects (:func:`enable_selective_load`, from its production wiring). The
toolsets widen where tools are really used — every tool-definition list
(``agent_runtime.chat_tools.tool_defs_observability``), a character's picture — and a widening loads
only the plugins it newly admits (``load_admitted``), never re-loading the rest.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import weakref
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

logger = logging.getLogger(__name__)

PLUGIN_USES_SCHEMA_VERSION = 3
#: The record, under the home it is of.
RECORD_PARTS = ("state", "plugin_uses.json")

#: A provider registration and the toolsets whose tools reach it.
PROVIDER_TOOLSETS: dict[str, frozenset[str]] = {
    "register_image_gen_provider": frozenset({"image_gen"}),
    "register_video_gen_provider": frozenset({"video_gen", "video"}),
    "register_web_search_provider": frozenset({"web"}),
    "register_browser_provider": frozenset({"browser", "browser-cdp", "browser-use"}),
    "register_browser_page_backend": frozenset({"browser", "browser-cdp", "browser-use"}),
    "register_tts_provider": frozenset({"tts"}),
    "register_delegation_provider": frozenset({"delegation"}),
}
#: Plugins of these folders sign people in to upstream's web dashboard; the process that serves it selects nothing.
DASHBOARD_ONLY = "dashboard_auth/"
#: Toolset names that resolve to every toolset (``toolsets.resolve_toolset``).
EVERY_TOOLSET = frozenset({"all", "*"})
#: Manager state a load grows as bookkeeping for a registration recorded by name above.
BOOKKEEPING_STATE = frozenset(
    {"_ownership_ledger", "_registration_order", "_plugin_tool_names", "_plugin_platform_names"}
)

RECEIPT = "plugin_uses op=%s admitted=%d held=%d toolsets=%d pid=%d"
RECORDED_RECEIPT = "plugin_uses op=recorded plugin=%s tools=%d registers=%d pid=%d"

_lock = threading.RLock()
_state: dict[str, Any] = {
    "enabled": False,
    "toolsets": None,  # frozenset once installed
    "all": False,  # a caller asked for every toolset
    "generation": 0,  # bumped on every widening
    "untrace": None,  # restores the live recording's patches
}
#: manager -> the generation it last loaded under.
_synced: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
#: a plugin's folder, name and version -> the mark of its files, taken once per process.
_marks: dict[tuple[str | None, str, str], str] = {}
#: home -> its record, read once per process.
_records: dict[str, dict[str, dict[str, Any]]] = {}
#: home -> {plugin key: (its row, its manifest)} for the plugins this home's discoveries held back.
_held: dict[str, dict[str, tuple[dict[str, Any], Any]]] = {}
#: home -> what :func:`held_tools` answers, until that home's ``_held`` changes.
_held_tools: dict[str, dict[str, str]] = {}
#: plugin key -> registrations not written down yet: of a load in progress, or of a platform that registered unloaded.
_loading: dict[str, dict[str, Any]] = {}


def _reset() -> None:
    import sys

    with _lock:
        untrace = _state["untrace"]
        _state.update(enabled=False, toolsets=None, all=False, generation=0, untrace=None)
        _synced.clear()
        _records.clear()
        _marks.clear()
        _held.clear()
        _held_tools.clear()
        _loading.clear()
    if untrace is not None:
        untrace()
    plugins = sys.modules.get("hermes_cli.plugins")
    if plugins is not None:
        plugins.set_plugin_load_filter(None)


register_process_state(__name__, _reset, holds=("_state", "_synced", "_records", "_marks", "_held", "_held_tools", "_loading"))


# ── recording ────────────────────────────────────────────────────────────────


def _manager_state_sizes(manager: Any) -> dict[str, int]:
    return {
        name: len(value)
        for name, value in vars(manager).items()
        if isinstance(value, (dict, list, set)) and name != "_plugins"
    }


def _trace_registrations(
    on_register: Callable[[str, str, tuple, dict], None],
    on_load: Callable[[Any, Any, set[str]], None],
) -> Callable[[], None]:
    """Report every ``register_*`` call and every plugin load; returns the undo.

    ``on_register(plugin key, method name, args, kwargs)`` runs before the call;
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
            on_register(self.plugin_id, _name, args, kwargs)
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


def _note_registration(row: dict[str, Any], name: str, args: tuple, kwargs: dict) -> None:
    if name == "register_tool":
        tool, toolset = (*args, None, None)[:2]
        row["tools"].setdefault(str(kwargs.get("toolset", toolset)), set()).add(str(kwargs.get("name", tool)))
    else:
        row["registers"].add(name)


def _blank() -> dict[str, Any]:
    return {"tools": {}, "registers": set()}


def _written(row: dict[str, Any]) -> dict[str, Any]:
    """A row as the record keeps it, beside its mark: ``{"tools": {toolset: [tool, ...]}, "registers": [...]}``."""

    return {"tools": {toolset: sorted(names) for toolset, names in sorted(row["tools"].items())},
            "registers": sorted(row["registers"])}


def _read_rows(path: Path) -> dict[str, dict[str, Any]]:
    """The rows of a record; an older record's are no rows, so its plugins are recorded anew."""

    try:
        plugins = json.loads(path.read_text(encoding="utf-8")).get("plugins")
    except (OSError, ValueError, AttributeError):
        return {}
    return {
        str(key): row for key, row in (plugins if isinstance(plugins, dict) else {}).items()
        if isinstance(row, dict) and isinstance(row.get("of"), str) and isinstance(row.get("tools"), dict) and isinstance(row.get("registers"), list)
    }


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


def _write_row(key: str, manifest: Any, home: Path | str, row: dict[str, Any]) -> None:
    from agent_runtime.vocabulary import write_json_atomic

    try:
        entry = {"of": _files_mark(manifest), **_written(row)}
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
    logger.info(RECORDED_RECEIPT, key, sum(map(len, entry["tools"].values())), len(entry["registers"]), os.getpid())


def _row_of(key: str, manifest: Any, home: Path | str) -> dict | None:
    """What the plugin registers; None where nobody wrote it down since its files last changed."""

    row = _record(_record_home(manifest, home)).get(key)
    try:
        return row if row is not None and row["of"] == _files_mark(manifest) else None
    except OSError:
        return None


def _row_needed(row: dict | None, toolsets: frozenset[str]) -> bool:
    if row is None:
        return True  # not written down: loaded, and recorded as it loads
    registers = set(row["registers"])
    if not registers and not row["tools"]:
        return True  # registered nothing where it was recorded: may register here
    if set(row["tools"]) & toolsets:
        return True
    for name in registers:
        reaches = PROVIDER_TOOLSETS.get(name)
        # MUTATION: treat an unnamed registration as droppable and
        # test_plugin_uses' "a plugin that registers anything else is admitted" reddens.
        if reaches is None or reaches & toolsets:
            return True
    return False


def _needed(key: str, row: dict | None, toolsets: frozenset[str]) -> bool:
    return not (row is not None and key.startswith(DASHBOARD_ONLY)) and _row_needed(row, toolsets)


# ── the live recording ───────────────────────────────────────────────────────


def _live_register(key: str, name: str, args: tuple, kwargs: dict) -> None:
    with _lock:
        _note_registration(_loading.setdefault(key, _blank()), name, args, kwargs)


def _live_load(manager: Any, manifest: Any, grew: set[str]) -> None:
    from hermes_cli.plugins_discovery import manifest_key

    key = manifest_key(manifest)
    with _lock:
        row = _loading.pop(key, None) or _blank()
    row["registers"].update(f"state:{name}" for name in grew)
    home = getattr(manager, "home_path", None)
    if home is not None:
        # MUTATION: drop this write and test_a_plugin_is_recorded_on_first_load_then_held loads it again.
        _write_row(key, manifest, home, row)


def record_unloaded_platforms() -> None:
    """Write down the platforms that registered their tools in the active home's discovery without being loaded."""

    from hermes_cli import plugins as plugin_mod
    from hermes_constants import get_hermes_home

    if not _loading:
        return
    manager = plugin_mod.get_plugin_manager()
    for key in list(_loading):
        plugin = manager._plugins.get(key)
        if plugin is not None and plugin.deferred:
            with _lock:
                row = _loading.pop(key, None)
            if row is not None:
                _write_row(key, plugin.manifest, getattr(manager, "home_path", None) or get_hermes_home(), row)


def _start_live_recording() -> None:
    with _lock:
        if _state["untrace"] is not None:
            return
        _state["untrace"] = _trace_registrations(_live_register, _live_load)


# ── the filter ───────────────────────────────────────────────────────────────


def member_toolsets(names: Iterable[str]) -> frozenset[str]:
    """``names`` with every toolset they include, recursively (a composite and its members)."""

    from tools.toolsets import TOOLSETS

    out: set[str] = set()
    stack = [str(name) for name in names if name]
    while stack:
        name = stack.pop()
        if name in out:
            continue
        out.add(name)
        stack.extend(str(member) for member in (TOOLSETS.get(name) or {}).get("includes", ()) or ())
    return frozenset(out)


def _admits(manifest: Any) -> bool:
    from hermes_cli.plugins_discovery import manifest_key
    from hermes_constants import get_hermes_home

    with _lock:
        if _state["all"]:
            return True
        toolsets = _state["toolsets"] or frozenset()
    home, key = get_hermes_home(), manifest_key(manifest)  # the manager's own home: discovery runs inside its home scope
    row = _row_of(key, manifest, home)
    if _needed(key, row, toolsets):
        return True
    with _lock:
        _held.setdefault(_home_key(home), {})[key] = (row, manifest)
        _held_tools.pop(_home_key(home), None)
    return False


def _log_receipt(op: str) -> None:
    from hermes_constants import get_default_hermes_root, get_hermes_home

    with _lock:
        toolsets, every = _state["toolsets"] or frozenset(), _state["all"]
    home = get_hermes_home()
    rows = {**_record(Path(home)), **_record(get_default_hermes_root(home=home))}
    held = 0 if every else sum(1 for key, row in rows.items() if not _needed(key, row, toolsets))
    logger.info(RECEIPT, op, len(rows) - held, held, len(toolsets), os.getpid())


def enable_selective_load() -> None:
    """Hold back plugins nothing readied uses, in THIS process: called before anything
    discovers, with no toolsets admitted."""

    from hermes_cli import plugins as plugin_mod

    with _lock:
        _state["enabled"] = True
        install = _state["toolsets"] is None
        if install:
            _state["toolsets"] = frozenset()
            _state["generation"] += 1
    _start_live_recording()
    if install:
        plugin_mod.set_plugin_load_filter(_admits)
        _log_receipt("install")


def _sync_active_manager() -> None:
    """Load into the active home's manager what the filter admits now and it has not loaded."""

    from hermes_cli import plugins as plugin_mod
    from hermes_constants import get_hermes_home

    manager = plugin_mod.get_plugin_manager()
    home = _home_key(getattr(manager, "home_path", None) or get_hermes_home())
    with _lock:
        generation, every = _state["generation"], _state["all"]
        toolsets = _state["toolsets"] or frozenset()
        if _synced.get(manager) == generation:
            return
        _synced[manager] = generation
        held = _held.get(home, {})
        # Only a plugin this home's discovery held can be newly admitted: no
        # rescan when the widening reaches none of them.
        if not any(every or _needed(key, row, toolsets) for key, (row, _manifest) in held.items()):
            return
        _held.pop(home, None)  # the load below gates every held plugin again
        _held_tools.pop(home, None)
    if getattr(manager, "_discovered", False):
        # MUTATION: skip this load and test_plugin_uses' "a newly needed plugin
        # is loaded once, beside the ones already loaded" reddens.
        manager.load_admitted()


def admit_for_toolsets(toolsets: Iterable[str] | None) -> None:
    """Admit the plugins agents with ``toolsets`` use (``None``: every toolset), and load them.

    A no-op outside a process that called :func:`enable_selective_load`.
    """

    from hermes_cli import plugins as plugin_mod

    with _lock:
        if not _state["enabled"]:
            return
    wanted = None if toolsets is None else member_toolsets(toolsets)
    if wanted is not None and wanted & EVERY_TOOLSET:
        wanted = None  # "all" / "*" resolve to every toolset
    with _lock:
        previous = _state["toolsets"]
        if _state["all"] or (wanted is not None and previous is not None and wanted <= previous):
            op = None
        else:
            if wanted is None:
                _state["all"] = True
            _state["toolsets"] = (wanted or frozenset()) if previous is None else previous | (wanted or frozenset())
            _state["generation"] += 1
            op = "all" if wanted is None else "install" if previous is None else "widen"
    if op is not None:
        plugin_mod.set_plugin_load_filter(_admits)
        _log_receipt(op)
    _sync_active_manager()


def held_tools() -> dict[str, str]:
    """``{tool: its toolset}`` of the plugins the active home's discoveries held back and its settings would load."""

    from agent_runtime.upstream_doors import disabled_plugins, enabled_plugins
    from hermes_cli.config import load_config_readonly
    from hermes_cli.plugins_discovery import gate_manifest
    from hermes_constants import get_hermes_home

    home = _home_key(get_hermes_home())
    with _lock:
        if home in _held_tools:
            return _held_tools[home]
        held = dict(_held.get(home, {}))
    with_tools = [(row, manifest) for row, manifest in held.values() if row["tools"]]
    config = load_config_readonly()
    disabled, enabled = disabled_plugins(config), enabled_plugins(config)
    tools = {
        tool: toolset for row, manifest in with_tools
        # MUTATION: drop the gate and test_a_held_plugins_tools_are_known_by_name names a switched-off plugin's tool.
        if gate_manifest(manifest, disabled, enabled, frozenset(held)).action != "placeholder"
        for toolset, names in row["tools"].items() for tool in names
    }
    with _lock:
        return _held_tools.setdefault(home, tools)

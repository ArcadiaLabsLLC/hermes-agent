"""Which plugins a readied agent uses, so a process loads only those, each once.

Owner rulings 2026-11-22/23: "it should load only the plugins it uses", "load
each plugin once, and only the ones the readied agent uses", and on the upstream
footprint: "its fine as long as its a thin entry into upstream code". The thin
entries are ``hermes_cli.plugins.set_plugin_load_filter`` and
``PluginManager.load_admitted``; every decision about WHICH plugins lives here.

What a plugin uses is read off what it REGISTERS, never off its manifest's
names: ``eternia-harness`` registers ``skill_search`` into the builtin ``skills``
toolset, which no manifest field says. Two records say it, both taken the same
way (:func:`_trace_registrations`: each ``PluginContext.register_*`` call, a
tool by name under its toolset, and every other piece of manager state a load grew):

* the COMMITTED record, ``agent_runtime/chat_tools/plugin_uses.json``, for the plugins in
  Hermes's own tree (``scripts/dump_plugin_uses.py``;
  ``tests/agent_runtime/test_plugin_uses.py`` re-records it live);
* each home's LOCAL record, ``<home>/state/plugin_uses.json``, for every other
  plugin (a catalog or user plugin such as ``homeassistant``), keyed by name and
  version and written by the selecting process that first loads it. A plugin
  neither record knows is loaded and recorded; from then on it is held like the
  others.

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

import json
import logging
import os
import threading
import weakref
from collections.abc import Callable, Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

logger = logging.getLogger(__name__)

PLUGIN_USES_PATH = Path(__file__).resolve().parent / "plugin_uses.json"
PLUGIN_USES_SCHEMA_VERSION = 2
#: A home's record of the plugins the committed record does not know, under that home.
LOCAL_RECORD_PARTS = ("state", "plugin_uses.json")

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
RECORDED_RECEIPT = "plugin_uses op=recorded plugin=%s version=%s tools=%d registers=%d pid=%d"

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
#: home -> its local record, read once per process.
_local: dict[str, dict[str, dict[str, Any]]] = {}
#: home -> {plugin key: (its row, its manifest)} for the plugins this home's discoveries held back.
_held: dict[str, dict[str, tuple[dict[str, Any], Any]]] = {}
#: home -> what :func:`held_tools` answers, until that home's ``_held`` changes.
_held_tools: dict[str, dict[str, str]] = {}
#: plugin key -> registrations of a load in progress (plugins the committed record does not know).
_loading: dict[str, dict[str, Any]] = {}


def _reset() -> None:
    import sys

    with _lock:
        untrace = _state["untrace"]
        _state.update(enabled=False, toolsets=None, all=False, generation=0, untrace=None)
        _synced.clear()
        _local.clear()
        _held.clear()
        _held_tools.clear()
        _loading.clear()
    if untrace is not None:
        untrace()
    plugins = sys.modules.get("hermes_cli.plugins")
    if plugins is not None:
        plugins.set_plugin_load_filter(None)


register_process_state(__name__, _reset, holds=("_state", "_synced", "_local", "_held", "_held_tools", "_loading"))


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
    """A row as both records keep it: ``{"tools": {toolset: [tool, ...]}, "registers": [...]}``."""

    return {"tools": {toolset: sorted(names) for toolset, names in sorted(row["tools"].items())},
            "registers": sorted(row["registers"])}


def _read_rows(path: Path) -> dict[str, dict[str, Any]]:
    """The rows of a record; a row without the tools' names (an older record) is no row, so the plugin is recorded anew."""

    try:
        plugins = json.loads(path.read_text(encoding="utf-8")).get("plugins")
    except (OSError, ValueError, AttributeError):
        return {}
    return {
        str(key): row for key, row in (plugins if isinstance(plugins, dict) else {}).items()
        if isinstance(row, dict) and isinstance(row.get("tools"), dict) and isinstance(row.get("registers"), list)
    }


def record_plugin_uses() -> dict[str, dict[str, Any]]:
    """Discover every enabled plugin of the current home with its registrations recorded (:func:`_written`).

    Only the plugins that loaded here are recorded, and a platform that registered its tools without loading.
    """

    from hermes_cli import plugins as plugin_mod
    from hermes_cli.plugins_discovery import manifest_key

    recorded: dict[str, dict[str, Any]] = {}

    def on_register(key: str, name: str, args: tuple, kwargs: dict) -> None:
        _note_registration(recorded.setdefault(key, _blank()), name, args, kwargs)

    def on_load(_manager: Any, manifest: Any, grew: set[str]) -> None:
        if grew or manifest_key(manifest) in recorded:
            recorded.setdefault(manifest_key(manifest), _blank())["registers"].update(f"state:{n}" for n in grew)

    untrace = _trace_registrations(on_register, on_load)
    try:
        manager = plugin_mod.get_plugin_manager()
        manager.discover_and_load(force=True)
        loaded = {key for key, plugin in manager._plugins.items()
                  if plugin.enabled and not plugin.error and (not plugin.deferred or key in recorded)}
    finally:
        untrace()
    return {key: _written(recorded.get(key) or _blank()) for key in sorted(loaded)}


# ── the records ──────────────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def committed_plugin_uses() -> dict[str, dict[str, Any]]:
    """The committed record; an unreadable file is an empty record (every plugin admitted)."""

    return _read_rows(PLUGIN_USES_PATH)


def local_record_path(home: Path | str) -> Path:
    return Path(home).joinpath(*LOCAL_RECORD_PARTS)


def _home_key(home: Path | str) -> str:
    return str(Path(home).resolve())


def local_plugin_uses(home: Path | str) -> dict[str, dict[str, Any]]:
    """``home``'s local record: each row with the ``version`` it was taken of; unreadable = empty."""

    key = _home_key(home)
    with _lock:
        if key in _local:
            return _local[key]
    rows = _read_rows(local_record_path(home))
    with _lock:
        return _local.setdefault(key, rows)


def _write_local_row(home: Path | str, plugin: str, version: str, row: dict[str, Any]) -> None:
    from agent_runtime.vocabulary import write_json_atomic

    entry = {"version": version, **_written(row)}
    path = local_record_path(home)
    with _lock:
        local_plugin_uses(home)[plugin] = entry
        # merge onto the file: the other selecting process may have recorded meanwhile
        merged = {**_read_rows(path), plugin: entry}
        try:
            write_json_atomic(path, {"schema_version": PLUGIN_USES_SCHEMA_VERSION, "plugins": dict(sorted(merged.items()))})
        except OSError:
            logger.debug("plugin_uses local record not written for %s", plugin, exc_info=True)
            return
    logger.info(RECORDED_RECEIPT, plugin, version or "-", sum(map(len, entry["tools"].values())),
                len(entry["registers"]), os.getpid())


def record_row(key: str, version: Any, home: Path | str | None = None) -> dict | None:
    """What ``key`` registers: the committed row, else this home's row for this version, else ``None``."""

    row = committed_plugin_uses().get(key)
    if row is not None:
        return row
    if home is None:
        from hermes_constants import get_hermes_home

        home = get_hermes_home()
    local = local_plugin_uses(home).get(key)
    if local is None or local.get("version") != str(version or ""):
        return None
    return local


def _row_needed(row: dict | None, toolsets: frozenset[str]) -> bool:
    if row is None:
        return True  # unknown to both records: loaded, and recorded as it loads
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


def needed(key: str, toolsets: frozenset[str], record: dict | None = None) -> bool:
    """Whether a process readying agents with ``toolsets`` needs the plugin ``key``."""

    return _needed(key, (committed_plugin_uses() if record is None else record).get(key), toolsets)


def _needed(key: str, row: dict | None, toolsets: frozenset[str]) -> bool:
    return not (row is not None and key.startswith(DASHBOARD_ONLY)) and _row_needed(row, toolsets)


# ── the live recording ───────────────────────────────────────────────────────


def _live_register(key: str, name: str, args: tuple, kwargs: dict) -> None:
    if key in committed_plugin_uses():
        return
    with _lock:
        _note_registration(_loading.setdefault(key, _blank()), name, args, kwargs)


def _live_load(manager: Any, manifest: Any, grew: set[str]) -> None:
    from hermes_cli.plugins_discovery import manifest_key

    key = manifest_key(manifest)
    if key in committed_plugin_uses():
        return
    with _lock:
        row = _loading.pop(key, None) or _blank()
    row["registers"].update(f"state:{name}" for name in grew)
    home = getattr(manager, "home_path", None)
    version = str(getattr(manifest, "version", "") or "")
    if home is not None and record_row(key, version, home) is None:
        # MUTATION: drop this write and test_plugin_uses' "a plugin outside
        # the committed record is recorded on first load, then held" reddens.
        _write_local_row(home, key, version, row)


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
    row = record_row(key, getattr(manifest, "version", ""), home)
    if _needed(key, row, toolsets):
        return True
    with _lock:
        _held.setdefault(_home_key(home), {})[key] = (row, manifest)
        _held_tools.pop(_home_key(home), None)
    return False


def _log_receipt(op: str) -> None:
    from hermes_constants import get_hermes_home

    with _lock:
        toolsets, every = _state["toolsets"] or frozenset(), _state["all"]
    rows = {**local_plugin_uses(get_hermes_home()), **committed_plugin_uses()}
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

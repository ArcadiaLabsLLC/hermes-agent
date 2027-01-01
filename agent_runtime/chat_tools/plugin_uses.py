"""Which plugins Eternia's Hermes loads: each once for each agent, and a provider's when somebody asks for one.

Owner rulings 2026-11-22/23: "it should load only the plugins it uses", "load each plugin once", and on the upstream
footprint: "its fine as long as its a thin entry into upstream code". The thin entries are
``hermes_cli.plugins.set_plugin_load_filter`` and ``PluginManager.load_admitted``; every decision about WHICH lives here.

Held back are only Hermes's own plugins, and of those only the ones whose code names no registration but a provider's
(an image, video or speech service, a web search, a browser, delegation), or that sign people in to upstream's web
dashboard. One that names anything else, a tool, a hook, a messaging platform, is always loaded, and so is every
plugin a person installed. So no list of tools ever lacks one for it. It is read off the code and not off a load, since
what a load registers may hang on the keys and settings of the agent it was for.

What is held back comes when it is asked for, in the asking agent's home alone:

- whoever reads a kind of provider, in a turn or outside one, gets all of that kind loaded first
  (:func:`_load_what_is_asked_for`);
- the web dashboard, mounted when a web request asks for it, is not there before all that signs people in to it is
  (:func:`_load_the_dashboards_sign_ins`).
"""

from __future__ import annotations

import functools
import logging
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import function_in, register_process_state, when_whole

__layer__ = "stores"

logger = logging.getLogger(__name__)

#: A registration that brings a provider, and the label of the registry it goes to.
PROVIDER_KINDS = {"register_image_gen_provider": "Image gen", "register_video_gen_provider": "Video gen",
                  "register_web_search_provider": "Web", "register_browser_provider": "Browser",
                  "register_browser_page_backend": "Browser page backend", "register_tts_provider": "TTS",
                  "register_delegation_provider": "Delegation"}
_KINDS = frozenset(PROVIDER_KINDS.values())
#: What the plugins of this folder bring: they sign people in to upstream's web dashboard.
DASHBOARD = "dashboard_auth"
#: Every way a plugin's code adds something, wherever it stands: one named in a comment keeps the plugin loaded.
_ADDS = re.compile(rb"\b(?:register_\w*|subscribe|spawn_task)\b")

RECEIPT = "plugin_uses op=load home=%s loaded=%d pid=%d"

_lock = threading.RLock()
_state = {"enabled": False}
#: home -> what was asked for in it: kinds of provider, and the dashboard.
_asked: dict[str, set[str]] = {}
#: (home, kind) whose held plugins are loaded.
_brought: set[tuple[str, str]] = set()
#: a plugin's folder -> what it brings (:func:`brings`), read once per process.
_brings: dict[str, frozenset[str] | None] = {}
#: home -> {plugin key: what it brings} for the plugins this home's discoveries held back.
_held: dict[str, dict[str, frozenset[str]]] = {}


def _reset() -> None:
    with _lock:
        _state.update(enabled=False)
        for kept in (_asked, _brought, _brings, _held):
            kept.clear()
    plugins = sys.modules.get("hermes_cli.plugins")
    if plugins is not None:
        plugins.set_plugin_load_filter(None)


register_process_state(__name__, _reset, holds=("_state", "_asked", "_brought", "_brings", "_held"))


def _home_key(home: Path | str) -> str:
    return str(Path(home).resolve())


def brings(manifest: Any) -> frozenset[str] | None:
    """What the plugin may wait for, all of it: kinds of provider, or the dashboard. None: it may not wait."""

    # MUTATION: take a person's too and test_only_hermes_own_providers_wait reddens.
    if getattr(manifest, "source", "") != "bundled" or not manifest.path:
        return None
    if Path(manifest.path).parent.name == DASHBOARD:
        return frozenset({DASHBOARD})
    with _lock:
        if manifest.path in _brings:
            return _brings[manifest.path]
    try:
        names = {name.decode() for code in Path(manifest.path).rglob("*.py") for name in _ADDS.findall(code.read_bytes())}
    except OSError:  # its files are being replaced
        return None
    # MUTATION: leave out what is no provider and test_only_hermes_own_providers_wait reddens.
    found = frozenset(PROVIDER_KINDS[name] for name in names) if names and names <= set(PROVIDER_KINDS) else None
    with _lock:
        return _brings.setdefault(manifest.path, found)


def _admits(manifest: Any) -> bool:
    from hermes_cli.plugins_discovery import manifest_key
    from hermes_constants import get_hermes_home

    if (waits_for := brings(manifest)) is None:
        return True
    home = _home_key(get_hermes_home())  # the manager's own home: discovery runs inside its home scope
    with _lock:
        # MUTATION: take every home's and test_what_one_agent_uses_loads_nothing_for_another loads it for both.
        if waits_for & _asked.get(home, set()):
            return True
        _held.setdefault(home, {})[manifest_key(manifest)] = waits_for
    return False


def enable_selective_load() -> None:
    """Hold back what nobody has asked for, in THIS process: called before anything discovers."""

    from hermes_cli import plugins as plugin_mod

    _state["enabled"] = True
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


def _bring(kind: str) -> None:
    """Load what the active home holds back of *kind*, beside what it has."""

    from hermes_cli import plugins as plugin_mod
    from hermes_cli.plugins_loader import in_plugin_load_worker
    from hermes_constants import get_hermes_home

    home = _home_key(get_hermes_home())
    if (home, kind) in _brought or in_plugin_load_worker():  # a plugin that asks as it loads: its loader holds the lock
        return
    manager = plugin_mod.get_plugin_manager()
    # MUTATION: take no lock and test_two_chats_of_one_agent_at_once_both_get_its_providers has one that is short of some.
    with manager._discovery_lock:
        with _lock:
            _asked.setdefault(home, set()).add(kind)
            needed = [key for key, waits_for in _held.get(home, {}).items() if kind in waits_for]
            if needed:
                del _held[home]  # the load below gates every held plugin again
        if needed:
            manager.load_admitted()
            logger.info(RECEIPT, Path(home).name, len(needed), os.getpid())
        _brought.add((home, kind))


def _load_the_dashboards_sign_ins(_web_server: Any) -> None:
    """Before whoever imports the dashboard gets it, in every home as a start that holds nothing back does. What fails
    here fails that import, and the gateway answers that it has no dashboard."""

    from contextvars import Context

    from hermes_cli.plugins import discover_plugins
    from hermes_constants import get_process_hermes_home, set_hermes_home_override

    def load(home: str) -> None:
        set_hermes_home_override(home)
        discover_plugins()
        _bring(DASHBOARD)

    if not _state["enabled"]:
        return
    with _lock:
        homes = [*_held]
    # MUTATION: load none and test_the_dashboard_is_not_there_before_its_sign_ins finds it without one.
    for home in dict.fromkeys([*homes, _home_key(get_process_hermes_home())]):
        Context().run(load, home)

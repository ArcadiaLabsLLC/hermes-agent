"""The bundled edition runs only the plugins and hooks that come with it.

They run in Hermes's own process, and Eternia has no page that installs one. What comes with the program is told by
where the code lies, never by its name. The files in a Hermes home and ``plugins.enabled`` stay as they are.

Upstream finds them in several ways, and each asks here:

* the general sweep: its manifests, before a home's copy can win over the bundled one;
* the bundled folder, which the environment may name;
* memory, context, cron, computer use and secret stores: their one reader of a home's folder, ``plugin_loader``;
* model providers of a home, and packages that declare an entry point: upstream's ``installed_plugin_removal`` and
  ``in_process_import_refusal``, asked before code that did not come with Hermes is imported;
* the hook folders of a home;
* a home's dashboard plugins, whose ``plugin_api.py`` the web dashboard runs: the chat owner's own as it mounts the
  dashboard at the first web request, another agent's in a process of its own (``web_server_plugin_profiles``).

A scheduled job's script stays in the home too, and is a program of its own: it needs the shell of the agent whose home
it is. The job is kept, and its run says why it did not start.

:func:`hold_to_shipped_plugins` puts these in place as each module is imported. ``hermes_bootstrap`` calls it before
any of them is, and the phone's start does. The edition is asked at each call: at a process's start its stamp may not
be readable yet. The Developer Edition is upstream's. It puts in place what ``starts_itself``,
``manifests_parsed_once`` and ``around_upstream`` hold too.

In both editions Eternia's own plugins get longer to load than upstream's ten seconds (:data:`_OWN_LOADS_WITHIN_S`).
"""

from __future__ import annotations

import contextvars
import functools
import logging
import os
import sys
from pathlib import Path

from agent_runtime.vocabulary import function_in, on_import
from hermes_cli.fork_install import around_upstream, manifests_parsed_once, starts_itself
from hermes_cli.fork_install.start_watch import watch_the_start

logger = logging.getLogger(__name__)
_PLUGINS = Path(__file__).resolve().parents[2] / "plugins"
_WHY = "this edition runs only what comes with it"
_NO_SHELL = ("This job runs a script, and its agent has no shell on this computer. The job was kept; allow the terminal and "
             "code for this agent to run it.")
_said: set[str] = set()
#: Upstream's limit is for a plugin that hangs, and counts time in which a busy computer let this one do nothing: a chat
#: owner then started without Eternia's part. As long as an attach waits for an owner (``owner_change.ATTACH_SECONDS``).
_OWN_LOADS_WITHIN_S = 90.0
_loads_our_own: contextvars.ContextVar[bool] = contextvars.ContextVar("eternia_loads_its_own", default=False)


def only_shipped_plugins() -> bool:
    from agent_runtime.install_roots import installed_profile

    return installed_profile.toolsets_withheld()


def _comes_with_the_program(path: object) -> bool:
    # MUTATION: answer True and test_the_bundled_edition_runs_only_its_own_plugins reddens.
    # A package's own "path" is a module name, which is none of ours.
    return os.path.isabs(str(path or "")) and Path(os.path.realpath(str(path))).is_relative_to(_PLUGINS)


def _say(what: str) -> None:
    if what not in _said:
        _said.add(what)
        logger.warning("not loaded: %s (%s)", what, _WHY)


def _its_own_folders(collect):
    def manifests(*args, **kwargs):
        found = collect(*args, **kwargs)
        if not only_shipped_plugins():
            return found
        for manifest in found:
            if not _comes_with_the_program(manifest.path):
                _say(f"plugin {manifest.name} at {manifest.path}")
        return [manifest for manifest in found if _comes_with_the_program(manifest.path)]

    return manifests


def _its_own_folder(named):
    def folder():
        return _PLUGINS if only_shipped_plugins() else named()

    return folder


def _no_folder(users):
    def folder():
        return None if only_shipped_plugins() else users()

    return folder


def _removed(check):
    def removal(name, plugin_dir):
        if only_shipped_plugins() and not _comes_with_the_program(plugin_dir):
            from hermes_cli.plugin_catalog import RemovedEntry

            _say(f"plugin {name} at {plugin_dir}")
            return RemovedEntry(name=str(name), reason=_WHY)
        return check(name, plugin_dir)

    return removal


def _refused(check):
    def refusal(what, *, source="user", config=None):
        if source != "bundled" and only_shipped_plugins():
            _say(what)
            return f"{what} was not loaded: {_WHY}"
        return check(what, source=source, config=config)

    return refusal


def _marks_our_own(load):
    def bounded(plugin_key, ctx, fn):
        ours = plugin_key.startswith("eternia-") and _comes_with_the_program(ctx.manifest.path)
        token = _loads_our_own.set(ours)
        try:
            return load(plugin_key, ctx, fn)
        finally:
            _loads_our_own.reset(token)

    return bounded


def _longer_for_our_own(limit):
    def seconds():
        given = limit()  # 0: no limit at all
        # MUTATION: answer given and test_eternias_own_plugin_has_time_on_a_busy_computer loses it.
        return max(given, _OWN_LOADS_WITHIN_S) if given > 0 and _loads_our_own.get() else given

    return seconds


def _no_home_hooks(load):
    def held(registry):
        if not only_shipped_plugins():
            return load(registry)
        from hermes_constants import get_hermes_home

        folder = get_hermes_home() / "hooks"
        if folder.is_dir() and any(folder.iterdir()):
            _say(f"the hooks in {folder}")
        return None

    return held


def _its_own_dashboard_plugins(discover):
    def plugins(search_dirs=None):
        if only_shipped_plugins():
            # Before the scan: a home's page named as a shipped one would push the shipped one out.
            upstreams = sys.modules[discover.__module__]  # not imported by name: a phone ships no dashboard
            folders = upstreams._dashboard_plugin_search_dirs() if search_dirs is None else search_dirs
            search_dirs = [row for row in folders if _comes_with_the_program(row[0])]
        return discover(search_dirs)

    return plugins


def _with_the_agents_shell(run):
    def script(*args, **kwargs):
        from agent_runtime.install_roots import toolsets_withheld_from
        from hermes_constants import get_hermes_home

        if {"terminal", "code_execution"} & set(toolsets_withheld_from(get_hermes_home())):
            return False, _NO_SHELL
        return run(*args, **kwargs)

    return script


#: Module, function, and what holds it.
_HELD = (
    ("hermes_cli.plugins_discovery", "collect_directory_manifests", _its_own_folders),
    ("hermes_cli.plugin_identity", "bundled_plugins_dir", _its_own_folder),
    ("plugins.plugin_loader", "user_plugins_dir", _no_folder),
    ("hermes_cli.plugins_cmd_catalog", "installed_plugin_removal", _removed),
    ("hermes_cli.plugin_isolation", "in_process_import_refusal", _refused),
    ("gateway.hooks", "HookRegistry.discover_and_load", _no_home_hooks),
    ("hermes_cli.web_server_dashboard", "_discover_dashboard_plugins", _its_own_dashboard_plugins),
    ("cron.scheduler_script", "_run_job_script", _with_the_agents_shell),
    ("hermes_cli.plugins_loader", "run_with_load_deadline", _marks_our_own),
    ("hermes_cli.plugins_loader", "_resolve_plugin_load_timeout", _longer_for_our_own),
    *starts_itself.HELD,
    *manifests_parsed_once.HELD,
    *around_upstream.HELD,
)


def _hold(qualname: str, hold, module) -> None:
    owner, name, function, _wrapper = function_in(module, qualname)
    if not getattr(function, "asks_for_shipped", False):
        held = functools.wraps(function)(hold(function))
        held.asks_for_shipped = True
        setattr(owner, name, held)


def _hold_back_what_nobody_uses(plugins) -> None:
    from agent_runtime.chat_tools.plugin_uses import select_in_the_chats_program

    select_in_the_chats_program(plugins)


def hold_to_shipped_plugins() -> None:
    """Once a process, before upstream's loaders are imported."""

    for module, qualname, hold in _HELD:
        rebind = functools.partial(_hold, qualname, hold)
        if module in sys.modules:
            rebind(sys.modules[module])
        on_import(module, ("shipped", qualname), rebind)
    on_import("hermes_cli.plugins", "only-what-is-used", _hold_back_what_nobody_uses)
    watch_the_start()

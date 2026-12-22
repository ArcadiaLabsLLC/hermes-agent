"""The bundled edition loads only the plugins that come with it (coordinator 2026-12-22, for the owner's list).

A plugin runs in Hermes's own process. Eternia has no page that installs one, and before the approval rule of 2026-12-22
an agent's file tools could write one, so one that lies in a Hermes home is not known to be a person's. What comes with
the program is told by where the code lies, never by its name: a planted ``eternia-harness`` would otherwise replace
the real one, and its guards. The folder and ``plugins.enabled`` stay as they are.

Upstream finds plugins in several ways, and each asks here:

* the general sweep: its manifests, before a home's copy can win over the bundled one (:func:`shipped`);
* the bundled folder, which the environment may name (:func:`shipped_plugins_dir`);
* memory, context, cron, computer use and secret stores: their one reader of a home's folder, ``plugin_loader``;
* model providers of a home, and packages that declare an entry point: upstream's ``installed_plugin_removal`` and
  ``in_process_import_refusal``, asked before code that did not come with Hermes is imported.

The Developer Edition is upstream's.
"""

from __future__ import annotations

import functools
import logging
import os
from pathlib import Path

__layer__ = "stores"
__all__ = ["hold_plugins_to_the_shipped", "only_shipped_plugins", "shipped", "shipped_plugins_dir"]

logger = logging.getLogger(__name__)
_PLUGINS = Path(__file__).resolve().parents[2] / "plugins"
_WHY = "this edition loads only the plugins that come with it"
_said: set[str] = set()


def only_shipped_plugins() -> bool:
    from agent_runtime.install_roots import installed_profile

    return installed_profile.toolsets_withheld()


def _comes_with_the_program(path: object) -> bool:
    # MUTATION: answer True and every case of test_a_plugin_that_did_not_come_with_the_program_never_runs reddens.
    return bool(path) and Path(os.path.realpath(str(path))).is_relative_to(_PLUGINS)


def _say(what: str) -> None:
    if what not in _said:
        _said.add(what)
        logger.warning("plugin not loaded: %s (%s)", what, _WHY)


def shipped(manifests: list) -> list:
    """*manifests* less those whose code did not come with the program."""

    if not only_shipped_plugins():
        return manifests
    kept = [manifest for manifest in manifests if _comes_with_the_program(manifest.path)]
    for manifest in manifests:
        if manifest not in kept:
            _say(f"{manifest.name} at {manifest.path}")
    return kept


def shipped_plugins_dir() -> Path | None:
    """The program's own bundled folder, whatever ``HERMES_BUNDLED_PLUGINS`` names; None leaves it to upstream."""

    return _PLUGINS if only_shipped_plugins() else None


def _removed(check):
    @functools.wraps(check)
    def removal(name, plugin_dir):
        if only_shipped_plugins() and not _comes_with_the_program(plugin_dir):
            from hermes_cli.plugin_catalog import RemovedEntry

            _say(f"{name} at {plugin_dir}")
            return RemovedEntry(name=str(name), reason=_WHY)
        return check(name, plugin_dir)

    return removal


def _refused(check):
    @functools.wraps(check)
    def refusal(what, *, source="user", config=None):
        if source != "bundled" and only_shipped_plugins():
            _say(what)
            return f"{what} was not loaded: {_WHY}"
        return check(what, source=source, config=config)

    return refusal


def hold_plugins_to_the_shipped() -> None:
    """Called by ``hermes_cli.plugins`` as it is imported, which every one of those loaders does first."""

    from hermes_cli import plugin_isolation, plugins_cmd_catalog

    plugins_cmd_catalog.installed_plugin_removal = _removed(plugins_cmd_catalog.installed_plugin_removal)
    plugin_isolation.in_process_import_refusal = _refused(plugin_isolation.in_process_import_refusal)

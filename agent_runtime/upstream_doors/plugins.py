"""The CLI's plugin filters and the loader's module eviction operation.

Use the CLI exports the caller patches. The caller reads configuration once and
applies the native manifest gate. Neither filter performs discovery.

Hook-PR rows:
- ``FH-UP-PLUGIN-ADMISSION-READS-BOTH-LISTS-FROM-ONE-CONFIG``
- ``FH-UP-THE-PLUGIN-LOADER-PUBLISHES-MODULE-EVICTION``
"""

from __future__ import annotations

from typing import Any

__layer__ = "models"
__all__ = [
    "disabled_plugins",
    "enabled_plugins",
    "evict_plugin_modules",
]


def disabled_plugins(config: Any) -> set[str]:
    """Plugins explicitly denied by this configuration."""
    from hermes_cli.plugins import _get_disabled_plugins

    return _get_disabled_plugins(config)


def enabled_plugins(config: Any) -> set[str] | None:
    """Preserve the distinction between an absent and an empty opt-in list."""
    from hermes_cli.plugins import _get_enabled_plugins

    return _get_enabled_plugins(config)


def evict_plugin_modules(module_name: str) -> None:
    """Evict the previous module tree before restoring a saved plugin."""
    from hermes_cli.plugins_loader import _evict_modules

    _evict_modules(module_name)

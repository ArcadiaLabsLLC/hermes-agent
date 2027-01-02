"""What this process has loaded: modules and bytes of source per package, and whose each is.

Read off ``sys.modules`` when asked; nothing is recorded before. Names and sizes only: a plugin's own name is a person's
choice, so plugins count together. It cannot say who brought a package in: ``scripts/loaded_code.py`` starts a process
of its own for that.
"""

from __future__ import annotations

import os
import sys
from functools import cache
from pathlib import Path
from typing import Any

__layer__ = "models"
__all__ = ["named_module", "package_and_owner", "plugin_kind", "what_is_loaded"]

_ROOT = str(Path(__file__).resolve().parents[2]) + os.sep
#: Fork code that lies in an engine package; the rest of ours is ``agent_runtime``.
_OURS = ("agent_runtime", "hermes_cli.harness_parts", "hermes_cli.fork_install", "hermes_cli.fork_postinstall")
_OUR_PLUGINS = ("eternia_harness", "eternia_lens")


def package_and_owner(name: str, file: str) -> tuple[str, str]:
    top = name.partition(".")[0]
    if top == "hermes_plugins":
        return top, "engine"
    two = ".".join(name.split(".")[:2])
    if name.startswith(_OURS):
        return two, "ours"
    if "site-packages" in file:
        return top, "libraries"
    return (two, "engine") if file.startswith(_ROOT) else (top, "python")


def what_is_loaded() -> dict[str, Any]:
    """``{"modules", "bytes", "owners": {owner: {"modules", "bytes"}}, "packages": [{"name", "owner", "modules", "bytes"}]}``,
    the largest package first. ``bytes`` is the source's size, or the library file's: a measure to compare with, not memory."""
    packages: dict[str, dict[str, Any]] = {}
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None) or ""
        package, owner = package_and_owner(name, file or next(iter(getattr(module, "__path__", ())), ""))
        try:
            size = os.stat(file).st_size if file else 0
        except OSError:
            size = 0
        row = packages.setdefault(package, {"name": package, "owner": owner, "modules": 0, "bytes": 0})
        row["modules"] += 1
        row["bytes"] += size
    owners: dict[str, dict[str, int]] = {}
    for row in packages.values():
        total = owners.setdefault(row["owner"], {"modules": 0, "bytes": 0})
        for key in total:
            total[key] += row[key]
    return {"modules": sum(row["modules"] for row in packages.values()), "bytes": sum(row["bytes"] for row in packages.values()),
            "owners": owners, "packages": sorted(packages.values(), key=lambda row: (-row["bytes"], row["name"]))}


_named: dict[str, str | None] = {}


def named_module(file: str, names: dict[str, Any]) -> str | None:
    """The name of this module if it came with the program, None for any other: a plugin's own name is a person's choice,
    wherever it lies. The copy each agent's home has of a plugin counts under the one name."""

    if file in _named:
        return _named[file]
    name = str(names.get("__name__") or "")
    if name.startswith("hermes_plugins."):
        # A copy for one home is ``hermes_plugins.<plugin>__home_<digest>``, its modules below that.
        # MUTATION: keep the end of it and test_a_plugin_is_named_only_where_it_is_our_own finds the mark of a home.
        plugin, *within = name.split(".")[1:]
        plugin = plugin.partition("__home_")[0]
        ours = plugin in _OUR_PLUGINS and file.startswith(f"{_ROOT}plugins{os.sep}{plugin.replace('_', '-')}{os.sep}")
        name = ".".join(("hermes_plugins", plugin, *within))
    else:
        place = file[len(_ROOT):].removesuffix(".py").removesuffix(f"{os.sep}__init__").replace(os.sep, ".")
        ours = file.startswith(_ROOT) and not name.startswith("plugins.") and name in ("__main__", place)
    _named[file] = name if ours else None
    return _named[file]


def plugin_kind(file: str) -> str | None:
    """``plugins/<kind>`` for a plugin in one of the program's own folders, whoever made it."""

    kind = file[len(_ROOT) + len("plugins/"):].partition(os.sep)[0] if file.startswith(f"{_ROOT}plugins{os.sep}") else ""
    return f"plugins/{kind}" if kind in _plugin_kinds() else None


@cache
def _plugin_kinds() -> frozenset[str]:
    """The folders the program sorts its plugins into: each holds plugins and is none itself."""

    def is_plugin(folder: Path) -> bool:
        return (folder / "plugin.yaml").is_file()

    return frozenset(folder.name for folder in Path(_ROOT, "plugins").iterdir() if folder.is_dir() and not is_plugin(folder)
                     and any(is_plugin(within) for within in folder.iterdir()))

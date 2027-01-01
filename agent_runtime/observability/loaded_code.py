"""What this process has loaded: modules and bytes of source per package, and whose each is.

Read off ``sys.modules`` when asked; nothing is recorded before. Names and sizes only: a plugin's own name is a person's
choice, so plugins count together. It cannot say who brought a package in: ``scripts/loaded_code.py`` starts a process
of its own for that.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

__layer__ = "models"
__all__ = ["what_is_loaded"]

_ROOT = str(Path(__file__).resolve().parents[2]) + os.sep
#: Fork code that lies in an engine package; the rest of ours is ``agent_runtime``.
_OURS = ("agent_runtime", "hermes_cli.harness_parts", "hermes_cli.fork_install", "hermes_cli.fork_postinstall")


def _package_and_owner(name: str, file: str) -> tuple[str, str]:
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
        package, owner = _package_and_owner(name, file or next(iter(getattr(module, "__path__", ())), ""))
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

"""A package door that serves its names lazily (PEP 562), shared by every door that must not import eagerly.

A door whose modules import things that import the door back (the devices door, the chat-tools door, the
fork plugins' doors) cannot import its modules at load: that closes an import cycle. It binds
``__getattr__ = lazy_door(__name__, TABLE)`` instead, and a name is imported on first read.

Layer ``models``, standard library only, so a door at any layer may bind it (it was in ``plugin_doors``, a
``wiring`` module, which made every lower door that used it an upward import).
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from typing import Any

__layer__ = "models"

__all__ = ["lazy_door"]


def lazy_door(module: str, table: Mapping[str, str]) -> Callable[[str], Any]:
    """A module ``__getattr__`` (PEP 562) serving ``table``'s names: ``name`` -> ``"<module>"`` (the same name
    there) or ``"<module>:<attr>"`` (renamed at the door). A name whose source is any submodule of the door,
    however deep, whose last segment is that name (``"<door>.<name>"``, ``"<door>.<pkg>.<name>"``) is the
    submodule itself. Resolved on every read, never cached, so a test that replaces a name on its own module
    is what every caller of the door gets."""

    def __getattr__(name: str) -> Any:
        spec = table.get(name)
        if spec is None:
            raise AttributeError(f"module {module!r} has no attribute {name!r}")
        source, _, attr = spec.partition(":")
        imported = importlib.import_module(source)
        if not attr and source.startswith(f"{module}.") and source.rpartition(".")[2] == name:
            return imported
        return getattr(imported, attr or name)

    return __getattr__

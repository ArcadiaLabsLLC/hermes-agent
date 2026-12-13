"""The contract catalog as ``tui_gateway.contracts`` declares it itself — what the generator renders.

``tui_gateway.contracts.registry``'s four tables are filled at package import (the topic
modules, the recovery seam, ``canonical``) and then GROW: importing ``tui_gateway.server`` runs
the fork lanes' ``declare_contracts()``, which add ``eternia.subagents.*``, the skills /
permission / app-function methods and a second ``SubagentSteerParams``. Those must stay in the
live tables (``test_generated.py::test_catalog_covers_the_whole_wire`` checks the tables against
``server._methods``), but upstream's TypeScript + OpenRPC must not depend on which modules the
rendering process imported first. So the package's ``__init__`` calls :func:`freeze` as its last
statement (the one copy, taken then — importing this module does nothing),
and ``scripts/gen_gateway_contracts.py`` renders these copies instead of the live tables (FH-FORK-CONTRACTS-MUTATE-RENDERED-REGISTRY; owner ruling 2026-10-27).
"""

from __future__ import annotations
__layer__ = "models"

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tui_gateway.contracts.registry import EventContract, MethodContract, ServerRequestContract

    METHODS: dict[str, MethodContract]
    CANONICAL_METHODS: dict[str, MethodContract]
    SERVER_REQUESTS: dict[str, ServerRequestContract]
    EVENTS: dict[str, EventContract]

__all__ = ["CANONICAL_METHODS", "EVENTS", "METHODS", "SERVER_REQUESTS", "freeze"]

_TABLES = ("METHODS", "CANONICAL_METHODS", "SERVER_REQUESTS", "EVENTS")
_copy: dict[str, dict] | None = None


def freeze() -> None:
    """Copy the live tables as they stand now — the package's own catalog.

    Called once, from the end of ``tui_gateway/contracts/__init__.py``; a later call (a reload)
    re-takes the copy, so the snapshot always equals the catalog the package itself declares."""
    global _copy
    from tui_gateway.contracts import registry

    _copy = {name: dict(getattr(registry, name)) for name in _TABLES}


def __getattr__(name: str):
    if name not in _TABLES:
        raise AttributeError(name)
    if _copy is None:
        import tui_gateway.contracts  # noqa: F401 — its last statement calls freeze()
    return _copy[name]

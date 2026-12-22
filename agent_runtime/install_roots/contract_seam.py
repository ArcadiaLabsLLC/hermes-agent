"""Which contract registry the gateway reads: pydantic's, or the generated catalog (phone profile).

The gateway validates its wire against the pydantic models in ``tui_gateway/contracts/``
(``registry.validate_params`` answers ``4000`` for an unknown key; results and payloads are
checked and logged). pydantic is ``pydantic-core`` (Rust), which a phone cannot load, and the
phone runs this same gateway in-process (``agent_runtime.chats.sessions.conversations.in_process_peer``). So
every runtime reader of the registry reads it through :data:`gateway_contracts` here, and the profile
switch ``tui_gateway.pydantic_contracts`` (default on) picks the implementation:

* on (desktop) — ``tui_gateway.contracts.registry``, unchanged;
* off (phone) — :mod:`agent_runtime.install_roots.contract_catalog`: the same catalog rendered from those
  models to plain data, with a pure-Python SHAPE validator (unknown keys, missing required
  keys, nested models and unions — never value types).

Why shape and not types is the phone's boundary: the check the gateway performs on params is
the unknown-key one (a client and a backend of different versions), which the shape answers
exactly (measured against pydantic in ``tests/tui_gateway/test_contract_catalog.py``); the
result / payload checks only log in production and gate the desktop suite, where the models
are; and the phone's one client ships in the same binary as this gateway, generated from the
same models (``apps/shared/src/gateway-contract.generated.ts``), so a value of the wrong type
has no version to come from.
"""

from __future__ import annotations
__layer__ = "policy"

import importlib.util
import sys
from types import ModuleType

__all__ = ["catalog_forced_in_this_process", "contract_registry", "gateway_contracts", "publish_catalog_without_pydantic",
           "pydantic_contracts_enabled", "use_catalog_in_this_process"]

_catalog_forced = False


def use_catalog_in_this_process() -> None:
    """Read the generated catalog in this process whatever the profile says (owner 2026-10-22,
    RT-WORKER-BOOT-PYDANTIC-CONTRACTS): a desktop conversation worker validates its wire with the
    phone's shape validator, so its boot never imports pydantic's contract package (~1.1 s).
    ``validate_params`` returns params unchanged on both registries, so the swap is behaviour-
    identical for the methods a worker serves. Call it before ``tui_gateway.server`` is imported:
    :mod:`agent_runtime.serve.rpc.gateway_extensions` reads :func:`catalog_forced_in_this_process` at import."""
    global _catalog_forced
    _catalog_forced = True


def catalog_forced_in_this_process() -> bool:
    return _catalog_forced


def pydantic_contracts_enabled() -> bool:
    """``tui_gateway.pydantic_contracts`` — off in a profile that ships no pydantic, and in a
    process that called :func:`use_catalog_in_this_process`."""
    if _catalog_forced:
        return False
    from agent_runtime.install_roots.distribution_switch import config_switch

    return config_switch("tui_gateway", "pydantic_contracts", default=True)


def contract_registry() -> ModuleType:
    """The registry module the profile switch selects (see the module docstring)."""
    if pydantic_contracts_enabled():
        from tui_gateway.contracts import registry as pydantic_registry

        return pydantic_registry
    import agent_runtime.install_roots.contract_catalog as contract_catalog

    return contract_catalog


class _Registry:
    """``tui_gateway.contracts.registry``'s attributes, resolved through the switch on each read."""

    __slots__ = ()

    def __getattr__(self, name: str):
        return getattr(contract_registry(), name)

    def __repr__(self) -> str:
        return "<gateway contract registry (tui_gateway.pydantic_contracts)>"


gateway_contracts = _Registry()


def publish_catalog_without_pydantic() -> None:
    """Where pydantic does not ship (a phone), serve the catalog under ``tui_gateway.contracts.registry``.

    Upstream code that imports the registry by its own name, never through :data:`gateway_contracts`
    (``tui_gateway.connection_capabilities``, which answers the in-process worker's ``client.capabilities``),
    would import the pydantic package and fail; every phone turn then failed "could not open the chat's
    gateway". The session authority reads two more by name: the registry's canonical half and
    ``canonical_hello``'s one bound (``gateway.session_hello``). Call it before ``tui_gateway.server`` is imported."""
    if "tui_gateway.contracts.registry" in sys.modules or importlib.util.find_spec("pydantic") is not None:
        return
    import agent_runtime.install_roots.contract_catalog as contract_catalog

    package, hello = ModuleType("tui_gateway.contracts"), ModuleType("tui_gateway.contracts.canonical_hello")
    hello.MAX_HELLO_SESSIONS = contract_catalog.MAX_HELLO_SESSIONS
    package.__path__, package.registry, package.canonical_hello = [], contract_catalog, hello
    sys.modules.update({"tui_gateway.contracts": package, "tui_gateway.contracts.registry": contract_catalog,
                        "tui_gateway.contracts.canonical_hello": hello})

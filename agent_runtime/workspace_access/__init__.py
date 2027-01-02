"""The one account access rule: who may read or change a workspace or a realm, asked by every surface (the fork
feature ``workspace-access``, lowest in workspaces' slot).

Modules, lowest first:

- ``access``: The one account access rule: who may read or change a workspace or a realm, asked by every surface.
- ``only_read``: whether an account reads a shared realm and is known not to publish it.

The surface is served lazily (PEP 562, ``lazy_door``), so reading one name loads only its module.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "Access": "agent_runtime.workspace_access.access",
    "AccessCheck": "agent_runtime.workspace_access.access",
    "AccessReader": "agent_runtime.workspace_access.access",
    "Intent": "agent_runtime.workspace_access.access",
    "OPERATOR": "agent_runtime.workspace_access.access",
    "Readable": "agent_runtime.workspace_access.access",
    "add_answer_listener": "agent_runtime.workspace_access.access",
    "WorkspaceAccessUnknown": "agent_runtime.workspace_access.access",
    "account_may_only_read": "agent_runtime.workspace_access.only_read",
    "account_workspace_list": "agent_runtime.workspace_access.access",
    "account_workspaces": "agent_runtime.workspace_access.access",
    "known_only_read": "agent_runtime.workspace_access.only_read",
    "may_only_read": "agent_runtime.workspace_access.only_read",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__

"""The native conversation turn's permission mode, bound per turn in the worker (design D2.07).

The SERVE resolves what a conversation turn may do (``tool_permissions.
permission_options_for_subject``, the operator lane's resolver) and, before
``prompt.submit``, tells the worker the MODE for that turn's execution id through
:data:`METHOD`. The worker derives the block itself
(``extra_blocked_tools_for_permission_mode``), because that table reads the Launcher
catalog registered in the process it runs in, and binds it for the turn through the
existing ``worker_app_functions.bind_app_function_turn`` / ``reset_app_function_turn`` seam.

Owner ruling 2026-10-15: read-only unless allowed. A turn the serve did not admit (no
execution id) or whose mode never arrived (or arrived for another execution) binds the
``read_only`` block and logs ``permission_bind_missing``; a turn with something to block refuses to run when
the eternia-harness doors (the ``llm_request`` middleware and the ``pre_tool_call``
hook) are not installed, rather than running unfiltered.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"
__all__ = ["METHOD", "TurnPermission", "app_functions_enabled", "bind", "declare_contracts", "register", "remember", "reset"]

logger = logging.getLogger(__name__)

METHOD = "eternia.permission.bind"

#: A mode handed over and never claimed by its turn (the submit failed) must not grow
#: without bound; the oldest are dropped first.
_PENDING_CAP = 256


class _PendingModes:
    """The modes handed over for turns of this worker, by execution id, until each turn takes its own."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._modes: dict[str, str] = {}

    def reset(self) -> None:
        with self._lock:
            self._modes.clear()

    def remember(self, execution_id: str, mode: str) -> None:
        with self._lock:
            self._modes.pop(execution_id, None)
            self._modes[execution_id] = mode
            while len(self._modes) > _PENDING_CAP:
                self._modes.pop(next(iter(self._modes)))

    def take(self, execution_id: str) -> str | None:
        with self._lock:
            return self._modes.pop(execution_id, None)


_PENDING = _PendingModes()
register_process_state(__name__, _PENDING.reset, holds=("_PENDING",))


@dataclass(frozen=True)
class TurnPermission:
    execution_id: str
    mode: str
    missing: bool = False


def declare_contracts() -> None:
    from tui_gateway.contracts import registry
    from tui_gateway.contracts.base import Result
    from tui_gateway.contracts.common import SessionParams

    if METHOD in registry.METHODS:
        return

    class PermissionBindParams(SessionParams):
        execution_id: str
        permission_mode: str

    class PermissionBindResult(Result):
        bound: bool

    registry.method(METHOD, params=PermissionBindParams, result=PermissionBindResult)


def _handle(rid, params):
    execution_id = str(params.get("execution_id") or "").strip()
    mode = str(params.get("permission_mode") or "").strip()
    if not execution_id or not mode:
        return {"jsonrpc": "2.0", "id": rid, "error": {
            "code": 4000, "message": "execution_id and permission_mode are required."}}
    remember(execution_id, mode)
    return {"jsonrpc": "2.0", "id": rid, "result": {"bound": True}}


def register(server, *, contracts: bool) -> None:
    """Installed with the other fork methods at gateway import (``gateway_extensions``), which hands in
    whether the profile reads pydantic's contract registry (``contracts``)."""
    if contracts:
        declare_contracts()
    server.register_method(METHOD, _handle)


def remember(execution_id: str, mode: str) -> None:
    _PENDING.remember(execution_id, mode)


def _doors_installed() -> bool:
    from hermes_cli.plugins import has_hook, has_middleware

    return bool(has_middleware("llm_request")) and bool(has_hook("pre_tool_call"))


def turn_permission(session: dict) -> TurnPermission:
    """This turn's mode. A turn the serve did not admit (no execution id) or whose mode
    never arrived is ``read_only`` and logged — read-only unless allowed."""

    from agent_runtime.vocabulary import PERMISSION_MODE_READ_ONLY

    execution = (session or {}).get("native_execution") or {}
    execution_id = str(execution.get("id") or "").strip()
    if not execution_id:
        logger.warning("permission_bind_missing execution_id=- reason=not_admitted mode=%s", PERMISSION_MODE_READ_ONLY)
        return TurnPermission("", PERMISSION_MODE_READ_ONLY, missing=True)
    mode = _PENDING.take(execution_id)
    if mode is None:
        logger.warning("permission_bind_missing execution_id=%s mode=%s", execution_id, PERMISSION_MODE_READ_ONLY)
        return TurnPermission(execution_id, PERMISSION_MODE_READ_ONLY, missing=True)
    return TurnPermission(execution_id, mode)


def app_functions_enabled(session):
    """Whether ``session`` is an Eternia chat that gets the app-function tools (a direct TUI session never does)."""

    return (session or {}).get("source") == "eternia_intelligence"


def bind(sid, session):
    """Bind this turn's block for its session ids; a token for :func:`reset`, or ``None``."""

    from agent_runtime.chat_tools import RUN_TOOL_BLOCKS, extra_blocked_tools_for_permission_mode

    if not app_functions_enabled(session):
        return None  # a direct TUI session is never touched
    permission = turn_permission(session)
    block = extra_blocked_tools_for_permission_mode(permission.mode)
    if block and not _doors_installed():
        raise RuntimeError("tool-block doors are not installed")
    return RUN_TOOL_BLOCKS.bind(block, session_ids=(sid, (session or {}).get("session_key")))


def reset(token) -> None:
    from agent_runtime.chat_tools import RUN_TOOL_BLOCKS

    if token is not None:
        RUN_TOOL_BLOCKS.reset(token)
